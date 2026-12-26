"""Chạy MỘT lần sau khi gán xong ba bảng trong label_web: chép nhãn và tính mọi kết quả cho báo cáo.

  python scripts/finalize_results.py

Các bước (dừng ngay nếu một bước lỗi):
  1. label_web.py export            chép nhãn từ trang web vào các file Excel
  2. build_benchmarks.py import     nhãn tay Traversal + Construction vào benchmark
  3. build_redocred_bench.py audit-score   P8: tỉ lệ nhãn dựng Re-DocRED sai
  4. eval_critics.py --score-only   chấm lại ba critic bằng nhãn người (không gọi LLM)
  5. kappa_report.py                RQ0a trên tập kiểm tra
  6. check_predictions.py           đối chiếu 10 dự đoán đặt trước
  7. report_results.py              sinh report/results_auto.tex cho báo cáo
Không bước nào gọi LLM hay cần khoá API.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
B = "data/benchmarks/main"
STEPS = [
    ("Chép nhãn web vào Excel", ["scripts/label_web.py", "export"]),
    ("Nhập nhãn tay", ["scripts/build_benchmarks.py", "import", "--out", B]),
    ("Chấm bảng kiểm tra Re-DocRED (P8)", ["scripts/build_redocred_bench.py", "audit-score"]),
    ("Chấm lại critic luật", ["scripts/eval_critics.py", "--gates", "rule", "--score-only", "--bench", B]),
    ("Chấm lại critic schema", ["scripts/eval_critics.py", "--gates", "schema", "--only", "construction",
                                "--score-only", "--bench", B]),
    ("Chấm lại critic LLM", ["scripts/eval_critics.py", "--gates", "llm", "--name", "llm-deepseek-v4.1-flash",
                             "--score-only", "--bench", B]),
    ("RQ0a: kappa trên tập kiểm tra", ["scripts/kappa_report.py", "--bench", B]),
    ("Đối chiếu dự đoán đặt trước", ["scripts/check_predictions.py"]),
    ("Sinh bảng cho báo cáo", ["scripts/report_results.py"]),
]


def main():
    for i, (name, cmd) in enumerate(STEPS, 1):
        print(f"\n=== [{i}/{len(STEPS)}] {name}", flush=True)
        r = subprocess.run([sys.executable, *cmd], cwd=ROOT)
        if r.returncode:
            print(f"\nDừng ở bước {i} ({name}). Sửa lỗi ở trên rồi chạy lại cả lệnh; các bước đều chạy lại được.")
            return r.returncode
    print("\nXong. Kết quả: data/benchmarks/main/eval/predictions_check.json và report/results_auto.tex")
    return 0


if __name__ == "__main__":
    sys.exit(main())
