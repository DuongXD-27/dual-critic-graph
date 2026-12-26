"""Đọc dữ liệu có sẵn của repo (chỉ ĐỌC; không ghi vào file benchmark/nhãn/Excel).

File được cache theo (đường dẫn, thời điểm sửa): người dùng chạy lại script (vd. build_benchmarks.py import)
thì lần gọi API sau tự thấy dữ liệu mới, không cần khởi động lại server.
"""
from __future__ import annotations

import json
import threading
from collections import defaultdict
from pathlib import Path

from dcg.common import read_json, read_jsonl
from dcg.evaluate import to_gate_label
from dcg.metrics import contains_gold
from dcg.store import GraphStore

from .config import settings

_cache: dict = {}
_lock = threading.RLock()


def cached(path: Path, loader, key: str = ""):
    path = Path(path)
    if not path.exists():
        return None
    mt = path.stat().st_mtime_ns
    k = (str(path), key)
    with _lock:
        hit = _cache.get(k)
        if hit and hit[0] == mt:
            return hit[1]
        val = loader(path)
        _cache[k] = (mt, val)
        return val


def clear_cache():
    with _lock:
        _cache.clear()
        _db_stores.clear()


# ---------------------------------------------------------------- dữ liệu chung
def relations() -> dict:
    return cached(settings.data_dir / "manual" / "relations.json", lambda p: read_json(p)["relations"]) or {}


def corpus() -> dict:
    return cached(settings.shared_dir / "corpus.json", read_json) or {}


def questions() -> dict:
    return cached(settings.shared_dir / "questions.json", lambda p: {q["_id"]: q for q in read_json(p)}) or {}


def translations() -> dict:
    """Bản dịch tiếng Việt (do LLM làm, dùng khi gán nhãn): quan hệ, câu hỏi, câu văn, đáp án."""
    out = {"relations": {}, "questions": {}, "sentences": {}, "answers": {}}
    for name in ("kappa_vi_translations.json", "construction_vi_translations.json"):
        d = cached(settings.label_dir / name, read_json) or {}
        for k in out:
            out[k].update(d.get(k) or {})
    return out


# ---------------------------------------------------------------- lượt chạy
def runs() -> list[dict]:
    out = []
    if not settings.runs_dir.exists():
        return out
    for d in sorted(settings.runs_dir.iterdir()):
        meta = cached(d / "run.json", read_json) if d.is_dir() else None
        if not meta:
            continue
        s = dict(meta.get("summary") or {})
        if s.get("gold_in_answer") is None and (d / "episodes.jsonl").exists():
            eps = episodes(d.name)
            s["gold_in_answer"] = sum(bool(e.get("gold_answer")) and contains_gold(e.get("answer") or "", e["gold_answer"])
                                      for e in eps)
            s.setdefault("n", len(eps))
        out.append({"id": d.name, "started": meta.get("started"), "finished": meta.get("finished"),
                    "gates": meta.get("gates"), "mode": meta.get("mode"), "n_questions": meta.get("n_questions"),
                    "model": (meta.get("llm") or {}).get("model"), "prompt": meta.get("agent_prompt_version"),
                    "has_episodes": (d / "episodes.jsonl").exists(),
                    "has_graph_after": (d / "graph_after.json").exists(),
                    "graph_store": (meta.get("graph_store") or {}).get("backend", "json"),
                    "summary": {k: s.get(k) for k in ("n", "em", "f1", "gold_in_answer", "writes_total",
                                                      "episodes_reading_text", "starts_total")}})
    return out


def episodes(run: str) -> list[dict]:
    return cached(settings.runs_dir / run / "episodes.jsonl", read_jsonl) or []


def gate_records(run: str) -> list[dict]:
    return cached(settings.runs_dir / run / "gates.jsonl", read_jsonl) or []


def episode_rows(run: str) -> list[dict]:
    qs = questions()
    rows = []
    for ep in episodes(run):
        qid = ep["episode_id"].split(":")[0]
        q = qs.get(qid, {})
        gold = ep.get("gold_answer")
        rows.append({"episode_id": ep["episode_id"], "qid": qid, "question": ep["question"],
                     "qtype": q.get("type"), "gold": gold, "answer": ep.get("answer"),
                     "correct": contains_gold(ep.get("answer") or "", gold) if gold else None,
                     "em": ep.get("em"), "follows": ep.get("follows"), "starts": ep.get("starts"),
                     "reads": len(ep.get("paragraphs_read") or []),
                     "writes": len([w for w in ep.get("writes") or [] if w.get("status") in ("added", "duplicate")]),
                     "writes_answer": sum(w.get("phase") == "answer" for w in ep.get("writes") or []),
                     "starts_refused": ep.get("starts_refused", 0)})
    return rows


def episode(run: str, episode_id: str) -> dict | None:
    for ep in episodes(run):
        if ep["episode_id"] == episode_id:
            return ep
    return None


# ---------------------------------------------------------------- đồ thị
def graph_path(name: str) -> Path:
    if name == "base":
        return settings.shared_dir / "graph.json"
    return settings.runs_dir / name / "graph_after.json"


_db_stores: dict = {}


def gid_of(name: str) -> str:
    """Tên đồ thị trên giao diện → gid trong CSDL."""
    return name if name in ("base", "live") else f"run/{name}"


def has_graph(name: str) -> bool:
    if graph_path(name).exists():
        return True
    if settings.graph_db and name != "base":
        from dcg.graphdb import connect, graph_exists
        return graph_exists(connect(settings.graph_db), gid_of(name))
    return False


def graph(name: str) -> GraphStore | None:
    """Đồ thị theo tên. Có DCG_GRAPH_DB: đọc từ CSDL (lần đầu tự nạp từ file JSON nếu CSDL chưa có).
    Không có: đọc file JSON như cũ."""
    if settings.graph_db:
        return db_graph(name)
    p = graph_path(name)
    return cached(p, lambda path: GraphStore.load(path, rels=relations(), corpus=corpus()))


def db_graph(name: str, gid: str | None = None) -> GraphStore | None:
    from dcg.common import read_json as _rj
    from dcg.graphdb import DBGraph, connect, graph_exists, load_corpus
    gid = gid or gid_of(name)
    with _lock:
        if gid in _db_stores:
            return _db_stores[gid]
        conn = connect(settings.graph_db)
        if not graph_exists(conn, gid):
            p = graph_path(name)
            if not p.exists():
                return None
            DBGraph.create_from_json(conn, gid, _rj(p), rels=relations(), source=str(p))
            load_corpus(conn, corpus())
        st = GraphStore.from_db(conn, gid, rels=relations(), corpus=corpus())
        _db_stores[gid] = st
        return st


# ---------------------------------------------------------------- benchmark
def _index_traversal(p: Path):
    items = read_jsonl(p)
    by_id = {it["id"]: it for it in items}
    by_state = defaultdict(list)
    for it in items:
        j = int(it["id"].split("-")[2])
        by_state[(it["run_id"], it["qid"], j)].append(it["id"])
    return {"items": items, "by_id": by_id, "by_state": dict(by_state)}


def traversal() -> dict:
    return cached(settings.bench_dir / "traversal.jsonl", _index_traversal) or {"items": [], "by_id": {}, "by_state": {}}


def state_key(item: dict) -> tuple:
    return (item["run_id"], item["qid"], int(item["id"].split("-")[2]))


def construction() -> dict:
    def load(p):
        items = read_jsonl(p)
        return {"items": items, "by_id": {it["id"]: it for it in items}}
    return cached(settings.bench_dir / "construction.jsonl", load) or {"items": [], "by_id": {}}


def kappa_ids() -> list[str]:
    from dcg.common import kappa_ids as _kids
    return _kids(cached(settings.label_dir / "traversal_kappa_sample_ids.json", read_json))


# ---------------------------------------------------------------- nhãn trong file (Excel → script import)
EXCEL = "excel"   # tên "người gán" cho nhãn đã nhập từ Excel bằng build_benchmarks.py import


def excel_traversal() -> dict:
    return cached(settings.label_dir / "traversal_human.json", read_json) or {}


def excel_construction(gate: bool = False) -> dict:
    out = {}
    for it in construction()["items"]:
        if it.get("gold_source") == "human" and it.get("gold_label"):
            out[it["id"]] = to_gate_label(it["gold_label"]) if gate else it["gold_label"]
    return out


def rule_traversal() -> dict:
    return {it["id"]: it["gold"] for it in traversal()["items"]}


# ---------------------------------------------------------------- critic đã chạy offline
def critics() -> dict:
    """{tên: {"traversal": {id: row}, "construction": {id: row}, "metrics": {...}}} từ data/benchmarks/eval/*/."""
    out = {}
    if not settings.eval_dir.exists():
        return out
    for d in sorted(settings.eval_dir.iterdir()):
        if not d.is_dir():
            continue
        entry = {}
        for kind in ("traversal", "construction"):
            rows = cached(d / f"{kind}_pred.jsonl", read_jsonl)
            if rows:
                entry[kind] = {r["id"]: r for r in rows}
        if entry:
            entry["metrics"] = cached(d / "metrics.json", read_json) or {}
            out[d.name] = entry
    return out


def preds_for(item_id: str, kind: str) -> dict:
    out = {}
    for name, c in critics().items():
        r = (c.get(kind) or {}).get(item_id)
        if r:
            out[name] = {"pred": r["pred"], "reason": r.get("reason"), "reason_code": r.get("reason_code")}
    return out


def enrich_evidence(evidence: list) -> list:
    """Thêm tên quan hệ cho các cạnh bằng chứng (log chỉ lưu mã PID)."""
    rels = relations()
    return [{**v, "relation_name": v.get("relation_name") or rels.get(v.get("relation"), v.get("relation"))}
            if v.get("type") == "edge" else v for v in evidence or []]


def dumps_safe(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)
