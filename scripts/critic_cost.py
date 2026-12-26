"""Chi phí của từng critic LLM, đọc lại từ cache (không gọi API, không cần khoá).

  python scripts/critic_cost.py

Với mỗi thư mục eval/llm-<model> trên benchmark chính và Re-DocRED, script dựng lại đúng các lời gọi critic (cùng mã,
cùng tình huống), tra file cache tương ứng, rồi đếm:
  - số lời gọi (gồm lời gọi sửa định dạng khi phản hồi hỏng),
  - độ dài prompt và độ dài phản hồi (ký tự; token ≈ ký tự / 4),
  - số phút có hoạt động và tốc độ (lời gọi / phút có hoạt động), từ thời điểm ghi file cache.
Giới hạn: phản hồi trong cache chỉ có phần nội dung; token "suy nghĩ" ẩn (nếu model có) không được đếm. Chi phí bằng
tiền lấy ở trang Usage của OpenCode, theo từng model.
Ghi: data/benchmarks/main/eval/critic_cost.json
"""
from __future__ import annotations

import json
import sys
import threading
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dcg.common import DATA, read_json, read_jsonl, write_json  # noqa: E402
from dcg.gates import GATES, make_context  # noqa: E402
from dcg.llm import BASE_URL, LLM  # noqa: E402

MAIN, RED = DATA / "benchmarks" / "main", DATA / "benchmarks" / "redocred"


class Missing(Exception):
    pass


class CacheOnlyLLM(LLM):
    """Như LLM nhưng không tạo client, không gọi mạng: chỉ đọc cache và ghi lại số liệu."""

    def __init__(self, model):  # noqa: D401 — cố ý không gọi LLM.__init__ (cần khoá API)
        import os
        self.base_url, self.model = BASE_URL, model
        self.temperature = float(os.environ.get("DCG_TEMPERATURE", "0"))
        self.use_cache, self.cache_salt = True, None
        self.cache_dir = DATA / "cache" / "llm"
        self._lock = threading.Lock()
        self.stats = {"calls": 0, "cache_hits": 0, "prompt_tokens": 0, "completion_tokens": 0}
        self.rec = []

    def chat(self, messages, tools=None, json_mode=False, session_id=None):
        payload = {"base_url": self.base_url, "model": self.model, "temperature": self.temperature,
                   "messages": messages, "tools": tools, "json_mode": json_mode}
        path = self.cache_dir / f"{self._key(payload)}.json"
        if not path.exists():
            with self._lock:
                self.rec.append({"missing": True})
            raise Missing()
        out = json.loads(path.read_text(encoding="utf-8"))
        with self._lock:
            self.rec.append({"prompt_chars": sum(len(m.get("content") or "") for m in messages),
                             "output_chars": len(out.get("content") or ""), "mtime": path.stat().st_mtime})
        return out


def replay(model):
    llm = CacheOnlyLLM(model)
    gates = GATES["llm"](llm=llm)
    name = f"llm-{model}"
    done = {"traversal": 0, "construction_main": 0, "redocred": 0, "missing_items": 0}

    tp = MAIN / "eval" / name / "traversal_pred.jsonl"
    if tp.exists():
        ids = {r["id"] for r in read_jsonl(tp)}
        items = [it for it in read_jsonl(MAIN / "traversal.jsonl") if it["id"] in ids]
        corpus = read_json(DATA / "interim" / "main" / "corpus.json")
        graphs = {r: {e["id"]: e for e in read_json(DATA / "runs" / r / "graph_after.json")["edges"]}
                  for r in {it["run_id"] for it in items}}
        for it in items:
            edges = graphs[it["run_id"]]
            provs = [edges[s["edge_id"]]["provenance"] for s in it["path"]
                     if s["type"] == "follow" and s["edge_id"] in edges]
            ctx = make_context(corpus, provs, it["action_edge"]["provenance"], it["paragraphs_read_before"])
            try:
                gates.traversal_gate(it["question"], it["path"], it["action"], context=ctx)
                done["traversal"] += 1
            except Missing:
                done["missing_items"] += 1
    for bench, key in ((MAIN, "construction_main"), (RED, "redocred")):
        cp = bench / "eval" / name / "construction_pred.jsonl"
        if not cp.exists():
            continue
        ids = {r["id"] for r in read_jsonl(cp)}
        for c in read_jsonl(bench / "construction.jsonl"):
            if c["id"] in ids:
                try:
                    gates.construction_gate(c["write"], c["evidence"], c["provenance"])
                    done[key] += 1
                except Missing:
                    done["missing_items"] += 1

    rec = [r for r in llm.rec if not r.get("missing")]
    mins = Counter(int(r["mtime"] // 60) for r in rec)
    pc, oc = sum(r["prompt_chars"] for r in rec), sum(r["output_chars"] for r in rec)
    return {"items": done, "calls": len(rec), "prompt_chars": pc, "output_chars": oc,
            "approx_prompt_tokens": round(pc / 4), "approx_output_tokens": round(oc / 4),
            "avg_output_chars": round(oc / len(rec)) if rec else None,
            "active_minutes": len(mins), "calls_per_active_minute": round(len(rec) / len(mins), 1) if mins else None}


def main():
    models = sorted(d.name[4:] for d in (MAIN / "eval").glob("llm-*") if d.is_dir())
    rep = {}
    for m in models:
        rep[m] = r = replay(m)
        print(f"{m:24s} lời gọi {r['calls']:5d}  prompt≈{r['approx_prompt_tokens']:>9,} tok  "
              f"phản hồi≈{r['approx_output_tokens']:>8,} tok (TB {r['avg_output_chars']} ký tự)  "
              f"{r['calls_per_active_minute']} lời gọi/phút  thiếu cache {r['items']['missing_items']}")
    write_json(MAIN / "eval" / "critic_cost.json", rep)
    return rep


if __name__ == "__main__":
    main()
