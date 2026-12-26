"""Thống kê cho đánh giá: khoảng tin cậy, kiểm định, các hệ số đồng thuận.

Vì sao cần: mẫu nhỏ (100 nhãn người, 43 phép ghi) và các dòng KHÔNG độc lập (nhiều tình huống cùng một câu hỏi,
cùng một trạng thái). Báo một con số trần (κ = 0,81) mà không có khoảng tin cậy dễ làm người đọc hiểu quá mức.

  wilson(k, n)                       khoảng tin cậy 95% cho một tỉ lệ (tốt hơn xấp xỉ chuẩn khi n nhỏ)
  cluster_bootstrap(rows, stat, key) khoảng tin cậy bootstrap, LẤY MẪU LẠI THEO CỤM (câu hỏi), không theo dòng
  mcnemar_exact(b, c)                kiểm định McNemar chính xác (hai critic trên cùng các mục)
  agreement(a, b, labels)            κ Cohen, Gwet AC1, PABAK, đồng thuận riêng từng nhãn
  weighted_agreement(...)            κ và tỉ lệ khớp ước lượng cho TOÀN BỘ benchmark từ mẫu phân tầng (trọng số = 1/xác
                                     suất được chọn), vì mẫu κ được bốc phân tầng theo nhãn quy tắc chứ không ngẫu nhiên
"""
from __future__ import annotations

import math
import random
from collections import Counter, defaultdict

Z = 1.959964


def wilson(k: int, n: int, z: float = Z):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0.0, c - h), 3), round(min(1.0, c + h), 3)


def cluster_bootstrap(rows: list, stat, key=lambda r: r.get("qid"), b: int = 2000, seed: int = 0, alpha: float = 0.05):
    """stat(rows) → số. Lấy mẫu lại các CỤM (mặc định: câu hỏi) có hoàn lại. Trả về (ước lượng, thấp, cao)."""
    if not rows:
        return None
    groups = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    keys = list(groups)
    est = stat(rows)
    rng = random.Random(seed)
    vals = []
    for _ in range(b):
        sample = [r for k in (rng.choice(keys) for _ in keys) for r in groups[k]]
        v = stat(sample)
        if v is not None:
            vals.append(v)
    if not vals or est is None:
        return None
    vals.sort()
    lo = vals[int(alpha / 2 * len(vals))]
    hi = vals[min(len(vals) - 1, int((1 - alpha / 2) * len(vals)))]
    return round(est, 3), round(lo, 3), round(hi, 3)


def mcnemar_exact(b: int, c: int) -> float:
    """b = số mục A đúng B sai, c = số mục A sai B đúng. p hai phía (nhị thức chính xác)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return round(min(1.0, 2 * p), 4)


def agreement(a: list, b: list, labels) -> dict | None:
    """Đồng thuận giữa hai nguồn nhãn trên cùng các mục.
    κ Cohen phụ thuộc mạnh vào phân bố nhãn (nghịch lý κ khi một nhãn áp đảo), nên báo kèm AC1 của Gwet, PABAK và đồng
    thuận riêng từng nhãn. AC1/PABAK chỉ là kiểm tra độ nhạy, không thay κ."""
    n = len(a)
    if not n:
        return None
    q = len(labels)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in labels) / (n * n)
    kappa = (po - pe) / (1 - pe) if pe < 1 else None
    pi = {k: (ca[k] + cb[k]) / (2 * n) for k in labels}
    pe_g = sum(p * (1 - p) for p in pi.values()) / (q - 1) if q > 1 else 0
    ac1 = (po - pe_g) / (1 - pe_g) if pe_g < 1 else None
    pabak = (q * po - 1) / (q - 1) if q > 1 else None
    specific = {}
    for k in labels:
        both = sum(x == k and y == k for x, y in zip(a, b))
        denom = ca[k] + cb[k]
        specific[k] = round(2 * both / denom, 3) if denom else None
    r = lambda x: None if x is None else round(x, 3)  # noqa: E731
    return {"n": n, "observed": r(po), "kappa": r(kappa), "gwet_ac1": r(ac1), "pabak": r(pabak),
            "specific_agreement": specific}


def weighted_agreement(rows: list, ref: str, other: str, stratum: str, stratum_sizes: dict, labels) -> dict:
    """Ước lượng cho toàn bộ benchmark từ mẫu phân tầng: mỗi mục mang trọng số N_tầng / n_tầng.
    Trả về tỉ lệ khớp, κ có trọng số và ma trận nhầm lẫn có trọng số (theo phần trăm)."""
    n_by = Counter(r[stratum] for r in rows)
    w = [stratum_sizes.get(r[stratum], 0) / n_by[r[stratum]] for r in rows]
    tot = sum(w)
    if not tot:
        return {}
    po = sum(wi for wi, r in zip(w, rows) if r[ref] == r[other]) / tot
    pa = {k: sum(wi for wi, r in zip(w, rows) if r[ref] == k) / tot for k in labels}
    pb = {k: sum(wi for wi, r in zip(w, rows) if r[other] == k) / tot for k in labels}
    pe = sum(pa[k] * pb[k] for k in labels)
    conf = defaultdict(float)
    for wi, r in zip(w, rows):
        conf[f"{r[ref]} → {r[other]}"] += 100 * wi / tot
    return {"observed": round(po, 3), "kappa": round((po - pe) / (1 - pe), 3) if pe < 1 else None,
            "confusion_pct": {k: round(v, 1) for k, v in sorted(conf.items())}}


def per_stratum_precision(rows: list, ref: str, stratum: str) -> dict:
    """Với mỗi tầng (= nhãn quy tắc), người đồng ý bao nhiêu (độ chính xác của quy tắc ở nhãn đó) + khoảng Wilson."""
    out = {}
    for s in sorted({r[stratum] for r in rows}):
        rs = [r for r in rows if r[stratum] == s]
        k = sum(r[ref] == s for r in rs)
        out[s] = {"agree": k, "n": len(rs), "precision": round(k / len(rs), 3), "ci95": wilson(k, len(rs))}
    return out
