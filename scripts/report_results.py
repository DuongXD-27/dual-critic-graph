"""Sinh report/results_auto.tex từ các file kết quả, để báo cáo luôn khớp số liệu.

  python scripts/report_results.py

Đọc (đều do các lệnh trong finalize_results.py tạo ra):
  data/benchmarks/main/eval/predictions_check.json     kết quả 10 dự đoán đặt trước
  data/benchmarks/main/eval/kappa_report.json          RQ0a trên tập kiểm tra
  data/benchmarks/main/eval/<critic>/metrics.json      RQ1 (nhãn người, Traversal), RQ2 (32 phép ghi)
  data/benchmarks/redocred/label/audit_report.json     P8: bảng kiểm tra 50 mục
Ghi: report/results_auto.tex — chỉ gồm macro và bảng; phần lời văn viết trong main.tex.
Thiếu file nào thì bảng tương ứng ghi "chưa có" thay vì báo lỗi.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dcg.common import kappa_ids  # noqa: E402
from dcg.stats import wilson  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT / "data" / "benchmarks" / "main"
RED = ROOT / "data" / "benchmarks" / "redocred"
OUT = ROOT / "report" / "results_auto.tex"
LLM = "llm-deepseek-v4.1-flash"          # critic LLM chính (P4–P7)
PRETTY = {"deepseek-v4.1-flash": "DeepSeek", "qwen3.7-plus": "Qwen", "gpt-6-luna": "GPT"}
# Mô tả ngắn hiển thị trong bảng đối chiếu (không đổi nội dung dự đoán trong predictions.json)
ABOUT = {"P1": "Nhãn quy tắc cho bước đi dự đoán được kết quả trả lời",
         "P1b": "Nhãn STOP của quy tắc dự đoán được kết quả trả lời",
         "P2": "Quy tắc khớp với nhãn người trên tập kiểm tra",
         "P3": "Critic luật chặn được bước sai nhưng chặn nhầm nhiều bước đúng",
         "P4": "Critic LLM chặn nhầm ít hơn và có macro-F1 cao hơn critic luật",
         "P4c": "Trên các bước agent đã đi, critic LLM chặn nhầm ít hơn critic luật",
         "P5": "Critic LLM trên bộ phép ghi dựng từ Re-DocRED",
         "P6": "Critic LLM làm sạch các phép ghi thật",
         "P7": "Tác động lên tỉ lệ trả lời đúng nếu đặt critic ở cổng đi",
         "P8": "Nhãn dựng của bộ Re-DocRED khớp với người",
         "P9": "Hai critic LLM khác họ cho kết quả cùng mức"}


def llm_name(dirname):
    m = dirname[4:]
    return "LLM (" + PRETTY.get(m, m) + ")"


def llm_dirs():
    """Mọi critic LLM có kết quả trên benchmark chính; critic chính đứng đầu."""
    ds = sorted(d.name for d in (MAIN / "eval").glob("llm-*") if d.is_dir()) if (MAIN / "eval").exists() else []
    return ([LLM] if LLM in ds else []) + [d for d in ds if d != LLM]


CRITICS = [("rule", "Luật"), ("schema", "Schema")] + [(d, llm_name(d)) for d in llm_dirs()]
STATUS = {"ĐẠT": r"\textbf{Đạt}", "KHÔNG ĐẠT": r"\textbf{Không đạt}", "CHƯA ĐỦ DỮ LIỆU": r"\textit{Chưa đủ dữ liệu}"}
MACRO_ID = {"P1": "POne", "P1b": "POneB", "P2": "PTwo", "P3": "PThree", "P4": "PFour", "P4c": "PFourC",
            "P5": "PFive", "P6": "PSix", "P7": "PSeven", "P8": "PEight", "P9": "PNine"}
PIDS = list(MACRO_ID)
CELL_VI = {"SUPPORTED/-": "Dương (có căn cứ)", "NOT_STATED/easy": "Văn bản không nói, dễ",
           "NOT_STATED/hard": "Văn bản không nói, khó", "WRONG_ENTITY/easy": "Sai thực thể, dễ",
           "WRONG_ENTITY/hard": "Sai thực thể, khó", "WRONG_DIRECTION/easy": "Sai chiều, dễ",
           "WRONG_DIRECTION/hard": "Sai chiều, khó", "WRONG_RELATION/easy": "Sai quan hệ, dễ",
           "WRONG_RELATION/hard": "Sai quan hệ, khó"}


def load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def n(x, d=3):
    """Số kiểu Việt: dấu phẩy thập phân."""
    if x is None:
        return "--"
    if isinstance(x, int):
        s = f"{abs(x):,}".replace(",", ".")
    else:
        s = f"{abs(x):.{d}f}".replace(".", "{,}")
    return ("$-$" if x < 0 and s.strip("0{,}.") else "") + s


def pct(x):
    return "--" if x is None else f"{round(100 * x)}\\%"


def ci(c, d=2):
    """[giá trị, thấp, cao] hoặc [thấp, cao] → 'thấp--cao'."""
    if not c:
        return "--"
    lo, hi = (c[1], c[2]) if len(c) == 3 else (c[0], c[1])
    return f"{n(lo, d)}--{n(hi, d)}"


def wil(s):
    """'8/32 (0.133, 0.421)' → '8/32 (13--42\\%)'."""
    try:
        f, rest = str(s).split(" ", 1)
        lo, hi = (float(x) for x in rest.strip("()").split(","))
        return f"{f} ({round(100 * lo)}--{round(100 * hi)}\\%)"
    except ValueError:
        return str(s) if s else "--"


def frac(s):
    """'25/35' → (25, 35)."""
    a, b = str(s).split("/")
    return int(a), int(b)


def hd(a, b):
    """Tiêu đề cột hai dòng."""
    return r"\textbf{\begin{tabular}[c]{@{}c@{}}" + a + r"\\" + b + r"\end{tabular}}"


def table(caption, label, spec, head, rows, small=True, note=None):
    out = [r"\begin{table}[htbp]", r"\centering", rf"\caption{{{caption}}}", rf"\label{{{label}}}",
           r"\renewcommand{\arraystretch}{1.2}"]
    if small:
        out.append(r"\small")
    out += [rf"\begin{{tabular}}{{{spec}}}", r"\toprule", " & ".join(head) + r" \\", r"\midrule"]
    out += [" & ".join(str(c) for c in r) + r" \\" for r in rows]
    out += [r"\bottomrule", r"\end{tabular}"]
    if note:
        out += [r"\\[2pt]", rf"\parbox{{0.92\textwidth}}{{\footnotesize {note}}}"]
    out.append(r"\end{table}")
    return "\n".join(out)


def jsonl(p: Path):
    try:
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    except OSError:
        return []


def preds_of(p: Path):
    return {r["id"]: r.get("pred") for r in jsonl(p)}


def audit_labels():
    """Nhãn người của bảng kiểm tra Re-DocRED (cột nhan của audit.xlsx)."""
    try:
        from openpyxl import load_workbook
        rows = list(load_workbook(RED / "label" / "audit.xlsx", read_only=True)["label"].iter_rows(values_only=True))
    except Exception:  # noqa: BLE001 — thiếu file hoặc openpyxl thì bỏ cột này
        return {}
    head = list(rows[0])
    i_id, i_lab = head.index("id"), head.index("nhan")
    return {r[i_id]: str(r[i_lab]).strip().upper() for r in rows[1:] if r[i_id] and r[i_lab]}


def macro(name, value):
    return rf"\newcommand{{\{name}}}{{{value}}}"



# ---- Bản tiếng Anh: dịch chuỗi của bản tiếng Việt (dùng cho report/main_en.tex) ----
OUT_EN = ROOT / "report" / "results_auto_en.tex"
EN = [
    ("% Tự sinh bởi scripts/report_results.py — đừng sửa tay, chạy lại script.",
     "% Generated by scripts/report_results.py (English version). Do not edit by hand."),
    ("Đối chiếu các dự đoán đặt trước (phiên bản", "Pre-registered predictions checked against the results (version"),
    (r"\textbf{Mã} & \textbf{Nội dung} & \textbf{Kết quả} & \textbf{Số liệu chính}",
     r"\textbf{ID} & \textbf{Prediction} & \textbf{Outcome} & \textbf{Key numbers}"),
    ("Nhãn quy tắc cho bước đi dự đoán được kết quả trả lời", "The rule's step labels predict answer outcomes"),
    ("Nhãn STOP của quy tắc dự đoán được kết quả trả lời", "The rule's STOP labels predict answer outcomes"),
    ("Quy tắc khớp với nhãn người trên tập kiểm tra", "The rule agrees with human labels on the test set"),
    ("Critic luật chặn được bước sai nhưng chặn nhầm nhiều bước đúng", "The rule critic blocks bad steps but also many good ones"),
    ("Critic LLM chặn nhầm ít hơn và có macro-F1 cao hơn critic luật", "The LLM critic blocks fewer good steps and has higher macro-F1 than the rule critic"),
    ("Trên các bước agent đã đi, critic LLM chặn nhầm ít hơn critic luật", "On the agent's actual steps, the LLM critic wrongly blocks fewer than the rule critic"),
    ("Critic LLM trên bộ phép ghi dựng từ Re-DocRED", "LLM critic on the Re-DocRED write set"),
    ("Critic LLM làm sạch các phép ghi thật", "The LLM critic cleans the real writes"),
    ("Tác động lên tỉ lệ trả lời đúng nếu đặt critic ở cổng đi", "Effect on answer accuracy of a critic at the traversal gate"),
    ("Nhãn dựng của bộ Re-DocRED khớp với người", "Re-DocRED construction labels agree with humans"),
    ("Hai critic LLM khác họ cho kết quả cùng mức", "Two LLM critics from other families perform at the same level"),
    ("chặn nhầm ACCEPT: LLM", "wrongly blocked ACCEPT: LLM"), ("chặn REJECT", "blocked REJECT"), ("chặn ACCEPT", "blocked ACCEPT"),
    ("điểm phần trăm", "percentage points"), ("cho qua", "accepted"), ("mục đúng", "positive items"),
    ("các phần đạt", "parts met"), ("không cổng", "no gate"), ("có critic LLM", "with LLM critic"),
    ("khớp 45/50; lệch:", "agree 45/50; disagreements:"), ("so với", "vs."), ("chênh", "difference"),
    (", luật ", ", rule "), ("luật $", "rule $"), ("ghi ", "writes "),
    ("Nhãn quy tắc đã khoá so với nhãn người trên tập kiểm tra (100 tình huống, 76 câu hỏi, gán mù)",
     "Locked rule labels vs. human labels on the test set (100 situations, 76 questions, blind)"),
    (r"\textbf{Chỉ số} & \textbf{Giá trị}", r"\textbf{Measure} & \textbf{Value}"),
    ("Tỉ lệ khớp", "Raw agreement"), ("(3 nhãn)", "(3 labels)"), ("KTC95 (bootstrap theo câu hỏi)", r"95\% CI (bootstrap by question)"),
    ("(đi / không đi)", "(go / no go)"), ("(bỏ dòng cần đáp án)", "(excluding needs-answer rows)"),
    ("Khớp riêng từng nhãn A / R / S", "Per-label agreement A / R / S"), ("KTC95", r"95\% CI"),
    ("Ma trận nhầm lẫn giữa nhãn người và nhãn quy tắc trên tập kiểm tra", "Confusion matrix of human vs. rule labels on the test set"),
    (r"\textbf{Người} $\backslash$ \textbf{Quy tắc}", r"\textbf{Human} $\backslash$ \textbf{Rule}"),
    (r"Các critic ở cổng đi, chấm bằng nhãn người trên tập kiểm tra (khoảng tin cậy 95\% trong ngoặc)",
     r"Traversal critics scored against human labels on the test set (95\% CI in brackets)"),
    (r"Chặn\\bước sai", r"Blocks\\bad steps"), (r"Chặn nhầm\\bước đúng", r"Wrongly blocks\\good steps"),
    ("McNemar trên accuracy, critic DeepSeek so với critic luật", "McNemar on accuracy, DeepSeek critic vs. rule critic"),
    ("Bước sai, bước đúng: tình huống người gán", "Bad and good steps: situations labeled by the human as"),
    ("Các critic ở cổng ghi, chấm bằng nhãn người trên 32 phép ghi thật", "Construction critics scored against human labels on the 32 real writes"),
    (r"Cho ghi /\\chặn", r"Accept /\\block"), (r"Có căn cứ /\\cho ghi", r"Supported /\\accepted"),
    (r"Chặn\\nhầm", r"Wrongly\\blocked"), (r"Chặn\\đúng", r"Correctly\\blocked"),
    ("Tỉ lệ phép ghi có căn cứ: khi không có cổng", "Share of supported writes: without a gate"),
    ("trong số phép ghi critic DeepSeek accepted", "among writes accepted by the DeepSeek critic"),
    ("trong số phép ghi critic DeepSeek cho qua", "among writes accepted by the DeepSeek critic"),
    ("(khoảng tin cậy Wilson trong ngoặc)", "(Wilson interval in brackets)"),
    ("``Chặn nhầm'': số phép ghi người gán", "``Wrongly blocked'': writes labeled"),
    ("bị chặn; ``chặn đúng'':", "that were blocked; ``correctly blocked'':"), ("bị chặn.", "that were blocked."),
    ("Bảng kiểm tra 50 mục Re-DocRED: số mục nhãn dựng khớp nhãn người ở mức cổng (cho ghi / chặn)",
     "Re-DocRED audit of 50 items: construction labels agreeing with human labels at the gate level (accept / block)"),
    (r"\textbf{Ô} & \textbf{Khớp}", r"\textbf{Cell} & \textbf{Agree}"),
    ("Dương (có căn cứ)", "Positive (supported)"), ("Văn bản không nói, dễ", "Not stated, easy"),
    ("Văn bản không nói, khó", "Not stated, hard"), ("Sai thực thể, dễ", "Wrong entity, easy"),
    ("Sai thực thể, khó", "Wrong entity, hard"), ("Sai chiều, dễ", "Wrong direction, easy"),
    ("Sai chiều, khó", "Wrong direction, hard"), ("Sai quan hệ, dễ", "Wrong relation, easy"),
    ("Sai quan hệ, khó", "Wrong relation, hard"), (r"\textbf{Tổng}", r"\textbf{Total}"),
    ("Các critic trên bộ Re-DocRED: nhãn dựng (300 mục) và nhãn người (bảng kiểm tra 50 mục)",
     "Critics on the Re-DocRED set: construction labels (300 items) and human labels (50-item audit)"),
    (r"Cho qua\\mục đúng", r"Accepts\\positives"), (r"Chặn\\mục sai", r"Blocks\\negatives"),
    (r"Macro-F1\\(nhãn dựng)", r"Macro-F1\\(constr. labels)"), (r"Khớp người\\(50 mục)", r"Agrees with\\human (50)"),
    (r"\textbf{Không đạt}", r"\textbf{Not met}"), (r"\textbf{Đạt}", r"\textbf{Met}"),
    ("\nLuật &", "\nRule &"), ("{,}", "."),
]


def to_english(text):
    for a, b in sorted(EN, key=lambda x: -len(x[0])):  # chuỗi dài trước, tránh thay một phần
        text = text.replace(a, b)
    return text


def main():
    pc = load(MAIN / "eval" / "predictions_check.json") or {}
    res = {r["id"]: r for r in pc.get("results", [])}
    kap = load(MAIN / "eval" / "kappa_report.json")
    met = {g: load(MAIN / "eval" / g / "metrics.json") for g, _ in CRITICS}
    aud = load(RED / "label" / "audit_report.json")
    preds = {p["id"]: p for p in (load(ROOT / "data" / "manual" / "predictions.json") or {}).get("predictions", [])}

    L = ["% Tự sinh bởi scripts/report_results.py — đừng sửa tay, chạy lại script.",
         macro("ResultsReady", "1" if pc and kap else "0")]
    for pid in PIDS:
        L.append(macro("Status" + MACRO_ID[pid],
                       STATUS.get(res.get(pid, {}).get("status"), r"\textit{chưa kiểm tra}")))
    passed = sum(r["status"] == "ĐẠT" for r in res.values())
    failed = sum(r["status"] == "KHÔNG ĐẠT" for r in res.values())
    L += [macro("PredPassed", passed), macro("PredFailed", failed), macro("PredTotal", len(res))]

    # ---- Bảng tổng hợp 10 dự đoán ----
    def key(pid):
        d = res.get(pid, {}).get("detail", {})
        try:
            if pid == "P1":
                return f"chênh {n(d['mean_adv_accept_minus_reject'])}, $p = {n(d['p'])}$"
            if pid == "P1b":
                return f"chênh {n(d['mean_qstop_stop_minus_other'], 2)}, $p = {n(d['p'])}$"
            if pid == "P2":
                return f"$\\kappa$ = {n(d['kappa_ci95'][0])}, KTC95 {ci(d['kappa_ci95'])}"
            if pid == "P3":
                return f"chặn REJECT {d['blocks_human_reject']}, chặn ACCEPT {d['blocks_human_accept']}"
            if pid == "P4":
                return (f"chặn nhầm ACCEPT: LLM {d['llm']['blocks_human_accept']}, luật {d['rule']['blocks_human_accept']}; "
                        f"macro-F1 {n(d['macro_f1_llm'])} so với {n(d['macro_f1_rule'])}")
            if pid == "P4c":
                return f"LLM {d['llm'].split(' ')[0]}, luật {d['rule'].split(' ')[0]}"
            if pid == "P5":
                ok = "".join(k for k in "abcd" if d.get(k))
                return f"cho qua {d['a_positives_accepted']}/100 mục đúng; các phần đạt: {', '.join(ok) or 'không'}"
            if pid == "P6":
                return f"không cổng {d['no_gate'].split(' ')[0]}, có critic LLM {d['llm_gate'].split(' ')[0]}"
            if pid == "P7":
                r, l = d["delta_accuracy_ci95"]["rule"], d["delta_accuracy_ci95"]["llm"]
                return f"luật {n(100 * r[0], 1)}, LLM {n(100 * l[0], 1)} điểm phần trăm"
            if pid == "P8":
                dis = d.get("disagree_by_cell") or {}
                return f"khớp {d['agree']}; lệch: " + ", ".join(
                    ("mục đúng" if k.startswith("SUPPORTED") else k) + f" {v}" for k, v in dis.items())
            if pid == "P9":
                return "; ".join(f"{PRETTY.get(k[4:], k[4:])}: F1 {n(v['a_macro_f1_trav_human'])}, ghi {v['b_write_precision']}, "
                                 f"Re-DocRED {v['c_positives_accepted']}" for k, v in d.items())
        except (KeyError, TypeError, IndexError, AttributeError):
            pass
        return "--"

    rows = [[pid, ABOUT.get(pid) or preds.get(pid, {}).get("about", ""), STATUS.get(res.get(pid, {}).get("status"), "--"), key(pid)]
            for pid in PIDS if pid in res or pid in preds]
    L.append(macro("TabPredCheck", "%\n" + table(
        r"Đối chiếu các dự đoán đặt trước (phiên bản \code{" + pc.get("predictions_version", "?") + "}, sha1 \\code{"
        + pc.get("predictions_sha1", "?") + "})", "tab:predcheck",
        r">{\raggedright\arraybackslash}p{0.9cm} >{\raggedright\arraybackslash}p{5.4cm} l >{\raggedright\arraybackslash}p{5.6cm}",
        [r"\textbf{Mã}", r"\textbf{Nội dung}", r"\textbf{Kết quả}", r"\textbf{Số liệu chính}"], rows)))

    # ---- RQ0a: quy tắc so với nhãn người trên tập kiểm tra ----
    if kap:
        vh = kap["vs_human"]
        rk = next((v for k, v in vh.items() if k.startswith("quy")), None)
        L += [macro("TestN", kap.get("n_labeled")), macro("TestQuestions", kap.get("n_questions")),
              macro("TestNeedsAnswer", kap.get("n_needs_answer")),
              macro("TestHumanAccept", kap["human_labels"].get("ACCEPT", 0)),
              macro("TestHumanReject", kap["human_labels"].get("REJECT", 0)),
              macro("TestHumanStop", kap["human_labels"].get("STOP", 0))]
        if rk:
            a, w = rk["all"], rk["without_needs_answer"]
            L += [macro("TestKappa", n(a["kappa"])), macro("TestKappaCI", ci(a["kappa_ci95_by_question"])),
                  macro("TestKappaLow", n(a["kappa_ci95_by_question"][1]))]
            rows = [["Tỉ lệ khớp", n(a["accuracy"], 2)],
                    [r"$\kappa$ (3 nhãn)", r"\textbf{" + n(a["kappa"]) + "}"],
                    [r"\quad KTC95 (bootstrap theo câu hỏi)", ci(a["kappa_ci95_by_question"])],
                    [r"$\kappa$ (đi / không đi)", n(a["kappa_go_vs_no"])],
                    [r"$\kappa$ (bỏ dòng cần đáp án)", n(w["kappa"])],
                    ["AC1 / PABAK", n(a["agreement"]["gwet_ac1"]) + " / " + n(a["agreement"]["pabak"])],
                    ["Khớp riêng từng nhãn A / R / S",
                     " / ".join(n(a["agreement"]["specific_agreement"].get(x), 2) for x in ("ACCEPT", "REJECT", "STOP"))]]
            L.append(macro("TabTestKappa", "%\n" + table(
                rf"Nhãn quy tắc đã khoá so với nhãn người trên tập kiểm tra ({kap['n_labeled']} tình huống, "
                rf"{kap['n_questions']} câu hỏi, gán mù)", "tab:testkappa", "l c",
                [r"\textbf{Chỉ số}", r"\textbf{Giá trị}"], rows, small=False)))
            conf = a["confusion"]
            hdr = [r"\textbf{Người} $\backslash$ \textbf{Quy tắc}", r"\lbl{ACCEPT}", r"\lbl{REJECT}", r"\lbl{STOP}"]
            crow = [[r"\lbl{" + h + "}"] + [conf.get(f"nguoi={h} / {q}", 0) for q in ("ACCEPT", "REJECT", "STOP")]
                    for h in ("ACCEPT", "REJECT", "STOP")]
            L.append(macro("TabTestConfusion", "%\n" + table(
                "Ma trận nhầm lẫn giữa nhãn người và nhãn quy tắc trên tập kiểm tra", "tab:testconf", "l c c c",
                hdr, crow, small=False)))

    # ---- RQ1: các critic Traversal so với nhãn người ----
    h = load(MAIN / "label" / "traversal_human.json") or {}
    sample = set(kappa_ids(load(MAIN / "label" / "traversal_kappa_sample_ids.json") or {}))
    p34 = res.get("P4", {}).get("detail") or {}
    rows = []
    for g, name in [("rule", "Luật")] + [(d, llm_name(d)) for d in llm_dirs()]:
        m = (met.get(g) or {}).get("traversal", {}).get("kappa_sample_vs_human")
        crit = next((v["all"] for k, v in (kap or {}).get("vs_human", {}).items() if k.endswith(" " + g)), None)
        pr = preds_of(MAIN / "eval" / g / "traversal_pred.jsonl")
        ids = [i for i in sample if i in h and i in pr]
        if not m or not ids:
            rows.append([name] + ["--"] * 5)
            continue
        rej = [i for i in ids if h[i] == "REJECT"]
        acc = [i for i in ids if h[i] == "ACCEPT"]
        br, ba = sum(pr[i] != "ACCEPT" for i in rej), sum(pr[i] != "ACCEPT" for i in acc)
        rows.append([name, n(m["accuracy"], 2), f"{n(m['macro_f1'])} [{ci(m['ci95_by_question']['macro_f1'])}]",
                     n(crit["kappa"]) if crit else "--",
                     f"{br}/{len(rej)}", f"{ba}/{len(acc)}"])
    note = (f"McNemar trên accuracy, critic DeepSeek so với critic luật: $p = {n(p34.get('mcnemar_p'))}$."
            if p34.get("mcnemar_p") is not None else None)
    L.append(macro("TabTestCritics", "%\n" + table(
        "Các critic ở cổng đi, chấm bằng nhãn người trên tập kiểm tra (khoảng tin cậy 95\\% trong ngoặc)",
        "tab:testcritics", "l c c c c c",
        [r"\textbf{Critic}", r"\textbf{Accuracy}", r"\textbf{Macro-F1}", r"$\bm{\kappa}$",
         hd("Chặn", "bước sai"), hd("Chặn nhầm", "bước đúng")], rows,
        note=(note or "") + " Bước sai, bước đúng: tình huống người gán \\lbl{REJECT}, \\lbl{ACCEPT}.")))

    # ---- RQ2: 32 phép ghi thật ----
    rows = []
    for g, name in CRITICS:
        c = (met.get(g) or {}).get("construction") or {}
        vh = c.get("vs_human")
        if not vh:
            rows.append([name] + ["--"] * 5)
            continue
        rej = vh["per_label"].get("REJECT", {})
        rr = c.get("reject_rate_by_human_label", {})
        npass = c['pred'].get('ACCEPT', 0)
        try:
            bs, ts = (int(x) for x in str(rr.get("SUPPORTED")).split("/"))
            good = f"{ts - bs}/{npass}"
        except (ValueError, TypeError):
            good = "--"
        rows.append([name, f"{npass} / {c['pred'].get('REJECT', 0)}",
                     f"{n(vh['macro_f1'])} [{ci(vh['ci95_by_question']['macro_f1'])}]", good,
                     rr.get("SUPPORTED", "--"), f"{rr.get('UNSUPPORTED', '--')} ; {rr.get('WRONG', '--')}"])
    lab = (met.get(LLM) or {}).get("construction", {})
    if lab.get("n_labeled"):
        L.append(macro("ConsLabeled", lab["n_labeled"]))
    d6 = res.get("P6", {}).get("detail") or {}
    note = (f"Tỉ lệ phép ghi có căn cứ: khi không có cổng {wil(d6.get('no_gate'))}; trong số phép ghi critic DeepSeek "
            f"cho qua {wil(d6.get('llm_gate'))} (khoảng tin cậy Wilson trong ngoặc)." if d6 else None)
    L.append(macro("TabTestCons", "%\n" + table(
        "Các critic ở cổng ghi, chấm bằng nhãn người trên 32 phép ghi thật", "tab:testcons",
        "l c c c c c",
        [r"\textbf{Critic}", hd("Cho ghi /", "chặn"), r"\textbf{Macro-F1}", hd("Có căn cứ /", "cho ghi"),
         hd("Chặn", "nhầm"), hd("Chặn", "đúng")], rows,
        note=(note or "") + r" ``Chặn nhầm'': số phép ghi người gán \lbl{SUPPORTED} bị chặn; ``chặn đúng'': "
                            r"\lbl{UNSUPPORTED} ; \lbl{WRONG} bị chặn.")))

    # ---- P8: bảng kiểm tra Re-DocRED ----
    if aud:
        L += [macro("AuditAgree", aud["agree_gate_level"]), macro("AuditN", aud["labeled"]),
              macro("AuditCI", ci(aud["agree_ci95"])), macro("AuditErr", pct(aud["label_error_rate"]))]
        rows = [[CELL_VI.get(k, k), v] for k, v in sorted(aud["by_cell"].items(), key=lambda kv: list(CELL_VI).index(kv[0])
                                                                                     if kv[0] in CELL_VI else 99)]
        rows.append([r"\textbf{Tổng}", rf"\textbf{{{aud['agree_gate_level']}/{aud['labeled']}}} ({ci(aud['agree_ci95'])})"])
        L.append(macro("TabAudit", "%\n" + table(
            "Bảng kiểm tra 50 mục Re-DocRED: số mục nhãn dựng khớp nhãn người ở mức cổng (cho ghi / chặn)",
            "tab:redocred-audit", "l c", [r"\textbf{Ô}", r"\textbf{Khớp}"], rows, small=False)))

    # ---- Re-DocRED: mọi critic, kèm mức khớp với nhãn người trên bảng kiểm tra ----
    gold = {i: r for i, r in ((x["id"], x) for x in jsonl(RED / "construction.jsonl"))}
    hum = audit_labels()
    rows = []
    for g, name in [("rule", "Luật"), ("schema", "Schema")] + \
            [(d.name, llm_name(d.name)) for d in sorted((RED / "eval").glob("llm-*"), key=lambda d: (d.name != LLM, d.name))
             if d.is_dir()]:
        pr = preds_of(RED / "eval" / g / "construction_pred.jsonl")
        mm = (load(RED / "eval" / g / "metrics.json") or {}).get("construction", {}).get("vs_human")
        if not pr or not mm:
            continue
        pos = [i for i, x in gold.items() if x["ctrl"] == "SUPPORTED" and i in pr]
        neg = [i for i, x in gold.items() if x["ctrl"] != "SUPPORTED" and i in pr]
        ap = sum(pr[i] == "ACCEPT" for i in pos)
        rn = sum(pr[i] != "ACCEPT" for i in neg)
        ha = [i for i in hum if i in pr]
        agree = sum((pr[i] == "ACCEPT") == (hum[i] == "SUPPORTED") for i in ha)
        rows.append([name, f"{ap}/{len(pos)}", f"{rn}/{len(neg)}",
                     f"{n(mm['macro_f1'])} [{ci(mm['ci95_by_question']['macro_f1'])}]", f"{agree}/{len(ha)}" if ha else "--"])
    if rows:
        L.append(macro("TabRedocredCritics", "%\n" + table(
            "Các critic trên bộ Re-DocRED: nhãn dựng (300 mục) và nhãn người (bảng kiểm tra 50 mục)",
            "tab:redocred-critics", "l c c c c",
            [r"\textbf{Critic}", hd("Cho qua", "mục đúng"), hd("Chặn", "mục sai"), hd("Macro-F1", "(nhãn dựng)"),
             hd("Khớp người", "(50 mục)")], rows)))

    for name in ["TabTestKappa", "TabTestConfusion", "TabAudit", "TabRedocredCritics"]:
        if not any(x.startswith(rf"\newcommand{{\{name}}}") for x in L):
            L.append(macro(name, r"\chuaviet{Chưa có số liệu: chạy scripts/finalize\_results.py.}"))
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    OUT_EN.write_text(to_english("\n".join(L) + "\n"), encoding="utf-8")
    print(f"Đã ghi {OUT.relative_to(ROOT)}: {passed} đạt, {failed} không đạt / {len(res)} dự đoán")


if __name__ == "__main__":
    sys.exit(main())
