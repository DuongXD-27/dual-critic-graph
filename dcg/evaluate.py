"""Evaluator: so một nguồn nhãn (dự đoán) với một nguồn khác (tham chiếu).

Một "nguồn nhãn" là dict {item_id: nhãn}. Dùng chung cho server (bảng xếp hạng, độ đồng thuận) và có thể dùng
trong script. Cùng công thức với scripts/eval_critics.py và scripts/build_benchmarks.py.
"""
from __future__ import annotations

from collections import Counter

TRAVERSAL_LABELS = ("ACCEPT", "REJECT", "STOP")
CONSTRUCTION_LABELS = ("ACCEPT", "REJECT")
CONSTRUCTION_HUMAN_LABELS = ("SUPPORTED", "UNSUPPORTED", "WRONG")


def to_gate_label(label: str | None) -> str | None:
    """Nhãn tay Construction (3 mức) → nhãn cổng. Nhãn cổng giữ nguyên."""
    if label is None:
        return None
    label = str(label).strip().upper()
    if label == "SUPPORTED":
        return "ACCEPT"
    if label in ("UNSUPPORTED", "WRONG"):
        return "REJECT"
    return label


def prf(gold, pred, pos):
    tp = sum(g == pos and p == pos for g, p in zip(gold, pred))
    fp = sum(g != pos and p == pos for g, p in zip(gold, pred))
    fn = sum(g == pos and p != pos for g, p in zip(gold, pred))
    pr = tp / (tp + fp) if tp + fp else 0.0
    rc = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": round(pr, 3), "recall": round(rc, 3),
            "f1": round(2 * pr * rc / (pr + rc), 3) if pr + rc else 0.0, "support": sum(g == pos for g in gold)}


def macro_f1(gold, pred, labels) -> float:
    """Trung bình F1 trên các nhãn CÓ MẶT (trong đáp án hoặc trong dự đoán). Nhãn vắng cả hai bên không được tính
    là F1 = 0, nếu không macro-F1 bị kéo xuống oan trên tập con thiếu một nhãn (vd. câu so sánh không có STOP)."""
    present = [lab for lab in labels if lab in gold or lab in pred]
    if not present:
        return None
    return round(sum(prf(gold, pred, lab)["f1"] for lab in present) / len(present), 3)


def cohen_kappa(a, b):
    """κ của Cohen giữa hai danh sách nhãn cùng độ dài. Trả về (κ, tỉ lệ khớp)."""
    n = len(a)
    if not n:
        return None, None
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    if pe >= 1:   # cả hai bên chỉ dùng đúng một nhãn: κ không xác định (không phải 1,0)
        return None, round(po, 3)
    k = (po - pe) / (1 - pe)
    return round(k, 3), round(po, 3)


def compare(reference: dict, prediction: dict, labels=TRAVERSAL_LABELS, ids=None) -> dict | None:
    """So prediction với reference trên các item cả hai đều có nhãn (và thuộc ids nếu cho)."""
    common = [i for i in reference if i in prediction and reference[i] and prediction[i]]
    if ids is not None:
        ids = set(ids)
        common = [i for i in common if i in ids]
    if not common:
        return None
    gold = [reference[i] for i in common]
    pred = [prediction[i] for i in common]
    per = {lab: prf(gold, pred, lab) for lab in labels}
    k, po = cohen_kappa(gold, pred)
    return {"n": len(common), "accuracy": po, "kappa": k, "macro_f1": macro_f1(gold, pred, labels),
            "per_label": per,
            "confusion": dict(sorted(Counter(f"{g} → {p}" for g, p in zip(gold, pred)).items()))}


def disagreements(reference: dict, prediction: dict, ids=None) -> list[str]:
    ids = set(ids) if ids is not None else None
    return [i for i in reference if i in prediction and reference[i] and prediction[i]
            and reference[i] != prediction[i] and (ids is None or i in ids)]
