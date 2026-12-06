"""API đánh giá: bảng xếp hạng critic theo nhiều bộ đáp án, độ đồng thuận giữa người gán, các chỗ lệch, chạy critic."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from dcg.evaluate import (CONSTRUCTION_HUMAN_LABELS, CONSTRUCTION_LABELS, TRAVERSAL_LABELS, compare,
                          disagreements, to_gate_label)

from . import repo, state

router = APIRouter(prefix="/api")

RULE = "quy tắc"


def references(kind: str, gate: bool = True) -> dict:
    """Các bộ đáp án: {tên: {id: nhãn}}. gate=True: nhãn Construction quy về ACCEPT/REJECT."""
    db = state.db()
    out = {}
    if kind == "traversal":
        out[RULE] = repo.rule_traversal()
        if repo.excel_traversal():
            out[repo.EXCEL] = repo.excel_traversal()
    else:
        ex = repo.excel_construction(gate=gate)
        if ex:
            out[repo.EXCEL] = ex
    for a in db.annotators(kind):
        labs = {i: (to_gate_label(r["label"]) if gate else r["label"]) for i, r in db.labels_of(kind, a).items()}
        if labs:
            out[a] = labs
    return out


def predictors(kind: str) -> dict:
    """Các nguồn dự đoán: critic đã chạy offline + mốc "luôn REJECT" (+ quy tắc gán nhãn cho Traversal)."""
    out = {}
    universe = set()
    for name, c in repo.critics().items():
        rows = c.get(kind)
        if rows:
            out[name] = {i: r["pred"] for i, r in rows.items()}
            universe |= set(rows)
    if kind == "traversal":
        universe |= set(repo.kappa_ids())
        out[f"{RULE} (quy tắc gán nhãn)"] = repo.rule_traversal()
    else:
        universe |= set(repo.construction()["by_id"])
    out["mốc: luôn REJECT"] = {i: "REJECT" for i in universe}
    return out


@router.get("/eval/leaderboard")
def leaderboard(kind: str = "traversal"):
    if kind not in ("traversal", "construction"):
        raise HTTPException(400, "kind không hợp lệ")
    labels = TRAVERSAL_LABELS if kind == "traversal" else CONSTRUCTION_LABELS
    refs, preds = references(kind), predictors(kind)
    rows = []
    for pname, p in preds.items():
        row = {"name": pname, "type": "baseline" if pname.startswith("mốc") else ("rule" if pname.startswith(RULE)
                                                                                 else "critic"),
               "n_pred": len(p), "cells": {}}
        for rname, r in refs.items():
            if pname.startswith(RULE) and rname == RULE:
                continue
            row["cells"][rname] = compare(r, p, labels)
        c = repo.critics().get(pname)
        if kind == "traversal" and c and c.get("traversal"):
            ch = [x for x in c["traversal"].values() if x.get("agent_chose")]
            row["agent_steps"] = {"n": len(ch), "rule_bad": sum(x["gold"] != "ACCEPT" for x in ch),
                                  "blocked_bad": sum(x["gold"] != "ACCEPT" and x["pred"] != "ACCEPT" for x in ch),
                                  "blocked_good": sum(x["gold"] == "ACCEPT" and x["pred"] != "ACCEPT" for x in ch)}
        if kind == "construction" and c and c.get("construction"):
            row["reason_codes"] = {}
            for x in c["construction"].values():
                rc = x.get("reason_code") or "?"
                row["reason_codes"][rc] = row["reason_codes"].get(rc, 0) + 1
            fine = references(kind, gate=False)
            row["reject_rate_by_label"] = {
                rname: {lab: [sum(p.get(i) == "REJECT" for i in r if r[i] == lab), sum(1 for i in r if r[i] == lab)]
                        for lab in CONSTRUCTION_HUMAN_LABELS} for rname, r in fine.items()}
        rows.append(row)
    return {"kind": kind, "labels": labels, "references": [{"name": k, "n": len(v)} for k, v in refs.items()],
            "rows": rows}


@router.get("/eval/agreement")
def agreement(kind: str = "traversal"):
    """κ từng cặp bộ đáp án (người–người, người–quy tắc), nhãn gốc (Construction: 3 mức)."""
    refs = references(kind, gate=False)
    labels = TRAVERSAL_LABELS if kind == "traversal" else CONSTRUCTION_HUMAN_LABELS
    names = list(refs)
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            c = compare(refs[a], refs[b], labels)
            if c:
                pairs.append({"a": a, "b": b, **{k: c[k] for k in ("n", "accuracy", "kappa", "confusion")}})
    return {"kind": kind, "sources": [{"name": k, "n": len(v)} for k, v in refs.items()], "pairs": pairs}


@router.get("/eval/disagreements")
def eval_disagreements(kind: str, predictor: str, reference: str, limit: int = 200):
    refs, preds = references(kind), predictors(kind)
    if reference not in refs:
        refs = {**refs, **{k: v for k, v in preds.items() if k == reference}}
    if predictor not in preds and predictor in refs:
        preds = {**preds, predictor: refs[predictor]}
    if reference not in refs or predictor not in preds:
        raise HTTPException(404, "không có nguồn nhãn này")
    ids = disagreements(refs[reference], preds[predictor])[:limit]
    out = []
    if kind == "traversal":
        by = repo.traversal()["by_id"]
        for i in ids:
            it = by.get(i)
            if it:
                a = it["action"]
                out.append({"id": i, "question": it["question"], "edge": f"{a['from']} —{a.get('relation_name')}→ {a['to']}",
                            "reference": refs[reference][i], "prediction": preds[predictor][i],
                            "reason": ((repo.critics().get(predictor) or {}).get("traversal") or {}).get(i, {}).get("reason")})
    else:
        by = repo.construction()["by_id"]
        for i in ids:
            it = by.get(i)
            if it:
                w = it["write"]
                out.append({"id": i, "question": it["question"],
                            "edge": f"{w['head']} —{w.get('relation_name')}→ {w['tail']}",
                            "reference": refs[reference][i], "prediction": preds[predictor][i],
                            "reason": ((repo.critics().get(predictor) or {}).get("construction") or {}).get(i, {}).get("reason")})
    return {"total": len(disagreements(refs[reference], preds[predictor])), "items": out}


class EvalReq(BaseModel):
    critic: str = "rule"
    name: str | None = None
    only: str | None = None
    limit: int | None = None
    workers: int = 4
    full: bool = False
    score_only: bool = False


@router.post("/eval/run")
def eval_run(req: EvalReq):
    if not (req.critic in ("rule", "schema", "accept_all", "llm") or req.critic.startswith("llm:")):
        raise HTTPException(400, "critic phải là rule, schema, accept_all, llm hoặc llm:<model>")
    return {"job_id": state.jobs().submit("eval", req.model_dump())}


@router.get("/jobs")
def jobs_list():
    return state.jobs().list()


@router.get("/jobs/{job_id}")
def job_get(job_id: str):
    j = state.jobs().get(job_id)
    if not j:
        raise HTTPException(404, "không có tác vụ này")
    return j
