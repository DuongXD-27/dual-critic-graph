"""API gán nhãn trên web (thay cho Excel; Excel vẫn dùng được song song).

Màn hình gán nhãn ở chế độ "mù": không trả nhãn quy tắc, dự đoán critic hay nhãn của người khác.
Nhãn web lưu trong SQLite theo tên người gán → người gán thứ hai chỉ cần mở link và nhập tên.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from dcg.evaluate import CONSTRUCTION_HUMAN_LABELS, TRAVERSAL_LABELS

from . import repo, state

router = APIRouter(prefix="/api/labels")

KINDS = {"traversal": TRAVERSAL_LABELS, "construction": CONSTRUCTION_HUMAN_LABELS}


def label_sets() -> dict:
    tr, co = repo.traversal(), repo.construction()
    sets = {
        "construction-all": {"kind": "construction", "title": "Construction: 116 phép ghi của agent",
                             "ids": [it["id"] for it in co["items"]]},
        "traversal-kappa": {"kind": "traversal", "title": "Traversal: mẫu κ 100 tình huống (người gán thứ hai)",
                            "ids": [i for i in repo.kappa_ids() if i in tr["by_id"]]},
        "traversal-agent": {"kind": "traversal", "title": "Traversal: các bước agent thật sự đã đi",
                            "ids": [it["id"] for it in tr["items"] if it["agent_chose"]]},
    }
    for name, c in repo.critics().items():
        if c.get("traversal"):
            sets["traversal-eval"] = {"kind": "traversal", "title": f"Traversal: tập đánh giá ({len(c['traversal'])} tình huống)",
                                      "ids": [i for i in c["traversal"] if i in tr["by_id"]]}
            break
    return sets


@router.get("/sets")
def sets(annotator: str = ""):
    db = state.db()
    out = []
    for sid, s in label_sets().items():
        done = db.labels_of(s["kind"], annotator) if annotator else {}
        out.append({"id": sid, "kind": s["kind"], "title": s["title"], "n": len(s["ids"]),
                    "done": sum(i in done for i in s["ids"])})
    return out


@router.get("/annotators")
def annotators():
    return state.db().annotators()


@router.get("/task")
def task(set: str, annotator: str):  # noqa: A002
    s = label_sets().get(set)
    if not s:
        raise HTTPException(404, "không có bộ nhãn này")
    done = state.db().labels_of(s["kind"], annotator) if annotator else {}
    return {"set": set, "kind": s["kind"], "title": s["title"], "ids": s["ids"],
            "done": {i: done[i]["label"] for i in s["ids"] if i in done}}


def _vi(text, table):
    return table.get((text or "").strip()) if text else None


@router.get("/item/{kind}/{item_id}")
def item(kind: str, item_id: str, annotator: str = ""):
    tr_vi = repo.translations()
    corpus = repo.corpus()
    mine = state.db().one("SELECT label, note, updated_at FROM labels WHERE kind=? AND item_id=? AND annotator=?",
                          (kind, item_id, annotator)) if annotator else None
    rel_vi = tr_vi["relations"]
    if kind == "traversal":
        tr = repo.traversal()
        it = tr["by_id"].get(item_id)
        if not it:
            raise HTTPException(404, "không có tình huống này")
        q = repo.questions().get(it["qid"], {})
        sib = []
        for i in tr["by_state"][repo.state_key(it)]:
            a = tr["by_id"][i]["action"]
            sib.append({"item_id": i, "edge_id": a["edge_id"], "from": a["from"], "to": a["to"],
                        "relation_name": a.get("relation_name"), "relation_vi": rel_vi.get(a.get("relation_name") or ""),
                        "direction": a["direction"], "is_current": i == item_id,
                        "evidence": tr["by_id"][i].get("action_evidence")})
        path_edges = [s["edge_id"] for s in it["path"] if s.get("type") == "follow"]
        reads = [{"title": t, "sentences": [{"sid": k, "text": s.strip(), "vi": _vi(s, tr_vi["sentences"])}
                                            for k, s in enumerate(corpus.get(t, []))]}
                 for t in it["paragraphs_read_before"]]
        a = it["action"]
        return {"kind": kind, "id": item_id, "question": it["question"],
                "question_vi": _vi(it["question"], tr_vi["questions"]), "qtype": it["qtype"],
                "answer": q.get("answer"), "answer_vi": _vi(q.get("answer"), tr_vi["answers"]),
                "path": it["path"], "node": a["from"],
                "action": {**a, "relation_vi": rel_vi.get(a.get("relation_name") or "")},
                "evidence": [{"text": s, "vi": _vi(s, tr_vi["sentences"])} for s in it.get("action_evidence") or []],
                "siblings": sib, "reads": reads, "graph_name": it["run_id"],
                "graph_edges": path_edges + [x["edge_id"] for x in sib], "mine": mine, "labels": KINDS[kind]}
    if kind == "construction":
        it = repo.construction()["by_id"].get(item_id)
        if not it:
            raise HTTPException(404, "không có phép ghi này")
        w = it["write"]
        ev = []
        for v in it["evidence"]:
            if v["type"] == "sentence":
                ev.append({**v, "vi": _vi(v.get("text"), tr_vi["sentences"])})
            else:
                rels = repo.relations()
                rn = rels.get(v["relation"], v["relation"])
                ev.append({**v, "relation_name": rn, "relation_vi": rel_vi.get(rn),
                           "sentences": [{**s, "vi": _vi(s.get("text"), tr_vi["sentences"])} for s in v.get("sentences", [])]})
        return {"kind": kind, "id": item_id, "question": it["question"],
                "question_vi": _vi(it["question"], tr_vi["questions"]), "phase": it.get("phase"),
                "write": {**w, "relation_vi": rel_vi.get(w.get("relation_name") or "")}, "evidence": ev,
                "mine": mine, "labels": KINDS[kind]}
    raise HTTPException(400, "kind phải là traversal hoặc construction")


class LabelReq(BaseModel):
    kind: str
    item_id: str
    annotator: str
    label: str | None = None
    note: str | None = None


@router.post("")
def save(req: LabelReq):
    if req.kind not in KINDS:
        raise HTTPException(400, "kind không hợp lệ")
    annotator = req.annotator.strip()
    if not annotator or annotator == repo.EXCEL:
        raise HTTPException(400, f"cần tên người gán (không dùng tên {repo.EXCEL!r})")
    by_id = repo.traversal()["by_id"] if req.kind == "traversal" else repo.construction()["by_id"]
    if req.item_id not in by_id:
        raise HTTPException(404, "không có mẫu này")
    db = state.db()
    if not req.label:
        db.delete_label(req.kind, req.item_id, annotator)
        return {"ok": True, "deleted": True}
    lab = req.label.strip().upper()
    if lab not in KINDS[req.kind]:
        raise HTTPException(400, f"nhãn phải thuộc {KINDS[req.kind]}")
    db.upsert_label(req.kind, req.item_id, annotator, lab, (req.note or "").strip() or None)
    return {"ok": True}


@router.get("/export")
def export(annotator: str, kind: str):
    rows = state.db().labels_of(kind, annotator)
    return {"annotator": annotator, "kind": kind,
            "labels": {i: {"label": r["label"], "note": r["note"], "updated_at": r["updated_at"]} for i, r in rows.items()}}
