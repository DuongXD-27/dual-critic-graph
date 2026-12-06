"""RemoteGates: dùng dịch vụ kiểm chứng (server/) làm cổng cho bất kỳ agent nào.

    from dcg.remote import RemoteGates
    gates = RemoteGates("http://localhost:8000", critic="llm")
    gates.traversal_gate(question, path, action, context)   # → {"verdict": ..., "reason": ...}
    gates.construction_gate(write, evidence, provenance)     # → {"verdict": ..., "reason_code": ...}

Mọi lời gọi được dịch vụ ghi lại (lịch sử kiểm chứng); phép ghi bị chặn vào hàng đợi duyệt.
Chỉ dùng thư viện chuẩn (urllib), không cần cài thêm.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request


class RemoteGates:
    def __init__(self, base_url: str = "http://localhost:8000", critic: str = "rule", client: str = "dcg-agent",
                 timeout: float = 120.0, apply_writes: bool = False):
        self.base_url = base_url.rstrip("/")
        self.critic = critic
        self.client = client
        self.timeout = timeout
        self.apply_writes = apply_writes
        self.name = f"remote:{critic}"

    def _post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(self.base_url + path, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"dịch vụ kiểm chứng trả lỗi {e.code}: {e.read().decode('utf-8', 'replace')}") from e

    def traversal_gate(self, question, path, action, context=None):
        r = self._post("/api/verify/traversal", {"question": question, "path": path, "action": action,
                                                 "context": context, "critic": self.critic, "client": self.client})
        return r["result"]

    def construction_gate(self, write, evidence, provenance):
        r = self._post("/api/verify/write", {"write": write, "evidence": evidence, "provenance": provenance,
                                             "critic": self.critic, "client": self.client,
                                             "apply": self.apply_writes})
        return r["result"]
