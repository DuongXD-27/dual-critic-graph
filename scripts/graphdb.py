"""Quản lý đồ thị trong CSDL đồ thị (Neo4j). Kết nối lấy từ DCG_GRAPH_DB, NEO4J_USER, NEO4J_PASSWORD trong .env.

  python scripts/graphdb.py status                                   kiểm tra kết nối, liệt kê các đồ thị
  python scripts/graphdb.py load --gid base --graph data/interim/main/graph.json [--replace]
                                                                     nạp đồ thị JSON (+ corpus.json cùng thư mục)
  python scripts/graphdb.py export --gid run/main --out graph.json   xuất một đồ thị ra JSON
  python scripts/graphdb.py drop --gid run/thu                       xoá một đồ thị
  python scripts/graphdb.py check                                    kiểm tra CSDL cho cùng kết quả với JSON
                                                                     (chạy tests/test_graphdb.py trên CSDL này)

Mỗi đồ thị có một mã gid: "base" (đồ thị gốc mà trang web hiển thị), "run/<tên lượt chạy>" (run_agent.py tạo),
"live" (đồ thị sống của trang web). Mở http://localhost:7474 (Neo4j Browser) để xem trực tiếp, ví dụ:
  MATCH (n:Entity {gid: 'run/main'})-[r:RELATES_TO]->(m) WHERE r.origin <> 'EXTRACTED' RETURN n, r, m
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dcg.common import read_json, write_json  # noqa: E402
from dcg.graphdb import (DBGraph, configured_url, connect, drop_graph, graph_exists, list_graphs,  # noqa: E402
                         load_corpus)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "load", "export", "drop", "check"])
    ap.add_argument("--db", help="URL CSDL (mặc định DCG_GRAPH_DB)")
    ap.add_argument("--gid")
    ap.add_argument("--graph", help="file đồ thị JSON (load)")
    ap.add_argument("--out", help="file JSON đầu ra (export)")
    ap.add_argument("--replace", action="store_true", help="load: ghi đè nếu gid đã có")
    args = ap.parse_args(argv)
    url = args.db or configured_url()
    if not url:
        raise SystemExit("Chưa cấu hình CSDL: thêm DCG_GRAPH_DB=neo4j://localhost:7687 và NEO4J_PASSWORD=... vào .env")

    if args.cmd == "check":
        cmd = [sys.executable, str(ROOT / "tests" / "test_graphdb.py"), "--db", url]
        if args.graph:
            cmd += ["--graph", args.graph]
        raise SystemExit(subprocess.call(cmd))

    conn = connect(url)
    if args.cmd == "status":
        print("CSDL:", conn.describe(), "|", conn.server_info())
        rows = list_graphs(conn)
        n_par = conn.run("MATCH (p:Paragraph) RETURN count(p) AS c")[0]["c"]
        print(f"Kho văn bản: {n_par} đoạn")
        if not rows:
            print("Chưa có đồ thị nào.")
        for r in rows:
            g = DBGraph(conn, r["gid"])
            n, m = g.counts()
            print(f"  {r['gid']:24s} {n:>7} nút {m:>7} cạnh   tạo lúc {r.get('created_at')}  nguồn {r.get('source')}")
        return

    if not args.gid:
        raise SystemExit("cần --gid")
    if args.cmd == "load":
        if not args.graph:
            raise SystemExit("cần --graph")
        gpath = Path(args.graph)
        if graph_exists(conn, args.gid) and not args.replace:
            raise SystemExit(f"đồ thị {args.gid} đã có; thêm --replace để nạp lại")
        g = DBGraph.create_from_json(conn, args.gid, read_json(gpath), replace=args.replace, source=str(gpath))
        cp = gpath.parent / "corpus.json"
        new = load_corpus(conn, read_json(cp)) if cp.exists() else 0
        n, m = g.counts()
        print(f"Đã nạp {args.gid}: {n} nút, {m} cạnh; kho văn bản thêm {new} đoạn")
    elif args.cmd == "export":
        out = Path(args.out or f"{args.gid.replace('/', '_')}.json")
        write_json(out, DBGraph(conn, args.gid).to_json())
        print("Đã xuất", out)
    elif args.cmd == "drop":
        if not graph_exists(conn, args.gid):
            raise SystemExit(f"không có đồ thị {args.gid}")
        drop_graph(conn, args.gid)
        print("Đã xoá", args.gid)


if __name__ == "__main__":
    main()
