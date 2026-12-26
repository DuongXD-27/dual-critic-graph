"""Trang web gán nhãn chạy trên máy của bạn (không cần internet, không cần cài thêm gì ngoài openpyxl).

    python scripts/label_web.py              # mở http://127.0.0.1:8765 trong trình duyệt
    python scripts/label_web.py export       # ghi nhãn đã gán vào các file Excel (nếu không bấm nút trên trang)

Ba bảng: Traversal (traversal_kappa_sample_vi.xlsx), Construction (construction_vi.xlsx) và kiểm tra Re-DocRED
(audit.xlsx). Nội dung lấy đúng từ các file Excel đó, nên trang cũng GÁN MÙ như bảng: không có nhãn quy tắc, không có
kết quả critic, không có nhãn dựng.

Mỗi lần bấm nhãn, trang lưu NGAY vào label/web_labels.json cạnh file Excel (ghi an toàn: ghi file tạm rồi đổi tên).
Trước khi chạy `build_benchmarks.py import` hoặc `build_redocred_bench.py audit-score`, bấm "Xuất ra Excel" trên trang
(hoặc chạy lệnh export) để chép nhãn vào cột nhan / loai_loi / ghi_chu của file Excel. Đóng file trong Excel trước khi
xuất, vì Windows khoá file đang mở.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dcg.common import DATA  # noqa: E402

HTML = Path(__file__).with_name("label_web.html")
TASKS = {
    "traversal": {"title": "Traversal", "kind": "traversal",
                  "xlsx": DATA / "benchmarks" / "main" / "label" / "traversal_kappa_sample_vi.xlsx"},
    "construction": {"title": "Construction", "kind": "construction",
                     "xlsx": DATA / "benchmarks" / "main" / "label" / "construction_vi.xlsx"},
    "audit": {"title": "Kiểm tra Re-DocRED", "kind": "audit",
              "xlsx": DATA / "benchmarks" / "redocred" / "label" / "audit.xlsx"},
}
# Chú thích thực thể (chỉ cho người gán; agent không thấy): câu đầu đoạn Wikipedia của thực thể và lớp "là một" (P31).
GLOSS = {"graph": DATA / "runs" / "main" / "graph_after.json", "corpus": DATA / "interim" / "main" / "corpus.json",
         "vi": [DATA / "benchmarks" / "main" / "label" / "entity_vi.json",
                DATA / "benchmarks" / "main" / "label" / "vi_translations.json"]}
NER_VI = {"PER": "người", "ORG": "tổ chức", "LOC": "địa điểm", "TIME": "thời gian", "NUM": "số", "MISC": "khác"}
_GLOSS_CACHE = {}
LABELS = {"traversal": ["ACCEPT", "REJECT", "STOP"], "construction": ["SUPPORTED", "UNSUPPORTED", "WRONG"],
          "audit": ["SUPPORTED", "UNSUPPORTED", "WRONG"]}
CODES = {"UNSUPPORTED": ["NOT_STATED", "NO_EVIDENCE"],
         "WRONG": ["WRONG_RELATION", "WRONG_DIRECTION", "WRONG_ENTITY", "NOT_ENTITY"]}
LOCK = threading.Lock()


def store_path(task):
    return TASKS[task]["xlsx"].parent / "web_labels.json"


def read_store(task):
    p = store_path(task)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8")).get(task, {})
    return {}


def write_store(task, labels):
    p = store_path(task)
    allv = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    allv[task] = labels
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(allv, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def load_task(task):
    """Đọc bảng Excel: các dòng, hướng dẫn, bảng quan hệ (nếu có); nhãn đã có trong Excel được lấy làm điểm xuất phát."""
    from openpyxl import load_workbook

    cfg = TASKS[task]
    if not cfg["xlsx"].exists():
        return None
    wb = load_workbook(cfg["xlsx"], read_only=True)
    rows = list(wb["label"].iter_rows(values_only=True))
    head = [str(h) for h in rows[0]]
    items = [{k: ("" if v is None else str(v)) for k, v in zip(head, r)} for r in rows[1:] if r and r[0]]
    guide = [str(r[0]) for r in wb["huong_dan"].iter_rows(values_only=True)] if "huong_dan" in wb.sheetnames else []
    rels = {}
    rel_src = wb if "quan_he" in wb.sheetnames else None
    if rel_src is None:   # bảng kiểm tra không có sheet quan hệ: mượn của bảng Construction (cùng 96 quan hệ)
        c = TASKS["construction"]["xlsx"]
        rel_src = load_workbook(c, read_only=True) if c.exists() else None
    if rel_src is not None and "quan_he" in rel_src.sheetnames:
        for r in list(rel_src["quan_he"].iter_rows(values_only=True))[1:]:
            if r and r[0]:
                pid = str(r[0]).rsplit("[", 1)[-1].rstrip("]").strip()
                rels[pid] = {"name": str(r[0]), "vi": r[1] or "", "en": r[2] or ""}
    wb.close()
    labels = read_store(task)
    for it in items:   # nhãn đã gõ thẳng vào Excel (nếu có) mà trang chưa biết
        if it.get("nhan") and it["id"] not in labels:
            labels[it["id"]] = {"nhan": it["nhan"].strip().upper(), "loai_loi": it.get("loai_loi", "").strip().upper(),
                                "ghi_chu": it.get("ghi_chu", "")}
    for it in items:
        for k in ("nhan", "loai_loi", "ghi_chu"):
            it.pop(k, None)
    # Chỉ Traversal: người gán cần biết nút đích là gì để xét quy ước 5g. Construction KHÔNG có chú thích, vì người gán
    # chỉ được dựa vào bằng chứng trong dòng; thêm mô tả từ Wikipedia sẽ cho người gán thông tin ngoài bằng chứng.
    fields = {"traversal": ["duong_di", "nut_hien_tai", "canh_ung_vien", "cac_canh_khac"]}.get(task, [])
    ents = glosses_for(items, fields) if fields else {}
    return {"key": task, "title": cfg["title"], "kind": cfg["kind"], "items": items, "guide": guide, "rels": rels,
            "entities": ents,
            "labels": labels, "file": cfg["xlsx"].name, "label_set": LABELS[task], "codes": CODES}


def gloss_index():
    """Tên → {types, ner, desc_en, desc_vi}. Đọc một lần."""
    if "idx" in _GLOSS_CACHE:
        return _GLOSS_CACHE["idx"]
    idx = {}
    if GLOSS["graph"].exists():
        g = json.loads(GLOSS["graph"].read_text(encoding="utf-8"))
        corpus = json.loads(GLOSS["corpus"].read_text(encoding="utf-8")) if GLOSS["corpus"].exists() else {}
        vi_s, vi_c = {}, {}
        for p in GLOSS["vi"]:
            if p.exists():
                d = json.loads(p.read_text(encoding="utf-8"))
                vi_s.update(d.get("sentences", {}))
                vi_c.update(d.get("classes", {}))
        name = {n["id"]: n["name"] for n in g["nodes"]}
        for n in g["nodes"]:
            e = idx.setdefault(n["name"], {"types": [], "ner": "", "desc_en": "", "desc_vi": ""})
            if n.get("type") and not e["ner"]:
                e["ner"] = NER_VI.get(n["type"], "")
        for ed in g["edges"]:
            if ed["relation"] == "P31":
                t = name[ed["tail"]]
                e = idx[name[ed["head"]]]
                if all(x["en"] != t for x in e["types"]):
                    e["types"].append({"en": t, "vi": vi_c.get(t, "")})
        for nm, e in idx.items():
            sents = corpus.get(nm)
            if sents:
                first = sents[0].strip()
                e["desc_en"], e["desc_vi"] = first, vi_s.get(first, "")
    _GLOSS_CACHE["idx"] = idx
    return idx


def glosses_for(items, fields):
    """Chú thích cho mọi tên xuất hiện trong các cột cho trước (đường đi, cạnh, đầu/đuôi...)."""
    import re
    idx = gloss_index()
    names = set()
    for it in items:
        for f in fields:
            for part in re.split(r"\s*—[^→]+→\s*|\s*←[^—]+—\s*|\[bắt đầu\]|\||\n", it.get(f, "")):
                if part.strip():
                    names.add(part.strip())
    return {n: idx[n] for n in names if n in idx}


def export(task):
    """Chép nhãn vào cột nhan / loai_loi / ghi_chu của file Excel. Trả về số dòng đã ghi."""
    from openpyxl import load_workbook

    labels = read_store(task)
    path = TASKS[task]["xlsx"]
    wb = load_workbook(path)
    ws = wb["label"]
    head = [c.value for c in ws[1]]
    col = {k: head.index(k) + 1 for k in ("id", "nhan", "loai_loi", "ghi_chu") if k in head}
    n = 0
    for r in range(2, ws.max_row + 1):
        lab = labels.get(ws.cell(r, col["id"]).value)
        if not lab:
            continue
        ws.cell(r, col["nhan"]).value = lab.get("nhan") or None
        if "loai_loi" in col:
            ws.cell(r, col["loai_loi"]).value = lab.get("loai_loi") or None
        ws.cell(r, col["ghi_chu"]).value = lab.get("ghi_chu") or None
        n += bool(lab.get("nhan"))
    wb.save(path)
    return n


def check(task, lab):
    if lab.get("nhan") and lab["nhan"] not in LABELS[task]:
        return f"nhãn không hợp lệ: {lab['nhan']}"
    if lab.get("loai_loi") and lab["loai_loi"] not in CODES.get(lab.get("nhan"), []):
        return f"loại lỗi {lab['loai_loi']} không hợp với nhãn {lab.get('nhan')}"
    return None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self.send(200, HTML.read_bytes(), "text/html; charset=utf-8")
        if self.path == "/api/tasks":
            return self.send(200, [t for t in (load_task(k) for k in TASKS) if t])
        self.send(404, {"error": "not found"})

    def do_POST(self):
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            task = body.get("task")
            if task not in TASKS:
                return self.send(400, {"error": "task?"})
            if self.path == "/api/label":
                lab = {k: (body.get(k) or "").strip() for k in ("nhan", "loai_loi", "ghi_chu")}
                lab["nhan"], lab["loai_loi"] = lab["nhan"].upper(), lab["loai_loi"].upper()
                err = check(task, lab)
                if err:
                    return self.send(400, {"error": err})
                with LOCK:
                    labels = read_store(task)
                    if any(lab.values()):
                        labels[body["id"]] = lab
                    else:
                        labels.pop(body["id"], None)
                    write_store(task, labels)
                return self.send(200, {"ok": True, "n": sum(bool(v.get("nhan")) for v in labels.values())})
            if self.path == "/api/export":
                with LOCK:
                    try:
                        n = export(task)
                    except PermissionError:
                        return self.send(409, {"error": f"Không ghi được {TASKS[task]['xlsx'].name}: file đang mở "
                                                         "trong Excel. Đóng file rồi bấm lại."})
                return self.send(200, {"ok": True, "written": n, "file": TASKS[task]["xlsx"].name})
            self.send(404, {"error": "not found"})
        except Exception as e:  # noqa: BLE001
            self.send(500, {"error": f"{type(e).__name__}: {e}"})


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", nargs="?", default="serve", choices=["serve", "export"])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "export":
        for t in TASKS:
            if TASKS[t]["xlsx"].exists() and store_path(t).exists():
                print(f"{t}: ghi {export(t)} nhãn vào {TASKS[t]['xlsx']}")
        return
    srv = None
    for port in range(args.port, args.port + 10):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"Trang gán nhãn: {url}   (Ctrl+C để tắt; nhãn đã lưu ngay khi bấm)")
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã tắt. Nhớ bấm 'Xuất ra Excel' (hoặc chạy: python scripts/label_web.py export) trước khi import.")


if __name__ == "__main__":
    main()
