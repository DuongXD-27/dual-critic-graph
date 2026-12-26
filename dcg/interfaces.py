"""Giao diện chung của hệ thống (dùng cho server, script và agent).

Các lớp hiện có đã khớp các giao diện này; file chỉ ghi lại hợp đồng để code mới (server, critic mới,
client từ xa) dựa vào, không bắt code cũ thay đổi.

  Critic       = một bộ cổng: traversal_gate + construction_gate (dcg.gates.*, dcg.remote.RemoteGates)
  GraphStore   = đồ thị + truy vấn cho giao diện (dcg.store.GraphStore, bọc dcg.graph.KG hoặc dcg.graphdb.DBGraph)
  Evaluator    = chỉ số so một nguồn nhãn với một nguồn khác (dcg.evaluate)
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

TraversalVerdict = dict[str, Any]     # {"verdict": ACCEPT|REJECT|STOP, "reason": str, ...}
ConstructionVerdict = dict[str, Any]  # {"verdict": ACCEPT|REJECT, "reason_code": str, ...}


@runtime_checkable
class Critic(Protocol):
    name: str

    def traversal_gate(self, question: str, path: list[dict], action: dict,
                       context: dict | None = None) -> TraversalVerdict: ...

    def construction_gate(self, write: dict, evidence: list[dict], provenance: dict) -> ConstructionVerdict: ...


@runtime_checkable
class GraphStoreLike(Protocol):
    def search(self, query: str, limit: int = 10) -> list[dict]: ...

    def neighborhood(self, node_id: str, depth: int = 1, limit: int = 80) -> dict: ...

    def edge(self, edge_id: str) -> dict | None: ...
