"""Dựng benchmark cho hai cổng từ log một lượt chạy. Không gọi LLM.

  .venv\\Scripts\\python scripts\\build_benchmarks.py build            # từ data/runs/shared-v2
  .venv\\Scripts\\python scripts\\build_benchmarks.py import           # đọc nhãn tay trong các file Excel

Đầu ra trong data/benchmarks/ :
  traversal.jsonl     mỗi dòng = (câu hỏi, đường đi, MỘT cạnh ứng viên tại nút hiện tại) + nhãn tự động theo quy tắc
  construction.jsonl  mỗi dòng = một phép ghi agent đã nộp cho cổng; nhãn (gold) điền sau khi gán tay
  stats.json          thống kê
  label/traversal_kappa_sample.xlsx   100 tình huống duyệt để NGƯỜI gán độc lập (không hiện nhãn quy tắc) → κ (RQ0a)
  label/construction.xlsx             116 phép ghi để người gán SUPPORTED / UNSUPPORTED / WRONG
File Excel đã có thì KHÔNG ghi đè (tránh mất nhãn đã gán), trừ khi dùng --force-labels.
"""
from __future__ import annotations

import argparse
import html
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dcg.agent import in_question  # noqa: E402
from dcg.common import DATA, load_relations, read_json, read_jsonl, strip_paren, write_json  # noqa: E402
from dcg.evaluate import cohen_kappa  # noqa: E402,F401  (kappa_report dùng lại)
from dcg.metrics import normalize_answer  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _guides import CONS_GUIDE, CONS_REASON_CODES, GUIDE_VERSION, TRAV_GUIDE  # noqa: E402  (scripts/_guides.py)

RULE_VERSION = "trav-rule-2026-12"   # khoá trước khi gán tập kiểm tra; không sửa sau khi đã thấy nhãn của tập đó
OUT = DATA / "benchmarks"
TRAV_LABELS = ("ACCEPT", "REJECT", "STOP")
CONS_LABELS = ("SUPPORTED", "UNSUPPORTED", "WRONG")


# ---------------------------------------------------------------- Traversal
def episode_states(ep, trav_gates):
    """Các trạng thái agent đã đứng: sau mỗi start_at / follow_edge thành công.
    Mỗi trạng thái: đường đi tới đó, nút hiện tại, các cạnh agent nhìn thấy, đoạn đã đọc, cạnh agent chọn đi tiếp."""
    states, k, reads = [], 0, []
    for e in ep["events"]:
        if e["phase"] != "answer":
            continue
        res = e.get("result")
        if e["tool"] == "read_paragraph" and isinstance(res, dict) and "sentences" in res:
            if res["paragraph"] not in reads:
                reads.append(res["paragraph"])
        if e["tool"] in ("start_at", "follow_edge") and isinstance(res, dict) and "current" in res:
            g = trav_gates[k]
            k += 1
            states.append({"path": g["path"] + [g["action"]], "node": res["current"], "node_name": res["name"],
                           "candidates": [x["edge_id"] for x in res["edges"]], "reads": list(reads)})
    assert k == len(trav_gates), (ep["episode_id"], k, len(trav_gates))
    for j, st in enumerate(states):
        nxt = trav_gates[j + 1]["action"] if j + 1 < len(trav_gates) else None
        st["chosen"] = nxt["edge_id"] if nxt and nxt["type"] == "follow" else None
        st["next"] = "follow" if st["chosen"] else ("start" if nxt else "answer")
    return states


# Thuộc tính mà một câu SO SÁNH cần, đoán từ từ khoá trong câu hỏi → các quan hệ diễn đạt thuộc tính đó.
# Câu so sánh không đi qua thực thể trung gian: cạnh có ích là cạnh mang đúng thuộc tính đem ra so.
COMPARE_CUES = [
    (r"\b(older|younger|oldest|youngest|born)\b", {"P569", "P571"}),
    (r"\b(died|death|lived longer)\b", {"P570", "P569"}),
    (r"\b(founded|established|formed|created|opened|built|older|first|earlier)\b", {"P571", "P577", "P580"}),
    (r"\b(released|published|came out|premiered|aired|first|earlier)\b", {"P577", "P571", "P580", "P585"}),
    (r"\b(nationality|citizen\w*|same country|american|british|english|french|german|canadian|australian)\b",
     {"P27", "P17", "P495", "P172"}),
    (r"\b(located|same (state|city|county|country)|in the same)\b", {"P131", "P17", "P159", "P276", "P740"}),
    (r"\b(genre|kind of|type of)\b", {"P136"}),
    (r"\bdirect\w*\b", {"P57"}),
    (r"\b(written|wrote|writer|author)\b", {"P50", "P58", "P676"}),
    (r"\bproduc\w*\b", {"P162", "P272"}),
    (r"\b(starred|starring|cast)\b", {"P161"}),
    (r"\b(play\w* for|team)\b", {"P54", "P118"}),
]


def compare_relations(question: str) -> set:
    q = question.lower()
    out = set()
    for pat, rels in COMPARE_CUES:
        if re.search(pat, q):
            out |= rels
    return out


CLASS_RELATIONS = {"P31", "P279"}   # "là một", "lớp con của": đầu kia là một LOẠI (film, song...), không phải thực thể


def on_path(q, relation, other_name, sf_titles) -> bool:
    """relevant(), trừ trường hợp đầu kia chỉ là một từ chỉ loại có trong câu hỏi (quy ước 5g: biết "đây là một bộ
    phim" không giúp so ngày ra mắt). Từ chỉ loại vẫn tính nếu nó là đáp án hoặc tên một đoạn bằng chứng."""
    if relation in CLASS_RELATIONS:
        a, nn = normalize_answer(q["answer"]), normalize_answer(other_name)
        is_answer = a and a not in ("yes", "no") and nn == a
        is_sf = any(in_question(html.unescape(other_name), strip_paren(html.unescape(t))) for t in sf_titles)
        return bool(is_answer or is_sf)
    return relevant(other_name, q["question"], q["answer"], sf_titles)


def useful_edge(q, relation, other_name, sf_titles):
    """Cạnh có mang một sự kiện câu hỏi cần không. Đi theo cạnh chỉ cho biết SỰ KIỆN CỦA CẠNH ĐÓ (bộ ba), không
    cho biết cả câu văn đã sinh ra cạnh. Vì vậy cạnh có ích khi:
      - đầu kia "nằm trên đường" tới đáp án (là thực thể của một đoạn bằng chứng, là đáp án, hoặc có trong câu hỏi); hoặc
      - câu so sánh, và quan hệ của cạnh đúng là thuộc tính đem ra so (vd. "ai lớn tuổi hơn" ↔ ngày sinh)."""
    if on_path(q, relation, other_name, sf_titles):
        return True
    return q["type"] == "comparison" and relation in compare_relations(q["question"])


def covered_sf(q, path, reads, sf, edges, sf_titles):
    """Các câu bằng chứng agent đã thật sự nắm: câu của các đoạn đã đọc (đọc trọn đoạn), cộng với câu đã sinh ra một cạnh
    CÓ ÍCH mà agent đã đi theo (cạnh đó mang đúng sự kiện cần lấy từ câu)."""
    cov = {x for x in sf if x[0] in reads}
    for s in path:
        if s["type"] == "follow" and s["edge_id"] in edges:
            e = edges[s["edge_id"]]
            if useful_edge(q, e["relation"], s["to"], sf_titles):
                cov |= {tuple(p) for p in e["provenance"]} & sf
    return cov


def relevant(name, question, gold, sf_titles):
    """Nút 'nằm trên đường' tới đáp án: là thực thể của một đoạn bằng chứng, là đáp án, hoặc có trong câu hỏi.
    Tên nút nằm trong tiêu đề đoạn bằng chứng (theo từ, bỏ ngoặc và mã HTML): "Derry City" ~ "Derry City F.C.".
    Không xét chiều ngược lại: "Big Stone Gap, Virginia" KHÔNG khớp đoạn "Big Stone Gap (film)"."""
    for t in sf_titles:
        if in_question(html.unescape(name), strip_paren(html.unescape(t))):
            return True
    a, nn = normalize_answer(gold), normalize_answer(name)
    if a and a not in ("yes", "no") and (nn == a or (len(a) >= 4 and a in nn)):
        return True
    return in_question(name, question)


def label_candidate(q, state, edge, other_name, edges):
    """Quy tắc gán nhãn tự động cho một cạnh ứng viên. Trả về (nhãn, chi tiết).
    STOP    mọi câu bằng chứng của HotpotQA đã được nắm (xem covered_sf).
    REJECT  đi lại cạnh cũ; hoặc cạnh không sinh ra từ một đoạn bằng chứng (đến từ đoạn nhiễu).
    (Đã thử thêm luật "sự kiện đã biết vì đoạn sinh ra cạnh đã được đọc" theo 5e, nhưng trên tập phát triển nó gây
    thêm 2 chỗ lệch: người vẫn ACCEPT vì nút đích dẫn tiếp tới thông tin còn thiếu (5g). Không dùng.)
    ACCEPT  cạnh sinh ra từ đoạn bằng chứng VÀ có ích (xem useful_edge).
    REJECT  còn lại (lạc hướng)."""
    sf = {tuple(x) for x in q["supporting_facts"]}
    sf_titles = {t for t, _ in sf}
    cov = covered_sf(q, state["path"], state["reads"], sf, edges, sf_titles)
    prov = {tuple(p) for p in edge["provenance"]}
    d = {"sf_covered": len(cov), "sf_total": len(sf), "prov_in_sf": bool(prov & sf),
         "prov_in_sf_paragraph": any(t in sf_titles for t, _ in prov),
         "other_end_relevant": on_path(q, edge["relation"], other_name, sf_titles),
         "already_known": bool(prov) and all(t in state["reads"] for t, _ in prov),
         "relation_compared": q["type"] == "comparison" and edge["relation"] in compare_relations(q["question"])}
    if cov == sf:
        return "STOP", {**d, "why": "evidence_complete"}
    if any(s["type"] == "follow" and s["edge_id"] == edge["id"] for s in state["path"]):
        return "REJECT", {**d, "why": "revisit"}
    if not d["prov_in_sf_paragraph"]:
        return "REJECT", {**d, "why": "not_evidence"}
    if d["other_end_relevant"] or d["relation_compared"]:
        return "ACCEPT", {**d, "why": "evidence_on_path"}
    return "REJECT", {**d, "why": "off_path"}


def build_traversal(run_dir, questions, graph, corpus):
    episodes = read_jsonl(run_dir / "episodes.jsonl")
    gates = read_jsonl(run_dir / "gates.jsonl")
    by_ep = {}
    for g in gates:
        if g["kind"] == "traversal":
            by_ep.setdefault(g["episode_id"], []).append(g)
    nodes = {n["id"]: n for n in graph["nodes"]}
    edges = {e["id"]: e for e in graph["edges"]}
    items = []
    for ep in episodes:
        qid = ep["episode_id"].split(":")[0]
        q = questions[qid]
        for j, st in enumerate(episode_states(ep, by_ep.get(ep["episode_id"], []))):
            for eid in st["candidates"]:
                e = edges[eid]
                fwd = e["head"] == st["node"]
                other = nodes[e["tail"] if fwd else e["head"]]["name"]
                gold, detail = label_candidate(q, st, e, other, edges)
                items.append({
                    "id": f"t-{qid[:10]}-{j}-{eid}", "kind": "traversal", "run_id": run_dir.name, "qid": qid,
                    "qtype": q["type"], "question": q["question"], "path": st["path"],
                    "action": {"type": "follow", "from": st["node_name"], "edge_id": eid, "relation": e["relation"],
                               "relation_name": e.get("relation_name"), "to": other,
                               "direction": "forward" if fwd else "backward"},
                    "action_edge": {"origin": e["origin"], "provenance": e["provenance"]},
                    "action_evidence": [corpus[t][i].strip() for t, i in e["provenance"]
                                        if t in corpus and i < len(corpus[t])],
                    "paragraphs_read_before": st["reads"],
                    "agent_chose": st["chosen"] == eid, "agent_next": st["next"],
                    "gold": gold, "gold_source": RULE_VERSION, "rule_detail": detail})
    return items


# ---------------------------------------------------------------- Construction
def build_construction(run_dir):
    """Mọi lần gọi cổng Construction. Thêm hai cờ để phân tích (đối chiếu với kết quả phép ghi trong episodes.jsonl):
      already_in_graph  — cạnh đã có sẵn trong đồ thị (lượt chạy cũ gọi cổng trước khi kiểm trùng; hệ thống mới không
                          gọi cổng cho các phép ghi này) → bỏ khỏi bảng gán nhãn và khỏi phân tích chính của RQ2;
      evidence_not_read — có câu bằng chứng thuộc đoạn agent chưa đọc (hệ thống mới không cho phép)."""
    status = {}
    for ep in read_jsonl(run_dir / "episodes.jsonl"):
        gated = [w for w in ep.get("writes", []) if w.get("status") in ("added", "duplicate", "rejected")]
        status[ep["episode_id"]] = [w["status"] for w in gated]
    seen = Counter()
    items = []
    for k, g in enumerate(r for r in read_jsonl(run_dir / "gates.jsonl") if r["kind"] == "construction"):
        j = seen[g["episode_id"]]
        seen[g["episode_id"]] += 1
        st = status.get(g["episode_id"], [])
        items.append({"id": f"c-{k:03d}", "kind": "construction", "run_id": run_dir.name,
                      "episode_id": g["episode_id"], "phase": g["phase"], "question": g["question"],
                      "write": g["write"], "evidence": g["evidence"], "provenance": g["provenance"],
                      "already_in_graph": j < len(st) and st[j] == "duplicate",
                      "evidence_not_read": any(v.get("type") == "sentence" and v.get("agent_had_read") is False
                                               for v in g["evidence"]),
                      "gold": None, "gold_label": None, "gold_reason_code": None, "gold_source": None})
    return items


# ---------------------------------------------------------------- Excel
def path_text(path):
    parts = []
    for s in path:
        if s["type"] == "start":
            parts.append(("  |  " if parts else "") + f"[bắt đầu] {s['to']}")
        else:
            arrow = f" —{s.get('relation_name') or s['relation']}→ " if s["direction"] == "forward" \
                else f" ←{s.get('relation_name') or s['relation']}— "
            parts.append(f"{arrow}{s['to']}")
    return "".join(parts)


def read_text(titles, corpus):
    """Toàn văn các đoạn agent đã đọc (để người gán biết đã đủ bằng chứng chưa)."""
    parts = [f"■ {t}\n" + "\n".join(f"[{i}] {x.strip()}" for i, x in enumerate(corpus.get(t, []))) for t in titles]
    return "\n\n".join(parts) or "(chưa đọc đoạn nào)"


def evidence_text(ev, rels=None):
    rels = rels or {}
    out = []
    for v in ev:
        if v["type"] == "sentence":
            out.append(f"[{v.get('title')} #{v.get('sid')}] {v['text']}" if v.get("text") else f"(câu không hợp lệ: {v.get('ref')})")
        else:   # cạnh bằng chứng: chỉ sự kiện của cạnh, đúng như critic thấy (không kèm câu văn sinh ra cạnh)
            out.append(f"[cạnh có sẵn] {v['head']} —{rels.get(v['relation'], v['relation'])}→ {v['tail']}")
    return "\n".join(out) or "(không có bằng chứng)"


def write_sheet(path, headers, rows, label_col, choices, guide, widths, extra_lists=None, extra_sheets=None):
    """extra_lists: {cột: [lựa chọn]} thêm danh sách thả xuống; extra_sheets: {tên sheet: [dòng]}."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "label"
    ws.append(headers)
    for r in rows:
        ws.append(r)
    for c in ws[1]:
        c.font = Font(bold=True)
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    dv = DataValidation(type="list", formula1='"' + ",".join(choices) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"{label_col}2:{label_col}{len(rows) + 1}")
    for col, opts in (extra_lists or {}).items():
        dv2 = DataValidation(type="list", formula1='"' + ",".join(opts) + '"', allow_blank=True)
        ws.add_data_validation(dv2)
        dv2.add(f"{col}2:{col}{len(rows) + 1}")
    ws.freeze_panes = "A2"
    g = wb.create_sheet("huong_dan")
    for line in guide:
        g.append([line])
    g.column_dimensions["A"].width = 140
    for name, lines in (extra_sheets or {}).items():
        x = wb.create_sheet(name)
        for line in lines:
            x.append(line if isinstance(line, (list, tuple)) else [line])
        x.column_dimensions["A"].width = 30
        x.column_dimensions["B"].width = 120
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def state_key(item_id: str) -> str:
    """'t-<qid10>-<j>-<eid>' → 't-<qid10>-<j>': mọi cạnh nhìn thấy ở cùng một trạng thái."""
    return item_id.rsplit("-", 1)[0]


def kappa_sample(items, n, seed, per_state=1, per_question=2):
    """Mẫu gán tay để kiểm tra quy tắc (tập kiểm tra).
    Bản cũ: 40/40/20 theo nhãn quy tắc, không giới hạn cụm (một trạng thái góp tới 7 dòng; 13 nhãn STOP của người chỉ
    đến từ 3 câu hỏi) và không có phần ngẫu nhiên → không ước lượng được độ khớp trên toàn bộ benchmark.
    Bản này:
      - 25% ngẫu nhiên đều trên toàn bộ benchmark (ước lượng trực tiếp độ khớp trên tổng thể);
      - 75% phân tầng theo nhãn quy tắc: 40% ACCEPT, 40% REJECT, 20% STOP (đo độ chính xác của quy tắc ở từng nhãn);
      - tối đa `per_state` dòng mỗi trạng thái và `per_question` dòng mỗi câu hỏi (các dòng gần độc lập).
    Trả về (mẫu, {id: tầng}, {tầng: kích thước tầng trong benchmark})."""
    rng = random.Random(seed)
    n_rand = n // 4
    n_strat = n - n_rand
    want = {"ACCEPT": n_strat * 2 // 5, "REJECT": n_strat * 2 // 5}
    want["STOP"] = n_strat - sum(want.values())
    used_state, used_q = Counter(), Counter()
    pick, strata = [], {}

    def ok(it):
        return used_state[state_key(it["id"])] < per_state and used_q[it["qid"]] < per_question and it["id"] not in strata

    def take(it, stratum):
        pick.append(it)
        strata[it["id"]] = stratum
        used_state[state_key(it["id"])] += 1
        used_q[it["qid"]] += 1

    pool_all = list(items)
    rng.shuffle(pool_all)
    for it in pool_all:
        if sum(1 for v in strata.values() if v == "random") >= n_rand:
            break
        if ok(it):
            take(it, "random")
    for lab, k in want.items():
        pool = [it for it in items if it["gold"] == lab]
        rng.shuffle(pool)
        got = 0
        for it in pool:
            if got >= k:
                break
            if ok(it):
                take(it, lab)
                got += 1
    for it in pool_all:   # tầng nào thiếu (vd. ít trạng thái STOP) thì bù bằng mẫu ngẫu nhiên cho đủ n
        if len(pick) >= n:
            break
        if ok(it):
            take(it, "random")
    rng.shuffle(pick)
    sizes = dict(Counter(it["gold"] for it in items))
    sizes["random"] = len(items)
    return pick, strata, sizes


def traversal_rows(sample, questions, items_all, corpus):
    """Dòng của bảng gán nhãn Traversal (tiếng Anh). Không có câu nguồn (5b); có các cạnh khác ở cùng trạng thái (5h)."""
    by_state = {}
    for it in items_all:
        by_state.setdefault(state_key(it["id"]), []).append(it)
    rows = []
    for it in sample:
        others = [edge_label(x["action"]) for x in by_state.get(state_key(it["id"]), []) if x["id"] != it["id"]]
        rows.append([it["id"], it["question"], questions[it["qid"]]["answer"], path_text(it["path"]), it["action"]["from"],
                     edge_label(it["action"]),
                     ", ".join(sorted({t for t, _ in it["action_edge"]["provenance"]})) or "(không có)",
                     "\n".join(others) or "(không có)",
                     "\n".join(it["paragraphs_read_before"]) or "(chưa đọc đoạn nào)",
                     read_text(it["paragraphs_read_before"], corpus), None, None])
    return rows


TRAV_HEADERS = ["id", "cau_hoi", "dap_an", "duong_di", "nut_hien_tai", "canh_ung_vien", "doan_nguon_cua_canh",
                "cac_canh_khac", "doan_da_doc", "noi_dung_doan_da_doc", "nhan", "ghi_chu"]


def edge_label(a, rel=None):
    r = rel(a["relation_name"]) if rel else a["relation_name"]
    return f"{a['from']} —{r}→ {a['to']}" if a["direction"] == "forward" else f"{a['to']} —{r}→ {a['from']}"


def cmd_build(args):
    run_dir = Path(args.run)
    gdir = Path(args.shared)
    questions = {q["_id"]: q for q in read_json(gdir / "questions.json")}
    corpus = read_json(gdir / "corpus.json")
    graph = read_json(run_dir / "graph_after.json")
    out = Path(args.out)
    rels = load_relations()
    trav = build_traversal(run_dir, questions, graph, corpus)
    for it in trav:
        it["action"]["relation_name"] = rels.get(it["action"]["relation"], "?")
    cons = build_construction(run_dir)
    write_jsonl(out / "traversal.jsonl", trav)
    if (out / "construction.jsonl").exists() and not args.force_labels:
        print("construction.jsonl đã có (có thể đã gán nhãn) → giữ nguyên")
    else:
        write_jsonl(out / "construction.jsonl", cons)

    chosen = [it for it in trav if it["agent_chose"]]
    stats = {
        "run": run_dir.name, "run_dir": run_dir.as_posix(), "shared": gdir.as_posix(), "rule": RULE_VERSION,
        "traversal_items": len(trav), "traversal_states": len({it["id"].rsplit("-", 1)[0] for it in trav}),
        "traversal_gold": dict(Counter(it["gold"] for it in trav)),
        "traversal_why": dict(Counter(it["rule_detail"]["why"] for it in trav)),
        "traversal_gold_by_qtype": {t: dict(Counter(it["gold"] for it in trav if it["qtype"] == t))
                                    for t in ("bridge", "comparison")},
        "agent_chosen_edges_vs_rule": dict(Counter(it["gold"] for it in chosen)),
        "construction_items": len(cons),
        "construction_already_in_graph": sum(bool(c.get("already_in_graph")) for c in cons),
        "construction_evidence_not_read": sum(bool(c.get("evidence_not_read")) for c in cons),
        "construction_by_phase": dict(Counter(c["phase"] for c in cons)),
        "construction_by_origin": dict(Counter(c["write"]["origin"] for c in cons)),
    }
    write_json(out / "stats.json", stats)
    print("Thống kê:", stats)

    lab = out / "label"
    tpath, cpath = lab / "traversal_kappa_sample.xlsx", lab / "construction.xlsx"
    if tpath.exists() and not args.force_labels:
        print(f"{tpath} đã có → không ghi đè")
    else:
        sample, strata, sizes = kappa_sample(trav, args.kappa_n, args.seed)
        write_json(lab / "traversal_kappa_sample_ids.json",
                   {"ids": [it["id"] for it in sample], "strata": strata, "stratum_sizes": sizes,
                    "rule_labels_at_sampling": {it["id"]: it["gold"] for it in sample}, "seed": args.seed,
                    "guide_version": GUIDE_VERSION})
        write_trav_sheet(tpath, traversal_rows(sample, questions, trav, corpus))
        print(f"→ {tpath} ({len(sample)} dòng; tầng: {dict(Counter(strata.values()))})")
    if cpath.exists() and not args.force_labels:
        print(f"{cpath} đã có → không ghi đè")
    else:
        write_cons_sheet(cpath, cons, rels)
    return stats


def write_trav_sheet(path, rows):
    write_sheet(path, TRAV_HEADERS, rows, "K", TRAV_LABELS, TRAV_GUIDE,
                {"A": 14, "B": 40, "C": 16, "D": 40, "E": 20, "F": 36, "G": 24, "H": 40, "I": 20, "J": 70, "K": 10,
                 "L": 25})


def relation_sheet(rels):
    from dcg.common import relation_descriptions
    desc = relation_descriptions()
    return [["quan_he", "định nghĩa (chủ thể -> đối tượng: nghĩa; KHÔNG dùng cho ...)"]] + \
        [[f"{pid} {name}", desc.get(pid, "")] for pid, name in rels.items()]


def write_cons_sheet(path, cons, rels):
    todo = [c for c in cons if not c.get("already_in_graph")]
    rows = [[c["id"], c["question"], c["phase"], c["write"]["head"], f"{c['write']['relation']} {c['write']['relation_name']}",
             c["write"]["tail"], c["write"]["origin"], evidence_text(c["evidence"], rels), None, None, None] for c in todo]
    write_sheet(path, ["id", "cau_hoi", "luc_ghi", "dau", "quan_he", "duoi", "nguon_goc", "bang_chung",
                       "nhan", "loai_loi", "ghi_chu"], rows, "I", CONS_LABELS, CONS_GUIDE,
                {"A": 8, "B": 40, "C": 9, "D": 25, "E": 22, "F": 25, "G": 14, "H": 80, "I": 14, "J": 18, "K": 25},
                extra_lists={"J": CONS_REASON_CODES}, extra_sheets={"quan_he": relation_sheet(rels)})
    print(f"→ {path} ({len(rows)} dòng; bỏ {len(cons) - len(todo)} phép ghi trùng cạnh có sẵn)")


# ---------------------------------------------------------------- import nhãn tay
def read_sheet(path, label_col_name):
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True)
    rows = list(wb["label"].iter_rows(values_only=True))
    wb.close()
    h = list(rows[0])
    i_id, i_lab, i_note = h.index("id"), h.index(label_col_name), h.index("ghi_chu")
    i_code = h.index("loai_loi") if "loai_loi" in h else None
    return {r[i_id]: {"label": (str(r[i_lab]).strip().upper() if r[i_lab] else None), "note": r[i_note],
                      "code": (str(r[i_code]).strip().upper() if i_code is not None and r[i_code] else None)}
            for r in rows[1:] if r[i_id]}


def sync_vi(en_path, vi_path):
    """Chép nhãn + ghi chú từ bản tiếng Việt (scripts/kappa_sheet_vi.py, scripts/construction_sheet_vi.py)
    sang bản tiếng Anh, theo id.
    Chỉ chép ô đã có nhãn ở bản tiếng Việt; trả về số dòng đã chép."""
    from openpyxl import load_workbook

    vi_wb = load_workbook(vi_path, read_only=True)
    vrows = list(vi_wb["label"].iter_rows(values_only=True))
    vi_wb.close()
    vh = list(vrows[0])
    vcode = vh.index("loai_loi") if "loai_loi" in vh else None
    src = {r[vh.index("id")]: (r[vh.index("nhan")], r[vh.index("ghi_chu")], r[vcode] if vcode is not None else None)
           for r in vrows[1:] if r[vh.index("id")] and r[vh.index("nhan")]}
    wb = load_workbook(en_path)
    ws = wb["label"]
    eh = [c.value for c in ws[1]]
    i_id, i_lab, i_note = eh.index("id") + 1, eh.index("nhan") + 1, eh.index("ghi_chu") + 1
    i_code = eh.index("loai_loi") + 1 if "loai_loi" in eh else None
    n = 0
    for r in range(2, ws.max_row + 1):
        rid = ws.cell(r, i_id).value
        if rid in src:
            ws.cell(r, i_lab).value, ws.cell(r, i_note).value = src[rid][0], src[rid][1]
            if i_code:
                ws.cell(r, i_code).value = src[rid][2]
            n += 1
    wb.save(en_path)
    wb.close()
    return n


def cmd_import(args):
    out = Path(args.out)
    lab = out / "label"
    report = {}
    tpath = lab / "traversal_kappa_sample.xlsx"
    vpath = lab / "traversal_kappa_sample_vi.xlsx"
    if tpath.exists() and vpath.exists():
        report["copied_from_vi"] = sync_vi(tpath, vpath)
        print(f"Đã chép {report['copied_from_vi']} nhãn từ {vpath.name} sang {tpath.name}")
    if tpath.exists():
        human = read_sheet(tpath, "nhan")
        gold = {it["id"]: it["gold"] for it in read_jsonl(out / "traversal.jsonl")}
        done = [(gold[i], h["label"]) for i, h in human.items() if h["label"] in TRAV_LABELS and i in gold]
        write_json(lab / "traversal_human.json", {i: h["label"] for i, h in human.items() if h["label"] in TRAV_LABELS})
        bad = [i for i, h in human.items() if h["label"] and h["label"] not in TRAV_LABELS]
        if done:
            k, po = cohen_kappa([g for g, _ in done], [h for _, h in done])
            conf = Counter(f"quy_tac={g} / nguoi={h}" for g, h in done)
            report["traversal_kappa"] = {"labeled": len(done), "of": len(human), "kappa": k, "agreement": po,
                                         "confusion": dict(sorted(conf.items())), "invalid_labels": bad}
            # κ hai lớp (đi / không đi): STOP và REJECT cùng nghĩa "không đi theo cạnh này"
            bin_ = lambda x: "GO" if x == "ACCEPT" else "NO"  # noqa: E731
            report["traversal_kappa"]["kappa_go_vs_no"] = cohen_kappa([bin_(g) for g, _ in done],
                                                                      [bin_(h) for _, h in done])[0]
    rpath, rvpath = lab / "traversal_retest.xlsx", lab / "traversal_retest_vi.xlsx"
    if rpath.exists():
        if rvpath.exists():
            report["retest_copied_from_vi"] = sync_vi(rpath, rvpath)
        rh = read_sheet(rpath, "nhan")
        write_json(lab / "traversal_retest_human.json", {i: h["label"] for i, h in rh.items() if h["label"] in TRAV_LABELS})
    cpath = lab / "construction.xlsx"
    cvpath = lab / "construction_vi.xlsx"
    if cpath.exists() and cvpath.exists():
        report["construction_copied_from_vi"] = sync_vi(cpath, cvpath)
        print(f"Đã chép {report['construction_copied_from_vi']} nhãn từ {cvpath.name} sang {cpath.name}")
    if cpath.exists():
        human = read_sheet(cpath, "nhan")
        items = read_jsonl(out / "construction.jsonl")
        n_lab = 0
        for c in items:
            h = human.get(c["id"])
            if h and h["label"] in CONS_LABELS:
                c.update(gold="ACCEPT" if h["label"] == "SUPPORTED" else "REJECT", gold_label=h["label"],
                         gold_reason_code="SUPPORTED" if h["label"] == "SUPPORTED" else h.get("code"),
                         gold_source="human", gold_note=h["note"])
                n_lab += 1
        write_jsonl(out / "construction.jsonl", items)
        report["construction"] = {"labeled": n_lab, "of": len(items),
                                  "labels": dict(Counter(c["gold_label"] for c in items if c["gold_label"])),
                                  "invalid_labels": [i for i, h in human.items() if h["label"] and h["label"] not in CONS_LABELS],
                                  # nhãn không SUPPORTED mà thiếu loại lỗi, hoặc loại lỗi không khớp nhãn
                                  "missing_or_inconsistent_reason_code": [
                                      i for i, h in human.items() if h["label"] in ("UNSUPPORTED", "WRONG") and not (
                                          (h["label"] == "UNSUPPORTED" and h.get("code") in ("NOT_STATED", "NO_EVIDENCE"))
                                          or (h["label"] == "WRONG" and h.get("code") in (
                                              "WRONG_RELATION", "WRONG_DIRECTION", "WRONG_ENTITY", "NOT_ENTITY")))]}
    write_json(out / "labels_report.json", report)
    print("Nhãn tay:", report)
    return report


def write_jsonl(path, rows):
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def cmd_relabel(args):
    """Gán lại nhãn tự động cho traversal.jsonl có sẵn theo quy tắc hiện tại. Chỉ đổi gold / gold_source / rule_detail;
    không đụng tới file Excel, nhãn người hay construction.jsonl."""
    out = Path(args.out)
    shared = Path(args.shared)
    run = Path(args.run)
    qs = {q["_id"]: q for q in read_json(shared / "questions.json")}
    graph = read_json(run / "graph_after.json")
    edges = {e["id"]: e for e in graph["edges"]}
    path = out / "traversal.jsonl"
    items = read_jsonl(path)
    before = Counter(it["gold"] for it in items)
    for it in items:
        st = {"path": it["path"], "reads": it["paragraphs_read_before"]}
        gold, detail = label_candidate(qs[it["qid"]], st, edges[it["action"]["edge_id"]], it["action"]["to"], edges)
        it.update(gold=gold, gold_source=RULE_VERSION, rule_detail=detail)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    after = Counter(it["gold"] for it in items)
    report = {"before": dict(before), "after": dict(after)}
    human_path = out / "label" / "traversal_human.json"
    if human_path.exists():
        human = read_json(human_path)
        by = {it["id"]: it["gold"] for it in items}
        ids = [i for i in human if i in by]
        agree = sum(human[i] == by[i] for i in ids)
        report["human_agreement"] = {"n": len(ids), "agree": agree}
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return report


def cmd_retest(args):
    """Bảng gán lại để đo ĐỘ ỔN ĐỊNH CỦA CHÍNH NGƯỜI GÁN (intra-rater) — cách chuẩn khi chỉ có một người gán.
    Lấy ngẫu nhiên args.retest_n dòng ĐÃ gán ở tập kiểm tra, xáo thứ tự, để trống nhãn. Gán lại sau ít nhất 2 tuần,
    không mở bảng cũ. kappa_report.py tự tính κ giữa hai lần gán."""
    out = Path(args.out)
    lab = out / "label"
    path = lab / "traversal_retest.xlsx"
    if path.exists() and not args.force_labels:
        raise SystemExit(f"{path} đã có")
    human = read_sheet(lab / "traversal_kappa_sample.xlsx", "nhan")
    done = sorted(i for i, h in human.items() if h["label"] in TRAV_LABELS)
    if len(done) < args.retest_n:
        raise SystemExit(f"mới gán {len(done)} dòng; cần gán xong tập kiểm tra trước")
    rng = random.Random(args.seed + 1)
    ids = rng.sample(done, args.retest_n)
    gdir = Path(args.shared)
    questions = {q["_id"]: q for q in read_json(gdir / "questions.json")}
    corpus = read_json(gdir / "corpus.json")
    trav = read_jsonl(out / "traversal.jsonl")
    by = {it["id"]: it for it in trav}
    write_trav_sheet(path, traversal_rows([by[i] for i in ids], questions, trav, corpus))
    print(f"→ {path} ({len(ids)} dòng). Gán lại sau ít nhất 2 tuần, KHÔNG mở traversal_kappa_sample*.xlsx.")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "import", "relabel", "retest"])
    ap.add_argument("--run", default=str(DATA / "runs" / "shared-v2"))
    ap.add_argument("--shared", default=str(DATA / "interim" / "shared"), help="thư mục có questions.json, corpus.json")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--kappa-n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--force-labels", action="store_true", help="ghi đè file Excel và construction.jsonl (MẤT nhãn đã gán)")
    ap.add_argument("--retest-n", type=int, default=30, help="retest: số dòng gán lại")
    args = ap.parse_args(argv)
    return {"build": cmd_build, "import": cmd_import, "relabel": cmd_relabel, "retest": cmd_retest}[args.cmd](args)


if __name__ == "__main__":
    main()
