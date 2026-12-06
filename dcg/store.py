"""GraphStore: một đồ thị + các truy vấn cho giao diện và dịch vụ kiểm chứng.

Đồ thị bên dưới có thể là:
  - dcg.graph.KG       đọc/ghi file JSON (cách cũ, vẫn dùng cho kiểm thử và tái lập lượt chạy thử nghiệm);
  - dcg.graphdb.DBGraph đồ thị trong CSDL đồ thị (Neo4j), mọi truy vấn là Cypher.
GraphStore chỉ dùng giao diện chung của hai lớp này. An toàn khi nhiều luồng cùng đọc/ghi (một khoá cho mọi thao tác ghi).
"""
from __future__ import annotations

import threading
from collections import deque
from pathlib import Path

from .common import read_json, write_json
from .graph import KG


class GraphStore:
    def __init__(self, kg, rels: dict | None = None, corpus: dict | None = None, path: Path | None = None):
        self.kg = kg
        self.rels = rels or {}
        self.corpus = corpus or {}
        self.path = Path(path) if path else None
        self.lock = threading.RLock()

    @property
    def backend(self) -> str:
        return "json" if isinstance(self.kg, KG) else getattr(self.kg.conn, "dialect", "db")

    # ---------- nạp / lưu ----------
    @classmethod
    def load(cls, path, rels=None, corpus=None) -> "GraphStore":
        return cls(KG.from_json(read_json(path)), rels=rels, corpus=corpus, path=Path(path))

    @classmethod
    def from_db(cls, conn, gid: str, rels=None, corpus=None) -> "GraphStore":
        from .graphdb import DBGraph
        return cls(DBGraph(conn, gid, rels), rels=rels, corpus=corpus)

    def save(self, path=None):
        """KG: ghi file JSON. CSDL: mỗi phép ghi đã được lưu ngay; chỉ xuất JSON khi được đưa path."""
        with self.lock:
            if isinstance(self.kg, KG):
                write_json(path or self.path, self.kg.to_json())
            elif path:
                write_json(path, self.kg.to_json())

    def counts(self) -> tuple[int, int]:
        return self.kg.counts()

    # ---------- xem ----------
    def node_view(self, nid: str) -> dict:
        return {**self.kg.node(nid), "degree": self.kg.degree(nid)}

    def edge_view(self, e: dict, with_text: bool = False) -> dict:
        v = {"id": e["id"], "head": e["head"], "tail": e["tail"],
             "head_name": self.kg.name(e["head"]), "tail_name": self.kg.name(e["tail"]),
             "relation": e["relation"], "relation_name": self.rels.get(e["relation"], e["relation"]),
             "origin": e.get("origin", "EXTRACTED"), "provenance": e.get("provenance", []),
             "created_by": e.get("created_by"), "provenance_suspect": e.get("provenance_suspect", False)}
        if with_text:
            v["sentences"] = self.sentences(e.get("provenance", []))
        return v

    def sentences(self, provenance) -> list[dict]:
        out = []
        for t, i in provenance:
            s = self.corpus.get(t)
            out.append({"title": t, "sid": i, "text": s[i].strip() if s and i < len(s) else None})
        return out

    def edge(self, edge_id: str) -> dict | None:
        e = self.kg.edge(edge_id)
        return self.edge_view(e, with_text=True) if e else None

    # ---------- truy vấn ----------
    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Cùng thứ hạng với công cụ search_nodes của agent: trùng tên → bắt đầu bằng → chứa."""
        return [self.node_view(n["id"]) for n in self.kg.search_nodes(query, limit=limit, contained=False)]

    def neighborhood(self, node_id: str, depth: int = 1, limit: int = 80, edge_ids=None) -> dict:
        """Các nút cách node_id ≤ depth bước (BFS), tối đa `limit` cạnh. edge_ids: luôn đưa vào (vd. cạnh đang xét)."""
        if not self.kg.has_node(node_id):
            return {"nodes": [], "edges": []}
        seen_nodes, seen_edges, edges = {node_id}, [], {}
        for x in edge_ids or []:
            e = self.kg.edge(x)
            if e:
                seen_edges.append(x)
                edges[x] = e
                seen_nodes |= {e["head"], e["tail"]}
        frontier = deque([(node_id, 0)])
        while frontier and len(seen_edges) < limit:
            nid, d = frontier.popleft()
            if d >= depth:
                continue
            for e in self.kg.incident(nid):
                if e["id"] in edges:
                    continue
                if len(seen_edges) >= limit:
                    break
                seen_edges.append(e["id"])
                edges[e["id"]] = e
                other = self.kg.other_end(e, nid)
                if other not in seen_nodes:
                    seen_nodes.add(other)
                    frontier.append((other, d + 1))
        return {"center": node_id,
                "nodes": [self.node_view(n) for n in seen_nodes],
                "edges": [self.edge_view(edges[x]) for x in seen_edges],
                "truncated": len(seen_edges) >= limit}

    def subgraph(self, node_ids=(), edge_ids=()) -> dict:
        nodes, edges = set(x for x in node_ids if self.kg.has_node(x)), []
        for x in edge_ids:
            e = self.kg.edge(x)
            if e:
                edges.append(self.edge_view(e))
                nodes |= {e["head"], e["tail"]}
        return {"nodes": [self.node_view(n) for n in nodes], "edges": edges}

    def stats(self) -> dict:
        return self.kg.stats()

    # ---------- ghi ----------
    def add_edge(self, head: str, relation: str, tail: str, provenance=(), origin="AGENT_TEXT", **meta) -> dict:
        """Ghi một cạnh theo TÊN đầu/đuôi (tạo nút nếu chưa có). Trả về {edge_id, status}."""
        with self.lock:
            h = self.kg.add_node(head, origin=origin)
            t = self.kg.add_node(tail, origin=origin)
            eid, new = self.kg.add_edge(h, relation, t, [list(p) for p in provenance], origin=origin, **meta)
            return {"edge_id": eid, "status": "added" if new else "duplicate"}
