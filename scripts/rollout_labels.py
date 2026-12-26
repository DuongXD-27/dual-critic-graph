"""Nhãn Traversal theo KẾT QUẢ (rollout) — nguồn nhãn thứ ba, không do tác giả viết luật hay gán tay.

Vì sao cần: nhãn quy tắc và nhãn tay của Traversal đều do một người (tác giả) làm. Nhãn theo kết quả hỏi một câu khác,
khách quan hơn: "nếu ép agent đi bước này rồi để nó tự đi tiếp, nó có trả lời đúng không?" (cách làm của Math-Shepherd
cho từng bước suy luận). Không ai phán bước đó đúng hay sai; chỉ đo kết cục.

Cách làm, với mỗi tình huống (trạng thái s, cạnh ứng viên e):
  1. Dựng lại trạng thái s: chạy lại đúng các lần gọi công cụ của agent trong episodes.jsonl tới lúc agent đứng ở s
     (đồ thị: graph_after.json của lượt chạy; kiểm tra nút hiện tại khớp, không khớp thì bỏ và đếm).
  2. FOLLOW: ép agent đi theo e, rồi để agent (cùng mô hình, không critic) đi tiếp tới khi trả lời. Lặp K lần (nhiệt độ T).
  3. STOP: ép agent dừng và trả lời ngay ở s. Lặp K lần. (Tính một lần cho mỗi trạng thái.)
  4. q_follow, q_stop = tỉ lệ rollout trả lời đúng (F1 ≥ 0,5 với đáp án vàng).
Nhãn theo kết quả (luật chốt TRƯỚC khi chạy, không chỉnh sau khi thấy số):
  STOP   nếu q_stop ≥ 0,75 và q_follow ≤ q_stop       (dừng ở đây đã đủ trả lời đúng)
  ACCEPT nếu q_follow > q_stop                         (đi bước này làm tăng khả năng trả lời đúng)
  REJECT còn lại                                       (đi bước này không giúp gì so với dừng)
Giới hạn (ghi trong báo cáo): rollout đo "có ích cho CHÍNH agent này", không phải "đúng về logic"; agent có thể đúng nhờ
may mắn hoặc kiến thức sẵn có của mô hình; K nhỏ nên q có sai số lớn; đồ thị dùng là đồ thị CUỐI lượt chạy.

  python scripts/rollout_labels.py run    --bench data/benchmarks/main --k 4      # cần khoá; mặc định: mẫu κ (100 dòng)
  python scripts/rollout_labels.py report --bench data/benchmarks/main            # so với nhãn quy tắc / người / critic
  python scripts/rollout_labels.py check  --bench data/benchmarks/main            # không cần khoá: chỉ kiểm tra dựng lại
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dcg.agent import Episode  # noqa: E402
from dcg.common import DATA, kappa_ids, load_relations, read_json, read_jsonl, write_json  # noqa: E402
from dcg.gates import AcceptAllGates  # noqa: E402
from dcg.graph import KG  # noqa: E402
from dcg.metrics import f1  # noqa: E402
from dcg.stats import agreement, cluster_bootstrap, wilson  # noqa: E402

RULE_VERSION = "outcome-rule-2026-12"
SUCCESS_F1 = 0.5
STOP_Q = 0.75
STOP_PROMPT = ("Stop exploring now. Call the answer tool with a short answer, using only what you have seen so far.")
LABELS = ("ACCEPT", "REJECT", "STOP")


def outcome_label(q_follow: float, q_stop: float) -> str:
    if q_stop >= STOP_Q and q_follow <= q_stop:
        return "STOP"
    if q_follow > q_stop:
        return "ACCEPT"
    return "REJECT"


def state_index(item_id: str) -> int:
    return int(item_id.split("-")[2])


class Setup:
    def __init__(self, bench: Path, runs_root: Path, shared: Path | None):
        self.bench = bench
        self.items = {it["id"]: it for it in read_jsonl(bench / "traversal.jsonl")}
        run_ids = {it["run_id"] for it in self.items.values()}
        assert len(run_ids) == 1, run_ids
        self.run_id = run_ids.pop()
        run_dir = runs_root / self.run_id
        run = read_json(run_dir / "run.json")
        shared = shared or (DATA.parent / run["graph"].replace("\\", "/")).parent   # run.json ghi trên Windows dùng "\\"
        self.questions = {q["_id"]: q for q in read_json(shared / "questions.json")}
        self.corpus = read_json(shared / "corpus.json")
        self.graph_json = read_json(run_dir / "graph_after.json")
        self.episodes = {e["episode_id"].split(":")[0]: e for e in read_jsonl(run_dir / "episodes.jsonl")
                         if e["episode_id"].endswith(":main")}
        self.rels = load_relations()

    def prefix(self, item):
        """Các sự kiện (pha trả lời) từ đầu lượt tới lúc agent tới trạng thái của item (lần start/follow thành công thứ j)."""
        ep = self.episodes[item["qid"]]
        j, k = state_index(item["id"]), -1
        out = []
        for e in ep["events"]:
            if e["phase"] != "answer":
                continue
            out.append(e)
            res = e.get("result")
            if e["tool"] in ("start_at", "follow_edge") and isinstance(res, dict) and "current" in res:
                k += 1
                if k == j:
                    return out, res["current"]
        return None, None

    def episode(self, item, llm):
        q = self.questions[item["qid"]]
        kg = KG.from_json(self.graph_json)       # bản riêng cho mỗi rollout: agent có thể ghi trong lúc đi tiếp
        ep = Episode(kg, q, q["question"], llm, AcceptAllGates(), self.rels, f"rollout:{self.run_id}",
                     f"{item['qid']}:rollout", paragraphs=self.corpus)
        ep.memory = False
        return ep

    def rebuild(self, item, llm):
        events, node = self.prefix(item)
        if events is None:
            return None, None, "no_prefix"
        ep = self.episode(item, llm)
        messages = ep.replay(events)
        if ep.current != node:
            return None, None, "node_mismatch"
        if ep.final_answer is not None:
            return None, None, "answered_in_prefix"
        return ep, messages, None


def rollout(setup, item, action, llm):
    ep, messages, err = setup.rebuild(item, llm)
    if err:
        return {"error": err}
    calls = sum(1 for m in messages if m["role"] == "tool")
    if action == "follow":
        res = {"content": None, "tool_calls": [{"id": "forced", "name": "follow_edge",
                                                "arguments": json.dumps({"edge_id": item["action"]["edge_id"]})}]}
        ep._call_tools(messages, res)
        if not (isinstance(ep.events[-1]["result"], dict) and "current" in ep.events[-1]["result"]):
            return {"error": "forced_follow_failed", "result": str(ep.events[-1]["result"])[:200]}
    else:
        messages.append({"role": "user", "content": STOP_PROMPT})
    ep.run(messages=messages, calls=calls + 1)
    gold = setup.questions[item["qid"]]["answer"]
    score = f1(ep.final_answer or "", gold)
    return {"answer": ep.final_answer, "f1": round(score, 3), "success": score >= SUCCESS_F1, "follows_after": ep.follows}


def select(setup, args):
    if args.ids == "kappa":
        ids = kappa_ids(read_json(setup.bench / "label" / "traversal_kappa_sample_ids.json"))
    elif args.ids == "chosen":
        ids = [i for i, it in setup.items.items() if it["agent_chose"]]
    else:
        ids = sorted(setup.items)
    return ids[: args.limit] if args.limit else ids


def cmd_check(args):
    """Không gọi LLM: dựng lại mọi trạng thái được chọn và đếm số khớp."""
    setup = Setup(Path(args.bench), Path(args.runs_root), Path(args.shared) if args.shared else None)

    class NoLLM:
        stats = {}

        def chat(self, *a, **k):
            raise RuntimeError("check không gọi LLM")

    out = Counter()
    for i in select(setup, args):
        _, _, err = setup.rebuild(setup.items[i], NoLLM())
        out[err or "ok"] += 1
    print(dict(out))
    return dict(out)


def cmd_run(args, llm_factory=None):
    setup = Setup(Path(args.bench), Path(args.runs_root), Path(args.shared) if args.shared else None)
    out_dir = setup.bench / "outcome"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "rollouts.jsonl"
    done = {(r["id"], r["action"], r["k"]) for r in read_jsonl(path)} if path.exists() else set()
    if llm_factory is None:
        from dcg.llm import LLM

        def llm_factory(k):
            return LLM(temperature=args.temperature, cache_salt=f"rollout-{k}")
    llms = [llm_factory(k) for k in range(args.k)]
    jobs = []
    seen_state = set()
    for i in select(setup, args):
        it = setup.items[i]
        st = (it["qid"], state_index(i))
        for k in range(args.k):
            if (i, "follow", k) not in done:
                jobs.append((i, "follow", k))
            if st not in seen_state and (i, "stop", k) not in done:
                jobs.append((i, "stop", k))
        seen_state.add(st)
    print(f"{len(jobs)} rollout cần chạy ({len(done)} đã có), K={args.k}, T={args.temperature}")

    def one(job):
        i, action, k = job
        it = setup.items[i]
        try:
            r = rollout(setup, it, action, llms[k])
        except Exception as e:  # noqa: BLE001 — ghi lỗi, không dừng cả lượt
            r = {"error": f"{type(e).__name__}: {e}"[:300]}
        return {"id": i, "qid": it["qid"], "state": f'{it["qid"]}#{state_index(i)}', "action": action, "k": k, **r}

    with open(path, "a", encoding="utf-8") as f, ThreadPoolExecutor(max(1, args.workers)) as ex:
        for n, r in enumerate(ex.map(one, jobs), 1):
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()
            if n % 20 == 0:
                print(f"  {n}/{len(jobs)}")
    write_json(out_dir / "run.json", {"rule_version": RULE_VERSION, "k": args.k, "temperature": args.temperature,
                                      "success_f1": SUCCESS_F1, "stop_q": STOP_Q, "ids": args.ids,
                                      "llm": llms[0].info() if hasattr(llms[0], "info") else None})
    return cmd_report(args)


def cmd_report(args):
    bench = Path(args.bench)
    rows = read_jsonl(bench / "outcome" / "rollouts.jsonl")
    items = {it["id"]: it for it in read_jsonl(bench / "traversal.jsonl")}
    ok = [r for r in rows if "error" not in r]
    errors = Counter(r["error"].split(":")[0] for r in rows if "error" in r)
    stop_q = defaultdict(list)
    fol_q = defaultdict(list)
    for r in ok:
        (stop_q[r["state"]] if r["action"] == "stop" else fol_q[r["id"]]).append(r["success"])
    labels = {}
    for i, v in fol_q.items():
        st = f'{items[i]["qid"]}#{state_index(i)}'
        if st not in stop_q:
            continue
        qf, qs = sum(v) / len(v), sum(stop_q[st]) / len(stop_q[st])
        labels[i] = {"q_follow": round(qf, 3), "q_stop": round(qs, 3), "advantage": round(qf - qs, 3),
                     "label": outcome_label(qf, qs), "k_follow": len(v), "k_stop": len(stop_q[st])}
    write_json(bench / "outcome" / "outcome_labels.json", labels)
    rep = {"rule_version": RULE_VERSION, "rollouts": len(rows), "errors": dict(errors), "items_labeled": len(labels),
           "outcome_labels": dict(Counter(v["label"] for v in labels.values()))}
    ids = sorted(labels)
    # so với nhãn quy tắc
    rule = [items[i]["gold"] for i in ids]
    out = [labels[i]["label"] for i in ids]
    rep["rule_vs_outcome"] = agreement(rule, out, LABELS)
    rows_q = [{"qid": items[i]["qid"], "a": items[i]["gold"], "b": labels[i]["label"]} for i in ids]
    rep["rule_vs_outcome_kappa_ci95_by_question"] = cluster_bootstrap(
        rows_q, lambda rs: agreement([r["a"] for r in rs], [r["b"] for r in rs], LABELS)["kappa"])
    # "đi" (ACCEPT) vs "không đi" — câu hỏi mà critic thật sự phải trả lời
    go = lambda x: "GO" if x == "ACCEPT" else "NO"  # noqa: E731
    rep["rule_vs_outcome_go_vs_no"] = agreement([go(x) for x in rule], [go(x) for x in out], ("GO", "NO"))
    # so với nhãn người (nếu đã gán)
    hp = bench / "label" / "traversal_human.json"
    if hp.exists():
        human = read_json(hp)
        both = [i for i in ids if i in human]
        if both:
            rep["human_vs_outcome"] = agreement([human[i] for i in both], [labels[i]["label"] for i in both], LABELS)
    # critic: các bước critic chặn có lợi thế âm (đi bước đó làm giảm khả năng đúng) không?
    rep["critics"] = {}
    for pred_path in sorted((bench / "eval").glob("*/traversal_pred.jsonl")):
        preds = {r["id"]: r["pred"] for r in read_jsonl(pred_path)}
        cs = [i for i in ids if i in preds]
        if not cs:
            continue
        blocked = [i for i in cs if preds[i] != "ACCEPT"]
        passed = [i for i in cs if preds[i] == "ACCEPT"]
        hurt = lambda xs: sum(labels[i]["advantage"] < 0 for i in xs)  # noqa: E731
        rep["critics"][pred_path.parent.name] = {
            "n": len(cs),
            "vs_outcome": agreement([preds[i] for i in cs], [labels[i]["label"] for i in cs], LABELS),
            "blocked_harmful": f"{hurt(blocked)}/{len(blocked)}", "passed_harmful": f"{hurt(passed)}/{len(passed)}",
            "harmful_blocked_rate_ci95": wilson(hurt(blocked), hurt(blocked) + hurt(passed))
            if hurt(blocked) + hurt(passed) else None}
    write_json(bench / "outcome" / "outcome_report.json", rep)
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return rep


def main(argv=None, llm_factory=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["run", "report", "check"])
    ap.add_argument("--bench", default=str(DATA / "benchmarks" / "main"))
    ap.add_argument("--runs-root", default=str(DATA / "runs"))
    ap.add_argument("--shared", help="thư mục có questions.json, corpus.json (mặc định: theo run.json)")
    ap.add_argument("--ids", choices=["kappa", "chosen", "all"], default="kappa",
                    help="kappa: mẫu κ (so được với nhãn người); chosen: các bước agent đã chọn; all: mọi tình huống")
    ap.add_argument("--k", type=int, default=4, help="số rollout mỗi hành động")
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int)
    args = ap.parse_args(argv)
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "run":
        return cmd_run(args, llm_factory)
    return cmd_report(args)


if __name__ == "__main__":
    main()
