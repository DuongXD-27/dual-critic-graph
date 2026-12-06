"""Đối chiếu kết quả với các dự đoán ĐẶT TRƯỚC (data/manual/predictions.json).

Vì sao có file này: mọi thí nghiệm phải có cơ sở để tin trước khi chạy, và kết quả được đọc so với điều đã dự đoán,
không phải đọc xong rồi mới giải thích. Các dự đoán (kèm lý do) được viết và commit TRƯỚC khi có nhãn tay của tập kiểm
tra, trước khi chạy critic LLM trên lượt chạy chính / bộ Re-DocRED, và trước khi chạy rollout. Script này chỉ tính và
báo ĐẠT / KHÔNG ĐẠT / CHƯA ĐỦ DỮ LIỆU cho từng dự đoán; nó không được sửa ngưỡng.

  python scripts/check_predictions.py                 # in bảng, ghi data/benchmarks/main/eval/predictions_check.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dcg.common import DATA, kappa_ids, read_json, read_jsonl, write_json  # noqa: E402
from dcg.stats import agreement, cluster_bootstrap, mcnemar_exact, wilson  # noqa: E402

PRED = DATA / "manual" / "predictions.json"
MAIN = DATA / "benchmarks" / "main"
REDO = DATA / "benchmarks" / "redocred"
TRAV = ("ACCEPT", "REJECT", "STOP")
NA = "CHƯA ĐỦ DỮ LIỆU"


def jl(path):
    return {r["id"]: r for r in read_jsonl(path)} if path.exists() else {}


def critic_dir(bench, kind):
    """eval/rule, eval/schema, hoặc thư mục critic LLM đầu tiên (tên bắt đầu bằng 'llm')."""
    if kind != "llm":
        d = bench / "eval" / kind
        return d if d.exists() else None
    ds = sorted(d for d in (bench / "eval").glob("llm*") if d.is_dir()) if (bench / "eval").exists() else []
    return ds[0] if ds else None


def preds(bench, kind, what):
    d = critic_dir(bench, kind)
    return {i: r["pred"] for i, r in jl(d / f"{what}_pred.jsonl").items()} if d else {}


def permutation_greater(a, b, n=10000, seed=0):
    """p một phía cho mean(a) > mean(b)."""
    if not a or not b:
        return None
    obs = sum(a) / len(a) - sum(b) / len(b)
    pool, k = a + b, len(a)
    rng = random.Random(seed)
    hit = 0
    for _ in range(n):
        rng.shuffle(pool)
        if sum(pool[:k]) / k - sum(pool[k:]) / (len(pool) - k) >= obs - 1e-12:
            hit += 1
    return round(obs, 3), round((hit + 1) / (n + 1), 4)


def human_trav():
    p = MAIN / "label" / "traversal_human.json"
    return read_json(p) if p.exists() else {}


def sample_ids():
    return kappa_ids(read_json(MAIN / "label" / "traversal_kappa_sample_ids.json"))


def outcome():
    p = MAIN / "outcome" / "outcome_labels.json"
    return read_json(p) if p.exists() else {}


# ------------------------------------------------------------------ từng dự đoán
def p1(items):
    out, ids = outcome(), sample_ids()
    adv = {lab: [out[i]["advantage"] for i in ids if i in out and items[i]["gold"] == lab] for lab in TRAV}
    if len(adv["ACCEPT"]) < 10 or len(adv["REJECT"]) < 10:
        return NA, {"n": {k: len(v) for k, v in adv.items()}}
    diff, p = permutation_greater(adv["ACCEPT"], adv["REJECT"])
    return ("ĐẠT" if p < 0.05 else "KHÔNG ĐẠT"), {"mean_adv_accept_minus_reject": diff, "p": p,
                                                  "n": {k: len(v) for k, v in adv.items()}}


def p1b(items):
    out, ids = outcome(), sample_ids()
    a = [out[i]["q_stop"] for i in ids if i in out and items[i]["gold"] == "STOP"]
    b = [out[i]["q_stop"] for i in ids if i in out and items[i]["gold"] != "STOP"]
    if len(a) < 5 or len(b) < 10:
        return NA, {"n_stop": len(a), "n_other": len(b)}
    diff, p = permutation_greater(a, b)
    return ("ĐẠT" if p < 0.05 else "KHÔNG ĐẠT"), {"mean_qstop_stop_minus_other": diff, "p": p, "n_stop": len(a)}


def p2(items):
    h = human_trav()
    ids = [i for i in sample_ids() if i in h]
    if len(ids) < 90:
        return NA, {"labeled": len(ids)}
    rows = [{"qid": items[i]["qid"], "a": h[i], "b": items[i]["gold"]} for i in ids]
    k = cluster_bootstrap(rows, lambda rs: agreement([r["a"] for r in rs], [r["b"] for r in rs], TRAV)["kappa"])
    return ("ĐẠT" if k[1] >= 0.6 else "KHÔNG ĐẠT"), {"kappa_ci95": k, "n": len(ids)}


def p2b(items):
    h, rp = human_trav(), MAIN / "label" / "traversal_retest_human.json"
    r = read_json(rp) if rp.exists() else {}
    both = [i for i in r if i in h]
    if len(both) < 25:
        return NA, {"retest_labeled": len(both)}
    k = agreement([h[i] for i in both], [r[i] for i in both], TRAV)["kappa"]
    return ("ĐẠT" if k is not None and k >= 0.8 else "KHÔNG ĐẠT"), {"kappa": k, "n": len(both)}


def block_rates(pred, h, ids):
    """Tỉ lệ chặn (dự đoán khác ACCEPT) trên tình huống người gán REJECT và người gán ACCEPT."""
    rej = [i for i in ids if h[i] == "REJECT" and i in pred]
    acc = [i for i in ids if h[i] == "ACCEPT" and i in pred]
    br = sum(pred[i] != "ACCEPT" for i in rej)
    ba = sum(pred[i] != "ACCEPT" for i in acc)
    return {"blocks_human_reject": f"{br}/{len(rej)}", "rate_reject": round(br / len(rej), 3) if rej else None,
            "ci_reject": wilson(br, len(rej)), "blocks_human_accept": f"{ba}/{len(acc)}",
            "rate_accept": round(ba / len(acc), 3) if acc else None, "ci_accept": wilson(ba, len(acc))}


def p3(items):
    h, pr = human_trav(), preds(MAIN, "rule", "traversal")
    ids = [i for i in sample_ids() if i in h and i in pr]
    if len(ids) < 90:
        return NA, {"labeled_and_predicted": len(ids)}
    b = block_rates(pr, h, ids)
    ok = b["rate_reject"] >= 0.6 and b["rate_accept"] >= 0.5
    return ("ĐẠT" if ok else "KHÔNG ĐẠT"), b


def macro_f1(gold, pred, labels=TRAV):
    from dcg.evaluate import macro_f1 as mf
    return mf(gold, pred, labels)


def p4(items):
    h, pl, pr = human_trav(), preds(MAIN, "llm", "traversal"), preds(MAIN, "rule", "traversal")
    ids = [i for i in sample_ids() if i in h and i in pl and i in pr]
    if len(ids) < 90:
        return NA, {"labeled_and_predicted": len(ids), "llm_dir": str(critic_dir(MAIN, "llm"))}
    bl, br = block_rates(pl, h, ids), block_rates(pr, h, ids)
    fl = macro_f1([h[i] for i in ids], [pl[i] for i in ids])
    fr = macro_f1([h[i] for i in ids], [pr[i] for i in ids])
    b = sum(pl[i] == h[i] and pr[i] != h[i] for i in ids)
    c = sum(pl[i] != h[i] and pr[i] == h[i] for i in ids)
    ok = bl["rate_accept"] < br["rate_accept"] and fl > fr
    return ("ĐẠT" if ok else "KHÔNG ĐẠT"), {"llm": bl, "rule": br, "macro_f1_llm": round(fl, 3),
                                             "macro_f1_rule": round(fr, 3), "mcnemar_p": mcnemar_exact(b, c)}


def p4c(items):
    pl, pr = preds(MAIN, "llm", "traversal"), preds(MAIN, "rule", "traversal")
    good = [i for i, it in items.items() if it["agent_chose"] and it["gold"] == "ACCEPT" and i in pl and i in pr]
    if len(good) < 50:
        return NA, {"chosen_accept_predicted": len(good)}
    kl, kr = sum(pl[i] != "ACCEPT" for i in good), sum(pr[i] != "ACCEPT" for i in good)
    cl, cr = wilson(kl, len(good)), wilson(kr, len(good))
    return ("ĐẠT" if cl[1] < cr[0] else "KHÔNG ĐẠT"), {"llm": f"{kl}/{len(good)} {cl}", "rule": f"{kr}/{len(good)} {cr}"}


def p5(_items):
    gold = jl(REDO / "construction.jsonl")
    pl, ps = preds(REDO, "llm", "construction"), preds(REDO, "schema", "construction")
    if len(pl) < 290:
        return NA, {"llm_predicted": len(pl)}
    cell = defaultdict(lambda: [0, 0])
    for i, g in gold.items():
        if i in pl:
            c = f'{g["ctrl"]}/{g["difficulty"]}'
            cell[c][0] += pl[i] == g["gold"]
            cell[c][1] += 1
    pos = cell["SUPPORTED/-"][0]
    a = 70 <= pos <= 97
    need = ["WRONG_RELATION/easy", "WRONG_RELATION/hard", "WRONG_DIRECTION/easy", "WRONG_DIRECTION/hard",
            "WRONG_ENTITY/hard"]
    b = all(cell[k][0] >= 13 for k in need)
    neg = {k: v[0] / v[1] for k, v in cell.items() if k != "SUPPORTED/-" and v[1]}
    c = neg.get("NOT_STATED/hard", 1) <= min(neg.values())
    both = [i for i in gold if i in pl and i in ps]
    bb = sum(pl[i] == gold[i]["gold"] and ps[i] != gold[i]["gold"] for i in both)
    cc = sum(pl[i] != gold[i]["gold"] and ps[i] == gold[i]["gold"] for i in both)
    p = mcnemar_exact(bb, cc)
    d = bb > cc and p < 0.05
    return ("ĐẠT" if a and b and c and d else "KHÔNG ĐẠT"), {
        "a_positives_accepted": pos, "a": a, "b": b, "c": c, "d": d, "mcnemar": [bb, cc, p],
        "by_cell": {k: f"{v[0]}/{v[1]}" for k, v in sorted(cell.items())}}


def p6(_items):
    cons = [c for c in read_jsonl(MAIN / "construction.jsonl") if not c.get("already_in_graph")]
    lab = [c for c in cons if c.get("gold_label")]
    pl = preds(MAIN, "llm", "construction")
    if len(lab) < 30 or not pl:
        return NA, {"labeled": len(lab), "llm_predicted": len(pl)}
    base = sum(c["gold_label"] == "SUPPORTED" for c in lab)
    acc = [c for c in lab if pl.get(c["id"]) == "ACCEPT"]
    s = sum(c["gold_label"] == "SUPPORTED" for c in acc)
    r0, r1 = base / len(lab), (s / len(acc) if acc else 0)
    return ("ĐẠT" if r1 > r0 else "KHÔNG ĐẠT"), {"no_gate": f"{base}/{len(lab)} {wilson(base, len(lab))}",
                                                 "llm_gate": f"{s}/{len(acc)} {wilson(s, len(acc)) if acc else None}"}


def p7(items):
    """Δ = Σ_{bước agent đã đi bị chặn} (q_dừng − q_đi) / số câu hỏi; KTC95 bootstrap theo câu hỏi."""
    out = outcome()
    chosen = [i for i, it in items.items() if it["agent_chose"] and i in out]
    if len(chosen) < 140:
        return NA, {"chosen_with_rollouts": len(chosen)}
    qids = sorted({it["qid"] for it in items.values()})
    res = {}
    for kind in ("rule", "llm"):
        pr = preds(MAIN, kind, "traversal")
        if not all(i in pr for i in chosen):
            return NA, {f"{kind}_missing": sum(i not in pr for i in chosen)}
        per_q = defaultdict(float)
        for i in chosen:
            if pr[i] != "ACCEPT":
                per_q[items[i]["qid"]] += out[i]["q_stop"] - out[i]["q_follow"]
        rows = [{"qid": q, "d": per_q.get(q, 0.0)} for q in qids]
        res[kind] = cluster_bootstrap(rows, lambda rs: sum(r["d"] for r in rs) / len(rs))
    ok = res["rule"][0] < 0 and res["llm"][0] > res["rule"][0]
    return ("ĐẠT" if ok else "KHÔNG ĐẠT"), {"delta_accuracy_ci95": res}


def p8(_items):
    p = REDO / "label" / "audit_report.json"
    if not p.exists():
        return NA, {}
    r = read_json(p)
    if r["labeled"] < 45:
        return NA, {"labeled": r["labeled"]}
    lost = defaultdict(int)
    for d in r["disagreements"]:
        lost[d["cell"]] += 1
    a = r["agree_gate_level"] >= 45
    b = (not lost) or lost.get("NOT_STATED/hard", 0) == max(lost.values())
    return ("ĐẠT" if a and b else "KHÔNG ĐẠT"), {"agree": f'{r["agree_gate_level"]}/{r["labeled"]}',
                                                 "disagree_by_cell": dict(lost)}


CHECKS = {"p1_advantage_accept_vs_reject": p1, "p1b_stop_qstop": p1b, "p2_kappa_lb": p2, "p2b_intra": p2b,
          "p3_rule_critic": p3, "p4_llm_vs_rule_human": p4, "p4c_chosen": p4c, "p5_redocred_llm": p5,
          "p6_write_precision": p6, "p7_effect": p7, "p8_audit": p8}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(MAIN / "eval" / "predictions_check.json"))
    args = ap.parse_args(argv)
    raw = PRED.read_bytes()
    spec = json.loads(raw)
    items = {it["id"]: it for it in read_jsonl(MAIN / "traversal.jsonl")}
    rep = {"predictions_version": spec["version"], "predictions_sha1": hashlib.sha1(raw).hexdigest()[:12], "results": []}
    print(f"Dự đoán đặt trước: {spec['version']} (sha1 {rep['predictions_sha1']})\n")
    for p in spec["predictions"]:
        status, detail = CHECKS[p["metric"]](items)
        rep["results"].append({"id": p["id"], "status": status, "detail": detail})
        print(f"{p['id']:4s} {status:16s} {p['about']}")
        if status != NA:
            print(f"       {json.dumps(detail, ensure_ascii=False)[:300]}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    write_json(Path(args.out), rep)
    return rep


if __name__ == "__main__":
    main()
