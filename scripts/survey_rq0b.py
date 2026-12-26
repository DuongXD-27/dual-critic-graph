"""Khảo sát dữ liệu cho benchmark Construction (RQ0b): Re-DocRED, Re²-DocRED, CoDEx.

Chỉ ĐỌC dữ liệu thô trong data/raw/ (gitignored), ghi số liệu vào data/interim/survey/:
  rq0b_stats.json          mọi con số dùng trong docs/SURVEY_RQ0b.md
  samples_redocred.md      10 bộ ba đúng + 10 lỗi sinh thử (để xem tay, đề cương: 10+10 mẫu)
  samples_codex.md         10 bộ ba đúng + 10 mẫu âm khó của CoDEx kèm đoạn trích Wikipedia

Tải dữ liệu thô (đã làm 08/11/2026):
  data/raw/re-docred/data/{train,dev,test}_revised.json        github.com/tonytan48/Re-DocRED
  data/raw/re2-docred-main/dataset/re2docred_*_re.json          github.com/klassessg/re2-docred (EACL 2026)
  data/raw/codex/data/{entities,relations,types,triples}/...    github.com/tsafavi/codex (chỉ tiếng Anh)

Chạy:  python scripts/survey_rq0b.py [--raw data/raw]
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dcg.common import DATA, read_json, write_json  # noqa: E402

SPLITS = ("train", "dev", "test")


# ================================================================ Re-DocRED / Re²-DocRED
def load_docred(raw: Path):
    re1 = {s: json.load(open(raw / "re-docred" / "data" / f"{s}_revised.json", encoding="utf-8")) for s in SPLITS}
    re2 = {s: json.load(open(raw / "re2-docred-main" / "dataset" / f"re2docred_{s}_re.json", encoding="utf-8"))
           for s in SPLITS}
    return re1, re2


def docred_basic(docs):
    labs = [l for d in docs for l in d["labels"]]
    ev = Counter(min(len(l.get("evidence") or []), 4) for l in labs)
    return {"docs": len(docs), "sentences_per_doc": round(sum(len(d["sents"]) for d in docs) / len(docs), 1),
            "entities_per_doc": round(sum(len(d["vertexSet"]) for d in docs) / len(docs), 1),
            "triples": len(labs), "with_evidence": sum(1 for l in labs if l.get("evidence")),
            "evidence_size": {("4+" if k == 4 else str(k)): v for k, v in sorted(ev.items())}}


def sent_text(doc, i):
    return " ".join(doc["sents"][i])


def ent_name(doc, k):
    return doc["vertexSet"][k][0]["name"]


def ent_type(doc, k):
    return doc["vertexSet"][k][0]["type"]


def ent_sents(doc, k):
    return {m["sent_id"] for m in doc["vertexSet"][k]}


def docred_feasibility(re1_docs, re2_by_title, rels, seed=0):
    """Từ bộ ba ĐÚNG có câu bằng chứng (Re-DocRED), sinh được bao nhiêu lỗi có kiểm soát mà vẫn biết chắc là sai?
    "Biết chắc là sai" dựa vào Re²-DocRED (đã bổ sung bộ ba bị sót): bộ ba sinh ra không có trong Re² mới dùng."""
    rng = random.Random(seed)
    pos = []
    gold2 = {}
    for d in re1_docs:
        d2 = re2_by_title.get(d["title"], d)
        gold2[d["title"]] = {(l["h"], l["t"], l["r"]) for l in d2["labels"]}
        for l in d["labels"]:
            if l.get("evidence"):
                pos.append((d, l))
    # quan hệ đối xứng: ≥50% bộ ba có chiều ngược cùng quan hệ
    inv, tot = Counter(), Counter()
    for d in re1_docs:
        g = gold2[d["title"]]
        for (h, t, r) in g:
            tot[r] += 1
            inv[r] += (t, h, r) in g
    symmetric = sorted(r for r in tot if tot[r] >= 10 and inv[r] / tot[r] >= 0.5)
    # cặp loại thực thể mà mỗi quan hệ dùng (để thay quan hệ "hợp kiểu")
    typepairs = defaultdict(Counter)
    for d in re1_docs:
        for l in d["labels"]:
            typepairs[(ent_type(d, l["h"]), ent_type(d, l["t"]))][l["r"]] += 1
    # quan hệ hay đi cùng nhau trên cùng một cặp (h,t) → nhầm lẫn "gần nghĩa"
    co = Counter()
    for d in re1_docs:
        byp = defaultdict(set)
        for (h, t, r) in gold2[d["title"]]:
            byp[(h, t)].add(r)
        for rs in byp.values():
            for a in rs:
                for b in rs:
                    if a < b:
                        co[(a, b)] += 1
    out = Counter()
    out_rel_explicit = Counter()
    samples = defaultdict(list)
    for d, l in pos:
        g = gold2[d["title"]]
        h, t, r = l["h"], l["t"], l["r"]
        ev = set(l["evidence"])
        # bộ ba "nói thẳng": đúng 1 câu bằng chứng và câu đó nhắc cả đầu lẫn đuôi (khớp nguyên lý của cổng ghi)
        if len(ev) == 1 and next(iter(ev)) in (ent_sents(d, h) & ent_sents(d, t)):
            out["explicit_single_sentence"] += 1
            out_rel_explicit[r] += 1
        # 1. đảo chiều
        if r not in symmetric and not any((t, h, x) in g for x in [r]):
            out["wrong_direction"] += 1
            samples["wrong_direction"].append((d, l, {"h": t, "t": h, "r": r}))
        # 2. thay quan hệ (cùng cặp loại, không có trong vàng của Re²)
        tp = (ent_type(d, h), ent_type(d, t))
        alts = [x for x, c in typepairs[tp].items() if x != r and c >= 5 and (h, t, x) not in g]
        if alts:
            out["wrong_relation"] += 1
            near = [x for x in alts if co[tuple(sorted((r, x)))] > 0]
            out["wrong_relation_near"] += bool(near)
            samples["wrong_relation"].append((d, l, {"h": h, "t": t, "r": rng.choice(near or alts)}))
        # 3. thay đuôi bằng thực thể cùng loại trong tài liệu
        cands = [k for k in range(len(d["vertexSet"])) if k not in (h, t) and ent_type(d, k) == ent_type(d, t)
                 and (h, k, r) not in g]
        if cands:
            out["wrong_entity"] += 1
            in_ev = [k for k in cands if ent_sents(d, k) & ev]
            out["wrong_entity_in_evidence"] += bool(in_ev)
            samples["wrong_entity"].append((d, l, {"h": h, "t": rng.choice(in_ev or cands), "r": r}))
        # 4. câu khác nhắc cả hai thực thể nhưng không phải câu bằng chứng (khó) / chỉ nhắc đầu (dễ)
        both = (ent_sents(d, h) & ent_sents(d, t)) - ev
        only_h = ent_sents(d, h) - ent_sents(d, t) - ev
        out["not_stated_cooccur"] += bool(both)
        out["not_stated_head_only"] += bool(only_h)
        if both:
            samples["not_stated_cooccur"].append((d, l, {"h": h, "t": t, "r": r, "evidence": [min(both)]}))
    ntri_noev = sum(1 for d in re1_docs for l in d["labels"] if not l.get("evidence"))
    return {"positives_with_evidence": len(pos), "symmetric_relations": symmetric,
            "generatable": {k: v for k, v in out.items()},
            "positives_without_evidence": ntri_noev,
            "explicit_by_relation_ge30": sum(1 for r, n in out_rel_explicit.items() if n >= 30),
            "explicit_top": [{"r": r, "name": rels.get(r), "n": n} for r, n in out_rel_explicit.most_common(10)],
            "near_relation_pairs_top": [{"a": a, "a_name": rels.get(a), "b": b, "b_name": rels.get(b), "n": n}
                                        for (a, b), n in co.most_common(15)]}, samples, pos


def docred_relations(docs, rels):
    c = Counter(l["r"] for d in docs for l in d["labels"] if l.get("evidence"))
    return {"distinct": len(c), "top": [{"r": r, "name": rels.get(r), "n": n} for r, n in c.most_common(20)],
            "lt30": sorted(r for r in rels if c[r] < 30), "counts": dict(c)}


def write_docred_samples(path, pos, samples, rels, seed=0):
    rng = random.Random(seed)
    lines = ["# Re-DocRED: 10 bộ ba đúng + 10 lỗi sinh thử", "",
             "Sinh tự động bằng `scripts/survey_rq0b.py` để xem tay (đề cương: 10+10 mẫu). Chưa phải benchmark.", ""]
    lines.append("## 10 bộ ba đúng (có câu bằng chứng)\n")
    for d, l in rng.sample(pos, 10):
        lines.append(f"- **{ent_name(d, l['h'])}** —{rels.get(l['r'], l['r'])} ({l['r']})→ **{ent_name(d, l['t'])}**  ")
        for i in l["evidence"]:
            lines.append(f"  > [{d['title']} #{i}] {sent_text(d, i)}")
        lines.append("")
    lines.append("## 10 lỗi sinh thử (đáp án theo cách sinh: REJECT)\n")
    kinds = ["wrong_direction", "wrong_relation", "wrong_entity", "not_stated_cooccur"]
    picks = []
    for k in kinds:
        picks += [(k, x) for x in rng.sample(samples[k], min(3 if k != "wrong_direction" else 1, len(samples[k])))]
    for k, (d, l, w) in picks[:10]:
        ev = w.get("evidence", l["evidence"])
        lines.append(f"- `{k}` — gốc: {ent_name(d, l['h'])} —{rels.get(l['r'])}→ {ent_name(d, l['t'])}  ")
        lines.append(f"  sinh: **{ent_name(d, w['h'])}** —{rels.get(w['r'], w['r'])} ({w['r']})→ **{ent_name(d, w['t'])}**  ")
        for i in ev:
            lines.append(f"  > [{d['title']} #{i}] {sent_text(d, i)}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


# ================================================================ CoDEx
def load_codex(raw: Path):
    base = raw / "codex" / "data"
    rel = json.load(open(base / "relations" / "en" / "relations.json", encoding="utf-8"))
    ent = json.load(open(base / "entities" / "en" / "entities.json", encoding="utf-8"))
    trip = {}
    for size in ("s", "m", "l"):
        d = base / "triples" / f"codex-{size}"
        for f in sorted(d.glob("*.txt")):
            trip[(size, f.stem)] = [tuple(x.split("\t")) for x in f.read_text(encoding="utf-8").split("\n") if x.strip()]
    z = zipfile.ZipFile(base / "entities" / "en" / "extracts.zip")
    return rel, ent, trip, z


def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (s or "").lower())).strip()


def mentions(label, text):
    lab = norm(label)
    return bool(lab) and f" {lab} " in f" {norm(text)} "


def split_sents(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text or "") if s.strip()]


def codex_text_support(trips, ent, z, names):
    """Tỉ lệ bộ ba mà đoạn trích Wikipedia của ĐẦU có một câu nhắc tên ĐUÔI (thô: so khớp chuỗi nhãn)."""
    cache = {}

    def extract(q):
        if q not in cache:
            n = f"extracts/{q}.txt"
            cache[q] = z.read(n).decode("utf-8", "replace") if n in names else None
        return cache[q]

    res = Counter()
    by_rel = defaultdict(Counter)
    for h, r, t in trips:
        tx = extract(h)
        if tx is None:
            res["no_extract"] += 1
            continue
        hit = any(mentions(ent.get(t, {}).get("label"), s) for s in split_sents(tx))
        res["tail_in_head_extract"] += hit
        res["n_with_extract"] += 1
        by_rel[r]["n"] += 1
        by_rel[r]["hit"] += hit
    return res, by_rel


def write_codex_samples(path, rel, ent, trip, z, names, seed=0):
    rng = random.Random(seed)

    def show(q, t):
        n = f"extracts/{q}.txt"
        tx = z.read(n).decode("utf-8", "replace") if n in names else ""
        lab = ent.get(t, {}).get("label")
        hits = [s for s in split_sents(tx) if mentions(lab, s)]
        return hits[0] if hits else "(đoạn trích của ĐẦU không có câu nào nhắc tên ĐUÔI)"

    lines = ["# CoDEx-M: 10 bộ ba đúng + 10 mẫu âm khó", "",
             "Câu trích dẫn = câu đầu tiên trong đoạn trích Wikipedia của ĐẦU có nhắc tên ĐUÔI (so khớp chuỗi thô).", ""]
    for title, key in (("10 bộ ba đúng (test)", ("m", "test")), ("10 mẫu âm khó (test_negatives, người đã xác nhận là SAI)", ("m", "test_negatives"))):
        lines.append(f"## {title}\n")
        for h, r, t in rng.sample(trip[key], 10):
            lines.append(f"- **{ent.get(h, {}).get('label')}** —{rel.get(r, {}).get('label')} ({r})→ **{ent.get(t, {}).get('label')}**  ")
            lines.append(f"  > {show(h, t)}")
            lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


# ================================================================ main
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=str(DATA / "raw"))
    ap.add_argument("--out", default=str(DATA / "interim" / "survey"))
    args = ap.parse_args(argv)
    raw, out = Path(args.raw), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rels = read_json(DATA / "manual" / "relations.json")["relations"]
    stats = {}

    # ---- Re-DocRED / Re²-DocRED
    re1, re2 = load_docred(raw)
    stats["redocred"] = {s: docred_basic(re1[s]) for s in SPLITS}
    stats["re2docred"] = {s: docred_basic(re2[s]) for s in SPLITS}
    added_ev = 0
    for s in SPLITS:
        t1 = {d["title"]: d for d in re1[s]}
        for d in re2[s]:
            o = {(l["h"], l["t"], l["r"]) for l in t1[d["title"]]["labels"]}
            added_ev += sum(1 for l in d["labels"] if (l["h"], l["t"], l["r"]) not in o and l.get("evidence"))
    stats["re2_added_with_evidence"] = added_ev
    rel_used = {l["r"] for s in SPLITS for d in re2[s] for l in d["labels"]}
    stats["relation_set"] = {"ours": len(rels), "in_re2": len(rel_used), "same_set": rel_used == set(rels),
                             "only_ours": sorted(set(rels) - rel_used), "only_re2": sorted(rel_used - set(rels))}
    ev_docs = re1["dev"] + re1["test"]
    stats["relations_dev_test"] = docred_relations(ev_docs, rels)
    types = Counter(m["type"] for s in SPLITS for d in re1[s] for v in d["vertexSet"] for m in v[:1])
    stats["entity_types"] = dict(types)
    by_title2 = {d["title"]: d for s in ("dev", "test") for d in re2[s]}
    feas, samples, pos = docred_feasibility(ev_docs, by_title2, rels)
    stats["feasibility_dev_test"] = feas
    write_docred_samples(out / "samples_redocred.md", pos, samples, rels)
    # trùng tiêu đề với kho đoạn văn HotpotQA của đồ thị chung
    corpus_titles = set(read_json(DATA / "interim" / "shared" / "corpus.json"))
    all_titles = {d["title"] for s in SPLITS for d in re1[s]}
    stats["overlap_hotpot_corpus_titles"] = len(all_titles & corpus_titles)

    # ---- CoDEx
    rel, ent, trip, z = load_codex(raw)
    names = set(z.namelist())
    stats["codex"] = {
        "sizes": {f"{k[0]}/{k[1]}": len(v) for k, v in trip.items()},
        "relations": {size: len({r for (sz, sp), v in trip.items() if sz == size for _, r, _ in v}) for size in "sml"},
        "entities_with_extract": sum(1 for q in ent if f"extracts/{q}.txt" in names), "entities": len(ent)}
    cod_rels = {r for v in trip.values() for _, r, _ in v}
    stats["codex"]["relation_overlap_with_docred"] = {
        "codex": len(cod_rels), "shared": sorted(cod_rels & set(rels)),
        "codex_only": [{"r": r, "name": rel.get(r, {}).get("label")} for r in sorted(cod_rels - set(rels))]}
    stats["codex"]["most_common_relations_m"] = [
        {"r": r, "name": rel.get(r, {}).get("label"), "n": n}
        for r, n in Counter(r for _, r, _ in trip[("m", "train")]).most_common(10)]
    neg_rel = Counter(r for _, r, _ in trip[("m", "test_negatives")] + trip[("m", "valid_negatives")])
    stats["codex"]["negatives_m_by_relation"] = [{"r": r, "name": rel.get(r, {}).get("label"), "n": n}
                                                 for r, n in neg_rel.most_common(10)]
    sup = {}
    for key in (("m", "test"), ("m", "test_negatives")):
        res, by_rel = codex_text_support(trip[key], ent, z, names)
        sup[f"{key[0]}/{key[1]}"] = {**res, "by_relation_top": sorted(
            [{"r": r, "name": rel.get(r, {}).get("label"), "n": c["n"], "hit": c["hit"]} for r, c in by_rel.items()],
            key=lambda x: -x["n"])[:12]}
    stats["codex"]["text_support"] = sup
    write_codex_samples(out / "samples_codex.md", rel, ent, trip, z, names)

    write_json(out / "rq0b_stats.json", stats)
    print(json.dumps({k: v for k, v in stats.items() if k != "relations_dev_test"}, ensure_ascii=False, indent=1)[:6000])
    return stats


if __name__ == "__main__":
    main()
