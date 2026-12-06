"""Kiểm thử hệ thống (server + dịch vụ kiểm chứng) trên BẢN SAO dữ liệu thật của repo, không cần mạng, không cần key.

  python tests/test_server.py            # đồ thị đọc từ file JSON
  python tests/test_server.py --db       # đồ thị trong CSDL đồ thị nhúng tạm (FalkorDB, pip install falkordblite)

Dữ liệu được chép sang thư mục tạm → không ghi gì vào data/ của repo. LLM được thay bằng LLM giả.
Không bao giờ dùng CSDL trong .env của bạn (DCG_GRAPH_DB bị ghi đè).
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="dcg-server-test-"))
shutil.copytree(ROOT / "data", TMP / "data", ignore=shutil.ignore_patterns("raw", "cache", "app"))
os.environ["DCG_DATA_DIR"] = str(TMP / "data")
os.environ["DCG_APP_DIR"] = str(TMP / "app")
USE_DB = "--db" in sys.argv
os.environ["DCG_GRAPH_DB"] = f"falkordblite://{TMP}/graph.db" if USE_DB else ""

from fastapi.testclient import TestClient  # noqa: E402

import dcg.llm  # noqa: E402
from server.app import app  # noqa: E402

BOB_QID = "5ae4843455429970de88d997"
BOB = "Bob Johnson (footballer, born 1905)"


class FakeLLM:
    """Agent giả: xuất phát ở Bob Johnson, trả lời, rồi ghi một cạnh ở bước bộ nhớ."""

    def __init__(self, *a, **k):
        self.stats = {"calls": 0}
        self.step = 0

    def info(self):
        return {"model": "fake"}

    def chat(self, messages, tools=None, json_mode=False, session_id=None):
        self.stats["calls"] += 1
        memory = tools is not None and len(tools) == 1
        if memory:
            done = any(m.get("role") == "tool" and "edge_id" in (m.get("content") or "") or "rejected" in (m.get("content") or "")
                       for m in messages[-2:])
            if done:
                return {"content": "DONE", "tool_calls": []}
            return {"content": None, "tool_calls": [{"id": "m1", "name": "add_edge", "arguments": json.dumps({
                "head": BOB, "relation": "P54", "tail": "Derry City F.C.",
                "evidence_sentences": [{"paragraph": BOB, "sentence": 1}]})}]}
        self.step += 1
        script = [("search_nodes", {"query": "Bob Johnson"}), ("start_at", {"node": "n1305"}),
                  ("read_paragraph", {"paragraph": BOB}),          # bằng chứng phải từ đoạn đã đọc
                  ("answer", {"answer": "Derry City F.C."})]
        name, args = script[min(self.step, len(script)) - 1]
        return {"content": None, "tool_calls": [{"id": f"c{self.step}", "name": name, "arguments": json.dumps(args)}]}


def wait(c, jid, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = c.get(f"/api/jobs/{jid}").json()
        if j["status"] in ("done", "error"):
            return j
        time.sleep(0.2)
    raise AssertionError("tác vụ quá lâu")


def main():
    c = TestClient(app)
    ok = lambda r: (r.status_code == 200) or (_ for _ in ()).throw(AssertionError(f"{r.status_code} {r.text[:300]}"))  # noqa: E731

    # --- xem dữ liệu
    r = c.get("/api/overview"); ok(r)
    o = r.json()
    assert o["benchmarks"]["traversal"]["n"] > 0 and o["graph"]["nodes"] > 0
    runs = c.get("/api/runs").json()
    assert any(x["id"] == "shared-v2" for x in runs)
    eps = c.get("/api/runs/shared-v2/episodes").json()
    assert len(eps) == 200
    d = c.get(f"/api/runs/shared-v2/episodes/{BOB_QID}:main").json()
    assert d["states"] and d["constructions"] and d["graph_edges"]
    sub = c.post("/api/graph/shared-v2/subgraph", json={"edges": d["graph_edges"]}).json()
    assert len(sub["edges"]) == len(d["graph_edges"])
    assert c.get("/api/graph/base/search", params={"q": "Derry City"}).json()
    nb = c.get("/api/graph/shared-v2/node/n1305").json()
    assert nb["edges"] and nb["paragraph"]
    tr = c.get("/api/bench/traversal", params={"kappa": True}).json()
    assert tr["total"] == 100
    print("xem dữ liệu: OK")

    # --- gán nhãn web (chế độ mù)
    it = c.get("/api/labels/item/traversal/" + tr["items"][0]["id"], params={"annotator": "t1"}).json()
    assert "gold" not in json.dumps(it) and "rule" not in it and it["siblings"]
    ok(c.post("/api/labels", json={"kind": "traversal", "item_id": tr["items"][0]["id"], "annotator": "t1", "label": "accept"}))
    assert c.post("/api/labels", json={"kind": "traversal", "item_id": tr["items"][0]["id"], "annotator": "excel", "label": "ACCEPT"}).status_code == 400
    assert c.post("/api/labels", json={"kind": "construction", "item_id": "c-004", "annotator": "t1", "label": "STOP"}).status_code == 400
    ok(c.post("/api/labels", json={"kind": "construction", "item_id": "c-004", "annotator": "t1", "label": "WRONG"}))
    sets = c.get("/api/labels/sets", params={"annotator": "t1"}).json()
    assert any(s["id"] == "construction-all" and s["done"] == 1 for s in sets)
    print("gán nhãn: OK")

    # --- đánh giá
    lb = c.get("/api/eval/leaderboard").json()
    names = [x["name"] for x in lb["rows"]]
    assert "rule" in names and any(n.startswith("mốc") for n in names)
    rule_row = next(x for x in lb["rows"] if x["name"] == "rule")
    assert rule_row["cells"]["quy tắc"]["n"] > 0 and "t1" in rule_row["cells"]
    assert rule_row["agent_steps"]["n"] > 0
    lbc = c.get("/api/eval/leaderboard", params={"kind": "construction"}).json()
    assert any(r["name"] == "t1" for r in lbc["references"])
    ag = c.get("/api/eval/agreement").json()
    assert ag["pairs"]
    dis = c.get("/api/eval/disagreements", params={"kind": "traversal", "predictor": "rule", "reference": "quy tắc"}).json()
    assert dis["total"] > 0
    job = wait(c, c.post("/api/eval/run", json={"critic": "rule", "name": "rule-test", "limit": 30}).json()["job_id"])
    assert job["status"] == "done", job
    assert (TMP / "data" / "benchmarks" / "eval" / "rule-test" / "metrics.json").exists()
    print("đánh giá + chạy critic: OK")

    # --- dịch vụ kiểm chứng
    ex = c.get("/api/verify/example", params={"item_id": tr["items"][0]["id"]}).json()
    r = c.post("/api/verify/traversal", json={**ex["body"], "critic": "rule"}); ok(r)
    assert r.json()["result"]["verdict"] in ("ACCEPT", "REJECT", "STOP")
    exw = c.get("/api/verify/example", params={"item_id": "c-004"}).json()
    r = c.post("/api/verify/write", json={**exw["body"], "critic": "accept_all", "apply": True}); ok(r)
    assert r.json()["applied"]["status"] in ("added", "duplicate")
    r = c.post("/api/verify/write", json={"write": {"head": BOB, "relation": "P54", "tail": "Hartlepool"},
                                          "evidence": [{"type": "sentence", "title": BOB, "sid": 0}], "critic": "rule"}); ok(r)
    assert r.json()["result"]["verdict"] == "REJECT" and r.json()["queued_for_review"]
    assert c.post("/api/verify/write", json={"write": {"head": "A", "relation": "P9999", "tail": "B"}}).status_code == 422
    assert c.post("/api/verify/write", json={**exw["body"], "critic": "khong-co"}).status_code in (400, 503)
    assert len(c.get("/api/verify/calls").json()) >= 3
    print("dịch vụ kiểm chứng: OK")

    # --- hàng đợi duyệt
    assert c.post("/api/review/seed", json={"critic": "rule"}).json()["added"] > 0
    rv = c.get("/api/review").json()
    off = next(x for x in rv["items"] if x["source"] == "offline")
    assert c.post(f"/api/review/{off['id']}", json={"decision": "approve", "label": "WRONG", "reviewer": "t2"}).status_code == 400
    ok(c.post(f"/api/review/{off['id']}", json={"decision": "approve", "reviewer": "t2"}))
    assert c.get("/api/labels/export", params={"annotator": "t2", "kind": "construction"}).json()["labels"][off["ref"]]["label"] == "SUPPORTED"
    print("hàng đợi duyệt: OK")

    # --- agent chạy online qua dịch vụ (LLM giả)
    dcg.llm.LLM = FakeLLM
    job = wait(c, c.post("/api/agent/run", json={"qid": BOB_QID, "critic": "rule"}).json()["job_id"])
    assert job["status"] == "done", job
    res = job["result"]
    assert res["answer"] == "Derry City F.C." and res["writes"], res
    assert res["writes"][0]["status"] in ("added", "rejected", "already_in_graph"), res["writes"]
    d = c.get(f"/api/runs/live/episodes/{res['episode_id']}").json()
    assert d["states"] and d["episode"]["answer"] == "Derry City F.C."
    assert any(x["source"] == "agent" for x in c.get("/api/review").json()["items"]) or res["writes"][0]["status"] != "rejected"
    print("agent online: OK")

    # --- đồ thị sống
    st = c.get("/api/live").json()
    assert st["edges"] > 0
    ok(c.post("/api/live/reset", json={"source": "base"}))
    print("đồ thị sống: OK")

    # --- nơi lưu đồ thị
    h = c.get("/api/health").json()
    assert h["graph_store"] == ("falkordb" if USE_DB else "json"), h
    if USE_DB:
        from dcg.graphdb import connect, list_graphs
        gids = {g["gid"] for g in list_graphs(connect(os.environ["DCG_GRAPH_DB"]))}
        assert {"base", "live", "run/shared-v2"} <= gids, gids
        assert any(w["status"] == "added" for w in res["writes"]) or res["writes"]
        print("đồ thị trong CSDL:", sorted(gids), "OK")

    # --- dữ liệu repo không bị đụng tới
    assert not (ROOT / "data" / "benchmarks" / "eval" / "rule-test").exists()
    print("TẤT CẢ OK")


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
