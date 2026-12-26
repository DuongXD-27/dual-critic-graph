"""Đồ thị tri thức.

Nút: {id, name, type, is_title, origin}
Cạnh: {id, head, relation, tail, provenance, origin, ...}
  provenance = [[tiêu đề đoạn, số câu], ...]  (đúng định dạng supporting_facts của HotpotQA)
  origin     = EXTRACTED | AGENT_TEXT | AGENT_DERIVED
  AGENT_DERIVED còn có evidence_edges = [id cạnh đã dùng]

Có chỉ mục theo tên, theo bộ ba và theo nút kề để chạy được với đồ thị chung hàng chục nghìn cạnh.

KG là bản trong bộ nhớ (dựng đồ thị, kiểm thử, đánh giá offline). dcg.graphdb.DBGraph là bản nằm trong CSDL đồ thị
(Neo4j) với ĐÚNG giao diện này; agent, cổng và server chỉ dùng các phương thức dưới đây, không đụng vào dict bên trong.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from .common import norm, strip_paren

ORIGINS = ("EXTRACTED", "AGENT_TEXT", "AGENT_DERIVED")


class KG:
    def __init__(self, qid: str):
        self.qid = qid
        self.nodes: dict[str, dict] = {}
        self.edges: dict[str, dict] = {}
        self._by_name: dict[str, str] = {}
        self._by_triple: dict[tuple, str] = {}
        self._adj: dict[str, list[str]] = defaultdict(list)

    # ---------- nút ----------
    def node(self, nid: str) -> dict | None:
        return self.nodes.get(nid)

    def has_node(self, nid) -> bool:
        return isinstance(nid, str) and nid in self.nodes

    def search_nodes(self, query: str, limit: int = 10, contained: bool = True) -> list[dict]:
        """Tìm nút theo tên: trùng tên (kể cả khi bỏ phần ngoặc) → bắt đầu bằng → chứa → (tên nút nằm trong câu
        truy vấn, nếu contained). Cùng hạng thì tên ngắn trước, rồi theo thứ tự tạo nút."""
        q = norm(query or "")
        if not q:
            return []
        hits = []
        for n in self.nodes.values():
            name = norm(n["name"])
            if name == q or norm(strip_paren(n["name"])) == q:
                rank = 0
            elif name.startswith(q):
                rank = 1
            elif q in name:
                rank = 2
            elif contained and len(name) >= 4 and name in q:
                rank = 3
            else:
                continue
            hits.append((rank, len(name), n))
        hits.sort(key=lambda x: (x[0], x[1]))
        return [n for _, _, n in hits[:limit]]

    def find(self, name: str):
        return self._by_name.get(norm(name))

    def add_node(self, name: str, type_=None, is_title=False, origin="EXTRACTED") -> str:
        nid = self.find(name)
        if nid:
            node = self.nodes[nid]
            if is_title:
                node["is_title"] = True
            if type_ and not node.get("type"):
                node["type"] = type_
            return nid
        nid = f"n{len(self.nodes)}"
        self.nodes[nid] = {"id": nid, "name": name, "type": type_, "is_title": is_title, "origin": origin}
        self._by_name[norm(name)] = nid
        return nid

    # ---------- cạnh ----------
    def find_edge(self, head: str, relation: str, tail: str):
        return self._by_triple.get((head, relation, tail))

    def add_edge(self, head: str, relation: str, tail: str, provenance, origin="EXTRACTED", **meta) -> tuple[str, bool]:
        """Trả về (id cạnh, có_phải_cạnh_mới). Cạnh trùng thì gộp provenance."""
        assert origin in ORIGINS, origin
        eid = self.find_edge(head, relation, tail)
        if eid:
            e = self.edges[eid]
            for p in provenance:
                if list(p) not in e["provenance"]:
                    e["provenance"].append(list(p))
            return eid, False
        eid = f"e{len(self.edges)}"
        self.edges[eid] = {"id": eid, "head": head, "relation": relation, "tail": tail,
                           "provenance": [list(p) for p in provenance], "origin": origin, **meta}
        self._index_edge(self.edges[eid])
        return eid, True

    def _index_edge(self, e: dict):
        self._by_triple[(e["head"], e["relation"], e["tail"])] = e["id"]
        self._adj[e["head"]].append(e["id"])
        if e["tail"] != e["head"]:
            self._adj[e["tail"]].append(e["id"])

    def edge(self, eid) -> dict | None:
        return self.edges.get(eid) if isinstance(eid, str) else None

    def incident(self, nid: str) -> list[dict]:
        return [self.edges[x] for x in self._adj.get(nid, [])]

    def other_end(self, edge: dict, nid: str) -> str:
        return edge["tail"] if edge["head"] == nid else edge["head"]

    def name(self, nid: str) -> str:
        return self.nodes[nid]["name"]

    def degree(self, nid: str) -> int:
        return len(self._adj.get(nid, []))

    def counts(self) -> tuple[int, int]:
        return len(self.nodes), len(self.edges)

    def stats(self) -> dict:
        deg = Counter()
        for e in self.edges.values():
            deg[e["head"]] += 1
            deg[e["tail"]] += 1
        n = len(self.nodes)
        hubs = [{"id": k, "name": self.name(k), "degree": self.degree(k)}
                for k in sorted(self.nodes, key=lambda k: (-self.degree(k), int(k[1:]) if k[1:].isdigit() else 0))[:10]]
        return {"nodes": n, "edges": len(self.edges),
                "title_nodes": sum(bool(x.get("is_title")) for x in self.nodes.values()),
                "relations_used": len({e["relation"] for e in self.edges.values()}),
                "mean_degree": round(2 * len(self.edges) / n, 2) if n else 0,
                "degree_one": sum(1 for k in self.nodes if self.degree(k) == 1),
                "isolated": sum(1 for k in self.nodes if self.degree(k) == 0),
                "edges_by_origin": dict(Counter(e.get("origin", "EXTRACTED") for e in self.edges.values())),
                "node_types": dict(Counter(x.get("type") or "?" for x in self.nodes.values())),
                "hubs": hubs, "store": {"backend": "json"}}

    # ---------- lưu/đọc ----------
    def to_json(self) -> dict:
        return {"qid": self.qid, "nodes": list(self.nodes.values()), "edges": list(self.edges.values())}

    @classmethod
    def from_json(cls, d: dict) -> "KG":
        kg = cls(d["qid"])
        for n in d["nodes"]:
            kg.nodes[n["id"]] = dict(n)
            kg._by_name[norm(n["name"])] = n["id"]
        for e in d["edges"]:
            kg.edges[e["id"]] = {**e, "provenance": [list(p) for p in e["provenance"]]}  # không dùng chung list với d
            kg._index_edge(kg.edges[e["id"]])
        return kg

    def to_networkx(self):
        import networkx as nx

        g = nx.MultiDiGraph()
        for n in self.nodes.values():
            g.add_node(n["id"], **n)
        for e in self.edges.values():
            g.add_edge(e["head"], e["tail"], key=e["id"], **e)
        return g
