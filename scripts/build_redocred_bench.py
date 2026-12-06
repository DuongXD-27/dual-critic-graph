"""Benchmark Construction có kiểm soát, dựng từ Re-DocRED. Nhãn biết trước do CÁCH DỰNG, không do tác giả gán.

Vì sao cần: nhãn tay của benchmark Construction chính (32 phép ghi) do một mình tác giả gán, mà tác giả cũng viết critic
luật. Bộ này cho một nguồn nhãn KHÔNG đến từ tác giả, lớn hơn, và chia theo từng loại lỗi, để trả lời: critic bắt được
loại lỗi nào, bỏ lọt loại nào.

Cách dựng (mỗi mục giống hệt một phép ghi của agent: bộ ba + câu bằng chứng):
  Dương (SUPPORTED): bộ ba có nhãn trong Re-DocRED, bằng chứng đúng MỘT câu, và câu đó nhắc cả đầu lẫn đuôi.
  Âm, sinh từ một bộ ba dương, 4 loại lỗi × 2 mức khó:
    WRONG_RELATION  dễ: quan hệ không bao giờ nối hai loại thực thể này (vd. ngày sinh cho người–nơi chốn)
                    khó: quan hệ khác nhưng CÙNG kiểu đầu–đuôi (vd. nơi sinh ↔ nơi mất)
    WRONG_DIRECTION dễ: đảo đầu–đuôi khi hai đầu khác loại;  khó: khi hai đầu cùng loại (cha ↔ con)
    WRONG_ENTITY    dễ: thay đuôi bằng thực thể cùng loại KHÔNG có trong câu;  khó: thực thể cùng loại CÓ trong câu
    NOT_STATED      dễ: bằng chứng là câu chỉ nhắc đầu;  khó: câu nhắc cả đầu lẫn đuôi nhưng không phải câu bằng chứng
  Mọi mục âm được đối chiếu với nhãn của Re-DocRED VÀ Re²-DocRED (bản sửa đầy đủ hơn): nếu một trong hai có bộ ba đó
  (so theo tên thực thể) thì bỏ, để mục âm không phải là sự thật bị sót nhãn.
  Quan hệ đối xứng (vợ/chồng, anh chị em, giáp ranh...) không dùng cho WRONG_DIRECTION; quan hệ nghịch đảo (follows ↔
  followed by...) không dùng làm quan hệ thay thế.

Giới hạn còn lại (ghi trong báo cáo): Re-DocRED vẫn có thể sót nhãn; mục NOT_STATED khó có thể thật ra được câu đó nói.
Vì vậy có bảng kiểm tra 50 mục (audit.xlsx), gán MÙ (không hiện nhãn dựng), để ước lượng tỉ lệ nhãn dựng sai.

  python scripts/build_redocred_bench.py build            # → data/benchmarks/redocred/
  python scripts/eval_critics.py --gates rule   --bench data/benchmarks/redocred --only construction
  python scripts/eval_critics.py --gates schema --bench data/benchmarks/redocred --only construction
  python scripts/eval_critics.py --gates llm    --bench data/benchmarks/redocred --only construction   # cần khoá
  python scripts/build_redocred_bench.py audit-score      # sau khi gán audit.xlsx: tỉ lệ nhãn dựng sai
"""
from __future__ import annotations

import argparse
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dcg.gates import DEMONYMS  # noqa: E402
from dcg.common import DATA, load_relations, read_json, read_jsonl, relation_definition, write_json  # noqa: E402

BUILD_VERSION = "redocred-ctrl-2026-12"
OUT = DATA / "benchmarks" / "redocred"
RAW = DATA / "raw"
SRC = {"test": (RAW / "re-docred" / "data" / "test_revised.json", RAW / "re2-docred-main" / "dataset" / "re2docred_test_re.json"),
       "dev": (RAW / "re-docred" / "data" / "dev_revised.json", RAW / "re2-docred-main" / "dataset" / "re2docred_dev_re.json")}

SYMMETRIC = {"P26", "P3373", "P47", "P190", "P530", "P1327"}
INVERSE = [("P155", "P156"), ("P1365", "P1366"), ("P355", "P749"), ("P361", "P527"), ("P131", "P150"), ("P36", "P1376"),
           ("P22", "P40"), ("P25", "P40"), ("P807", "P155")]
INV = defaultdict(set)
for a, b in INVERSE:
    INV[a].add(b)
    INV[b].add(a)
# NOT_STATED khó: bỏ các quan hệ quốc gia/vị trí, vì câu nhắc cả hai thường NGẦM nói luôn quan hệ đó ("chính phủ Nigeria
# lập ra Đại học Uyo" → Uyo ở Nigeria) dù Re-DocRED không ghi câu đó là bằng chứng.
GEO_IMPLIED = {"P17", "P131", "P27", "P495", "P30", "P205", "P150", "P276"}
ERRORS = ("WRONG_RELATION", "WRONG_DIRECTION", "WRONG_ENTITY", "NOT_STATED")
LABEL_OF = {"WRONG_RELATION": "WRONG", "WRONG_DIRECTION": "WRONG", "WRONG_ENTITY": "WRONG", "NOT_STATED": "UNSUPPORTED"}


def write_jsonl(path, rows):
    import json
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def detok(tokens) -> str:
    s = " ".join(tokens)
    s = re.sub(r" ([,.;:!?%)\]}])", r"\1", s)
    s = re.sub(r"([(\[{$]) ", r"\1", s)
    s = re.sub(r" (['’]s)\b", r"\1", s)
    return s.replace(" - ", "-").replace("`` ", '"').replace(" ''", '"')


class Doc:
    def __init__(self, d, re2):
        self.title, self.sents, self.vs = d["title"], d["sents"], d["vertexSet"]
        self.text = [detok(s) for s in self.sents]
        self.type = [Counter(m["type"] for m in v).most_common(1)[0][0] for v in self.vs]
        self.names = [frozenset(m["name"].lower() for m in v) for v in self.vs]
        self.in_sent = defaultdict(set)                       # câu → các thực thể được nhắc
        for i, v in enumerate(self.vs):
            for m in v:
                self.in_sent[m["sent_id"]].add(i)
        self.labels = d.get("labels", [])
        self.by_pair = defaultdict(list)                      # (h, t) → [(r, evidence)]
        for x in self.labels:
            self.by_pair[(x["h"], x["t"])].append((x["r"], x.get("evidence", [])))
        # bộ ba "đúng" theo TÊN từ cả hai bản nhãn: (tập tên đầu, r, tập tên đuôi)
        self.true_named = [(self.names[x["h"]], x["r"], self.names[x["t"]]) for x in self.labels]
        if re2:
            rv = re2["vertexSet"]
            rn = [frozenset(m["name"].lower() for m in v) for v in rv]
            self.true_named += [(rn[x["h"]], x["r"], rn[x["t"]]) for x in re2.get("labels", [])]

    def mention(self, ent, sid=None) -> str | None:
        """Tên dùng trong phép ghi: lần nhắc dài nhất trong câu bằng chứng. Nếu đó là tính từ quốc tịch ('German' — DocRED
        gán nó vào thực thể Germany) thì dùng tên khác của thực thể trong văn bản ('Germany'), đúng quy ước C3 của hướng
        dẫn gán nhãn (đuôi phải là quốc gia; câu dùng tính từ vẫn được coi là nói tới quốc gia đó). Không có → None."""
        names = [detok(m["name"].split()) for m in self.vs[ent]]
        ms = [detok(m["name"].split()) for m in self.vs[ent] if sid is None or m["sent_id"] == sid] or names
        ok = [n for n in ms if n.lower() not in DEMONYMS] or [n for n in names if n.lower() not in DEMONYMS]
        return max(ok, key=len) if ok else None

    def is_true(self, h_names, r, t_names) -> bool:
        return any(r == r2 and h_names & h2 and t_names & t2 for h2, r2, t2 in self.true_named)

    def related(self, h, t) -> bool:
        """Có nhãn nào (bất kỳ quan hệ, bất kỳ chiều) giữa h và t."""
        return any((h_ & self.names[h] and t_ & self.names[t]) or (h_ & self.names[t] and t_ & self.names[h])
                   for h_, _, t_ in self.true_named)


def item(doc, did, head, rel, tail, sid, rels, ctrl, difficulty, src, label):
    code = "SUPPORTED" if label == "SUPPORTED" else ctrl
    return {"id": None, "kind": "construction", "run_id": f"redocred:{did}", "episode_id": f"{doc.title}",
            "phase": "controlled", "question": None, "qid": doc.title,
            "write": {"operation": "ADD_EDGE", "head": head, "relation": rel, "relation_name": rels[rel], "tail": tail,
                      "origin": "AGENT_TEXT"},
            "evidence": [{"type": "sentence", "title": doc.title, "sid": sid, "text": doc.text[sid], "agent_had_read": True}],
            "provenance": {"sentences": [[doc.title, sid]], "edges": [], "episode_id": doc.title},
            "gold": "ACCEPT" if label == "SUPPORTED" else "REJECT", "gold_label": label, "gold_reason_code": code,
            "gold_source": f"construction:{BUILD_VERSION}", "ctrl": ctrl, "difficulty": difficulty, "source_triple": src}


def candidates(docs, rels, sig):
    """Bộ ba dương dùng được: bằng chứng đúng một câu, câu nhắc cả đầu lẫn đuôi, quan hệ thuộc bộ 96, và kiểu đầu–đuôi
    là kiểu thường gặp của quan hệ đó (≥ 20% số nhãn của quan hệ). Điều kiện cuối loại các nhãn lỗi của dữ liệu gốc,
    vd. 'Hanoverian —quốc tịch→ George I' (đầu và đuôi bị đảo trong nhãn)."""
    out = []
    for di, doc in enumerate(docs):
        for x in doc.labels:
            ev = x.get("evidence") or []
            if x["r"] not in rels or len(ev) != 1:
                continue
            sid = ev[0]
            ht = (doc.type[x["h"]], doc.type[x["t"]])
            if sig[x["r"]][ht] < 0.2 * sum(sig[x["r"]].values()):
                continue
            if x["h"] in doc.in_sent[sid] and x["t"] in doc.in_sent[sid] and x["h"] != x["t"]:
                out.append((di, x["h"], x["r"], x["t"], sid))
    return out


def build(args):
    rels = load_relations()
    re_path, re2_path = SRC[args.split]
    raw = read_json(re_path)
    re2 = {d["title"]: d for d in read_json(re2_path)} if re2_path.exists() else {}
    docs = [Doc(d, re2.get(d["title"])) for d in raw]
    sig = defaultdict(Counter)                                 # quan hệ → kiểu (đầu, đuôi)
    for doc in docs:
        for x in doc.labels:
            sig[x["r"]][(doc.type[x["h"]], doc.type[x["t"]])] += 1
    cands = candidates(docs, rels, sig)
    rng = random.Random(args.seed)
    rng.shuffle(cands)
    used_doc = Counter()
    items, stats = [], Counter()

    def take(it, cell):
        items.append(it)
        stats[cell] += 1
        used_doc[it["qid"]] += 1

    def room(doc):
        return used_doc[doc.title] < args.per_doc

    # dương
    for di, h, r, t, sid in cands:
        if stats["SUPPORTED"] >= args.pos:
            break
        doc = docs[di]
        if room(doc) and doc.mention(h, sid) and doc.mention(t, sid):
            take(item(doc, di, doc.mention(h, sid), r, doc.mention(t, sid), sid, rels, "SUPPORTED", "-",
                      [doc.title, h, r, t], "SUPPORTED"), "SUPPORTED")

    def neg(kind, diff, di, h, r, t, sid):
        doc = docs[di]
        hn, tn = doc.names[h], doc.names[t]
        if kind == "WRONG_RELATION":
            ht = (doc.type[h], doc.type[t])
            pool = [q for q in rels if q != r and q not in INV[r] and not doc.is_true(hn, q, tn)
                    and not any(q2 == q for q2, _ in doc.by_pair[(h, t)])]
            if diff == "easy":
                pool = [q for q in pool if sig[q][ht] == 0 and sum(sig[q].values()) >= 20]
            else:
                pool = [q for q in pool if sig[q][ht] >= 0.2 * sum(sig[q].values()) and sig[q][ht] >= 10]
            if not pool:
                return None
            q = rng.choice(sorted(pool))
            return doc.mention(h, sid), q, doc.mention(t, sid), sid
        if kind == "WRONG_DIRECTION":
            if r in SYMMETRIC or doc.is_true(tn, r, hn) or any(r2 in INV[r] for r2, _ in doc.by_pair[(h, t)]):
                return None
            same = doc.type[h] == doc.type[t]
            if (diff == "hard") != same:
                return None
            return doc.mention(t, sid), r, doc.mention(h, sid), sid
        if kind == "WRONG_ENTITY":
            others = [e for e in range(len(doc.vs)) if e not in (h, t) and doc.type[e] == doc.type[t]
                      and not doc.is_true(hn, r, doc.names[e]) and not (doc.names[e] & tn)]
            others = [e for e in others if (e in doc.in_sent[sid]) == (diff == "hard")
                      and not (doc.names[e] & DEMONYMS)]          # tính từ quốc tịch là lỗi NOT_ENTITY, không phải WRONG_ENTITY
            if not others:
                return None
            e = rng.choice(others)
            # thực thể thay thế phải KHÔNG được nhắc trong câu (dễ) — kiểm cả bằng tên, vì nhiều thực thể trùng tên
            name = doc.mention(e, sid if diff == "hard" else None)
            if not name or (diff == "easy" and name.lower() in doc.text[sid].lower()):
                return None
            return doc.mention(h, sid), r, name, sid
        if kind == "NOT_STATED":
            ev_all = {s for r2, ev in doc.by_pair[(h, t)] for s in ev} | {s for r2, ev in doc.by_pair[(t, h)] for s in ev}
            if diff == "easy":
                ss = [s for s in range(len(doc.sents)) if s != sid and h in doc.in_sent[s] and t not in doc.in_sent[s]
                      and doc.mention(t).lower() not in doc.text[s].lower()]
            else:
                if r in GEO_IMPLIED:
                    return None
                ss = [s for s in range(len(doc.sents)) if s != sid and s not in ev_all
                      and h in doc.in_sent[s] and t in doc.in_sent[s]]
            if not ss:
                return None
            s = rng.choice(ss)
            return doc.mention(h, s), r, doc.mention(t, s if diff == "hard" else None), s
        raise ValueError(kind)

    for kind in ERRORS:
        for diff in ("easy", "hard"):
            cell = f"{kind}/{diff}"
            order = cands[:]
            rng.shuffle(order)
            for di, h, r, t, sid in order:
                if stats[cell] >= args.per_cell:
                    break
                doc = docs[di]
                if not room(doc):
                    continue
                out = neg(kind, diff, di, h, r, t, sid)
                if out is None:
                    continue
                head, rel, tail, s = out
                if not head or not tail or head.lower() == tail.lower():
                    continue
                take(item(doc, di, head, rel, tail, s, rels, kind, diff, [doc.title, h, r, t], LABEL_OF[kind]), cell)

    rng.shuffle(items)
    for i, it in enumerate(items):
        it["id"] = f"x-{i:03d}"
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "construction.jsonl", items)
    summary = {"build_version": BUILD_VERSION, "source": str(re_path.relative_to(DATA.parent)),
               "checked_against": str(re2_path.relative_to(DATA.parent)) if re2 else None, "seed": args.seed,
               "docs": len(docs), "positive_candidates": len(cands), "cells": dict(sorted(stats.items())),
               "n": len(items), "per_doc_cap": args.per_doc}
    write_json(out / "stats.json", summary)
    write_audit(items, out, args.audit_n, args.seed, rels)
    print(summary)
    return summary


AUDIT_HEADERS = ["id", "doan_van", "dau", "quan_he", "duoi", "dinh_nghia_quan_he", "bang_chung", "nhan", "loai_loi", "ghi_chu"]


def write_audit(items, out, n, seed, rels):
    """Bảng kiểm tra nhãn dựng: n mục phân tầng theo ô (loại lỗi × mức khó), KHÔNG hiện nhãn dựng (gán mù)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.worksheet.datavalidation import DataValidation

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _guides import CONS_GUIDE, CONS_REASON_CODES

    path = out / "label" / "audit.xlsx"
    if path.exists():
        print(f"(giữ nguyên {path}: đã có, có thể đã gán)")
        return
    rng = random.Random(seed + 1)
    cells = defaultdict(list)
    for it in items:
        cells[f'{it["ctrl"]}/{it["difficulty"]}'].append(it)
    per = max(1, n // len(cells))
    pick = []
    for k in sorted(cells):
        pick += rng.sample(cells[k], min(per, len(cells[k])))
    rest = [it for it in items if it not in pick]
    pick += rng.sample(rest, max(0, min(n - len(pick), len(rest))))
    rng.shuffle(pick)
    wb = Workbook()
    ws = wb.active
    ws.title = "label"
    ws.append(AUDIT_HEADERS)
    for c in ws[1]:
        c.font = Font(bold=True)
    for it in pick:
        w, ev = it["write"], it["evidence"][0]
        ws.append([it["id"], it["qid"], w["head"], f'{w["relation"]} {w["relation_name"]}', w["tail"],
                   relation_definition(w["relation"]), f'[{ev["title"]} #{ev["sid"]}] {ev["text"]}', None, None, None])
    for col, wd in zip("ABCDEFGHIJ", (8, 24, 22, 22, 22, 40, 70, 13, 17, 25)):
        ws.column_dimensions[col].width = wd
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    dv = DataValidation(type="list", formula1='"SUPPORTED,UNSUPPORTED,WRONG"', allow_blank=True)
    dv2 = DataValidation(type="list", formula1='"' + ",".join(CONS_REASON_CODES) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    ws.add_data_validation(dv2)
    dv.add(f"H2:H{len(pick) + 1}")
    dv2.add(f"I2:I{len(pick) + 1}")
    g = wb.create_sheet("huong_dan")
    for line in ["Bảng KIỂM TRA nhãn dựng tự động của bộ Re-DocRED có kiểm soát. Gán như bảng Construction (cùng hướng dẫn"
                 " dưới đây); mỗi dòng chỉ có MỘT câu bằng chứng, không có câu hỏi.",
                 "Không mở construction.jsonl trước khi gán xong (file đó chứa nhãn dựng).", ""] + CONS_GUIDE:
        g.append([line])
    g.column_dimensions["A"].width = 140
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    print(f"→ {path} ({len(pick)} dòng, {per}/ô)")


def audit_score(args):
    """So nhãn kiểm tra (người) với nhãn dựng: tỉ lệ nhãn dựng sai, theo ô."""
    from openpyxl import load_workbook
    out = Path(args.out)
    items = {it["id"]: it for it in read_jsonl(out / "construction.jsonl")}
    ws = load_workbook(out / "label" / "audit.xlsx")["label"]
    head = [c.value for c in ws[1]]
    rows = [dict(zip(head, [c.value for c in r])) for r in ws.iter_rows(min_row=2)]
    rows = [r for r in rows if r.get("nhan")]
    by = defaultdict(lambda: [0, 0])
    disagree = []
    for r in rows:
        it = items[r["id"]]
        cell = f'{it["ctrl"]}/{it["difficulty"]}'
        human = str(r["nhan"]).strip().upper()
        ok = (human == "SUPPORTED") == (it["gold_label"] == "SUPPORTED")       # đồng ý ở mức cổng (ACCEPT/REJECT)
        by[cell][0] += ok
        by[cell][1] += 1
        if not ok:
            disagree.append({"id": r["id"], "cell": cell, "built": it["gold_label"], "human": human, "note": r.get("ghi_chu")})
    from dcg.stats import wilson
    tot_ok, tot = sum(v[0] for v in by.values()), sum(v[1] for v in by.values())
    rep = {"labeled": tot, "agree_gate_level": tot_ok, "label_error_rate": round(1 - tot_ok / tot, 3) if tot else None,
           "agree_ci95": wilson(tot_ok, tot) if tot else None,
           "by_cell": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by.items())}, "disagreements": disagree}
    write_json(out / "label" / "audit_report.json", rep)
    print(rep)
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["build", "audit-score"])
    ap.add_argument("--split", choices=sorted(SRC), default="test")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--pos", type=int, default=100, help="số mục dương")
    ap.add_argument("--per-cell", type=int, default=25, help="số mục âm mỗi ô (loại lỗi × mức khó)")
    ap.add_argument("--per-doc", type=int, default=3, help="tối đa số mục mỗi văn bản (các mục gần độc lập)")
    ap.add_argument("--audit-n", type=int, default=50)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)
    return build(args) if args.cmd == "build" else audit_score(args)


if __name__ == "__main__":
    main()
