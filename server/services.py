"""Dịch vụ kiểm chứng + đồ thị sống + hàng đợi duyệt + tác vụ nền.

Đồ thị sống: bản sao làm việc của đồ thị, khởi tạo từ đồ thị sau lượt chạy mặc định (hoặc đồ thị gốc). Có CSDL đồ thị
(DCG_GRAPH_DB) thì nằm trong CSDL với gid "live"; không có thì là file data/app/live_graph.json. Mọi phép ghi qua dịch vụ (được cho qua, hoặc được người duyệt chấp nhận) và mọi phép ghi của agent
chạy từ giao diện đều vào đây. Các file đồ thị của repo không bao giờ bị sửa.
"""
from __future__ import annotations

import contextlib
import io
import os
import queue
import shutil
import sys
import threading
import time
import traceback
import uuid

from dcg import critics as critic_catalog
from dcg.common import read_json, write_json
from dcg.gates import make_context
from dcg.store import GraphStore

from . import repo
from .config import settings
from .db import DB, dumps, loads, now


# ================================================================ đồ thị sống
class LiveGraph:
    def __init__(self):
        self._store: GraphStore | None = None
        self.lock = threading.RLock()

    @property
    def meta_path(self):
        return settings.app_dir / "live_meta.json"

    def meta(self) -> dict:
        return read_json(self.meta_path) if self.meta_path.exists() else {}

    def store(self) -> GraphStore:
        with self.lock:
            if self._store is None:
                if settings.graph_db:
                    from dcg.graphdb import connect, graph_exists
                    conn = connect(settings.graph_db)
                    if not graph_exists(conn, "live"):
                        self.reset(self._default_source())
                    self._store = GraphStore.from_db(conn, "live", rels=repo.relations(), corpus=repo.corpus())
                else:
                    if not settings.live_graph_path.exists():
                        self.reset(self._default_source())
                    self._store = GraphStore.load(settings.live_graph_path, rels=repo.relations(),
                                                  corpus=repo.corpus())
            return self._store

    @staticmethod
    def _default_source() -> str:
        return settings.default_run if repo.has_graph(settings.default_run) else "base"

    def reset(self, source: str):
        with self.lock:
            settings.app_dir.mkdir(parents=True, exist_ok=True)
            if settings.graph_db:
                from dcg.graphdb import DBGraph
                src = repo.graph(source)
                if src is None:
                    raise FileNotFoundError(f"không có đồ thị nguồn: {source}")
                DBGraph.copy(src.kg.conn, src.kg.gid, "live", rels=repo.relations())
            else:
                src = repo.graph_path(source)
                if not src.exists():
                    raise FileNotFoundError(f"không có đồ thị nguồn: {source}")
                shutil.copyfile(src, settings.live_graph_path)
            write_json(self.meta_path, {"source": source, "created_at": now(), "writes": 0,
                                        "store": "db" if settings.graph_db else "json"})
            self._store = None

    def apply(self, write: dict, evidence: list, provenance: dict | None, created_by: str) -> dict:
        prov = (provenance or {}).get("sentences") or [[v["title"], v["sid"]] for v in evidence
                                                       if v.get("type") == "sentence" and v.get("title") is not None]
        used = (provenance or {}).get("edges") or [v["edge_id"] for v in evidence if v.get("type") == "edge"]
        origin = write.get("origin") or ("AGENT_TEXT" if prov else "AGENT_DERIVED")
        with self.lock:
            st = self.store()
            r = st.add_edge(write["head"], write["relation"], write["tail"], provenance=prov, origin=origin,
                            evidence_edges=used, created_by=created_by)
            st.save()
            m = self.meta()
            m["writes"] = m.get("writes", 0) + (r["status"] == "added")
            m["updated_at"] = now()
            write_json(self.meta_path, m)
        return r

    def status(self) -> dict:
        st = self.store()
        n, m = st.counts()
        return {**self.meta(), "nodes": n, "edges": m, "backend": st.backend}


# ================================================================ dịch vụ kiểm chứng
class Verifier:
    def __init__(self, db: DB, live: LiveGraph):
        self.db, self.live = db, live
        self._critics: dict = {}
        self._lock = threading.Lock()

    def critic(self, name: str):
        with self._lock:
            if name not in self._critics:
                self._critics[name] = critic_catalog.make(name, rels=repo.relations())
            return self._critics[name]

    def _log(self, kind, critic, client, request, result, error, t0) -> int:
        cur = self.db.execute(
            """INSERT INTO verify_calls(kind, critic, client, request, verdict, reason, reason_code, error,
               latency_ms, created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (kind, critic, client, dumps(request), (result or {}).get("verdict"), (result or {}).get("reason"),
             (result or {}).get("reason_code"), error, int((time.time() - t0) * 1000), now()))
        return cur.lastrowid

    def traversal(self, question, path, action, context=None, critic="rule", client=None,
                  action_provenance=None, path_provenances=None, read_titles=None) -> dict:
        t0 = time.time()
        if context is None and (action_provenance or path_provenances or read_titles):
            context = make_context(repo.corpus(), path_provenances or [], action_provenance or [], read_titles or [])
        req = {"question": question, "path": path, "action": action, "context": context}
        try:
            result = self.critic(critic).traversal_gate(question, path, action, context=context)
        except BaseException as e:  # noqa: BLE001 — SystemExit khi thiếu key LLM
            cid = self._log("traversal", critic, client, req, None, str(e), t0)
            raise VerifyError(str(e), cid) from None
        cid = self._log("traversal", critic, client, req, result, None, t0)
        return {"call_id": cid, "critic": critic, "result": result}

    def write(self, write, evidence, provenance=None, critic="rule", client=None, apply=False, question=None,
              source="verify") -> dict:
        t0 = time.time()
        evidence = fill_evidence(evidence or [])
        req = {"write": write, "evidence": evidence, "provenance": provenance, "question": question}
        try:
            result = self.critic(critic).construction_gate(write, evidence, provenance or {})
        except BaseException as e:  # noqa: BLE001
            cid = self._log("construction", critic, client, req, None, str(e), t0)
            raise VerifyError(str(e), cid) from None
        cid = self._log("construction", critic, client, req, result, None, t0)
        out = {"call_id": cid, "critic": critic, "result": result, "queued_for_review": False, "applied": None}
        if result["verdict"] != "ACCEPT":
            self.db.execute(
                """INSERT OR IGNORE INTO review(source, ref, critic, critic_verdict, critic_reason_code, critic_reason,
                   payload, created_at) VALUES(?,?,?,?,?,?,?,?)""",
                (source, str(cid), critic, result["verdict"], result.get("reason_code"), result.get("reason"),
                 dumps(req), now()))
            out["queued_for_review"] = True
        elif apply:
            out["applied"] = self.live.apply(write, evidence, provenance, created_by=f"verify:{cid}")
        return out


class VerifyError(Exception):
    def __init__(self, message, call_id):
        super().__init__(message)
        self.call_id = call_id


def fill_evidence(evidence: list) -> list:
    """Câu bằng chứng chỉ có (title, sid) → điền nội dung câu từ kho văn bản."""
    corpus = repo.corpus()
    out = []
    for v in evidence:
        v = dict(v)
        if v.get("type") == "sentence" and not v.get("text") and v.get("title") in corpus:
            s = corpus[v["title"]]
            sid = int(v.get("sid", -1))
            v["text"] = s[sid].strip() if 0 <= sid < len(s) else None
        out.append(v)
    return out


class LoggingGates:
    """Bọc một critic để agent chạy từ giao diện cũng đi qua dịch vụ: ghi lịch sử, phép ghi bị chặn vào hàng đợi."""

    def __init__(self, verifier: Verifier, critic: str, client: str):
        self.v, self.critic_name, self.client = verifier, critic, client
        self.name = critic

    def traversal_gate(self, question, path, action, context=None):
        return self.v.traversal(question, path, action, context=context, critic=self.critic_name,
                                client=self.client)["result"]

    def construction_gate(self, write, evidence, provenance):
        # agent tự ghi vào đồ thị sống khi được cho qua → không áp dụng lần nữa ở đây
        return self.v.write(write, evidence, provenance, critic=self.critic_name, client=self.client,
                            apply=False, source="agent")["result"]


# ================================================================ hàng đợi duyệt
def seed_review_from_offline(db: DB, critic: str) -> int:
    """Đưa các phép ghi mà critic (đã chạy offline) chặn vào hàng đợi duyệt."""
    c = repo.critics().get(critic)
    if not c or "construction" not in c:
        raise KeyError(f"critic {critic!r} chưa có dự đoán Construction")
    items = repo.construction()["by_id"]
    n = 0
    for cid, row in c["construction"].items():
        if row["pred"] == "ACCEPT" or cid not in items:
            continue
        it = items[cid]
        cur = db.execute(
            """INSERT OR IGNORE INTO review(source, ref, critic, critic_verdict, critic_reason_code, critic_reason,
               payload, created_at) VALUES(?,?,?,?,?,?,?,?)""",
            ("offline", cid, critic, row["pred"], row.get("reason_code"), row.get("reason"),
             dumps({"write": it["write"], "evidence": it["evidence"], "provenance": it["provenance"],
                    "question": it["question"], "phase": it.get("phase")}), now()))
        n += cur.rowcount
    return n


# ================================================================ tác vụ nền
class Jobs:
    """Một luồng chạy lần lượt các tác vụ (đánh giá critic, chạy agent) để không tranh chấp LLM/đồ thị."""

    def __init__(self, db: DB):
        self.db = db
        self.q: queue.Queue = queue.Queue()
        self.handlers: dict = {}
        threading.Thread(target=self._worker, daemon=True, name="dcg-jobs").start()

    def register(self, kind, fn):
        self.handlers[kind] = fn

    def submit(self, kind: str, params: dict) -> str:
        jid = uuid.uuid4().hex[:12]
        self.db.execute("INSERT INTO jobs(id, kind, params, status, created_at) VALUES(?,?,?,?,?)",
                        (jid, kind, dumps(params), "queued", now()))
        self.q.put(jid)
        return jid

    def get(self, jid: str) -> dict | None:
        r = self.db.one("SELECT * FROM jobs WHERE id=?", (jid,))
        if r:
            r["params"], r["result"] = loads(r["params"]), loads(r["result"])
        return r

    def list(self, limit=50) -> list[dict]:
        rows = self.db.query("SELECT id, kind, params, status, message, created_at, finished_at FROM jobs "
                             "ORDER BY created_at DESC LIMIT ?", (limit,))
        for r in rows:
            r["params"] = loads(r["params"])
        return rows

    def _worker(self):
        while True:
            jid = self.q.get()
            job = self.get(jid)
            if not job:
                continue
            self.db.execute("UPDATE jobs SET status='running' WHERE id=?", (jid,))
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    result = self.handlers[job["kind"]](job["params"], jid)
                self.db.execute("UPDATE jobs SET status='done', result=?, log=?, finished_at=? WHERE id=?",
                                (dumps(result), buf.getvalue()[-20000:], now(), jid))
            except BaseException as e:  # noqa: BLE001 — SystemExit (thiếu key) cũng phải được ghi lại
                msg = str(e) or e.__class__.__name__
                self.db.execute("UPDATE jobs SET status='error', message=?, log=?, finished_at=? WHERE id=?",
                                (msg, (buf.getvalue() + "\n" + traceback.format_exc())[-20000:], now(), jid))


def run_eval_job(params: dict, jid: str) -> dict:
    from dcg.common import ROOT
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    import eval_critics  # noqa: PLC0415

    critic = params.get("critic", "rule")
    gates = "llm" if critic.startswith("llm") else critic
    argv = ["--gates", gates, "--bench", str(settings.bench_dir),
            "--corpus", str(settings.shared_dir / "corpus.json"), "--runs-root", str(settings.runs_dir),
            "--workers", str(int(params.get("workers") or 4))]
    name = params.get("name") or (critic.replace(":", "-") if critic != "llm" else None)
    if name:
        argv += ["--name", name]
    if params.get("only") in ("traversal", "construction"):
        argv += ["--only", params["only"]]
    if params.get("limit"):
        argv += ["--limit", str(int(params["limit"]))]
    if params.get("full"):
        argv.append("--full")
    if params.get("score_only"):
        argv.append("--score-only")
    old = os.environ.get("DCG_CRITIC_MODEL")
    if critic.startswith("llm:"):
        os.environ["DCG_CRITIC_MODEL"] = critic.split(":", 1)[1]
    try:
        metrics = eval_critics.main(argv)
    finally:
        if critic.startswith("llm:"):
            if old is None:
                os.environ.pop("DCG_CRITIC_MODEL", None)
            else:
                os.environ["DCG_CRITIC_MODEL"] = old
    repo.clear_cache()
    return {"name": metrics.get("name"), "metrics": metrics}


def make_agent_job(verifier: Verifier, live: LiveGraph):
    def run_agent_job(params: dict, jid: str) -> dict:
        from dcg.common import ROOT
        if str(ROOT / "scripts") not in sys.path:
            sys.path.insert(0, str(ROOT / "scripts"))
        import run_agent  # noqa: PLC0415
        from dcg import agent as agent_mod
        from dcg.llm import LLM

        qid = params.get("qid")
        q = repo.questions().get(qid) if qid else None
        question = (q or {}).get("question") or params.get("question")
        if not question:
            raise ValueError("cần question hoặc qid")
        gold = (q or {}).get("answer") or params.get("gold")
        ex = q or {"_id": "custom", "question": question, "answer": gold, "context": [], "supporting_facts": [],
                   "type": "custom"}
        llm = LLM()
        critic = params.get("critic", "accept_all")
        gates = LoggingGates(verifier, critic, client=f"agent:{jid}")
        run_id = params.get("run_name") or "live"
        out = settings.runs_dir / run_id
        if not (out / "run.json").exists():
            write_json(out / "run.json", {"run_id": run_id, "started": now(), "mode": "live", "gates": "mixed",
                                          "llm": llm.info(), "agent_prompt_version": agent_mod.PROMPT_VERSION,
                                          "note": "lượt chạy từ giao diện, trên đồ thị sống"})
        store = live.store()
        episode_id = f"{qid or 'custom'}:{jid}"
        ep_mod_memory = bool(params.get("memory", True))
        orig = agent_mod.Episode.__init__

        def init(self, *a, **k):  # bật/tắt bước cập nhật bộ nhớ cho lượt này
            orig(self, *a, **k)
            self.memory = ep_mod_memory
        agent_mod.Episode.__init__ = init
        try:
            res = run_agent.run_episode(store.kg, ex, question, gold, llm, gates, repo.relations(), run_id,
                                        episode_id, out, paragraphs=repo.corpus())
        finally:
            agent_mod.Episode.__init__ = orig
        with live.lock:
            store.save()
        run_meta = read_json(out / "run.json")
        run_meta["finished"] = now()
        write_json(out / "run.json", run_meta)
        repo.clear_cache()
        return {"run": run_id, "episode_id": episode_id, "answer": res["answer"], "gold": gold,
                "gold_in_answer": res.get("gold_in_answer"),
                "writes": [{**{k: w.get(k) for k in ("head", "relation", "tail", "status", "phase")},
                    "relation_name": repo.relations().get(w.get("relation"), w.get("relation"))} for w in res["writes"]],
                "follows": res["follows"], "critic": critic}
    return run_agent_job
