"""Danh mục critic: tạo critic theo tên (dùng cho server và client).

  accept_all       luôn cho qua (baseline, không critic)
  rule             critic luật (không gọi LLM)
  llm              critic LLM, model = DCG_CRITIC_MODEL hoặc model mặc định của agent
  llm:<model>      critic LLM với model chỉ định (vd. llm:qwen3-coder) — để thử họ model khác
  remote:<url>     gọi dịch vụ kiểm chứng ở <url> (dcg.remote.RemoteGates), critic mặc định "rule"

LLM cần OPENCODE_API_KEY trong .env (không có thì báo lỗi khi tạo, không ảnh hưởng critic khác).
"""
from __future__ import annotations

from .gates import AcceptAllGates, LLMGates, RuleGates

CATALOG = [
    {"name": "accept_all", "title": "Luôn cho qua", "needs_llm": False,
     "description": "Baseline không critic: mọi bước đi và mọi phép ghi đều được chấp nhận."},
    {"name": "rule", "title": "Critic luật", "needs_llm": False,
     "description": "Traversal: cho đi nếu tên nút đích/quan hệ có từ chung với câu hỏi; không bao giờ STOP. "
                    "Construction: cho ghi nếu có câu bằng chứng nhắc cả đầu lẫn đuôi."},
    {"name": "llm", "title": "Critic LLM", "needs_llm": True,
     "description": "Một lời gọi LLM (JSON) cho mỗi quyết định; chỉ dựa vào bằng chứng, không biết đáp án."},
]


def make(name: str, rels: dict | None = None, llm=None):
    """Tạo critic theo tên. Ném ValueError nếu tên không hợp lệ; SystemExit nếu thiếu key LLM."""
    name = (name or "").strip()
    if name == "accept_all":
        return AcceptAllGates()
    if name == "rule":
        return RuleGates()
    if name == "llm" or name.startswith("llm:"):
        if llm is None:
            from .llm import LLM
            model = name.split(":", 1)[1] if ":" in name else None
            import os
            llm = LLM(model=model or os.environ.get("DCG_CRITIC_MODEL") or None)
        g = LLMGates(llm=llm, rels=rels)
        g.name = name
        return g
    if name.startswith("remote:"):
        from .remote import RemoteGates
        return RemoteGates(name.split(":", 1)[1])
    raise ValueError(f"critic không hợp lệ: {name!r}")
