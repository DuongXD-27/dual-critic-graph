"""Dùng chung cho kappa_sheet_vi.py và construction_sheet_vi.py: tham số dòng lệnh và bộ bản dịch.

Bản dịch là các file JSON {"relations", "answers", "questions", "sentences": {tiếng Anh: tiếng Việt}}, gộp từ:
  data/benchmarks/label/kappa_vi_translations.json, construction_vi_translations.json   (lượt chạy thử nghiệm)
  <bench>/label/vi_translations.json                                                    (benchmark đang tạo, nếu có)
Chuỗi chưa có bản dịch được giữ tiếng Anh và liệt kê bằng --missing <file.json> để dịch bổ sung.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from dcg.common import DATA, read_json, write_json

KINDS = ("relations", "answers", "questions", "sentences")


def args(desc: str):
    ap = argparse.ArgumentParser(description=desc)
    ap.add_argument("--bench", default=str(DATA / "benchmarks"), help="thư mục benchmark (vd. data/benchmarks/main)")
    ap.add_argument("--shared", default=None, help="thư mục có questions.json, corpus.json (mặc định: theo run.json "
                                                   "của benchmark, hoặc data/interim/shared)")
    ap.add_argument("--missing", help="ghi các chuỗi chưa có bản dịch ra file JSON này")
    ap.add_argument("--force", action="store_true", help="tạo lại file _vi.xlsx dù đã có (nhãn ở bản tiếng Anh vẫn được chép sang)")
    ap.add_argument("--retest", action="store_true", help="kappa_sheet_vi: tạo bản tiếng Việt của bảng gán lại "
                                                          "(traversal_retest.xlsx) thay cho mẫu κ")
    a = ap.parse_args()
    a.bench = Path(a.bench)
    if a.shared is None:
        st = a.bench / "stats.json"
        shared = None
        if st.exists():
            shared = read_json(st).get("shared")
        a.shared = Path(shared) if shared else DATA / "interim" / "shared"
    a.shared = Path(a.shared)
    return a


class Translations:
    def __init__(self, bench: Path):
        files = [DATA / "benchmarks" / "label" / "kappa_vi_translations.json",
                 DATA / "benchmarks" / "label" / "construction_vi_translations.json",
                 bench / "label" / "vi_translations.json"]
        self.d = {k: {} for k in KINDS}
        for f in files:
            if f.exists():
                t = read_json(f)
                for k in KINDS:
                    self.d[k].update({kk.strip(): v for kk, v in (t.get(k) or {}).items()})
        self.missing = {k: set() for k in KINDS}

    def get(self, kind: str, s):
        if s is None:
            return s
        key = s.strip()
        if key in self.d[kind]:
            return self.d[kind][key]
        if key:
            self.missing[kind].add(key)
        return key

    def dump_missing(self, path):
        out = {k: {s: "" for s in sorted(v)} for k, v in self.missing.items()}
        write_json(path, out)
        return {k: len(v) for k, v in out.items()}
