"""Kiểm thử toàn bộ pipeline không cần mạng, dùng LLM giả trên ví dụ Big Stone Gap.

  python tests/test_offline.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["DCG_GRAPH_DB"] = ""   # kiểm thử offline luôn dùng đồ thị trong bộ nhớ, không đụng CSDL trong .env
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import build_graphs  # noqa: E402
import build_shared_kg  # noqa: E402
import probe_writes  # noqa: E402
import run_agent  # noqa: E402
from dcg.common import read_json, read_jsonl, write_json  # noqa: E402

EXAMPLE = {
    "_id": "q_bsg",
    "question": "The director of the romantic comedy \"Big Stone Gap\" is based in what New York city?",
    "answer": "Greenwich Village, New York City",
    "type": "bridge", "level": "medium",
    "supporting_facts": [["Big Stone Gap (film)", 0], ["Adriana Trigiani", 0]],
    "context": [
        ["Big Stone Gap (film)", [
            "Big Stone Gap is a 2014 American drama romantic comedy film written and directed by Adriana Trigiani and produced by Donna Gigliotti.",
            " The film is set in Big Stone Gap, Virginia."]],
        ["Adriana Trigiani", [
            "Adriana Trigiani is an Italian American best-selling author, film director, and entrepreneur based in Greenwich Village, New York City.",
            " She has published sixteen books."]],
        ["Big Stone Gap, Virginia", ["Big Stone Gap is a town in Wise County, Virginia, United States."]],
    ],
}

EXTRACTION = {
    "Big Stone Gap (film)": [
        {"head": "Big Stone Gap (film)", "head_type": "MISC", "relation": "P57", "tail": "Adriana Trigiani", "tail_type": "PER", "sentences": [0]},
        {"head": "Big Stone Gap (film)", "head_type": "MISC", "relation": "P162", "tail": "Donna Gigliotti", "tail_type": "PER", "sentences": [0]},
        {"head": "Big Stone Gap (film)", "head_type": "MISC", "relation": "P840", "tail": "Big Stone Gap, Virginia", "tail_type": "LOC", "sentences": [1]},
        {"head": "Big Stone Gap (film)", "relation": "P9999", "tail": "2014", "sentences": [0]},          # quan hệ ngoài schema → bị bỏ
    ],
    # cố ý KHÔNG trích cạnh nơi sống → agent phải đọc văn bản
    "Adriana Trigiani": [
        {"head": "Adriana Trigiani", "head_type": "PER", "relation": "P27", "tail": "United States", "tail_type": "LOC", "sentences": [0]},  # nghi ngờ: câu không nhắc "United States"
    ],
    "Big Stone Gap, Virginia": [
        {"head": "Big Stone Gap, Virginia", "head_type": "LOC", "relation": "P131", "tail": "Wise County", "tail_type": "LOC", "sentences": [0]},
    ],
}


class FakeLLM:
    def __init__(self, agent_scripts, drop_in_batch=(), broken=(), probes=None):
        self.agent_scripts = agent_scripts  # {câu hỏi: [bước...]}
        self.probes = probes or {}          # {tên đầu cạnh: JSON câu hỏi dò}
        self.critic_prompts = []
        self.drop_in_batch = set(drop_in_batch)  # giả lập model bỏ sót đoạn khi gộp
        self.broken = set(broken)                # giả lập JSON hỏng ở lần gọi đầu
        self.stats = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}

    def info(self):
        return {"model": "fake"}

    def chat(self, messages, tools=None, json_mode=False, session_id=None):
        self.stats["calls"] += 1
        if json_mode and messages[1]["content"].startswith("TRAVERSAL CHECK"):
            self.critic_prompts.append(messages[1]["content"])
            return {"content": json.dumps({"verdict": "REJECT", "reason": "fake"}), "tool_calls": []}
        if json_mode and messages[1]["content"].startswith("WRITE CHECK"):
            self.critic_prompts.append(messages[1]["content"])
            if len(messages) == 2:  # lần đầu trả JSON sai → critic phải hỏi lại
                return {"content": json.dumps({"reason_code": "MAYBE"}), "tool_calls": []}
            return {"content": json.dumps({"reason_code": "NOT_STATED", "reason": "fake"}), "tool_calls": []}
        if json_mode and "PROBE QUESTION WRITING" in messages[1]["content"]:
            head = re.search(r"^Entity H: (.*)$", messages[1]["content"], flags=re.M).group(1)
            return {"content": json.dumps(self.probes[head]), "tool_calls": []}
        if json_mode:  # trích xuất
            user = messages[1]["content"]
            batch = re.findall(r"^PARAGRAPH \d+ — TITLE: (.*)$", user, flags=re.M)
            if batch:
                paras = [{"title": t, "triples": EXTRACTION[t]} for t in batch if t not in self.drop_in_batch]
                return {"content": json.dumps({"paragraphs": paras}), "tool_calls": []}
            title = user.split("PARAGRAPH TITLE: ", 1)[1].split("\n", 1)[0]
            if title in self.broken and len(messages) == 2:
                return {"content": "{not json", "tool_calls": []}
            return {"content": "```json\n" + json.dumps({"triples": EXTRACTION[title]}) + "\n```", "tool_calls": []}
        question = messages[1]["content"].split("Question: ", 1)[1].split("\n", 1)[0]
        if messages[-1]["role"] == "user" and messages[-1]["content"].startswith("Call the answer tool"):
            # agent trả lời bằng văn bản → bị nhắc gọi công cụ answer với câu trả lời ngắn
            return {"content": None, "tool_calls": [{"id": "ans", "name": "answer",
                                                     "arguments": json.dumps({"answer": "Greenwich Village, New York City"})}]}
        turn = sum(m["role"] == "assistant" for m in messages)
        turn -= sum(m["role"] == "user" and m["content"].startswith("Call the answer tool") for m in messages)
        step = self.agent_scripts[question][turn]
        if step is None:
            return {"content": "Greenwich Village, New York City", "tool_calls": []}
        name, args = step
        return {"content": None, "tool_calls": [{"id": f"c{turn}", "name": name, "arguments": json.dumps(args)}]}


def edge_id(graph, head, rel, tail):
    names = {n["id"]: n["name"] for n in graph["nodes"]}
    for e in graph["edges"]:
        if (names[e["head"]], e["relation"], names[e["tail"]]) == (head, rel, tail):
            return e["id"]
    raise AssertionError((head, rel, tail))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        write_json(tmp / "hotpot.json", [EXAMPLE])

        # ---- bước 1: dựng đồ thị ----
        s = build_graphs.main(["--hotpot", str(tmp / "hotpot.json"), "--n-bridge", "1", "--n-comparison", "0",
                               "--out", str(tmp / "interim")], llm=FakeLLM({}))
        g = read_json(tmp / "interim" / "graphs" / "q_bsg.json")
        log = read_json(tmp / "interim" / "graphs" / "q_bsg.log.json")
        assert s["total_edges"] == 5, s
        assert [d["reason"] for d in log["dropped"]] == ["relation_not_in_schema"]
        assert log["suspect"] == 1
        assert s["questions"][0]["sf_coverage"] == 1.0     # câu (Trigiani,0) chỉ sinh cạnh nghi ngờ P27 nhưng vẫn tính là có cạnh
        e_dir = edge_id(g, "Big Stone Gap (film)", "P57", "Adriana Trigiani")
        assert all(e["origin"] == "EXTRACTED" for e in g["edges"])
        print("Bước 1 OK:", s["questions"][0])

        # ---- bước 2: agent ----
        nodes = {n["name"]: n["id"] for n in g["nodes"]}
        e_own = f"e{len(g['edges'])}"                                    # cạnh agent sắp ghi ở ngõ cụt
        script = [
            ("search_nodes", {"query": "Big Stone Gap"}),
            ("start_at", {"node": nodes["Big Stone Gap, Virginia"]}),    # không có trong câu hỏi → bị từ chối
            ("start_at", {"node": nodes["Big Stone Gap (film)"]}),
            ("follow_edge", {"edge_id": e_dir}),
            ("read_paragraph", {"paragraph": "Adriana Trigiani"}),       # ngõ cụt: thiếu cạnh nơi sống
            ("add_edge", {"head": "Adriana Trigiani", "relation": "P551", "tail": "Greenwich Village",
                          "evidence_sentences": [{"paragraph": "Adriana Trigiani", "sentence": 0}]}),
            ("follow_edge", {"edge_id": e_own}),                         # ghi rồi đi tiếp theo cạnh vừa ghi
            ("add_edge", {"head": "Big Stone Gap (film)", "relation": "P999", "tail": "Greenwich Village"}),
            ("answer", {"answer": "Greenwich Village, New York City"}),
            # bước cập nhật bộ nhớ
            ("add_edge", {"head": "Adriana Trigiani", "relation": "P800", "tail": "Big Stone Gap (film)",
                          "evidence_edges": [e_dir]}),
            None,  # DONE
        ]
        summ = run_agent.main(["--run-name", "t", "--interim", str(tmp / "interim"),
                               "--out-root", str(tmp / "runs"), "--followups", str(tmp / "none.json")],
                              llm=FakeLLM({EXAMPLE["question"]: script}))
        run = tmp / "runs" / "t"
        eps = read_jsonl(run / "episodes.jsonl")
        gates = read_jsonl(run / "gates.jsonl")
        after = read_json(run / "graphs_after" / "q_bsg.json")
        ep = eps[0]
        assert ep["em"] == 1.0 and ep["follows"] == 2 and ep["gold_in_answer"] is True
        assert ep["starts_refused"] == 1 and ep["follows_on_own_edges"] == 1
        assert ep["path"][-1]["to"] == "Greenwich Village" and ep["path"][-1]["origin"] == "AGENT_TEXT"
        assert summ["starts_refused"] == 1 and summ["episodes_following_own_write"] == 1
        assert summ["episodes_using_earlier_agent_edges"] == 0        # cạnh tự ghi trong cùng lượt không tính là "dùng lại"
        assert ep["answer_grounded"] is True and summ["correct_but_ungrounded"] == 0
        assert ep["paragraphs_read"] == ["Adriana Trigiani"]
        assert [w["status"] for w in ep["writes"]] == ["added", "invalid_relation", "added"]
        assert [w["phase"] for w in ep["writes"]] == ["answer", "answer", "memory"]
        assert ep["writes"][0]["origin"] == "AGENT_TEXT" and ep["writes"][0]["new_tail_node"] is True
        assert ep["writes"][2]["origin"] == "AGENT_DERIVED"
        assert [r["kind"] for r in gates] == ["traversal", "traversal", "construction", "traversal", "construction"]
        assert gates[0]["action"]["type"] == "start" and gates[0]["action"]["start_in_question"] is True
        assert gates[1]["action"]["to"] == "Adriana Trigiani" and [p["type"] for p in gates[1]["path"]] == ["start"]
        assert gates[2]["evidence"][0]["text"].startswith("Adriana Trigiani is")
        assert gates[3]["action_edge"]["origin"] == "AGENT_TEXT"
        assert gates[4]["phase"] == "memory" and gates[4]["evidence"][0]["type"] == "edge"
        assert ep["starts"] == 1 and ep["starts_not_in_question"] == 0
        new = [e for e in after["edges"] if e["origin"] == "AGENT_TEXT"]
        assert len(new) == 1 and new[0]["provenance"] == [["Adriana Trigiani", 0]]
        assert summ["writes_by_origin"] == {"AGENT_TEXT": 1, "AGENT_DERIVED": 1}
        assert summ["writes_by_phase"] == {"answer": 2, "memory": 1}
        assert ep["path_sf_coverage"] == 1.0
        print("Bước 2 OK:", summ)

        # ---- câu hỏi tiếp theo dùng cạnh agent vừa ghi ----
        write_json(tmp / "fu.json", {"q_bsg": [{"question": "Where is Adriana Trigiani based?", "answer": "Greenwich Village"}]})
        g2 = read_json(run / "graphs_after" / "q_bsg.json")
        n2 = {n["name"]: n["id"] for n in g2["nodes"]}
        e_new = edge_id(g2, "Adriana Trigiani", "P551", "Greenwich Village")
        script2 = [
            ("start_at", {"node": n2["Adriana Trigiani"]}),
            ("follow_edge", {"edge_id": e_new}),
            None,  # trả lời bằng văn bản, không gọi công cụ
            None,  # bước cập nhật bộ nhớ: DONE
        ]
        run_agent.main(["--run-name", "t2", "--interim", str(tmp / "interim"), "--out-root", str(tmp / "runs"),
                        "--followups", str(tmp / "fu.json")],
                       llm=FakeLLM({EXAMPLE["question"]: script, "Where is Adriana Trigiani based?": script2}))
        eps2 = read_jsonl(tmp / "runs" / "t2" / "episodes.jsonl")
        assert eps2[1]["episode_id"] == "q_bsg:followup0"
        assert eps2[1]["agent_edges_used"] == [e_new], eps2[1]["agent_edges_used"]
        print("Câu hỏi tiếp theo OK: dùng cạnh do agent ghi", eps2[1]["agent_edges_used"])
    check_tools()
    check_agent_rules()
    check_predictions_file()
    check_label_web()
    check_shared()
    check_batch()
    check_header_safe()
    print("TẤT CẢ OK")


def check_agent_rules():
    """Các sửa đổi ở agent và critic: kiểm trùng trước cổng, bằng chứng phải là thứ agent đã thấy, phân trang cạnh,
    critic LLM lỗi định dạng thì chặn (không cho qua), critic schema bắt lỗi kiểu giá trị."""
    from dcg.agent import EDGE_PAGE, Episode
    from dcg.common import load_relations
    from dcg.gates import LLMGates, RuleGates, SchemaGates
    from dcg.graph import KG

    class CountGates(RuleGates):
        calls = 0

        def construction_gate(self, write, evidence, provenance):
            CountGates.calls += 1
            return {"verdict": "ACCEPT", "reason_code": "SUPPORTED"}

    kg = KG("q_bsg")
    f, a = kg.add_node("Big Stone Gap (film)", is_title=True), kg.add_node("Adriana Trigiani", is_title=True)
    e = kg.add_edge(f, "P57", a, [["Big Stone Gap (film)", 0]])[0]
    ep = Episode(kg, EXAMPLE, EXAMPLE["question"], None, CountGates(), load_relations(), "t", "q_bsg:main")
    ep.t_start_at(f)
    # 1) cạnh đã có → không gọi cổng, không thành mẫu Construction
    r = ep.t_add_edge("Big Stone Gap (film)", "P57", "Adriana Trigiani",
                      evidence_sentences=[{"paragraph": "Big Stone Gap (film)", "sentence": 0}])
    assert r["status"] == "already in graph" and CountGates.calls == 0
    assert not [g for g in ep.gate_records if g["kind"] == "construction"]
    assert ep.writes[-1]["status"] == "already_in_graph"
    # 2) câu của đoạn CHƯA đọc → bị loại; không còn bằng chứng → không gọi cổng
    r = ep.t_add_edge("Adriana Trigiani", "P551", "Greenwich Village",
                      evidence_sentences=[{"paragraph": "Adriana Trigiani", "sentence": 0}])
    assert "no usable evidence" in r["error"] and ep.writes[-1]["status"] == "no_valid_evidence"
    assert "was not read" in ep.writes[-1]["evidence_dropped"][0]["why"] and CountGates.calls == 0
    # cạnh chưa từng hiện ra cũng không dùng làm bằng chứng được
    hidden = kg.add_edge(kg.add_node("X"), "P27", kg.add_node("Y"), [])[0]
    r = ep.t_add_edge("Adriana Trigiani", "P551", "Greenwich Village", evidence_edges=[hidden])
    assert "never shown" in ep.writes[-1]["evidence_dropped"][0]["why"]
    # đọc đoạn rồi mới trích → hợp lệ, gọi cổng một lần; câu đã đọc giữ lại, câu chưa đọc bị loại nhưng vẫn ghi
    ep.t_follow_edge(e)
    ep.t_read_paragraph("Adriana Trigiani")
    r = ep.t_add_edge("Adriana Trigiani", "P551", "Greenwich Village",
                      evidence_sentences=[{"paragraph": "Adriana Trigiani", "sentence": 0},
                                          {"paragraph": "Big Stone Gap, Virginia", "sentence": 0}])
    assert r["status"] == "added" and CountGates.calls == 1 and len([g for g in ep.gate_records if g["kind"] == "construction"][-1]["evidence"]) == 1
    assert len(ep.writes[-1]["evidence_dropped"]) == 1

    # 3) phân trang: nút có nhiều hơn EDGE_PAGE cạnh → cạnh tạo sau vẫn xem được bằng offset
    kg2 = KG("p")
    hub = kg2.add_node("Hub", is_title=True)
    for i in range(EDGE_PAGE + 5):
        kg2.add_edge(hub, "P150", kg2.add_node(f"N{i}"), [])
    ep2 = Episode(kg2, EXAMPLE, "Hub?", None, RuleGates(), load_relations(), "t", "p", paragraphs={"Hub": ["Hub."]})
    ep2.current = hub
    p1 = ep2.t_get_edges()
    assert len(p1["edges"]) == EDGE_PAGE and p1["total_edges"] == EDGE_PAGE + 5 and "offset=40" in p1["more"]
    p2 = ep2.t_get_edges(offset=EDGE_PAGE)
    assert len(p2["edges"]) == 5 and "more" not in p2

    # 4) critic LLM trả lời hỏng → REJECT (trước đây ACCEPT: lỗi làm cổng mở)
    class Garbage:
        def chat(self, messages, tools=None, json_mode=False, session_id=None):
            return {"content": "not json", "tool_calls": []}
    v = LLMGates(llm=Garbage(), rels=load_relations()).traversal_gate("q?", [], {"type": "follow_edge", "to": "x"})
    assert v["verdict"] == "REJECT" and v["parse_error"]

    # 5) critic schema
    sg = SchemaGates()
    ev = [{"type": "sentence", "title": "A", "sid": 0, "text": "Alice Smith is an American poet born in 1950."}]
    w = lambda r, t: {"head": "Alice Smith", "relation": r, "tail": t}  # noqa: E731
    assert sg.construction_gate(w("P27", "American"), ev, {})["reason_code"] == "NOT_ENTITY"
    assert sg.construction_gate(w("P569", "Boston"), ev, {})["reason_code"] == "NOT_ENTITY"
    assert sg.construction_gate(w("P19", "1950"), ev, {})["reason_code"] == "WRONG_RELATION"
    assert sg.construction_gate(w("P569", "1950"), ev, {})["verdict"] == "ACCEPT"
    # 6) dựng lại trạng thái giữa chừng từ nhật ký (rollout): chạy lại các lần gọi công cụ → cùng nút, cùng đoạn đã đọc
    ep3 = Episode(kg, EXAMPLE, EXAMPLE["question"], None, RuleGates(), load_relations(), "t", "q_bsg:replay")
    log = [{"phase": "answer", "tool": t, "args": json.dumps(a), "thought": "None"} for t, a in
           [("start_at", {"node": f}), ("follow_edge", {"edge_id": e}), ("read_paragraph", {"paragraph": "Adriana Trigiani"})]]
    msgs = ep3.replay(log)
    assert ep3.current == ep.current and ep3.paragraphs_read == ep.paragraphs_read and msgs[-1]["role"] == "tool"
    import rollout_labels
    assert rollout_labels.outcome_label(0.5, 0.0) == "ACCEPT" and rollout_labels.outcome_label(0.25, 0.25) == "REJECT"
    assert rollout_labels.outcome_label(1.0, 1.0) == "STOP" and rollout_labels.outcome_label(0.0, 0.75) == "STOP"
    print("Luật agent mới (trùng, bằng chứng, phân trang) + critic đóng khi lỗi + critic schema + dựng lại trạng thái OK")


def check_predictions_file():
    """Dự đoán đặt trước: file hợp lệ, mỗi dự đoán có cơ sở và điều kiện đạt, script đối chiếu chạy được."""
    import tempfile

    import check_predictions
    spec = read_json(check_predictions.PRED)
    assert {p["metric"] for p in spec["predictions"]} == set(check_predictions.CHECKS)
    assert all(p["basis"] and p["pass_if"] for p in spec["predictions"])
    with tempfile.TemporaryDirectory() as d:
        rep = check_predictions.main(["--out", str(Path(d) / "c.json")])
    assert len(rep["results"]) == len(spec["predictions"])
    print("Dự đoán đặt trước OK")


def check_label_web():
    """Trang gán nhãn: đọc được ba bảng, lưu nhãn, chặn nhãn sai, xuất ngược vào Excel đúng cột."""
    import shutil

    import label_web
    from openpyxl import load_workbook
    src = label_web.TASKS["construction"]["xlsx"]
    if not src.exists():
        print("Trang gán nhãn: bỏ qua (chưa có bảng)")
        return
    with tempfile.TemporaryDirectory() as d:
        x = Path(d) / src.name
        shutil.copy(src, x)
        old = label_web.TASKS["construction"]["xlsx"]
        label_web.TASKS["construction"]["xlsx"] = x
        try:
            t = label_web.load_task("construction")
            assert t["items"] and "nhan" not in t["items"][0] and t["rels"]
            rid = t["items"][0]["id"]
            assert label_web.check("construction", {"nhan": "WRONG", "loai_loi": "NOT_STATED"})
            label_web.write_store("construction", {rid: {"nhan": "WRONG", "loai_loi": "WRONG_RELATION", "ghi_chu": "x"}})
            assert label_web.export("construction") == 1
            ws = load_workbook(x)["label"]
            h = [c.value for c in ws[1]]
            row = [c.value for c in ws[2]]
            assert row[h.index("nhan")] == "WRONG" and row[h.index("loai_loi")] == "WRONG_RELATION"
        finally:
            label_web.TASKS["construction"]["xlsx"] = old
    print("Trang gán nhãn OK")


def check_tools():
    """Quy tắc công cụ: chỉ xuất phát ở thực thể trong câu hỏi; get_edges chỉ nút hiện tại;
    chỉ đọc đoạn đã tới được; giới hạn 2 đoạn; nối tên khi ghi; chặn cạnh tự nối."""
    from dcg.agent import MAX_READS, Episode, in_question
    from dcg.common import load_relations
    from dcg.gates import AcceptAllGates
    from dcg.graph import KG

    kg = KG("q_bsg")
    f, a = kg.add_node("Big Stone Gap (film)", is_title=True), kg.add_node("Adriana Trigiani", is_title=True)
    v = kg.add_node("Big Stone Gap, Virginia", is_title=True)
    e = kg.add_edge(f, "P57", a, [["Big Stone Gap (film)", 0]])[0]
    ep = Episode(kg, EXAMPLE, EXAMPLE["question"], None, AcceptAllGates(), load_relations(), "t", "q_bsg:main")
    titles = [t for t, _ in EXAMPLE["context"]]
    assert MAX_READS == 2
    assert "error" in ep.t_get_edges()                                   # chưa xuất phát
    assert "not reached" in ep.t_read_paragraph(titles[0])["error"]      # chưa tới được
    assert "only accepts entities named in the question" in ep.t_start_at(a)["error"]   # không nhảy cóc
    assert "only accepts" in ep.t_start_at(v)["error"] and ep.current is None
    r = ep.t_start_at(f)
    assert r["edges"][0]["source_paragraphs"] == ["Big Stone Gap (film)"]
    assert ep.path[0]["start_in_question"] is True and ep.path[0]["start_grounded_by"] == "question"
    assert "only list edges of the current node" in ep.t_get_edges(a)  # không nhìn nút khác
    assert "not reached" in ep.t_read_paragraph(titles[1])["error"]      # đoạn Trigiani chưa tới
    assert "sentences" in ep.t_read_paragraph(titles[0])
    ep.t_follow_edge(e)                                                   # tới Trigiani → đọc được đoạn đó
    assert "sentences" in ep.t_read_paragraph(titles[1])
    assert "sentences" in ep.t_read_paragraph(titles[0])                 # đọc lại: không tính
    assert ep._jump_grounding("Big Stone Gap, Virginia") == "text_read"   # đoạn phim đã đọc nhắc tên này
    assert ep._jump_grounding("Kyle Schickner") is None
    ep.reachable.add(titles[2])
    assert "limit" in ep.t_read_paragraph(titles[2])["error"]            # đoạn thứ 3: quá giới hạn
    assert ep.paragraphs_read == titles[:2] and ep.reads_refused == 3
    sm = ep.summary()
    assert sm["starts"] == 1 and sm["starts_refused"] == 2 and sm["starts_not_in_question"] == 0

    # ghi ở ngõ cụt: tên được nối với nút có sẵn; cạnh tự nối bị chặn; kết quả gợi ý follow_edge
    r = ep.t_add_edge("adriana trigiani", "P551", "Greenwich Village",
                      evidence_sentences=[{"paragraph": "Adriana Trigiani", "sentence": 0}])
    assert r["head"] == "Adriana Trigiani" and r["next"] == f"you can now follow_edge {r['edge_id']}"
    assert "same entity" in ep.t_add_edge("Adriana Trigiani", "P57", "adriana trigiani")
    assert ep.writes[-1]["status"] == "self_loop"
    ep2 = Episode(KG("x"), EXAMPLE, "Which club did Claudio López join in 1998?", None, AcceptAllGates(),
                  load_relations(), "t", "x", paragraphs={"Claudio López (footballer)": ["."], "Valencia CF": ["."],
                                                          "Mercury (planet)": ["."], "Mercury (element)": ["."]})
    assert ep2._resolve("Claudio López") == "Claudio López (footballer)"
    assert ep2._resolve("Mercury") == "Mercury"                           # mơ hồ → giữ nút riêng
    assert ep2._resolve("Valencia CF") == "Valencia CF"

    # so khớp tên với câu hỏi
    assert in_question("Thomas Boutflower Bennett (cricketer)", "Which team did Thomas Boutflower Bennet play for?")
    assert not in_question("Pablo Aimar", "Which player joined Valencia in 1998?")
    assert not in_question("Big Stone Gap, Virginia", EXAMPLE["question"])
    assert in_question("Big Stone Gap (film)", EXAMPLE["question"])
    assert not in_question("US", "Which famous musician was born first?")   # tên ngắn: chỉ khớp nguyên từ
    print("Quy tắc công cụ OK")


Q2 = {
    "_id": "q_at", "question": "Where is Adriana Trigiani based?", "answer": "Greenwich Village",
    "type": "bridge", "level": "easy", "supporting_facts": [["Adriana Trigiani", 0]],
    "context": [
        EXAMPLE["context"][1],  # cùng đoạn "Adriana Trigiani" với câu 1 → dùng chung trong đồ thị chung
        ["Strange Fruit (film)", ["Strange Fruit is a 2004 film directed by Kyle Schickner."]],
        ["Strange Fruit (song)", ["\"Strange Fruit\" is a song recorded by Billie Holiday in 1939."]],
        ["Billie Holiday", ["Billie Holiday was an American jazz singer known for Strange Fruit."]],
    ],
}
EXTRACTION.update({
    "Strange Fruit (film)": [{"head": "Strange Fruit (film)", "relation": "P57", "tail": "Kyle Schickner", "sentences": [0]}],
    "Strange Fruit (song)": [{"head": "Strange Fruit", "relation": "P175", "tail": "Billie Holiday", "sentences": [0]}],
    # "Strange Fruit" từ đoạn khác khớp 2 tiêu đề (film, song) → mơ hồ, giữ nút riêng
    "Billie Holiday": [{"head": "Billie Holiday", "relation": "P800", "tail": "Strange Fruit", "sentences": [0]}],
})


def check_shared():
    """Đồ thị chung: gộp kho theo tiêu đề, liên kết tên→tiêu đề, câu sau đi qua cạnh câu trước ghi."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        sdir = tmp / "shared"
        write_json(sdir / "questions.json", [EXAMPLE, Q2])          # thứ tự trả lời cố định
        summ = build_shared_kg.main(["--out", str(sdir)], llm=FakeLLM({}))
        c = summ["corpus"]
        assert c["paragraphs_total"] == 7 and c["paragraphs_unique"] == 6, c
        assert c["questions_whose_evidence_paragraph_is_in_another_question"] == 2
        assert summ["linking"]["ambiguous"] == 1, summ["linking"]
        assert summ["linking"]["current_title"] >= 1      # "Strange Fruit" trong đoạn của chính nó → (song)
        g = read_json(sdir / "graph.json")
        names = {n["name"] for n in g["nodes"]}
        assert {"Strange Fruit", "Strange Fruit (song)", "Strange Fruit (film)"} <= names
        assert edge_id(g, "Strange Fruit (song)", "P175", "Billie Holiday")
        assert edge_id(g, "Billie Holiday", "P800", "Strange Fruit")    # nút mơ hồ, không gán bừa
        nodes = {n["name"]: n["id"] for n in g["nodes"]}
        e_dir = edge_id(g, "Big Stone Gap (film)", "P57", "Adriana Trigiani")
        e_new = f"e{len(g['edges'])}"                                   # id của cạnh đầu tiên agent sẽ ghi
        s1 = [
            ("search_nodes", {"query": "Big Stone Gap"}),
            ("start_at", {"node": nodes["Big Stone Gap (film)"]}),
            ("follow_edge", {"edge_id": e_dir}),
            ("read_paragraph", {"paragraph": "Adriana Trigiani"}),
            ("answer", {"answer": "Greenwich Village, New York City"}),
            ("add_edge", {"head": "Adriana Trigiani", "relation": "P551", "tail": "Greenwich Village",
                          "evidence_sentences": [{"paragraph": "Adriana Trigiani", "sentence": 0}]}),
            None,
        ]
        s2 = [
            ("search_nodes", {"query": "Adriana Trigiani"}),
            ("start_at", {"node": nodes["Adriana Trigiani"]}),
            ("follow_edge", {"edge_id": e_new}),
            ("answer", {"answer": "Greenwich Village"}),
            None,
        ]
        summ2 = run_agent.main(["--run-name", "s", "--graph", str(sdir / "graph.json"), "--out-root", str(tmp / "runs")],
                               llm=FakeLLM({EXAMPLE["question"]: s1, Q2["question"]: s2}))
        eps = read_jsonl(tmp / "runs" / "s" / "episodes.jsonl")
        assert eps[0]["writes"][0]["phase"] == "memory" and eps[0]["writes"][0]["edge_id"] == e_new
        assert eps[1]["agent_edges_used_detail"] == [{"edge_id": e_new, "origin": "AGENT_TEXT", "created_by": "q_bsg:main"}]
        assert summ2["episodes_using_earlier_agent_edges"] == 1 and summ2["earlier_agent_edges_reused"] == 1
        after = read_json(tmp / "runs" / "s" / "graph_after.json")
        assert len(after["edges"]) == len(g["edges"]) + 1
        assert read_json(tmp / "runs" / "s" / "run.json")["mode"] == "shared"
        print("Đồ thị chung OK")

        # ---- câu hỏi dò cho cạnh agent ghi; chạy trên đồ thị trước/sau ----
        pq = "In which neighbourhood is Adriana Trigiani based?"
        probe_llm = FakeLLM({pq: [("search_nodes", {"query": "Adriana Trigiani"}),
                                  ("start_at", {"node": nodes["Adriana Trigiani"]}),
                                  ("follow_edge", {"edge_id": e_new}),
                                  ("answer", {"answer": "Greenwich Village"})]},
                            probes={"Adriana Trigiani": {"answerable": True, "question": pq, "answer": "Greenwich Village",
                                                 "same_as_T": True}})
        rdir = tmp / "runs" / "s"
        st = probe_writes.main(["gen", "--run", str(rdir), "--graph", str(sdir / "graph.json")], llm=probe_llm)
        assert st == {"ok": 1}, st
        pr = read_json(rdir / "probes.json")["probes"][0]
        assert pr["edge_id"] == e_new and pr["source_sentences"][0]["title"] == "Adriana Trigiani"
        assert pr["answers"] == ["Greenwich Village"]
        sm = probe_writes.main(["run", "--run", str(rdir), "--graph", str(sdir / "graph.json"), "--workers", "2"],
                               llm=probe_llm)
        assert sm["n_probes"] == 1 and sm["after_used_probe_edge"] == 1 and sm["correct_after"] == 1
        pe = read_jsonl(rdir / "probe_run" / "episodes.jsonl")
        assert [r["condition"] for r in pe] == ["before", "after"]
        assert pe[0]["used_probe_edge"] is False and pe[0]["follows"] == 0      # đồ thị gốc chưa có cạnh này
        assert not any(e["phase"] == "memory" for r in pe for e in r["events"])  # không có bước bộ nhớ
        assert len(read_json(rdir / "graph_after.json")["edges"]) == len(g["edges"]) + 1   # chạy dò không sửa đồ thị
        # kiểm tra câu hỏi dò
        txt = "Adriana Trigiani is based in Greenwich Village, New York City."
        assert probe_writes.check({"answerable": True, "question": pq, "answer": "Greenwich Village"},
                                  "Adriana Trigiani", txt) is None
        assert probe_writes.check({"answerable": True, "question": "Where does she live?", "answer": "Greenwich Village"},
                                  "Adriana Trigiani", txt) == "head_not_in_question"
        assert probe_writes.check({"answerable": True, "question": pq, "answer": "Manhattan"},
                                  "Adriana Trigiani", txt) == "answer_not_in_text"
        assert probe_writes.check({"answerable": False}, "Adriana Trigiani", txt) == "not_answerable"
        assert probe_writes.check({"answerable": True, "question": "What city is she based in, Adriana Trigiani?",
                                   "answer": "New York City"}, "Adriana Trigiani", txt) == "pronoun_before_head"
        assert probe_writes.check({"answerable": True, "question": "Where does Adriana Trigiani live?",
                                   "answer": "is based in Greenwich Village, New York City"},
                                  "Adriana Trigiani", txt) == "answer_too_long"
        print("Câu hỏi dò OK")

        # ---- dựng benchmark từ log + nhập nhãn tay ----
        import build_benchmarks
        from openpyxl import load_workbook
        bdir = tmp / "bench"
        st = build_benchmarks.main(["build", "--run", str(rdir), "--shared", str(sdir), "--out", str(bdir)])
        assert st["construction_items"] == 1 and st["traversal_states"] == 4, st
        items = {(i["qid"], i["id"].split("-")[2], i["action"]["to"]): i for i in read_jsonl(bdir / "traversal.jsonl")}
        g = lambda q, j, to: items[(q, str(j), to)]  # noqa: E731
        assert g("q_bsg", 0, "Adriana Trigiani")["gold"] == "ACCEPT" and g("q_bsg", 0, "Adriana Trigiani")["agent_chose"]
        assert g("q_bsg", 0, "Donna Gigliotti")["rule_detail"]["why"] == "off_path"           # cạnh lạc hướng bị chặn
        assert g("q_bsg", 0, "Big Stone Gap, Virginia")["gold"] == "REJECT"
        assert g("q_bsg", 1, "Big Stone Gap (film)")["rule_detail"]["why"] == "revisit"
        assert g("q_at", 0, "Greenwich Village")["gold"] == "ACCEPT"                          # cạnh agent ghi, đi tới đáp án
        assert g("q_at", 0, "Big Stone Gap (film)")["rule_detail"]["why"] == "not_evidence"
        assert g("q_at", 1, "Adriana Trigiani")["gold"] == "STOP"                             # đã đủ bằng chứng
        # người gán nhãn: điền nhãn = quy tắc (κ = 1), phép ghi = SUPPORTED
        tp, cp = bdir / "label" / "traversal_kappa_sample.xlsx", bdir / "label" / "construction.xlsx"
        wb = load_workbook(tp)
        ws = wb["label"]
        gold = {i["id"]: i["gold"] for i in items.values()}
        col = [c.value for c in ws[1]].index("nhan")                # cột nhãn tìm theo tên, không theo vị trí
        for row in ws.iter_rows(min_row=2):
            row[col].value = gold[row[0].value]
        wb.save(tp)
        # bản tiếng Việt: nhãn gán ở đây được chép sang bản tiếng Anh theo id khi import
        from openpyxl import Workbook
        ids = [r[0].value for r in load_workbook(tp)["label"].iter_rows(min_row=2)]
        vwb = Workbook()
        vws = vwb.active
        vws.title = "label"
        vws.append(["id", "cau_hoi", "nhan", "ghi_chu"])
        vws.append([ids[0], "câu hỏi tiếng Việt", gold[ids[0]], "gán ở bản tiếng Việt"])
        vwb.save(bdir / "label" / "traversal_kappa_sample_vi.xlsx")
        cid = load_workbook(cp)["label"]["A2"].value                 # phép ghi gán ở bản tiếng Việt (construction_vi.xlsx)
        cwb = Workbook()
        cws = cwb.active
        cws.title = "label"
        cws.append(["id", "cau_hoi", "nhan", "ghi_chu"])
        cws.append([cid, "câu hỏi tiếng Việt", "supported", None])
        cwb.save(bdir / "label" / "construction_vi.xlsx")
        rep = build_benchmarks.main(["import", "--out", str(bdir)])
        assert rep["copied_from_vi"] == 1 and rep["construction_copied_from_vi"] == 1
        assert rep["traversal_kappa"]["kappa"] == 1.0 and rep["traversal_kappa"]["labeled"] == len(ids)
        # mẫu κ: tối đa 1 dòng mỗi trạng thái, 2 dòng mỗi câu hỏi (các dòng gần độc lập)
        assert len({build_benchmarks.state_key(i) for i in ids}) == len(ids) == 4
        meta = read_json(bdir / "label" / "traversal_kappa_sample_ids.json")
        assert set(meta["ids"]) == set(ids) and meta["stratum_sizes"]["random"] == len(items) and meta["guide_version"]
        assert rep["construction"]["labels"] == {"SUPPORTED": 1}
        c = read_jsonl(bdir / "construction.jsonl")[0]
        assert c["gold"] == "ACCEPT" and c["gold_source"] == "human" and c["write"]["relation"] == "P551"
        st2 = build_benchmarks.main(["build", "--run", str(rdir), "--shared", str(sdir), "--out", str(bdir)])
        assert read_jsonl(bdir / "construction.jsonl")[0]["gold"] == "ACCEPT"                # dựng lại không xoá nhãn
        assert build_benchmarks.cohen_kappa(["A", "A", "R", "R"], ["A", "R", "R", "R"])[0] == 0.5
        print("Benchmark OK")

        # ---- critic luật + critic LLM, đánh giá offline ----
        import eval_critics
        from dcg.gates import LLMGates, RuleGates
        common = ["--bench", str(bdir), "--corpus", str(sdir / "corpus.json"), "--runs-root", str(tmp / "runs")]
        m = eval_critics.main(["--gates", "rule", *common])
        assert m["traversal"]["all_vs_rule"]["n"] == len(items)
        assert m["construction"]["n_labeled"] == 1
        fake = FakeLLM({})
        m = eval_critics.main(["--gates", "llm", "--workers", "2", "--name", "llm-fake", *common], llm=fake)
        assert m["construction"]["vs_human"]["per_label"]["REJECT"]["support"] == 0     # người gán SUPPORTED
        assert m["construction"]["reject_rate_by_human_label"]["SUPPORTED"] == "1/1"    # critic giả chặn nhầm
        assert m["construction"]["parse_errors"] == 0 and m["traversal"]["parse_errors"] == 0
        assert m["traversal"]["all_vs_rule"]["per_label"]["REJECT"]["recall"] == 1.0
        tp = [p for p in fake.critic_prompts if p.startswith("TRAVERSAL CHECK")]
        # bằng chứng theo cạnh: critic KHÔNG thấy câu nguồn của cạnh (agent cũng không thấy), chỉ thấy đoạn đã đọc
        assert tp and not any("Adriana Trigiani is an Italian American" in p for p in tp)
        from dcg.gates import make_context
        ctx = make_context(read_json(sdir / "corpus.json"), [[["Adriana Trigiani", 0]]], [["Adriana Trigiani", 0]],
                           ["Adriana Trigiani"])
        assert list(ctx) == ["paragraphs_read"] and "Adriana Trigiani" in ctx["paragraphs_read"]
        wp = [p for p in fake.critic_prompts if p.startswith("WRITE CHECK")][0]
        assert 'head = "Adriana Trigiani", relation = P551' in wp and "[S1]" in wp
        m2 = eval_critics.main(["--gates", "llm", "--score-only", "--name", "llm-fake", *common])
        assert m2["construction"] == m["construction"]
        rg = RuleGates()
        ev = [{"type": "sentence", "text": "Adriana Trigiani is based in Greenwich Village."}]
        assert rg.construction_gate({"head": "Adriana Trigiani", "tail": "Greenwich Village"}, ev, {})["verdict"] == "ACCEPT"
        assert rg.construction_gate({"head": "Adriana Trigiani", "tail": "Italy"}, ev, {})["reason_code"] == "NOT_STATED"
        assert rg.construction_gate({"head": "A", "tail": "B"}, [], {})["reason_code"] == "NO_EVIDENCE"
        assert LLMGates(llm=fake).traversal_gate("q?", [], {"type": "start", "to": "X"})["verdict"] == "REJECT"
        print("Critic OK")


def check_header_safe():
    """Mã phiên gửi trong header phải là ASCII (tiêu đề Wikipedia có thể chứa '–', 'é'...)."""
    from dcg.llm import header_safe
    assert header_safe("extract:Big Stone Gap (film)") == "extract:Big Stone Gap (film)"
    h = header_safe("extract:Rolling Papers – Wiz Khalifa")
    assert h.isascii() and h.startswith("s-") and h == header_safe("extract:Rolling Papers – Wiz Khalifa")
    assert header_safe("extract:Beyoncé") != h
    print("Mã phiên ASCII OK")


def check_batch():
    """gộp đoạn + song song cho ra đúng đồ thị như từng đoạn; đoạn bị bỏ sót được gọi lại; thử nghiệm chạy được."""
    from dcg.common import load_relations
    from dcg.extract import build_shared_graph, make_batches

    corpus = {}
    for q in (EXAMPLE, Q2):
        for t, sents in q["context"]:
            corpus.setdefault(t, sents)
    rels = load_relations()

    def triples(kg):
        return sorted((kg.name(e["head"]), e["relation"], kg.name(e["tail"]), str(e["provenance"])) for e in kg.edges.values())

    batches = make_batches(corpus, 3, 1200, seed=0)
    assert sorted(t for b in batches for t in b) == sorted(corpus) and all(len(b) <= 3 for b in batches)
    kg1, log1 = build_shared_graph(corpus, FakeLLM({}), rels)
    kg2, log2 = build_shared_graph(corpus, FakeLLM({}, drop_in_batch={"Billie Holiday"}), rels,
                                   workers=3, per_call=3)
    assert triples(kg1) == triples(kg2)
    assert [n["name"] for n in kg1.nodes.values()] == [n["name"] for n in kg2.nodes.values()]  # cùng id
    assert log1["requests"] == 6 and log2["requests"] == len(batches) + 1
    assert log2["paragraph_skipped"] == ["Billie Holiday"] and log2["prompt_version"] == "extract-shared-batch"
    kg3, log3 = build_shared_graph(corpus, FakeLLM({}, broken={"Billie Holiday"}), rels, workers=2)
    assert triples(kg3) == triples(kg1) and log3["parse_retries"] == 1 and log3["requests"] == 7
    assert log3["parse_errors"] == []

    with tempfile.TemporaryDirectory() as tmp:
        sdir = Path(tmp) / "shared"
        write_json(sdir / "questions.json", [EXAMPLE, Q2])
        rep = build_shared_kg.main(["--out", str(sdir), "--pilot", "5", "--per-call", "3", "--workers", "2"],
                                   llm=FakeLLM({}))
        assert rep["paragraphs"] == 5 and rep["edge_jaccard"] == 1.0 and rep["decision"] == "per_call=3"
        assert (sdir / "pilot.json").exists() and not (sdir / "graph.json").exists()
    print("Gộp đoạn + song song + thử nghiệm OK")


if __name__ == "__main__":
    main()
