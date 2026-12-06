"""API xem dữ liệu: tổng quan, lượt chạy & trace, đồ thị, benchmark."""
from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from dcg import critics as critic_catalog

from . import repo, state
from .config import settings

router = APIRouter(prefix="/api")


# ---------------------------------------------------------------- tổng quan
@router.get("/health")
def health():
    out = {"ok": True, "data_dir": str(settings.data_dir), "graph_store": "json"}
    if settings.graph_db:
        from dcg.graphdb import connect
        try:
            c = connect(settings.graph_db)
            out.update(graph_store=c.dialect, graph_db=c.describe(), graph_db_server=c.server_info())
        except Exception as e:  # noqa: BLE001
            out.update(ok=False, graph_store="error", graph_db_error=str(e)[:300])
    return out


@router.get("/overview")
def overview():
    db = state.db()
    tr, co = repo.traversal(), repo.construction()
    base = repo.graph("base")
    web = db.query("SELECT kind, annotator, COUNT(*) AS n FROM labels GROUP BY kind, annotator")
    return {
        "graph": base.stats() if base else None,
        "runs": repo.runs(),
        "benchmarks": {
            "traversal": {"n": len(tr["items"]), "labels": dict(Counter(it["gold"] for it in tr["items"])),
                          "states": len(tr["by_state"]), "kappa_sample": len(repo.kappa_ids())},
            "construction": {"n": len(co["items"]),
                             "phases": dict(Counter(it.get("phase") for it in co["items"])),
                             "labeled_excel": len(repo.excel_construction())},
        },
        "labels": {"excel_traversal": len(repo.excel_traversal()),
                   "excel_construction": len(repo.excel_construction()), "web": web},
        "critics": sorted(repo.critics()),
        "review": {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) AS n FROM review GROUP BY status")},
        "verify_calls": (db.one("SELECT COUNT(*) AS n FROM verify_calls") or {}).get("n", 0),
        "live": state.live().meta(),
    }


@router.get("/critics")
def critics():
    offline = {}
    for name, c in repo.critics().items():
        offline[name] = {"traversal": len(c.get("traversal") or {}), "construction": len(c.get("construction") or {}),
                         "llm": (c.get("metrics") or {}).get("llm")}
    return {"catalog": critic_catalog.CATALOG, "offline": offline}


@router.get("/relations")
def relations():
    tr = repo.translations()["relations"]
    return [{"id": k, "name": v, "vi": tr.get(v)} for k, v in repo.relations().items()]


@router.get("/paragraph/{title:path}")
def paragraph(title: str):
    s = repo.corpus().get(title)
    if s is None:
        raise HTTPException(404, "không có đoạn văn này")
    tr = repo.translations()["sentences"]
    return {"title": title, "sentences": [{"sid": i, "text": x.strip(), "vi": tr.get(x.strip())} for i, x in enumerate(s)]}


# ---------------------------------------------------------------- lượt chạy & trace
@router.get("/runs")
def runs():
    return repo.runs()


@router.get("/runs/{run}/episodes")
def episodes(run: str, q: str = "", correct: str = "", wrote: bool = False, qtype: str = ""):
    rows = repo.episode_rows(run)
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r["question"].lower() or ql in (r["answer"] or "").lower()]
    if correct in ("yes", "no"):
        rows = [r for r in rows if r["correct"] is (correct == "yes")]
    if wrote:
        rows = [r for r in rows if r["writes"]]
    if qtype:
        rows = [r for r in rows if r["qtype"] == qtype]
    return rows


def _labels_for(kind: str, item_ids: list[str]) -> dict:
    """{item_id: {annotator: label}} gồm nhãn Excel (đã import) và nhãn web."""
    out = {i: {} for i in item_ids}
    excel = repo.excel_traversal() if kind == "traversal" else repo.excel_construction()
    for i in item_ids:
        if i in excel:
            out[i][repo.EXCEL] = excel[i]
    if item_ids:
        marks = ",".join("?" * len(item_ids))
        for r in state.db().query(f"SELECT item_id, annotator, label FROM labels WHERE kind=? AND item_id IN ({marks})",
                                  (kind, *item_ids)):
            out[r["item_id"]][r["annotator"]] = r["label"]
    return out


def _states_from_benchmark(run: str, qid: str) -> list[dict]:
    tr = repo.traversal()
    keys = sorted(k for k in tr["by_state"] if k[0] == run and k[1] == qid)
    out = []
    for k in keys:
        ids = tr["by_state"][k]
        labels = _labels_for("traversal", ids)
        first = tr["by_id"][ids[0]]
        cands = []
        for i in ids:
            it = tr["by_id"][i]
            a = it["action"]
            cands.append({"item_id": i, "edge_id": a["edge_id"], "from": a["from"], "to": a["to"],
                          "relation": a["relation"], "relation_name": a.get("relation_name"),
                          "direction": a["direction"], "origin": it["action_edge"]["origin"],
                          "agent_chose": it["agent_chose"], "rule": it["gold"],
                          "rule_why": (it.get("rule_detail") or {}).get("why"),
                          "preds": repo.preds_for(i, "traversal"), "human": labels[i],
                          "evidence": it.get("action_evidence")})
        cands.sort(key=lambda c: (not c["agent_chose"], c["to"]))
        out.append({"index": k[2], "node": first["action"]["from"], "path": first["path"],
                    "reads": first["paragraphs_read_before"], "next": first.get("agent_next"),
                    "candidates": cands, "source": "benchmark"})
    return out


def _states_from_events(ep: dict) -> list[dict]:
    out, reads = [], []
    path = []
    for e in ep["events"]:
        if e.get("phase") != "answer":
            continue
        res = e.get("result")
        if e["tool"] == "read_paragraph" and isinstance(res, dict) and "sentences" in res:
            if res["paragraph"] not in reads:
                reads.append(res["paragraph"])
        if e["tool"] in ("start_at", "follow_edge") and isinstance(res, dict) and "current" in res:
            cands = [{"item_id": None, "edge_id": x["edge_id"], "from": res["name"],
                      "to": x["tail"] if x["head"] == res["name"] else x["head"],
                      "relation": x["relation"], "relation_name": x.get("relation_name"),
                      "direction": "forward" if x["head"] == res["name"] else "backward",
                      "agent_chose": False, "rule": None, "preds": {}, "human": {}} for x in res["edges"]]
            out.append({"index": len(out), "node": res["name"], "path": list(path), "reads": list(reads),
                        "candidates": cands, "source": "events"})
    # đánh dấu cạnh agent chọn ở mỗi trạng thái = bước follow kế tiếp
    follows = [s for s in ep.get("path", [])]
    for j, st in enumerate(out):
        nxt = follows[j + 1] if j + 1 < len(follows) else None
        for c in st["candidates"]:
            c["agent_chose"] = bool(nxt and nxt.get("type") == "follow" and nxt.get("edge_id") == c["edge_id"])
    return out


@router.get("/runs/{run}/episodes/{episode_id}")
def episode_detail(run: str, episode_id: str):
    ep = repo.episode(run, episode_id)
    if not ep:
        raise HTTPException(404, "không có lượt trả lời này")
    qid = episode_id.split(":")[0]
    q = repo.questions().get(qid, {})
    gates = [g for g in repo.gate_records(run) if g["episode_id"] == episode_id]
    states = _states_from_benchmark(run, qid) if episode_id.endswith(":main") else []
    if not states:
        states = _states_from_events(ep)
    # phép ghi ↔ mẫu benchmark Construction (cùng thứ tự với build_benchmarks.build_construction)
    co = repo.construction()["by_id"]
    cons, k = [], 0
    for g in repo.gate_records(run):
        if g["kind"] != "construction":
            continue
        cid = f"c-{k:03d}"
        k += 1
        if g["episode_id"] != episode_id:
            continue
        in_bench = cid in co and co[cid]["episode_id"] == episode_id and co[cid]["run_id"] == run
        cons.append({"item_id": cid if in_bench else None, "phase": g.get("phase"), "write": g["write"],
                     "evidence": repo.enrich_evidence(g["evidence"]), "verdict": g.get("verdict"), "reason_code": g.get("reason_code"),
                     "preds": repo.preds_for(cid, "construction") if in_bench else {},
                     "human": _labels_for("construction", [cid])[cid] if in_bench else {}})
    edge_ids = sorted({c["edge_id"] for st in states for c in st["candidates"]}
                      | {s["edge_id"] for s in ep.get("path", []) if s.get("type") == "follow"}
                      | {w["edge_id"] for w in ep.get("writes", []) if w.get("edge_id")})
    return {"run": run, "episode": ep, "question": {"qtype": q.get("type"), "supporting_facts": q.get("supporting_facts"),
                                                     "gold": ep.get("gold_answer")},
            "gates": gates, "states": states, "constructions": cons, "graph_edges": edge_ids,
            "graph_name": run if repo.has_graph(run) else ("live" if run == "live" else "base")}


# ---------------------------------------------------------------- đồ thị
def _store(name: str):
    if name == "live":
        return state.live().store()
    st = repo.graph(name)
    if st is None:
        raise HTTPException(404, f"không có đồ thị {name!r}")
    return st


@router.get("/graphs")
def graphs():
    out = [{"name": "base", "title": "Đồ thị gốc (trích xuất)"}]
    out += [{"name": r["id"], "title": f"Sau lượt chạy {r['id']}"} for r in repo.runs()
            if r["has_graph_after"] or r.get("graph_store") not in (None, "json")]
    out.append({"name": "live", "title": "Đồ thị sống (dịch vụ)"})
    return out


@router.get("/graph/{name}/stats")
def graph_stats(name: str):
    return _store(name).stats()


@router.get("/graph/{name}/search")
def graph_search(name: str, q: str, limit: int = 20):
    return _store(name).search(q, limit=min(limit, 100))


@router.get("/graph/{name}/node/{node_id}")
def graph_node(name: str, node_id: str, depth: int = 1, limit: int = 80):
    st = _store(name)
    if not st.kg.has_node(node_id):
        raise HTTPException(404, "không có nút này")
    nb = st.neighborhood(node_id, depth=max(1, min(depth, 3)), limit=max(10, min(limit, 400)))
    para = repo.corpus().get(st.kg.name(node_id))
    return {"node": st.node_view(node_id), "paragraph": para, **nb}


@router.get("/graph/{name}/edge/{edge_id}")
def graph_edge(name: str, edge_id: str):
    e = _store(name).edge(edge_id)
    if not e:
        raise HTTPException(404, "không có cạnh này")
    return e


class SubgraphReq(BaseModel):
    nodes: list[str] = []
    edges: list[str] = []


@router.post("/graph/{name}/subgraph")
def graph_subgraph(name: str, req: SubgraphReq):
    return _store(name).subgraph(req.nodes, req.edges)


@router.get("/graph/{name}/find")
def graph_find(name: str, node_name: str):
    st = _store(name)
    nid = st.kg.find(node_name)
    if not nid:
        raise HTTPException(404, "không có nút này")
    return st.node_view(nid)


# ---------------------------------------------------------------- benchmark
@router.get("/bench/traversal")
def bench_traversal(offset: int = 0, limit: int = 50, rule: str = "", qtype: str = "", chosen: str = "",
                    q: str = "", kappa: bool = False):
    items = repo.traversal()["items"]
    if kappa:
        ids = set(repo.kappa_ids())
        items = [it for it in items if it["id"] in ids]
    if rule:
        items = [it for it in items if it["gold"] == rule]
    if qtype:
        items = [it for it in items if it["qtype"] == qtype]
    if chosen in ("yes", "no"):
        items = [it for it in items if it["agent_chose"] is (chosen == "yes")]
    if q:
        ql = q.lower()
        items = [it for it in items if ql in it["question"].lower() or ql in it["action"]["to"].lower()]
    page = items[offset: offset + limit]
    return {"total": len(items), "items": [
        {"id": it["id"], "question": it["question"], "qtype": it["qtype"], "from": it["action"]["from"],
         "relation_name": it["action"].get("relation_name"), "to": it["action"]["to"],
         "agent_chose": it["agent_chose"], "rule": it["gold"]} for it in page]}


@router.get("/bench/traversal/{item_id}")
def bench_traversal_item(item_id: str):
    tr = repo.traversal()
    it = tr["by_id"].get(item_id)
    if not it:
        raise HTTPException(404, "không có tình huống này")
    sib = tr["by_state"][repo.state_key(it)]
    return {"item": it, "siblings": [tr["by_id"][i]["action"] | {"item_id": i, "rule": tr["by_id"][i]["gold"]}
                                     for i in sib],
            "preds": repo.preds_for(item_id, "traversal"), "human": _labels_for("traversal", [item_id])[item_id],
            "answer": repo.questions().get(it["qid"], {}).get("answer")}


@router.get("/bench/construction")
def bench_construction(phase: str = "", q: str = ""):
    items = repo.construction()["items"]
    if phase:
        items = [it for it in items if it.get("phase") == phase]
    if q:
        ql = q.lower()
        items = [it for it in items if ql in it["question"].lower() or ql in it["write"]["head"].lower()
                 or ql in it["write"]["tail"].lower()]
    return [{"id": it["id"], "phase": it.get("phase"), "head": it["write"]["head"],
             "relation_name": it["write"].get("relation_name"), "tail": it["write"]["tail"],
             "origin": it["write"].get("origin"), "excel": it.get("gold_label")} for it in items]


@router.get("/bench/construction/{item_id}")
def bench_construction_item(item_id: str):
    it = repo.construction()["by_id"].get(item_id)
    if not it:
        raise HTTPException(404, "không có phép ghi này")
    it = {**it, "evidence": repo.enrich_evidence(it["evidence"])}
    return {"item": it, "preds": repo.preds_for(item_id, "construction"),
            "human": _labels_for("construction", [item_id])[item_id]}
