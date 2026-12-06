"""API dịch vụ kiểm chứng (hai cổng), lịch sử, hàng đợi duyệt phép ghi, đồ thị sống, chạy agent."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from dcg.evaluate import CONSTRUCTION_HUMAN_LABELS

from . import repo, state
from .db import dumps, loads, now
from .services import VerifyError, seed_review_from_offline

router = APIRouter(prefix="/api")


# ---------------------------------------------------------------- kiểm chứng
class TraversalReq(BaseModel):
    question: str
    path: list[dict] = []
    action: dict
    context: dict | None = None
    action_provenance: list | None = None   # thay cho context: [[tiêu đề, số câu], ...] của cạnh ứng viên
    path_provenances: list | None = None    # [[[tiêu đề, số câu], ...] cho từng cạnh đã đi]
    read_titles: list[str] | None = None    # các đoạn agent đã đọc
    critic: str = "rule"
    client: str | None = None


class WriteReq(BaseModel):
    write: dict
    evidence: list[dict] = []
    provenance: dict | None = None
    question: str | None = None
    critic: str = "rule"
    client: str | None = None
    apply: bool = False       # cho qua → ghi luôn vào đồ thị sống


@router.post("/verify/traversal")
def verify_traversal(req: TraversalReq):
    for k in ("type", "to"):
        if k not in req.action:
            raise HTTPException(422, f"action thiếu trường {k!r}")
    try:
        return state.verifier().traversal(req.question, req.path, req.action, req.context, req.critic, req.client,
                                          req.action_provenance, req.path_provenances, req.read_titles)
    except VerifyError as e:
        raise HTTPException(503, {"message": str(e), "call_id": e.call_id}) from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.post("/verify/write")
def verify_write(req: WriteReq):
    for k in ("head", "relation", "tail"):
        if not req.write.get(k):
            raise HTTPException(422, f"write thiếu trường {k!r}")
    rels = repo.relations()
    if req.write["relation"] not in rels:
        raise HTTPException(422, f"quan hệ {req.write['relation']!r} không thuộc 96 quan hệ")
    write = {"operation": "ADD_EDGE", "relation_name": rels[req.write["relation"]], **req.write}
    try:
        return state.verifier().write(write, req.evidence, req.provenance, req.critic, req.client, req.apply,
                                      req.question)
    except VerifyError as e:
        raise HTTPException(503, {"message": str(e), "call_id": e.call_id}) from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.get("/verify/example")
def verify_example(item_id: str):
    """Lấy một mẫu benchmark làm yêu cầu mẫu cho dịch vụ (để thử trên giao diện)."""
    if item_id.startswith("t-"):
        it = repo.traversal()["by_id"].get(item_id)
        if not it:
            raise HTTPException(404, "không có tình huống này")
        g = repo.graph(it["run_id"])
        edges = {}
        if g:
            for s in it["path"]:
                if s.get("type") == "follow":
                    e = g.kg.edge(s["edge_id"])
                    if e:
                        edges[s["edge_id"]] = e
        return {"kind": "traversal", "body": {
            "question": it["question"], "path": it["path"], "action": it["action"],
            "action_provenance": it["action_edge"]["provenance"],
            "path_provenances": [edges[s["edge_id"]]["provenance"] for s in it["path"]
                                 if s.get("type") == "follow" and s["edge_id"] in edges],
            "read_titles": it["paragraphs_read_before"]}}
    it = repo.construction()["by_id"].get(item_id)
    if not it:
        raise HTTPException(404, "không có phép ghi này")
    w = {k: v for k, v in it["write"].items() if k in ("head", "relation", "tail", "origin")}
    return {"kind": "construction", "body": {"write": w, "evidence": it["evidence"], "provenance": it["provenance"],
                                             "question": it["question"]}}


@router.get("/verify/calls")
def verify_calls(kind: str = "", critic: str = "", limit: int = 100):
    sql, params = "SELECT * FROM verify_calls WHERE 1=1", []
    if kind:
        sql += " AND kind=?"
        params.append(kind)
    if critic:
        sql += " AND critic=?"
        params.append(critic)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(min(limit, 1000))
    rows = state.db().query(sql, params)
    for r in rows:
        r["request"] = loads(r["request"])
    return rows


@router.get("/verify/stats")
def verify_stats():
    return state.db().query("SELECT kind, critic, verdict, COUNT(*) AS n, CAST(AVG(latency_ms) AS INTEGER) AS ms "
                            "FROM verify_calls GROUP BY kind, critic, verdict ORDER BY kind, critic, verdict")


# ---------------------------------------------------------------- hàng đợi duyệt
@router.get("/review")
def review_list(status: str = "pending", critic: str = "", limit: int = 200):
    sql, params = "SELECT * FROM review WHERE 1=1", []
    if status:
        sql += " AND status=?"
        params.append(status)
    if critic:
        sql += " AND critic=?"
        params.append(critic)
    sql += " ORDER BY id LIMIT ?"
    params.append(min(limit, 1000))
    rows = state.db().query(sql, params)
    rel_vi = repo.translations()["relations"]
    for r in rows:
        r["payload"] = loads(r["payload"])
        w = r["payload"]["write"]
        w["relation_vi"] = rel_vi.get(w.get("relation_name") or "")
        r["payload"]["evidence"] = repo.enrich_evidence(r["payload"].get("evidence"))
    counts = {x["status"]: x["n"] for x in state.db().query("SELECT status, COUNT(*) AS n FROM review GROUP BY status")}
    return {"counts": counts, "items": rows}


class SeedReq(BaseModel):
    critic: str


@router.post("/review/seed")
def review_seed(req: SeedReq):
    try:
        return {"added": seed_review_from_offline(state.db(), req.critic)}
    except KeyError as e:
        raise HTTPException(404, str(e)) from None


class DecisionReq(BaseModel):
    decision: str            # approve (cho ghi) | reject (giữ chặn)
    label: str | None = None  # SUPPORTED | UNSUPPORTED | WRONG (mặc định: approve→SUPPORTED, reject→UNSUPPORTED)
    reviewer: str
    note: str | None = None
    apply: bool = True       # approve → ghi vào đồ thị sống


@router.post("/review/{rid}")
def review_decide(rid: int, req: DecisionReq):
    db = state.db()
    r = db.one("SELECT * FROM review WHERE id=?", (rid,))
    if not r:
        raise HTTPException(404, "không có mục này")
    if req.decision not in ("approve", "reject"):
        raise HTTPException(400, "decision phải là approve hoặc reject")
    reviewer = req.reviewer.strip()
    if not reviewer:
        raise HTTPException(400, "cần tên người duyệt")
    label = (req.label or ("SUPPORTED" if req.decision == "approve" else "UNSUPPORTED")).upper()
    if label not in CONSTRUCTION_HUMAN_LABELS or (req.decision == "approve") != (label == "SUPPORTED"):
        raise HTTPException(400, "approve đi với SUPPORTED; reject đi với UNSUPPORTED hoặc WRONG")
    payload = loads(r["payload"])
    applied = None
    if req.decision == "approve" and req.apply:
        applied = state.live().apply(payload["write"], payload.get("evidence") or [], payload.get("provenance"),
                                     created_by=f"review:{rid}")
    db.execute("UPDATE review SET status=?, decision_label=?, reviewer=?, note=?, applied_edge=?, decided_at=? "
               "WHERE id=?", ("approved" if req.decision == "approve" else "rejected", label, reviewer, req.note,
                              dumps(applied) if applied else None, now(), rid))
    # quyết định của người duyệt trên mẫu benchmark = một nhãn Construction (nguồn "review")
    if r["source"] == "offline" and r["ref"] in repo.construction()["by_id"]:
        db.upsert_label("construction", r["ref"], reviewer, label, req.note, source="review")
    return {"ok": True, "applied": applied}


# ---------------------------------------------------------------- đồ thị sống
@router.get("/live")
def live_status():
    return state.live().status()


class ResetReq(BaseModel):
    source: str


@router.post("/live/reset")
def live_reset(req: ResetReq):
    try:
        state.live().reset(req.source)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from None
    return state.live().status()


# ---------------------------------------------------------------- chạy agent
class AgentReq(BaseModel):
    qid: str | None = None
    question: str | None = None
    gold: str | None = None
    critic: str = "accept_all"
    memory: bool = True
    run_name: str = "live"


@router.post("/agent/run")
def agent_run(req: AgentReq):
    if not req.qid and not (req.question or "").strip():
        raise HTTPException(400, "cần qid (câu HotpotQA) hoặc question")
    if req.qid and req.qid not in repo.questions():
        raise HTTPException(404, "không có câu hỏi này")
    return {"job_id": state.jobs().submit("agent", req.model_dump())}


@router.get("/questions")
def questions(q: str = "", limit: int = 50):
    rows = [{"qid": k, "question": v["question"], "answer": v["answer"], "qtype": v.get("type")}
            for k, v in repo.questions().items()]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r["question"].lower()]
    return rows[:limit]
