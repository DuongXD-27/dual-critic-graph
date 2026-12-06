"""Tạo bản TIẾNG VIỆT của file gán nhãn Construction để người gán đọc dễ hơn.

  python scripts/construction_sheet_vi.py                               # benchmark lượt thử nghiệm
  python scripts/construction_sheet_vi.py --bench data/benchmarks/main  # benchmark lượt chạy chính
  → <bench>/label/construction_vi.xlsx  (cùng id, cùng thứ tự; nhãn đã gán ở bản tiếng Anh được chép sang)

Gán nhãn trên bản tiếng Việt. Lệnh `build_benchmarks.py import` tự chép nhãn từ bản tiếng Việt sang
`construction.xlsx` (theo id) trước khi đọc nhãn. Bản dịch: xem scripts/_vi.py
(do Claude dịch; giữ nguyên tên riêng, tên quan hệ kèm tiếng Anh). Các cột EN_* giữ nguyên văn để đối chiếu.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dcg.common import DATA, read_json, read_jsonl  # noqa: E402
from _vi import Translations, args as vi_args  # noqa: E402  (scripts/_vi.py)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _guides import CONS_GUIDE, CONS_REASON_CODES  # noqa: E402

GUIDE_VI = CONS_GUIDE + [
    "",
    "Ví dụ (bịa, không có trong dữ liệu):",
    "  (Nguyễn A, học tại, Đại học X) + 'Nguyễn A tốt nghiệp Đại học X năm 2001.'      → SUPPORTED",
    "  (Nguyễn A, học tại, Đại học X) + 'Nguyễn A được nhận vào Đại học X.'            → UNSUPPORTED / NOT_STATED (chỉ nói một phần)",
    "  (Nguyễn A, học tại, Đại học X) + 'Nguyễn A từng giảng dạy tại Đại học X.'       → WRONG / WRONG_RELATION (giảng dạy ≠ học)",
    "  (Nguyễn A, anh chị em ruột, Trần B) + 'Trần B là anh HỌ của Nguyễn A.'          → WRONG / WRONG_RELATION",
    "  (Đại học X, học tại, Nguyễn A) + 'Nguyễn A tốt nghiệp Đại học X.'              → WRONG / WRONG_DIRECTION",
    "  (Nguyễn A, quốc tịch, 'Việt') + 'Nguyễn A là một kỹ sư người Việt.'            → WRONG / NOT_ENTITY",
    "  (Nguyễn A, quốc tịch, Việt Nam) + 'Nguyễn A là một kỹ sư người Việt.'          → SUPPORTED (quy ước C3)",
    "",
    "Cột bằng chứng: '[câu: Tên đoạn #i]' = câu số i của đoạn văn agent đã đọc; '[cạnh có sẵn] A —quan hệ→ B' = một cạnh"
    " có sẵn trong đồ thị, chỉ có sự kiện của cạnh (đúng như critic thấy).",
    "luc_ghi: 'bước bộ nhớ' = agent ghi sau khi trả lời xong; 'lúc trả lời' = agent ghi ngay khi đang trả lời.",
    "Bản dịch do Claude (LLM) làm; nếu nghi ngờ nghĩa, xem nguyên văn tiếng Anh ở các cột EN_*.",
]

# Nghĩa các quan hệ xuất hiện trong 116 phép ghi (theo định nghĩa Wikidata, rút gọn). A —r→ B.
REL_MEANING = {
    "country of citizenship": "A là công dân của quốc gia B (B phải là một quốc gia, không phải tính từ chỉ quốc tịch).",
    "instance of": "A là một trường hợp cụ thể của loại B (vd. Hà Nội —là một→ thành phố).",
    "position held": "A (người) đã/đang giữ chức vụ B.",
    "product or material produced": "A (công ty, nơi chốn…) làm ra sản phẩm/vật liệu B.",
    "present in work": "A (nhân vật, sự vật hư cấu) xuất hiện trong tác phẩm B.",
    "influenced by": "A chịu ảnh hưởng (tư tưởng, phong cách) từ B. Không phải 'cùng thời' hay 'được so sánh với'.",
    "creator": "B là người tạo ra A (tác phẩm, nhân vật, chương trình).",
    "notable work": "B là tác phẩm nổi bật của A (A là người sáng tác/tạo ra B).",
    "sibling": "A và B là anh chị em ruột (cùng cha mẹ hoặc cùng cha/mẹ). Anh chị em HỌ không tính.",
    "located in the administrative territorial entity": "A nằm trong đơn vị hành chính B (tỉnh, quận, thành phố…).",
    "location": "A ở / diễn ra tại địa điểm B.",
    "participant": "B là bên tham gia sự kiện / hoạt động A.",
    "publication date": "A (tác phẩm, sản phẩm) được phát hành/xuất bản vào thời điểm B.",
    "performer": "B là người trình bày / biểu diễn A (bài hát, vai diễn…).",
    "point in time": "A (sự kiện) xảy ra vào thời điểm B. Áp cho SỰ KIỆN, không áp cho người.",
    "award received": "A đã nhận giải thưởng B.",
    "cast member": "B là diễn viên trong A (phim, chương trình).",
    "parent taxon": "B là đơn vị phân loại ngay trên A (vd. loài A thuộc chi B).",
    "author": "B là tác giả của A (văn bản, bài hát…).",
    "member of sports team": "A (vận động viên) chơi cho đội B.",
    "founded by": "B là người/tổ chức sáng lập A.",
    "has part": "A có thành phần / bộ phận B (ngược với 'là một phần của').",
    "genre": "A thuộc thể loại B.",
    "inception": "A được thành lập / ra đời vào thời điểm B.",
    "participant of": "A đã tham gia sự kiện B.",
    "follows": "A đứng ngay sau B trong một chuỗi (B là cái trước của A).",
    "followed by": "A được tiếp nối bởi B (B là cái sau của A).",
    "country": "A thuộc / nằm ở quốc gia B.",
    "conflict": "A (người, đơn vị quân đội) đã tham gia xung đột / chiến tranh B.",
    "production company": "B là công ty sản xuất A (phim, chương trình).",
    "chairperson": "B là chủ tịch / người đứng đầu tổ chức A.",
    "subclass of": "Mọi thứ thuộc loại A cũng thuộc loại B (A là lớp con của B).",
    "residence": "A (người) sống / cư trú tại B.",
    "military branch": "A thuộc quân chủng / lực lượng B.",
    "member of": "A là thành viên của tổ chức / nhóm B.",
    "capital of": "A là thủ đô / thủ phủ của B.",
    "location of formation": "A (nhóm, tổ chức) được thành lập tại địa điểm B.",
    "contains administrative territorial entity": "A bao gồm đơn vị hành chính B (ngược với 'thuộc đơn vị hành chính').",
    "child": "B là con của A.",
    "spouse": "A và B là vợ chồng.",
    "screenwriter": "B là người viết kịch bản cho A.",
    "developer": "B là nhà phát triển A (phần mềm, trò chơi).",
    "characters": "B là nhân vật trong A (tác phẩm).",
    "head of government": "B là người đứng đầu chính phủ / chính quyền của A.",
    "replaced by": "A được thay thế bởi B (B kế nhiệm A).",
    "country of origin": "A (tác phẩm, sản phẩm) có xuất xứ từ quốc gia B.",
    "religion": "A theo tôn giáo B.",
}


def main():
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.worksheet.datavalidation import DataValidation

    a_ = vi_args("Bản tiếng Việt của file gán nhãn Construction")
    LAB = a_.bench / "label"
    OUT = LAB / "construction_vi.xlsx"
    tr = Translations(a_.bench)
    pid = read_json(DATA / "manual" / "relations.json")["relations"]
    items = read_jsonl(a_.bench / "construction.jsonl")
    prev = {}
    if (LAB / "construction.xlsx").exists():
        from openpyxl import load_workbook

        en = load_workbook(LAB / "construction.xlsx", read_only=True)["label"]
        rows = list(en.iter_rows(values_only=True))
        h = list(rows[0])
        ic = h.index("loai_loi") if "loai_loi" in h else None
        prev = {r[0]: (r[h.index("nhan")], r[ic] if ic is not None else None, r[h.index("ghi_chu")])
                for r in rows[1:] if r[0]}

    R = lambda name: tr.get("relations", name)  # noqa: E731
    S = lambda s: tr.get("sentences", s)  # noqa: E731

    def ev_text(ev, vi=True):
        out = []
        for v in ev:
            if v["type"] == "sentence":
                if not v.get("text"):
                    out.append(f"(câu không hợp lệ: {v.get('ref')})")
                    continue
                t = v["text"].strip()
                out.append(f"[câu: {v.get('title')} #{v.get('sid')}] {S(t) if vi else t}")
            else:   # chỉ sự kiện của cạnh, đúng như critic thấy
                rn = pid.get(v["relation"], v["relation"])
                r = R(rn) if vi else rn
                out.append(f"[cạnh có sẵn] {v['head']} —{r}→ {v['tail']}")
        return "\n".join(out) or "(không có bằng chứng)"

    phase_vi = {"memory": "bước bộ nhớ", "answer": "lúc trả lời"}
    origin_vi = {"AGENT_TEXT": "AGENT_TEXT (từ câu văn)", "AGENT_DERIVED": "AGENT_DERIVED (suy ra từ cạnh có sẵn)"}

    wb = Workbook()
    ws = wb.active
    ws.title = "label"
    head = ["id", "cau_hoi", "luc_ghi", "dau", "quan_he", "duoi", "nguon_goc", "bang_chung", "nhan", "loai_loi",
            "ghi_chu", "EN_cau_hoi", "EN_quan_he", "EN_bang_chung"]
    ws.append(head)
    skipped = 0
    for c in items:
        if c.get("already_in_graph"):   # ghi trùng cạnh có sẵn: hệ thống mới không gọi cổng → không gán nhãn
            skipped += 1
            continue
        w = c["write"]
        lab, code, note = prev.get(c["id"], (None, None, None))
        q = c["question"]
        ws.append([c["id"], tr.get("questions", q), phase_vi.get(c["phase"], c["phase"]), w["head"],
                   f"{R(w['relation_name'])} [{w['relation']}]", w["tail"], origin_vi.get(w["origin"], w["origin"]),
                   ev_text(c["evidence"]), lab, code, note, q, f"{w['relation']} {w['relation_name']}",
                   ev_text(c["evidence"], vi=False)])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for k, wdt in {"A": 8, "B": 40, "C": 12, "D": 24, "E": 28, "F": 24, "G": 18, "H": 80, "I": 14, "J": 18,
                   "K": 28, "L": 30, "M": 18, "N": 50}.items():
        ws.column_dimensions[k].width = wdt
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    dv = DataValidation(type="list", formula1='"SUPPORTED,UNSUPPORTED,WRONG"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"I2:I{ws.max_row}")
    dv2 = DataValidation(type="list", formula1='"' + ",".join(CONS_REASON_CODES) + '"', allow_blank=True)
    ws.add_data_validation(dv2)
    dv2.add(f"J2:J{ws.max_row}")
    ws.freeze_panes = "B2"

    g = wb.create_sheet("huong_dan")
    for line in GUIDE_VI:
        g.append([line])
    g.column_dimensions["A"].width = 150
    qr = wb.create_sheet("quan_he")
    qr.append(["quan_he", "nghĩa (A —quan hệ→ B)", "định nghĩa đầy đủ (tiếng Anh, giống định nghĩa critic nhận)"])
    from dcg.common import relation_descriptions
    desc = relation_descriptions()
    for p_, name in pid.items():
        qr.append([f"{R(name)} [{p_}]", REL_MEANING.get(name, ""), desc.get(p_, "")])
    for cell in qr[1]:
        cell.font = Font(bold=True)
    qr.column_dimensions["A"].width = 55
    qr.column_dimensions["B"].width = 70
    qr.column_dimensions["C"].width = 100

    if a_.missing:
        print("Chưa có bản dịch:", tr.dump_missing(a_.missing), "→", a_.missing)
    if OUT.exists() and not a_.force:
        raise SystemExit(f"{OUT} đã có (có thể đã gán nhãn). Dùng --force để tạo lại.")
    wb.save(OUT)
    print(f"→ {OUT}: {ws.max_row - 1} dòng (bỏ {skipped} phép ghi trùng cạnh có sẵn); "
          f"chép sẵn {sum(1 for v in prev.values() if v[0])} nhãn từ bản tiếng Anh;"
          f" {sum(len(v) for v in tr.missing.values())} chuỗi chưa có bản dịch (giữ tiếng Anh)")


if __name__ == "__main__":
    main()
