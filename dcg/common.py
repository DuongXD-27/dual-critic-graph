"""Tiện ích dùng chung: đường dẫn, đọc/ghi JSON (luôn UTF-8 vì Windows mặc định cp1252), chuẩn hoá tên."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

ENTITY_TYPES = ["PER", "ORG", "LOC", "TIME", "NUM", "MISC"]


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:  # LF cả trên Windows: tránh git báo thay đổi giả
        json.dump(obj, f, ensure_ascii=False, indent=2)


def append_jsonl(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def norm(name: str) -> str:
    """Chuẩn hoá tên để so khớp: chữ thường, gộp khoảng trắng, bỏ khoảng trắng thừa trước dấu câu."""
    s = re.sub(r"\s+", " ", str(name)).strip().lower()
    s = re.sub(r"\s+([,.;:!?)])", r"\1", s)
    s = re.sub(r"\(\s+", "(", s)
    return s


def strip_paren(name: str) -> str:
    """'Strange Fruit (film)' → 'Strange Fruit' (phần trong ngoặc của tiêu đề Wikipedia chỉ để phân biệt)."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", str(name)).strip()


def load_relations(path=None) -> dict:
    return read_json(path or DATA / "manual" / "relations.json")["relations"]


_DESCRIPTIONS: dict | None = None


def relation_descriptions(path=None) -> dict:
    """Định nghĩa từng quan hệ (theo quy ước Wikidata), dùng chung cho trích xuất, agent và critic."""
    global _DESCRIPTIONS
    if path is not None:
        return read_json(path).get("descriptions", {})
    if _DESCRIPTIONS is None:
        p = DATA / "manual" / "relations.json"
        _DESCRIPTIONS = read_json(p).get("descriptions", {}) if p.exists() else {}
    return _DESCRIPTIONS


def relation_list_text(rels: dict) -> str:
    """Danh sách quan hệ đưa vào prompt: mã, tên và định nghĩa (chủ thể -> đối tượng: nghĩa, điều không được dùng)."""
    desc = relation_descriptions()
    return "\n".join(f"{pid} {name}: {desc[pid]}" if pid in desc else f"{pid}: {name}" for pid, name in rels.items())


def relation_definition(pid: str) -> str:
    return relation_descriptions().get(pid, "")


def load_dotenv(path=None):
    """Nạp .env ở gốc repo vào os.environ (không ghi đè biến đã có). Không cần thư viện ngoài."""
    path = Path(path) if path else ROOT / ".env"
    if not path.exists():
        return
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()
            v = v.strip().strip('"').strip("'")
            os.environ.setdefault(k, v)


def kappa_ids(data) -> list:
    """traversal_kappa_sample_ids.json: bản cũ là danh sách id; bản mới là {"ids": [...], "strata": {...}, ...}."""
    if isinstance(data, dict):
        return list(data.get("ids", []))
    return list(data or [])


def relations_fingerprint(path=None) -> str:
    """Mã băm của data/manual/relations.json (tên + định nghĩa quan hệ). Ghi vào nhật ký mỗi lần dựng đồ thị / chạy agent:
    tên phiên bản prompt không đổi khi chỉ sửa định nghĩa, nên cần mã này để biết lượt chạy dùng bộ định nghĩa nào."""
    import hashlib
    p = Path(path) if path else DATA / "manual" / "relations.json"
    return hashlib.sha1(p.read_bytes()).hexdigest()[:12]
