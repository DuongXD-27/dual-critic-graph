"""Báo cáo so sánh nhãn NGƯỜI (mẫu κ Traversal) với quy tắc gán nhãn tự động và các critic đã chạy.

  python scripts/kappa_report.py                              # benchmark lượt thử nghiệm (data/benchmarks)
  python scripts/kappa_report.py --bench data/benchmarks/main # benchmark lượt chạy chính (tập kiểm tra)

Đọc: <bench>/label/traversal_kappa_sample.xlsx (nhãn + ghi chú; chạy build_benchmarks.py import trước),
     <bench>/label/traversal_kappa_sample_ids.json (tầng lấy mẫu), <bench>/traversal.jsonl,
     <bench>/eval/<tên>/traversal_pred.jsonl (mọi critic đã chạy), <bench>/label/traversal_retest_human.json (nếu có).
Ghi: <bench>/eval/kappa_report.md và kappa_report.json.

Báo cáo gồm (vì sao: mẫu nhỏ, các dòng cùng câu hỏi không độc lập, mẫu bốc phân tầng theo chính nhãn quy tắc):
  - κ Cohen kèm khoảng tin cậy 95% bootstrap THEO CÂU HỎI; AC1 của Gwet, PABAK, đồng thuận riêng từng nhãn;
  - độ chính xác của quy tắc ở TỪNG tầng (người đồng ý bao nhiêu khi quy tắc nói ACCEPT / REJECT / STOP) + khoảng Wilson;
  - độ khớp trên TOÀN BỘ benchmark: trực tiếp từ phần mẫu ngẫu nhiên, và ước lượng có trọng số từ phần phân tầng;
  - McNemar chính xác giữa các critic (đúng/sai so với người), riêng cho các bước người coi là sai;
  - κ giữa hai lần gán của cùng một người (độ ổn định), nếu đã gán lại.
Dòng có ghi chú chứa "cần đáp án" / "nhờ đáp án" được tính thêm một lần ở cột "bỏ dòng cần đáp án".
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_benchmarks import TRAV_LABELS, read_sheet  # noqa: E402
from dcg.common import DATA, read_json, read_jsonl, write_json  # noqa: E402
from dcg.evaluate import cohen_kappa  # noqa: E402
from dcg.stats import (agreement, cluster_bootstrap, mcnemar_exact, per_stratum_precision,  # noqa: E402
                       weighted_agreement, wilson)

NEEDS_ANSWER = ("cần đáp án", "nhờ đáp án")


def go(x):
    return "GO" if x == "ACCEPT" else "NO"


def scores(human, pred, ids, qid):
    a, p = [human[i] for i in ids], [pred[i] for i in ids]
    if not ids:
        return None
    k, acc = cohen_kappa(a, p)
    rows = [{"qid": qid[i], "h": human[i], "p": pred[i]} for i in ids]
    return {"n": len(ids), "kappa": k, "accuracy": acc,
            "kappa_ci95_by_question": cluster_bootstrap(
                rows, lambda rs: cohen_kappa([r["h"] for r in rs], [r["p"] for r in rs])[0]),
            "kappa_go_vs_no": cohen_kappa([go(x) for x in a], [go(x) for x in p])[0],
            "agreement": agreement(a, p, TRAV_LABELS),
            "confusion": dict(sorted(Counter(f"nguoi={x} / {y}" for x, y in zip(a, p)).items()))}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", default=str(DATA / "benchmarks"))
    args = ap.parse_args(argv)
    bench = Path(args.bench)
    sheet = read_sheet(bench / "label" / "traversal_kappa_sample.xlsx", "nhan")
    human = {i: h["label"] for i, h in sheet.items() if h["label"] in TRAV_LABELS}
    notes = {i: (h["note"] or "") for i, h in sheet.items()}
    items = {it["id"]: it for it in read_jsonl(bench / "traversal.jsonl")}
    ids = [i for i in human if i in items]
    qid = {i: items[i]["qid"] for i in ids}
    needs = {i for i in ids if any(k in notes[i].lower() for k in NEEDS_ANSWER)}
    ids_clean = [i for i in ids if i not in needs]
    sample_meta = read_json(bench / "label" / "traversal_kappa_sample_ids.json")
    strata = sample_meta.get("strata", {}) if isinstance(sample_meta, dict) else {}

    sources = {"quy tắc (nhãn tự động)": {i: items[i]["gold"] for i in ids}}
    critics = {}
    for d in sorted((bench / "eval").glob("*/traversal_pred.jsonl")):
        pred = {r["id"]: r for r in read_jsonl(d)}
        if all(i in pred for i in ids):
            critics[d.parent.name] = pred
            sources[f"critic {d.parent.name}"] = {i: pred[i]["pred"] for i in ids}

    report = {"n_labeled": len(ids), "n_needs_answer": len(needs), "human_labels": dict(Counter(human[i] for i in ids)),
              "n_questions": len(set(qid.values())),
              "vs_human": {name: {"all": scores(human, p, ids, qid), "without_needs_answer": scores(human, p, ids_clean, qid)}
                           for name, p in sources.items()}}

    # ---- quy tắc: theo tầng, toàn bộ benchmark
    rule = sources["quy tắc (nhãn tự động)"]
    if strata:
        at_sampling = sample_meta.get("rule_labels_at_sampling", {})
        rows = [{"id": i, "human": human[i], "rule": rule[i], "stratum": strata.get(i)} for i in ids if strata.get(i)]
        strat_rows = [r for r in rows if r["stratum"] != "random"]
        rand_rows = [r for r in rows if r["stratum"] == "random"]
        changed = sum(at_sampling.get(r["id"]) != r["rule"] for r in rows)
        report["rule_by_stratum"] = per_stratum_precision(
            [{**r, "stratum": at_sampling.get(r["id"], r["rule"])} for r in strat_rows], "human", "stratum")
        report["rule_on_random_part"] = {
            "n": len(rand_rows), "agree": sum(r["human"] == r["rule"] for r in rand_rows),
            "ci95": wilson(sum(r["human"] == r["rule"] for r in rand_rows), len(rand_rows)),
            "agreement": agreement([r["human"] for r in rand_rows], [r["rule"] for r in rand_rows], TRAV_LABELS)}
        sizes = {k: v for k, v in sample_meta.get("stratum_sizes", {}).items() if k != "random"}
        report["rule_population_weighted"] = weighted_agreement(
            [{**r, "stratum": at_sampling.get(r["id"], r["rule"])} for r in strat_rows], "human", "rule", "stratum",
            sizes, TRAV_LABELS)
        report["rule_label_changed_since_sampling"] = changed

    # ---- McNemar giữa các critic
    pairs = {}
    names = list(critics)
    for x in range(len(names)):
        for y in range(x + 1, len(names)):
            a, b = critics[names[x]], critics[names[y]]
            ca = [a[i]["pred"] == human[i] for i in ids]
            cb = [b[i]["pred"] == human[i] for i in ids]
            bad = [i for i in ids if human[i] == "REJECT"]
            ka = [a[i]["pred"] != "ACCEPT" for i in bad]
            kb = [b[i]["pred"] != "ACCEPT" for i in bad]
            pairs[f"{names[x]} vs {names[y]}"] = {
                "accuracy": [round(sum(ca) / len(ids), 3), round(sum(cb) / len(ids), 3)],
                "discordant": [sum(p and not q for p, q in zip(ca, cb)), sum(q and not p for p, q in zip(ca, cb))],
                "mcnemar_p": mcnemar_exact(sum(p and not q for p, q in zip(ca, cb)), sum(q and not p for p, q in zip(ca, cb))),
                "bad_steps_caught": [sum(ka), sum(kb), len(bad)],
                "bad_steps_mcnemar_p": mcnemar_exact(sum(p and not q for p, q in zip(ka, kb)),
                                                     sum(q and not p for p, q in zip(ka, kb)))}
    report["critic_pairs"] = pairs

    # ---- độ ổn định của người gán (gán lại)
    rpath = bench / "label" / "traversal_retest_human.json"
    if rpath.exists():
        re_ = read_json(rpath)
        both = [i for i in re_ if i in human]
        report["intra_rater"] = {"n": len(both),
                                 "agreement": agreement([human[i] for i in both], [re_[i] for i in both], TRAV_LABELS)}

    md = ["# So sánh nhãn người với quy tắc và critic (mẫu κ Traversal)", "",
          f"Đã gán: {len(ids)} dòng từ {report['n_questions']} câu hỏi; nhãn người: {report['human_labels']}; "
          f"dòng cần đáp án: {len(needs)}.", "",
          "| Nguồn | n | κ (3 lớp) | KTC95 κ (theo câu hỏi) | đồng ý | AC1 | PABAK | κ (đi / không đi) | κ bỏ dòng cần đáp án |",
          "|---|---|---|---|---|---|---|---|---|"]
    for name, s in report["vs_human"].items():
        a, c = s["all"], s["without_needs_answer"]
        ag = a["agreement"]
        md.append(f"| {name} | {a['n']} | {a['kappa']} | {a['kappa_ci95_by_question']} | {a['accuracy']} | "
                  f"{ag['gwet_ac1']} | {ag['pabak']} | {a['kappa_go_vs_no']} | {c['kappa'] if c else '-'} |")
    if strata:
        md += ["", "## Quy tắc theo từng tầng lấy mẫu", "",
               "| Quy tắc nói | người đồng ý | KTC95 (Wilson) |", "|---|---|---|"]
        for k, v in report["rule_by_stratum"].items():
            md.append(f"| {k} | {v['agree']}/{v['n']} ({v['precision']}) | {v['ci95']} |")
        r = report["rule_on_random_part"]
        md += ["", f"Phần ngẫu nhiên ({r['n']} dòng): đồng ý {r['agree']}/{r['n']}, KTC95 {r['ci95']}.",
               f"Ước lượng có trọng số cho toàn bộ benchmark (từ phần phân tầng): {report['rule_population_weighted']}."]
    if pairs:
        md += ["", "## So sánh các critic (McNemar chính xác, so với nhãn người)", ""]
        for k, v in pairs.items():
            md.append(f"- **{k}**: accuracy {v['accuracy']}, cặp lệch {v['discordant']}, p = {v['mcnemar_p']}; "
                      f"bước sai bắt được {v['bad_steps_caught']}, p = {v['bad_steps_mcnemar_p']}")
    if "intra_rater" in report:
        ir = report["intra_rater"]
        md += ["", f"## Độ ổn định của người gán: {ir['n']} dòng gán lại, κ = {ir['agreement']['kappa']}, "
                   f"đồng ý {ir['agreement']['observed']}"]
    md += ["", "## Ma trận nhầm lẫn", ""]
    for name, s in report["vs_human"].items():
        md.append(f"- **{name}**: " + "; ".join(f"{k}: {v}" for k, v in s["all"]["confusion"].items()))

    cols = list(sources)
    md += ["", "## Các dòng có ít nhất một nguồn lệch nhãn người", "",
           "| id | câu hỏi | cạnh ứng viên | người | " + " | ".join(cols) + " | lý do quy tắc | ghi chú |",
           "|" + "---|" * (6 + len(cols))]
    rows = []
    for i in ids:
        preds = {c: sources[c][i] for c in cols}
        if all(p == human[i] for p in preds.values()):
            continue
        it, a = items[i], items[i]["action"]
        edge = f"{a['from']} —{a['relation_name']}→ {a['to']}" if a.get("direction") == "forward" \
            else f"{a['to']} —{a['relation_name']}→ {a['from']}"
        row = {"id": i, "question": it["question"], "edge": edge, "human": human[i], **preds,
               "rule_why": it["rule_detail"].get("why"), "note": notes[i],
               "critic_reasons": {c: critics[c][i].get("reason", "") for c in critics}}
        rows.append(row)
        cell = lambda s: str(s).replace("|", "/").replace("\n", " ")  # noqa: E731
        md.append(f"| {i} | {cell(it['question'][:80])} | {cell(edge)} | **{human[i]}** | "
                  + " | ".join(("" if preds[c] == human[i] else "≠ ") + preds[c] for c in cols)
                  + f" | {row['rule_why']} | {cell(notes[i])} |")
    report["disagreements"] = rows
    out = bench / "eval"
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "kappa_report.json", report)
    (out / "kappa_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    for name, s in report["vs_human"].items():
        a = s["all"]
        print(f"{name:40s} κ={a['kappa']} KTC95={a['kappa_ci95_by_question']} đồng ý={a['accuracy']} "
              f"AC1={a['agreement']['gwet_ac1']}")
    for k, v in pairs.items():
        print(f"{k}: McNemar p={v['mcnemar_p']}; bước sai bắt được {v['bad_steps_caught']} p={v['bad_steps_mcnemar_p']}")
    print(f"{len(rows)} dòng lệch -> {out / 'kappa_report.md'}")
    return report


if __name__ == "__main__":
    main()
