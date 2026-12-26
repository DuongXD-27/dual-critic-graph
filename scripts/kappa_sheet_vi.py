"""Tạo bản TIẾNG VIỆT của file gán nhãn κ để người gán đọc dễ hơn.

  python scripts/kappa_sheet_vi.py                                  # benchmark lượt thử nghiệm (data/benchmarks)
  python scripts/kappa_sheet_vi.py --bench data/benchmarks/main     # benchmark lượt chạy chính
  → <bench>/label/traversal_kappa_sample_vi.xlsx  (cùng id, cùng thứ tự; nhãn đã gán ở bản tiếng Anh được chép sang)

Gán nhãn trên bản tiếng Việt. Lệnh `build_benchmarks.py import` tự chép nhãn từ bản tiếng Việt sang bản tiếng Anh
(theo id) trước khi tính κ. Bản dịch: xem scripts/_vi.py (giữ nguyên tên riêng,
tên quan hệ kèm tiếng Anh trong ngoặc). Ba cột cuối giữ nguyên văn tiếng Anh để đối chiếu.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dcg.common import read_json, read_jsonl  # noqa: E402
from _vi import Translations, args as vi_args  # noqa: E402  (scripts/_vi.py)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _guides import TRAV_GUIDE  # noqa: E402
from build_benchmarks import state_key  # noqa: E402

GUIDE_VI = TRAV_GUIDE + [
    "Bản dịch do máy dịch; nếu nghi ngờ nghĩa, xem nguyên văn tiếng Anh ở các cột EN_ cuối bảng.",
    "Tên quan hệ có tiếng Anh trong ngoặc, ví dụ 'đạo diễn (director)'. Mũi tên A —quan hệ→ B nghĩa là: quan hệ của A là B.",
]


def main():
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.worksheet.datavalidation import DataValidation

    a_ = vi_args("Bản tiếng Việt của file gán nhãn Traversal (mẫu κ hoặc bảng gán lại)")
    LAB = a_.bench / "label"
    src_name = "traversal_retest.xlsx" if a_.retest else "traversal_kappa_sample.xlsx"
    out = LAB / src_name.replace(".xlsx", "_vi.xlsx")
    tr = Translations(a_.bench)
    corpus = read_json(a_.shared / "corpus.json")
    qs = {q["_id"]: q for q in read_json(a_.shared / "questions.json")}
    trav = read_jsonl(a_.bench / "traversal.jsonl")
    items = {it["id"]: it for it in trav}
    by_state = {}
    for it in trav:
        by_state.setdefault(state_key(it["id"]), []).append(it)
    en = load_workbook(LAB / src_name, read_only=True)["label"]
    rows = list(en.iter_rows(values_only=True))
    h = list(rows[0])
    prev = {r[0]: (r[h.index("nhan")], r[h.index("ghi_chu")]) for r in rows[1:] if r[0]}

    R = lambda name: tr.get("relations", name)  # noqa: E731
    S = lambda s: tr.get("sentences", s)  # noqa: E731

    def edge_vi(a):
        rn = R(a["relation_name"])
        return f"{a['from']} —{rn}→ {a['to']}" if a["direction"] == "forward" else f"{a['to']} —{rn}→ {a['from']}"

    def path_vi(path):
        parts = []
        for s in path:
            if s["type"] == "start":
                parts.append(("  |  " if parts else "") + f"[bắt đầu] {s['to']}")
            else:
                r = R(s.get("relation_name") or s["relation"])
                parts.append(f" —{r}→ {s['to']}" if s.get("direction") == "forward" else f" ←{r}— {s['to']}")
        return "".join(parts)

    def read_vi(titles, vi=True):
        out_ = []
        for t in titles:
            sents = corpus.get(t, [])
            out_.append(f"■ {t}\n" + "\n".join(f"[{i}] {S(x) if vi else x.strip()}" for i, x in enumerate(sents)))
        return "\n\n".join(out_) or "(chưa đọc đoạn nào)"

    wb = Workbook()
    ws = wb.active
    ws.title = "label"
    head = ["id", "cau_hoi", "dap_an", "duong_di", "nut_hien_tai", "canh_ung_vien", "doan_nguon_cua_canh",
            "cac_canh_khac", "doan_da_doc", "noi_dung_doan_da_doc", "nhan", "ghi_chu", "EN_cau_hoi",
            "EN_noi_dung_doan_da_doc"]
    ws.append(head)
    for r in rows[1:]:
        it = items[r[0]]
        a = it["action"]
        others = [edge_vi(x["action"]) for x in by_state.get(state_key(it["id"]), []) if x["id"] != it["id"]]
        gold = qs[it["qid"]]["answer"]
        lab, note = prev.get(r[0], (None, None))
        ws.append([r[0], tr.get("questions", it["question"]), tr.get("answers", gold), path_vi(it["path"]), a["from"],
                   edge_vi(a), ", ".join(sorted({t for t, _ in it["action_edge"]["provenance"]})) or "(không có)",
                   "\n".join(others) or "(không có)",
                   "\n".join(it["paragraphs_read_before"]) or "(chưa đọc đoạn nào)",
                   read_vi(it["paragraphs_read_before"]), lab, note,
                   it["question"], read_vi(it["paragraphs_read_before"], vi=False)])
    for c in ws[1]:
        c.font = Font(bold=True)
    for k, w in {"A": 14, "B": 40, "C": 18, "D": 40, "E": 20, "F": 36, "G": 24, "H": 40, "I": 20, "J": 70, "K": 10,
                 "L": 25, "M": 30, "N": 30}.items():
        ws.column_dimensions[k].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    dv = DataValidation(type="list", formula1='"ACCEPT,REJECT,STOP"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"K2:K{ws.max_row}")
    ws.freeze_panes = "B2"
    g = wb.create_sheet("huong_dan")
    for line in GUIDE_VI:
        g.append([line])
    g.column_dimensions["A"].width = 140
    if a_.missing:
        print("Chưa có bản dịch:", tr.dump_missing(a_.missing), "→", a_.missing)
    if out.exists() and not a_.force:
        raise SystemExit(f"{out} đã có (có thể đã gán nhãn). Dùng --force để tạo lại.")
    wb.save(out)
    print(f"→ {out}: {ws.max_row - 1} dòng; chép sẵn {sum(1 for v in prev.values() if v[0])} nhãn từ bản tiếng Anh")


if __name__ == "__main__":
    main()
