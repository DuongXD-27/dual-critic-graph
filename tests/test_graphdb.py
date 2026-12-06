"""Kiểm tra đồ thị trong CSDL (dcg.graphdb.DBGraph) cho ĐÚNG cùng kết quả với đồ thị JSON (dcg.graph.KG).

  python tests/test_graphdb.py                        # CSDL nhúng FalkorDB (pip install falkordblite), không cần máy chủ
  python tests/test_graphdb.py --db neo4j://localhost:7687   # Neo4j thật (NEO4J_PASSWORD trong .env); chỉ dùng
                                                             # các đồ thị tên test/..., xoá sau khi chạy
  python tests/test_graphdb.py --graph data/interim/main/graph.json   # kiểm trên một đồ thị khác

Kiểm tra:
  1. nạp rồi xuất lại JSON → giống hệt file gốc (nút, cạnh, thứ tự, mã id);
  2. với mọi nút: danh sách cạnh kề (đúng thứ tự agent nhìn thấy) giống hệt; find() giống hệt;
  3. tìm theo tên (search_nodes) cho ~600 truy vấn: cùng kết quả, cùng thứ tự;
  4. ghi cạnh (cạnh mới, cạnh trùng, nút mới) → cùng mã id, cùng trạng thái;
  5. agent giả chạy cùng một kịch bản trên hai bên → nhật ký cổng và đồ thị sau ghi giống hệt.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dcg.common import DATA, load_relations, read_json  # noqa: E402
from dcg.graph import KG  # noqa: E402
from dcg.graphdb import DBGraph, connect, drop_graph, load_corpus, read_corpus  # noqa: E402


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def parity(kg: KG, db: DBGraph, n_nodes=None, seed=0):
    rnd = random.Random(seed)
    ids = list(kg.nodes)
    sample = ids if n_nodes is None else rnd.sample(ids, min(n_nodes, len(ids)))
    for nid in sample:
        a, b = kg.incident(nid), db.incident(nid)
        check(a == b, f"incident({nid}) khác nhau:\n{a[:3]}\n{b[:3]}")
        check(db.name(nid) == kg.name(nid), f"name({nid})")
        check(db.degree(nid) == kg.degree(nid), f"degree({nid})")
        check(db.node(nid) == kg.node(nid), f"node({nid}) {db.node(nid)} != {kg.node(nid)}")
    names = [kg.name(x) for x in rnd.sample(ids, min(200, len(ids)))]
    queries = names + [n[: max(3, len(n) // 2)] for n in names] + [n.split(" (")[0] for n in names] \
        + [f"Who is {n} and why?" for n in names[:60]] + ["", "  ", "the", "zzzz-không-có"]
    for q in queries:
        for contained in (True, False):
            a = [n["id"] for n in kg.search_nodes(q, 10, contained)]
            b = [n["id"] for n in db.search_nodes(q, 10, contained)]
            check(a == b, f"search_nodes({q!r}, contained={contained}): {a} != {b}")
    for n in names:
        check(kg.find(n) == db.find(n), f"find({n!r})")
    check(kg.find("không có nút này") is None and db.find("không có nút này") is None, "find(không có)")
    return len(sample), len(queries)


def write_parity(kg: KG, db: DBGraph):
    ids = list(kg.nodes)
    e0 = next(iter(kg.edges.values()))
    cases = [
        ("Một thực thể mới hoàn toàn", "P31", "film", [["T", 0]], {"created_by": "q1:main", "evidence_edges": []}),
        (kg.name(e0["head"]), e0["relation"], kg.name(e0["tail"]), [["T", 1]], {}),   # cạnh trùng → gộp nguồn gốc
        (kg.name(ids[3]), "P17", kg.name(ids[5]), [], {"created_by": "q2:main", "evidence_edges": [e0["id"]]}),
    ]
    for h, r, t, prov, meta in cases:
        origin = "AGENT_TEXT" if prov else "AGENT_DERIVED"
        a = (kg.add_node(h, origin=origin), kg.add_node(t, origin=origin))
        b = (db.add_node(h, origin=origin), db.add_node(t, origin=origin))
        check(a == b, f"add_node {a} != {b}")
        ra = kg.add_edge(a[0], r, a[1], prov, origin=origin, **meta)
        rb = db.add_edge(b[0], r, b[1], prov, origin=origin, **meta)
        check(ra == rb, f"add_edge {ra} != {rb}")
        check(kg.edge(ra[0]) == db.edge(rb[0]), f"edge sau ghi {kg.edge(ra[0])} != {db.edge(rb[0])}")
    kg.add_node(kg.name(ids[7]), type_="PER", is_title=True)
    db.add_node(kg.name(ids[7]), type_="PER", is_title=True)
    check(kg.node(ids[7]) == db.node(ids[7]), "cập nhật nút")
    check(kg.to_json() == db.to_json(), "to_json sau khi ghi")


class ScriptLLM:
    """LLM giả: chạy cùng một kịch bản gọi công cụ (tìm, xuất phát, đi theo cạnh, đọc, ghi, trả lời, ghi bộ nhớ)."""

    def __init__(self, start_name, write):
        self.start_name, self.write, self.step, self.mem = start_name, write, 0, 0
        self.stats = {"calls": 0}

    def info(self):
        return {"model": "script"}

    def chat(self, messages, tools=None, json_mode=False, session_id=None):
        self.stats["calls"] += 1
        last = messages[-1]
        if tools is not None and len(tools) == 1:   # bước bộ nhớ
            self.mem += 1
            if self.mem == 1:
                return {"content": None, "tool_calls": [{"id": "m1", "name": "add_edge", "arguments": json.dumps(self.write)}]}
            return {"content": "DONE", "tool_calls": []}
        self.step += 1
        content = last.get("content") or ""
        if self.step == 1:
            call = ("search_nodes", {"query": self.start_name})
        elif self.step == 2:
            nid = json.loads(content)[0]["node"]
            call = ("start_at", {"node": nid})
        elif self.step == 3:     # đọc đoạn ở nút xuất phát TRƯỚC khi đi: bằng chứng phải đến từ đoạn đã đọc
            self.start_edges = json.loads(content).get("edges") or []
            call = ("read_paragraph", {"paragraph": self.start_name})
        elif self.step == 4:
            e = self.start_edges
            call = ("follow_edge", {"edge_id": e[0]["edge_id"]}) if e else ("answer", {"answer": "x"})
        elif self.step == 5:
            call = ("get_edges", {})
        else:
            call = ("answer", {"answer": "y"})
        return {"content": None, "tool_calls": [{"id": f"c{self.step}", "name": call[0], "arguments": json.dumps(call[1])}]}


def agent_parity(kg: KG, db: DBGraph, corpus: dict, questions: list):
    from dcg.agent import Episode, in_question
    from dcg.gates import GATES
    rels = load_relations()
    wrote = 0
    for q in questions:
        # xuất phát ở một đoạn bằng chứng có tên trong câu hỏi (start_at chỉ nhận thực thể của câu hỏi)
        titles = [t for t, _ in q["supporting_facts"]] + [t for t, _ in q["context"]]
        named = [t for t in titles if in_question(t, q["question"])]
        sf_title = named[0] if named else titles[0]
        write = {"head": sf_title, "relation": "P31", "tail": "test class",
                 "evidence_sentences": [{"paragraph": sf_title, "sentence": 0}]}
        outs = []
        for g in (kg, db):
            ep = Episode(g, q, q["question"], ScriptLLM(sf_title, write), GATES["accept_all"](), rels, "test", q["_id"] + ":main",
                         paragraphs=corpus)
            res = ep.run()
            outs.append((res, ep.gate_records))
        (ra, ga), (rb, gb) = outs
        check(json.dumps(ra, sort_keys=True, default=str) == json.dumps(rb, sort_keys=True, default=str),
              f"kết quả lượt {q['_id']} khác nhau")
        check(ga == gb, f"nhật ký cổng của {q['_id']} khác nhau")
        if named:
            check(any(w["status"] == "added" for w in ra["writes"]), f"lượt {q['_id']} không ghi được cạnh nào")
            wrote += 1
        else:   # không xuất phát được → không đọc được đoạn nào → phép ghi phải bị loại vì thiếu bằng chứng
            check(all(w["status"] == "no_valid_evidence" for w in ra["writes"]), f"lượt {q['_id']} ghi khi chưa đọc")
    check(wrote > 0, "không lượt nào ghi được cạnh")
    check(kg.to_json() == db.to_json(), "đồ thị sau khi agent ghi khác nhau")


class RunLLM:
    """LLM giả cho cả một lượt chạy run_agent.py: mỗi câu hỏi chạy kịch bản ScriptLLM với đoạn bằng chứng đầu tiên."""

    def __init__(self, questions):
        self.by_q = {q["question"]: q for q in questions}
        self.cur, self.key = None, None
        self.stats = {"calls": 0}

    def info(self):
        return {"model": "script"}

    def chat(self, messages, tools=None, json_mode=False, session_id=None):
        if session_id != self.key:
            self.key = session_id
            q = self.by_q[messages[1]["content"].removeprefix("Question: ")]
            t = q["supporting_facts"][0][0]
            self.cur = ScriptLLM(t, {"head": t, "relation": "P31", "tail": f"test class {q['_id'][:6]}",
                                     "evidence_sentences": [{"paragraph": t, "sentence": 0}]})
        self.stats["calls"] += 1
        return self.cur.chat(messages, tools, json_mode, session_id)


def run_agent_parity(url, gpath, tmp_root):
    """run_agent.py chạy 6 câu trên JSON và trên CSDL → episodes, gates, graph_after giống hệt."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import run_agent
    from dcg.common import read_jsonl
    questions = read_json(gpath.parent / "questions.json")[:6]
    outs = {}
    for mode in ("json", "db"):
        argv = ["--run-name", f"test-{mode}", "--graph", str(gpath), "--limit", "6", "--out-root", str(tmp_root),
                "--gates", "accept_all"]
        argv += ["--json"] if mode == "json" else ["--graph-db", url]
        run_agent.main(argv, llm=RunLLM(questions))
        d = Path(tmp_root) / f"test-{mode}"
        outs[mode] = (read_jsonl(d / "episodes.jsonl"), read_jsonl(d / "gates.jsonl"), read_json(d / "graph_after.json"),
                      read_json(d / "run.json"))
    (ea, ga, gra, rja), (eb, gb, grb, rjb) = outs["json"], outs["db"]
    strip = lambda rows: [{k: v for k, v in r.items() if k != "run_id"} for r in rows]  # noqa: E731
    check(strip(ea) == strip(eb), "episodes.jsonl khác nhau giữa JSON và CSDL")
    check(strip(ga) == strip(gb), "gates.jsonl khác nhau giữa JSON và CSDL")
    check(gra == grb, "graph_after.json khác nhau giữa JSON và CSDL")
    check(rjb["graph_store"]["gid"] == "run/test-db" and rja["graph_store"]["backend"] == "json", "run.json graph_store")
    return len(ea), sum(len(e["writes"]) for e in ea)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", help="URL CSDL đồ thị; mặc định falkordblite tạm")
    ap.add_argument("--graph", default=str(DATA / "interim" / "shared" / "graph.json"))
    ap.add_argument("--all-nodes", action="store_true", help="so cạnh kề của MỌI nút (mặc định 1.500 nút ngẫu nhiên)")
    args = ap.parse_args()

    tmp = None
    url = args.db
    if not url:
        try:
            import redislite  # noqa: F401
        except ImportError:
            print("BỎ QUA: chưa có falkordblite (pip install falkordblite) và không đưa --db")
            return
        tmp = tempfile.mkdtemp(prefix="dcg-graphdb-")
        url = f"falkordblite://{tmp}/test.db"
    conn = connect(url)
    print("CSDL:", conn.describe(), "|", conn.server_info())

    gpath = Path(args.graph)
    data = read_json(gpath)
    gids = ["test/parity", "test/agent"]
    try:
        t = time.time()
        db = DBGraph.create_from_json(conn, gids[0], data, replace=True, source=str(gpath))
        print(f"nạp {len(data['nodes'])} nút, {len(data['edges'])} cạnh: {time.time() - t:.1f}s")
        check(db.to_json() == data, "xuất lại JSON không giống file gốc")
        print("1. nạp → xuất JSON giống hệt: OK")
        kg = KG.from_json(read_json(gpath))
        t = time.time()
        n, nq = parity(kg, db, None if args.all_nodes else 1500)
        print(f"2-3. cạnh kề {n} nút, find, {nq} truy vấn tìm tên × 2 chế độ: giống hệt ({time.time() - t:.1f}s): OK")
        write_parity(kg, db)
        print("4. ghi cạnh/nút: cùng mã id, cùng trạng thái, cùng JSON: OK")

        corpus = read_json(gpath.parent / "corpus.json")
        if tmp:   # chỉ nạp kho văn bản vào CSDL tạm (không đụng kho văn bản trong Neo4j của bạn)
            load_corpus(conn, corpus)
            check(read_corpus(conn) == corpus and list(read_corpus(conn)) == list(corpus),
                  "kho văn bản đọc lại từ CSDL khác bản gốc")
            corpus = read_corpus(conn)
            print("   kho văn bản: nạp rồi đọc lại giống hệt (cả thứ tự): OK")
        questions = read_json(gpath.parent / "questions.json")[:8]
        kg2 = KG.from_json(read_json(gpath))
        db2 = DBGraph.create_from_json(conn, gids[1], read_json(gpath), replace=True)
        agent_parity(kg2, db2, corpus, questions)
        print(f"5. agent giả {len(questions)} câu (tìm, xuất phát, đi cạnh, đọc, ghi, bộ nhớ): nhật ký giống hệt: OK")
        if tmp:   # run_agent.py nạp kho văn bản vào CSDL nên chỉ chạy trên CSDL tạm
            n, w = run_agent_parity(url, gpath, Path(tmp) / "runs")
            print(f"6. run_agent.py {n} câu trên JSON và trên CSDL ({w} phép ghi): episodes, gates, graph_after giống hệt: OK")
    finally:
        for g in gids + ["run/test-db"]:
            drop_graph(conn, g)
    print("TẤT CẢ OK")


if __name__ == "__main__":
    main()
