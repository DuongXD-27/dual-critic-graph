"""Đồ thị tri thức trong cơ sở dữ liệu đồ thị (Neo4j; FalkorDB dùng cho kiểm thử), truy vấn bằng Cypher.

DBGraph có ĐÚNG giao diện của dcg.graph.KG (name, node, has_node, edge, incident, find, find_edge, search_nodes,
add_node, add_edge, to_json, counts, degree, stats), nên agent, hai cổng và server chạy được trên cả hai mà không
đổi một dòng nào. Cùng một đồ thị đầu vào, hai bên trả về cùng kết quả theo cùng thứ tự (kiểm bằng tests/test_graphdb.py).

Mô hình dữ liệu (một CSDL, nhiều đồ thị tách nhau bằng thuộc tính gid):
  (:Graph {gid, qid, next_node, next_edge, created_at, source})          thông tin của một đồ thị
  (:Entity {gid, id, seq, name, norm, norm_base, norm_len, type, is_title, origin})
  (:Entity)-[:RELATES_TO {gid, id, seq, head, tail, relation, name, fact, prov_titles, prov_sids, origin,
                          created_by, created_at, provenance_suspect, meta}]->(:Entity)
  (:Paragraph {title, n_sentences})-[:HAS_SENTENCE]->(:Sentence {title, sid, text})   kho văn bản dùng chung
  - Cạnh mang "fact" (câu sự kiện của chính cạnh) như Graphiti/Zep; nguồn gốc (prov_titles[i], prov_sids[i]) trỏ tới
    đúng một (:Sentence) → truy được từ cạnh về câu văn đã sinh ra nó.
  - gid: "base" (đồ thị gốc của server), "run/<tên lượt chạy>" (đồ thị agent ghi trong một lượt), "live" (đồ thị sống).

Kết nối (biến môi trường, đặt trong .env):
  DCG_GRAPH_DB      neo4j://localhost:7687 | bolt://... | falkordb://localhost:6379 | falkordblite:///đường/dẫn.db
  NEO4J_USER        mặc định neo4j
  NEO4J_PASSWORD
  NEO4J_DATABASE    mặc định neo4j
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from urllib.parse import urlparse

from .common import norm, strip_paren

ORIGINS = ("EXTRACTED", "AGENT_TEXT", "AGENT_DERIVED")
EDGE_KEYS = ("id", "head", "relation", "tail", "provenance", "origin")   # còn lại = meta (giữ nguyên thứ tự)
BATCH = 1000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean(d: dict) -> dict:
    """Bỏ giá trị None (CSDL đồ thị không lưu null)."""
    return {k: v for k, v in d.items() if v is not None}


# ================================================================ kết nối
class Conn:
    """Một kết nối tới CSDL đồ thị. run() trả về list[dict] theo tên cột (luôn đặt AS cho từng cột)."""
    dialect = "?"
    url = ""

    def run(self, query: str, **params) -> list[dict]:
        raise NotImplementedError

    def close(self):
        pass

    def describe(self) -> str:
        p = urlparse(self.url)
        return f"{self.dialect} {p.scheme}://{p.hostname or ''}{':' + str(p.port) if p.port else ''}{p.path or ''}"

    # ---------- lược đồ ----------
    def ensure_schema(self):
        if getattr(self, "_schema_ok", False):
            return
        if self.dialect == "neo4j":
            ddl = [
                "CREATE INDEX graph_gid IF NOT EXISTS FOR (g:Graph) ON (g.gid)",
                "CREATE INDEX entity_gid_id IF NOT EXISTS FOR (n:Entity) ON (n.gid, n.id)",
                "CREATE INDEX entity_gid_norm IF NOT EXISTS FOR (n:Entity) ON (n.gid, n.norm)",
                "CREATE INDEX rel_gid_id IF NOT EXISTS FOR ()-[r:RELATES_TO]-() ON (r.gid, r.id)",
                "CREATE INDEX paragraph_title IF NOT EXISTS FOR (p:Paragraph) ON (p.title)",
                "CREATE INDEX sentence_key IF NOT EXISTS FOR (s:Sentence) ON (s.title, s.sid)",
                "CREATE FULLTEXT INDEX entity_name_ft IF NOT EXISTS FOR (n:Entity) ON EACH [n.name]",
            ]
        else:  # FalkorDB: không có IF NOT EXISTS → bỏ qua lỗi "already indexed"
            ddl = [
                "CREATE INDEX FOR (g:Graph) ON (g.gid)",
                "CREATE INDEX FOR (n:Entity) ON (n.gid, n.id, n.norm)",
                "CREATE INDEX FOR ()-[r:RELATES_TO]-() ON (r.gid, r.id)",
                "CREATE INDEX FOR (p:Paragraph) ON (p.title)",
                "CREATE INDEX FOR (s:Sentence) ON (s.title, s.sid)",
            ]
        for q in ddl:
            try:
                self.run(q)
            except Exception as e:  # noqa: BLE001
                if "already" not in str(e).lower():
                    raise
        self._schema_ok = True


class Neo4jConn(Conn):
    dialect = "neo4j"

    def __init__(self, url: str, user=None, password=None, database=None):
        from neo4j import GraphDatabase

        p = urlparse(url)
        user = user or p.username or os.environ.get("NEO4J_USER", "neo4j")
        password = password or p.password or os.environ.get("NEO4J_PASSWORD", "")
        bare = url.replace(f"{p.username}:{p.password}@", "") if p.username else url
        self.url = bare
        self.database = database or os.environ.get("NEO4J_DATABASE", "neo4j")
        self.driver = GraphDatabase.driver(bare, auth=(user, password))
        self.driver.verify_connectivity()

    def run(self, query, **params):
        records, _, _ = self.driver.execute_query(query, params, database_=self.database)
        return [r.data() for r in records]

    def server_info(self) -> str:
        info = self.driver.get_server_info()
        return f"{info.agent} (protocol {info.protocol_version})"

    def close(self):
        self.driver.close()


class FalkorConn(Conn):
    dialect = "falkordb"

    def __init__(self, url: str):
        p = urlparse(url)
        self.url = url
        name = (p.fragment or "dcg")
        if p.scheme == "falkordblite":
            from redislite.falkordb_client import FalkorDB  # gói falkordblite: CSDL nhúng, chỉ để kiểm thử
            path = p.path if p.path else "dcg.falkordb"
            if os.name == "nt" and path.startswith("/") and ":" in path[:4]:
                path = path[1:]
            self.db = FalkorDB(path)
        else:
            from falkordb import FalkorDB
            self.db = FalkorDB(host=p.hostname or "localhost", port=p.port or 6379,
                               password=p.password or os.environ.get("FALKORDB_PASSWORD"))
        self.graph = self.db.select_graph(name)
        self.lock = threading.Lock()

    def run(self, query, **params):
        with self.lock:
            res = self.graph.query(query, params)
        cols = [h[1] for h in (res.header or [])]
        return [dict(zip(cols, row)) for row in res.result_set]

    def server_info(self) -> str:
        return "FalkorDB"


_CONNS: dict[str, Conn] = {}
_CONNS_LOCK = threading.Lock()


def configured_url() -> str | None:
    """URL CSDL đồ thị từ biến môi trường (có nạp .env). None = dùng file JSON như trước."""
    from .common import load_dotenv
    load_dotenv()
    url = (os.environ.get("DCG_GRAPH_DB") or "").strip()
    return url or None


def connect(url: str | None = None) -> Conn:
    """Kết nối (dùng lại kết nối đã mở cho cùng URL)."""
    url = url or configured_url()
    if not url:
        raise RuntimeError("chưa cấu hình DCG_GRAPH_DB (vd. neo4j://localhost:7687)")
    with _CONNS_LOCK:
        if url not in _CONNS:
            scheme = urlparse(url).scheme
            if scheme in ("neo4j", "neo4j+s", "neo4j+ssc", "bolt", "bolt+s", "bolt+ssc"):
                c = Neo4jConn(url)
            elif scheme in ("falkordb", "falkordblite", "redis"):
                c = FalkorConn(url)
            else:
                raise ValueError(f"không hỗ trợ CSDL '{scheme}' (dùng neo4j://, bolt://, falkordb://, falkordblite://)")
            c.ensure_schema()
            _CONNS[url] = c
        return _CONNS[url]


# ================================================================ đồ thị
def list_graphs(conn: Conn) -> list[dict]:
    rows = conn.run("MATCH (g:Graph) RETURN g.gid AS gid, g.qid AS qid, g.next_node AS nodes, g.next_edge AS edges, "
                    "g.created_at AS created_at, g.source AS source ORDER BY gid")
    return rows


def graph_exists(conn: Conn, gid: str) -> bool:
    return bool(conn.run("MATCH (g:Graph {gid: $gid}) RETURN g.gid AS gid", gid=gid))


def drop_graph(conn: Conn, gid: str):
    """Xoá một đồ thị (theo lô, để không làm đầy bộ nhớ giao dịch)."""
    while True:
        n = conn.run("MATCH (n:Entity {gid: $gid}) WITH n LIMIT 5000 DETACH DELETE n RETURN count(*) AS c", gid=gid)
        if not n or not n[0]["c"]:
            break
    conn.run("MATCH (g:Graph {gid: $gid}) DELETE g", gid=gid)


def _node_props(gid, n, seq):
    name = n["name"]
    nb = norm(strip_paren(name))
    return _clean({"gid": gid, "id": n["id"], "seq": seq, "name": name, "norm": norm(name), "norm_base": nb,
                   "norm_len": len(norm(name)), "type": n.get("type"), "is_title": bool(n.get("is_title")),
                   "origin": n.get("origin", "EXTRACTED")})


def _fact(head_name, relation, rel_name, tail_name):
    return f"{head_name} {rel_name or relation} {tail_name}"


def _edge_props(gid, e, seq, names, rels, created_at=None):
    meta = {k: v for k, v in e.items() if k not in EDGE_KEYS}
    prov = [list(p) for p in e.get("provenance", [])]
    rn = (rels or {}).get(e["relation"])
    return _clean({
        "gid": gid, "id": e["id"], "seq": seq, "head": e["head"], "tail": e["tail"], "relation": e["relation"],
        "name": rn, "fact": _fact(names.get(e["head"], e["head"]), e["relation"], rn, names.get(e["tail"], e["tail"])),
        "prov_titles": [p[0] for p in prov], "prov_sids": [int(p[1]) for p in prov],
        "origin": e.get("origin", "EXTRACTED"), "created_by": meta.get("created_by"), "created_at": created_at,
        "provenance_suspect": meta.get("provenance_suspect"),
        "meta": json.dumps(meta, ensure_ascii=False) if meta else None})


def _seq(x: str) -> int:
    try:
        return int(x[1:])
    except ValueError:
        return 0


def load_corpus(conn: Conn, corpus: dict, force: bool = False) -> int:
    """Nạp kho đoạn văn (dùng chung cho mọi đồ thị), giữ thứ tự đoạn và câu. Đoạn đã có thì bỏ qua.
    Trả về số đoạn mới."""
    have = {r["t"]: r["k"] for r in conn.run("MATCH (p:Paragraph) RETURN p.title AS t, p.seq AS k")}
    start = max(have.values(), default=-1) + 1
    todo = [(t, s) for t, s in corpus.items() if force or t not in have]
    rows = [{"title": t, "n": len(s), "seq": have.get(t, start + i)} for i, (t, s) in enumerate(todo)]
    for i in range(0, len(rows), 200):
        conn.run("UNWIND $rows AS row MERGE (p:Paragraph {title: row.title}) SET p.n_sentences = row.n, p.seq = row.seq",
                 rows=rows[i:i + 200])
    sents = [{"title": t, "sid": k, "text": x} for t, s in todo for k, x in enumerate(s)]
    for j in range(0, len(sents), BATCH):
        conn.run("UNWIND $rows AS row MATCH (p:Paragraph {title: row.title}) "
                 "MERGE (s:Sentence {title: row.title, sid: row.sid}) SET s.text = row.text "
                 "MERGE (p)-[:HAS_SENTENCE]->(s)", rows=sents[j:j + BATCH])
    return len(todo)


def read_corpus(conn: Conn, titles=None) -> dict:
    """{tiêu đề: [câu]} đọc từ CSDL, giữ thứ tự đoạn và câu như lúc nạp. titles: chỉ lấy các đoạn này."""
    out: dict[str, list] = {}
    where = "WHERE p.title IN $titles " if titles is not None else ""
    rows = conn.run("MATCH (p:Paragraph) " + where + "OPTIONAL MATCH (p)-[:HAS_SENTENCE]->(s:Sentence) "
                    "RETURN p.title AS t, p.seq AS k, s.sid AS i, s.text AS x ORDER BY k, i",
                    titles=list(titles) if titles is not None else None)
    for r in rows:
        lst = out.setdefault(r["t"], [])
        if r["i"] is not None:
            lst.append(r["x"])
    return out


class DBGraph:
    """Một đồ thị (gid) trong CSDL, cùng giao diện với dcg.graph.KG."""

    def __init__(self, conn: Conn, gid: str, rels: dict | None = None):
        self.conn, self.gid = conn, gid
        if rels is None:
            from .common import load_relations
            rels = load_relations()
        self.rels = rels
        g = conn.run("MATCH (g:Graph {gid: $gid}) RETURN g.qid AS qid", gid=gid)
        if not g:
            raise KeyError(f"CSDL chưa có đồ thị '{gid}'")
        self.qid = g[0]["qid"]
        self._names: dict[str, str] = {}
        self.lock = threading.RLock()

    # ---------- tạo / xuất ----------
    @classmethod
    def create_from_json(cls, conn: Conn, gid: str, data: dict, rels: dict | None = None, replace: bool = False,
                         source: str | None = None) -> "DBGraph":
        """Nạp đồ thị từ JSON (định dạng KG.to_json). Thứ tự nút/cạnh và mã id được giữ nguyên."""
        if rels is None:
            from .common import load_relations
            rels = load_relations()
        if graph_exists(conn, gid):
            if not replace:
                raise FileExistsError(f"đồ thị '{gid}' đã có trong CSDL")
            drop_graph(conn, gid)
        nodes, edges = data["nodes"], data["edges"]
        names = {n["id"]: n["name"] for n in nodes}
        rows = [_node_props(gid, n, _seq(n["id"])) for n in nodes]
        for i in range(0, len(rows), BATCH):
            conn.run("UNWIND $rows AS row CREATE (n:Entity) SET n += row", rows=rows[i:i + BATCH])
        rows = [{"h": e["head"], "t": e["tail"], "p": _edge_props(gid, e, _seq(e["id"]), names, rels)} for e in edges]
        for i in range(0, len(rows), BATCH):
            conn.run("UNWIND $rows AS row MATCH (h:Entity {gid: $gid, id: row.h}) MATCH (t:Entity {gid: $gid, id: row.t}) "
                     "CREATE (h)-[r:RELATES_TO]->(t) SET r += row.p", rows=rows[i:i + BATCH], gid=gid)
        conn.run("CREATE (g:Graph) SET g += $p", p=_clean({
            "gid": gid, "qid": data.get("qid"), "next_node": len(nodes), "next_edge": len(edges),
            "created_at": _now(), "source": source}))
        return cls(conn, gid, rels)

    @classmethod
    def copy(cls, conn: Conn, src_gid: str, dst_gid: str, rels=None, replace=True) -> "DBGraph":
        return cls.create_from_json(conn, dst_gid, cls(conn, src_gid, rels).to_json(), rels, replace=replace,
                                    source=f"copy:{src_gid}")

    def to_json(self) -> dict:
        nodes = self.conn.run(
            "MATCH (n:Entity {gid: $gid}) RETURN n.id AS id, n.name AS name, n.type AS type, n.is_title AS is_title, "
            "n.origin AS origin ORDER BY n.seq", gid=self.gid)
        edges = self.conn.run(
            "MATCH (:Entity {gid: $gid})-[r:RELATES_TO]->() " + self._EDGE_RETURN + " ORDER BY r.seq", gid=self.gid)
        return {"qid": self.qid,
                "nodes": [{"id": n["id"], "name": n["name"], "type": n["type"], "is_title": bool(n["is_title"]),
                           "origin": n["origin"]} for n in nodes],
                "edges": [self._edge_dict(r) for r in edges]}

    # ---------- nút ----------
    def _node_dict(self, r):
        return {"id": r["id"], "name": r["name"], "type": r["type"], "is_title": bool(r["is_title"]),
                "origin": r["origin"]}

    def node(self, nid: str) -> dict | None:
        r = self.conn.run("MATCH (n:Entity {gid: $gid, id: $id}) RETURN n.id AS id, n.name AS name, n.type AS type, "
                          "n.is_title AS is_title, n.origin AS origin", gid=self.gid, id=nid)
        if not r:
            return None
        self._names[nid] = r[0]["name"]
        return self._node_dict(r[0])

    def has_node(self, nid) -> bool:
        if not isinstance(nid, str):
            return False
        return nid in self._names or self.node(nid) is not None

    def name(self, nid: str) -> str:
        if nid not in self._names:
            if self.node(nid) is None:
                raise KeyError(nid)
        return self._names[nid]

    def find(self, name: str):
        r = self.conn.run("MATCH (n:Entity {gid: $gid, norm: $norm}) RETURN n.id AS id, n.name AS name "
                          "ORDER BY n.seq DESC LIMIT 1", gid=self.gid, norm=norm(name))
        if not r:
            return None
        self._names[r[0]["id"]] = r[0]["name"]
        return r[0]["id"]

    def search_nodes(self, query: str, limit: int = 10, contained: bool = True) -> list[dict]:
        """Cùng thứ hạng với KG.search_nodes: trùng tên (kể cả bỏ ngoặc) → bắt đầu bằng → chứa → (tên nằm trong câu
        truy vấn, nếu contained). Cùng hạng thì tên ngắn trước, rồi theo thứ tự tạo nút."""
        q = norm(query or "")
        if not q:
            return []
        rows = self.conn.run(
            "MATCH (n:Entity {gid: $gid}) "
            "WITH n, CASE WHEN n.norm = $q OR n.norm_base = $q THEN 0 WHEN n.norm STARTS WITH $q THEN 1 "
            "WHEN n.norm CONTAINS $q THEN 2 WHEN $contained AND n.norm_len >= 4 AND $q CONTAINS n.norm THEN 3 "
            "ELSE -1 END AS rank WHERE rank >= 0 "
            "RETURN n.id AS id, n.name AS name, n.type AS type, n.is_title AS is_title, n.origin AS origin "
            "ORDER BY rank, n.norm_len, n.seq LIMIT $limit", gid=self.gid, q=q, contained=contained, limit=limit)
        for r in rows:
            self._names[r["id"]] = r["name"]
        return [self._node_dict(r) for r in rows]

    def add_node(self, name: str, type_=None, is_title=False, origin="EXTRACTED") -> str:
        with self.lock:
            nid = self.find(name)
            if nid:
                sets = []
                if is_title:
                    sets.append("n.is_title = true")
                if type_:
                    sets.append("n.type = coalesce(n.type, $type)")
                if sets:
                    self.conn.run(f"MATCH (n:Entity {{gid: $gid, id: $id}}) SET {', '.join(sets)}",
                                  gid=self.gid, id=nid, type=type_)
                return nid
            props = _node_props(self.gid, {"id": "", "name": name, "type": type_, "is_title": is_title,
                                           "origin": origin}, 0)
            for k in ("id", "seq", "gid"):
                props.pop(k)
            props["created_at"] = _now()
            r = self.conn.run(
                "MATCH (g:Graph {gid: $gid}) SET g.next_node = g.next_node + 1 WITH g.next_node - 1 AS k "
                "CREATE (n:Entity) SET n += $p, n.gid = $gid, n.seq = k, n.id = 'n' + toString(k) RETURN n.id AS id",
                gid=self.gid, p=props)
            nid = r[0]["id"]
            self._names[nid] = name
            return nid

    # ---------- cạnh ----------
    _EDGE_RETURN = ("RETURN r.id AS id, r.head AS head, r.relation AS relation, r.tail AS tail, "
                    "r.prov_titles AS pt, r.prov_sids AS ps, r.origin AS origin, r.meta AS meta, r.seq AS seq")

    @staticmethod
    def _edge_dict(r) -> dict:
        prov = [[t, int(s)] for t, s in zip(r["pt"] or [], r["ps"] or [])]
        e = {"id": r["id"], "head": r["head"], "relation": r["relation"], "tail": r["tail"], "provenance": prov,
             "origin": r["origin"]}
        if r.get("meta"):
            e.update(json.loads(r["meta"]))
        return e

    def edge(self, eid) -> dict | None:
        if not isinstance(eid, str):
            return None
        r = self.conn.run("MATCH ()-[r:RELATES_TO {gid: $gid, id: $id}]->() " + self._EDGE_RETURN,
                          gid=self.gid, id=eid)
        return self._edge_dict(r[0]) if r else None

    def find_edge(self, head: str, relation: str, tail: str):
        r = self.conn.run("MATCH (:Entity {gid: $gid, id: $h})-[r:RELATES_TO {relation: $rel}]->(:Entity {gid: $gid, id: $t}) "
                          "RETURN r.id AS id ORDER BY r.seq DESC LIMIT 1", gid=self.gid, h=head, rel=relation, t=tail)
        return r[0]["id"] if r else None

    def incident(self, nid: str) -> list[dict]:
        """Mọi cạnh chạm nút (ra và vào), theo thứ tự tạo cạnh: giống hệt KG.incident."""
        rows = self.conn.run(
            "MATCH (n:Entity {gid: $gid, id: $id})-[r:RELATES_TO]->(m:Entity) "
            + self._EDGE_RETURN + ", n.name AS hn, m.name AS tn "
            "UNION ALL MATCH (n:Entity {gid: $gid, id: $id})<-[r:RELATES_TO]-(m:Entity) WHERE m.id <> n.id "
            + self._EDGE_RETURN + ", m.name AS hn, n.name AS tn", gid=self.gid, id=nid)
        rows.sort(key=lambda r: r["seq"])
        for r in rows:
            self._names[r["head"]] = r["hn"]
            self._names[r["tail"]] = r["tn"]
        return [self._edge_dict(r) for r in rows]

    def degree(self, nid: str) -> int:
        r = self.conn.run("MATCH (n:Entity {gid: $gid, id: $id})-[r:RELATES_TO]-() RETURN count(DISTINCT r) AS c",
                          gid=self.gid, id=nid)
        return r[0]["c"] if r else 0

    @staticmethod
    def other_end(edge: dict, nid: str) -> str:
        return edge["tail"] if edge["head"] == nid else edge["head"]

    def add_edge(self, head: str, relation: str, tail: str, provenance, origin="EXTRACTED", **meta) -> tuple[str, bool]:
        """Trả về (id cạnh, có_phải_cạnh_mới). Cạnh trùng (cùng đầu, quan hệ, đuôi) thì gộp nguồn gốc."""
        assert origin in ORIGINS, origin
        prov = [list(p) for p in provenance]
        with self.lock:
            eid = self.find_edge(head, relation, tail)
            if eid:
                e = self.edge(eid)
                merged = e["provenance"] + [p for p in prov if p not in e["provenance"]]
                if merged != e["provenance"]:
                    self.conn.run("MATCH ()-[r:RELATES_TO {gid: $gid, id: $id}]->() SET r.prov_titles = $pt, r.prov_sids = $ps",
                                  gid=self.gid, id=eid, pt=[p[0] for p in merged], ps=[int(p[1]) for p in merged])
                return eid, False
            names = {head: self.name(head), tail: self.name(tail)}
            e = {"id": "", "head": head, "relation": relation, "tail": tail, "provenance": prov, "origin": origin, **meta}
            props = _edge_props(self.gid, e, 0, names, self.rels, created_at=_now())
            for k in ("id", "seq", "gid"):
                props.pop(k)
            r = self.conn.run(
                "MATCH (g:Graph {gid: $gid}) MATCH (h:Entity {gid: $gid, id: $h}) MATCH (t:Entity {gid: $gid, id: $t}) "
                "SET g.next_edge = g.next_edge + 1 WITH g.next_edge - 1 AS k, h, t "
                "CREATE (h)-[r:RELATES_TO]->(t) SET r += $p, r.gid = $gid, r.seq = k, r.id = 'e' + toString(k) "
                "RETURN r.id AS id", gid=self.gid, h=head, t=tail, p=props)
            if not r:
                raise KeyError(f"không có nút {head} hoặc {tail} trong đồ thị {self.gid}")
            return r[0]["id"], True

    # ---------- thống kê ----------
    def counts(self) -> tuple[int, int]:
        n = self.conn.run("MATCH (n:Entity {gid: $gid}) RETURN count(n) AS c", gid=self.gid)[0]["c"]
        e = self.conn.run("MATCH (:Entity {gid: $gid})-[r:RELATES_TO]->() RETURN count(r) AS c", gid=self.gid)[0]["c"]
        return n, e

    def stats(self) -> dict:
        n, m = self.counts()
        deg = self.conn.run("MATCH (n:Entity {gid: $gid}) OPTIONAL MATCH (n)-[r:RELATES_TO]-() "
                            "WITH n, count(r) AS d RETURN n.id AS id, n.name AS name, d", gid=self.gid)
        by = lambda q: {r["k"] if r["k"] is not None else "?": r["c"] for r in self.conn.run(q, gid=self.gid)}  # noqa: E731
        hubs = sorted(deg, key=lambda r: (-r["d"], _seq(r["id"])))[:10]
        return {"nodes": n, "edges": m,
                "title_nodes": self.conn.run("MATCH (n:Entity {gid: $gid}) WHERE n.is_title RETURN count(n) AS c",
                                             gid=self.gid)[0]["c"],
                "relations_used": self.conn.run("MATCH (:Entity {gid: $gid})-[r:RELATES_TO]->() "
                                                "RETURN count(DISTINCT r.relation) AS c", gid=self.gid)[0]["c"],
                "mean_degree": round(2 * m / n, 2) if n else 0,
                "degree_one": sum(1 for r in deg if r["d"] == 1),
                "isolated": sum(1 for r in deg if r["d"] == 0),
                "edges_by_origin": by("MATCH (:Entity {gid: $gid})-[r:RELATES_TO]->() RETURN r.origin AS k, count(r) AS c"),
                "node_types": by("MATCH (n:Entity {gid: $gid}) RETURN n.type AS k, count(n) AS c"),
                "hubs": [{"id": r["id"], "name": r["name"], "degree": r["d"]} for r in hubs],
                "store": {"backend": self.conn.dialect, "gid": self.gid}}
