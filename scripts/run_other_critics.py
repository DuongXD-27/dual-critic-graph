"""Chạy hai critic LLM khác họ (P9) bằng MỘT lệnh: cùng prompt, cùng định nghĩa, chỉ đổi model.

  python scripts/run_other_critics.py            # Qwen3.7 Plus và GPT-6 Luna
  python scripts/run_other_critics.py --dry      # chỉ dò tên model và in các lệnh sẽ chạy, không gọi critic

Các bước, cho từng model:
  1. dò tên model chính xác trên OpenCode Go (GET /models) theo tên gần đúng;
  2. eval_critics.py --gates llm trên benchmark lượt chạy chính (Traversal + 32 phép ghi);
  3. eval_critics.py --gates llm trên bộ Re-DocRED (300 mục);
  4. dừng nếu phản hồi hỏng quá 20% (model không theo được định dạng thì kết quả không dùng được).
Sau cùng: kappa_report.py, check_predictions.py (có P9), report_results.py.

Critic dùng đúng mã của critic LLM hiện tại (dcg/gates.py); model chọn qua biến DCG_MODEL. Phản hồi được cache theo
model, nên chạy lại sau khi bị ngắt sẽ không gọi lại những gì đã có. Cần khoá API trong .env như các lệnh LLM khác.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TARGETS = ["Qwen3.7 Plus", "GPT-6 Luna"]   # khác họ DeepSeek; không chọn Claude (xem sửa đổi 26/12 của P9)
MAX_PARSE_ERR = 0.20


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def resolve(targets, available):
    out = {}
    for t in targets:
        nt = norm(t)
        exact = [m for m in available if norm(m) == nt]
        part = sorted((m for m in available if nt in norm(m)), key=len)
        pick = exact[0] if exact else (part[0] if part else None)
        if not pick:
            close = [m for m in available if norm(t)[:4] in norm(m)]
            raise SystemExit(f"Không tìm thấy model '{t}'. Các model gần giống: {close or available}\n"
                             f"Chạy lại với --models <tên1>,<tên2> theo đúng danh sách trên.")
        out[t] = pick
    return out


def run(cmd, env=None):
    print("\n$ " + " ".join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=ROOT, env=env)
    if r.returncode:
        raise SystemExit(f"Lệnh lỗi (mã {r.returncode}). Sửa lỗi ở trên rồi chạy lại; phần đã gọi được giữ trong cache.")


def check_parse(metrics_path, part):
    m = json.loads(metrics_path.read_text(encoding="utf-8"))
    sec = m.get(part) or {}
    n = sec.get("n_items") or (sec.get("all_vs_rule") or {}).get("n") or 0
    bad = sec.get("parse_errors") or 0
    print(f"   {part}: phản hồi hỏng {bad}/{n}")
    if n and bad / n > MAX_PARSE_ERR:
        raise SystemExit(f"Dừng: {metrics_path.parent.name} hỏng {bad}/{n} phản hồi ở {part} (> {MAX_PARSE_ERR:.0%}).")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--models", help="tên model chính xác, cách nhau bằng dấu phẩy (bỏ qua bước dò tên)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--dry", action="store_true", help="chỉ in các lệnh, không gọi critic")
    args = ap.parse_args(argv)

    if args.models:
        models = [m.strip() for m in args.models.split(",") if m.strip()]
    else:
        from dcg.llm import LLM
        available = LLM().list_models()
        found = resolve(TARGETS, available)
        for t, m in found.items():
            print(f"{t:14s} -> {m}")
        models = list(found.values())

    py = sys.executable
    for model in models:
        env = dict(os.environ, DCG_MODEL=model)
        name = f"llm-{model}"
        steps = [
            ([py, "scripts/eval_critics.py", "--gates", "llm", "--bench", "data/benchmarks/main",
              "--corpus", "data/interim/main/corpus.json", "--workers", str(args.workers)],
             ROOT / "data/benchmarks/main/eval" / name / "metrics.json", ["traversal", "construction"]),
            ([py, "scripts/eval_critics.py", "--gates", "llm", "--bench", "data/benchmarks/redocred",
              "--only", "construction", "--workers", str(args.workers)],
             ROOT / "data/benchmarks/redocred/eval" / name / "metrics.json", ["construction"]),
        ]
        print(f"\n=== Critic {model}")
        for cmd, mpath, parts in steps:
            if args.dry:
                print("$ DCG_MODEL=" + model + " " + " ".join(cmd))
                continue
            run(cmd, env)
            for part in parts:
                check_parse(mpath, part)

    if args.dry:
        return 0
    print("\n=== Tổng hợp")
    run([py, "scripts/kappa_report.py", "--bench", "data/benchmarks/main"])
    run([py, "scripts/check_predictions.py"])
    run([py, "scripts/report_results.py"])
    print("\nXong. Xem P9 trong data/benchmarks/main/eval/predictions_check.json; bảng mới trong report/results_auto.tex")
    return 0


if __name__ == "__main__":
    sys.exit(main())
