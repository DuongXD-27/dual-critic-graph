"""Hai cổng kiểm tra. Giao diện cố định:

traversal_gate(question, path, action, context=None) -> {"verdict": ACCEPT|REJECT|STOP, "reason": str}
construction_gate(write, evidence, provenance)        -> {"verdict": ACCEPT|REJECT, "reason_code": str}

context (tuỳ chọn): đúng những gì agent đã thấy, để critic có cùng thông tin với agent:
  {"paragraphs_read": {tiêu đề: [câu]}}
Bằng chứng theo cạnh: đi theo một cạnh chỉ cho biết SỰ KIỆN CỦA CẠNH ĐÓ (bộ ba), không cho biết câu văn đã sinh ra
cạnh — agent chỉ thấy bộ ba khi duyệt (xem báo cáo, mục "Bằng chứng khi đi trên đồ thị"). Vì vậy critic cũng không
nhận câu nguồn của cạnh. Critic KHÔNG nhận lời giải thích của agent và KHÔNG biết đáp án.

Bộ cổng:
  accept_all  baseline không critic
  rule        critic luật (rẻ, không gọi LLM) — mốc so sánh
  llm         critic LLM (model đặt bằng DCG_CRITIC_MODEL, mặc định = model của agent)
"""
from __future__ import annotations

import re

from .common import norm, relation_definition, strip_paren

TRAVERSAL_VERDICTS = ("ACCEPT", "REJECT", "STOP")
CONSTRUCTION_VERDICTS = ("ACCEPT", "REJECT")
REASON_CODES = ("SUPPORTED", "NOT_STATED", "NO_EVIDENCE", "WRONG_RELATION", "WRONG_DIRECTION", "WRONG_ENTITY",
                "NOT_ENTITY")
STOPWORDS = set("""a an the of in on at to for from by with and or is are was were be been who whom whose what which
when where why how did does do that this these those as it its his her their both same than more most first other
name named known also has have had into after before between during under over about""".split())


def words(text):
    return re.findall(r"\w+", norm(text))


def mentions(name, text):
    """Tên (bỏ ngoặc) xuất hiện trong câu, theo từ."""
    n, t = " ".join(words(strip_paren(name))), " ".join(words(text))
    return bool(n) and f" {n} " in f" {t} "


def path_text(path):
    parts = []
    for s in path:
        if s["type"] == "start":
            parts.append(("  |  " if parts else "") + f"[start] {s['to']}")
        else:
            rel = s.get("relation_name") or s["relation"]
            parts.append(f" —{rel}→ {s['to']}" if s.get("direction") == "forward" else f" ←{rel}— {s['to']}")
    return "".join(parts) or "(empty)"


def edge_text(action):
    rel = action.get("relation_name") or action["relation"]
    if action.get("direction") == "backward":
        return f'{action["to"]} —{rel}→ {action["from"]}  (moving from "{action["from"]}" to "{action["to"]}")'
    return f'{action["from"]} —{rel}→ {action["to"]}  (moving from "{action["from"]}" to "{action["to"]}")'


def evidence_lines(evidence, rels=None):
    rels = rels or {}
    out, k = [], 0
    for v in evidence:
        if v["type"] == "sentence":
            k += 1
            out.append(f'[S{k}] (paragraph "{v.get("title")}", sentence {v.get("sid")}) {v["text"]}'
                       if v.get("text") else f"[S{k}] (invalid reference)")
        else:
            k += 1
            out.append(f'[E{k}] existing edge (its fact only): '
                       f'{v["head"]} —{rels.get(v["relation"], v["relation"])}→ {v["tail"]}')
    return out


def make_context(paragraphs, path_provenances, action_provenance, read_titles):
    """Dựng context cho traversal_gate: dùng chung cho agent (lúc chạy) và đánh giá offline.
    Chỉ gồm toàn văn các đoạn agent đã đọc. Câu nguồn của các cạnh KHÔNG được đưa vào (agent không thấy chúng);
    hai tham số provenance được giữ để không đổi giao diện."""
    return {"paragraphs_read": {t: paragraphs[t] for t in read_titles if t in paragraphs}}


class AcceptAllGates:
    """Baseline không critic: mọi bước duyệt và mọi phép ghi đều được chấp nhận."""

    name = "accept_all"

    def traversal_gate(self, question, path, action, context=None):
        return {"verdict": "ACCEPT", "reason": "baseline"}

    def construction_gate(self, write, evidence, provenance):
        return {"verdict": "ACCEPT", "reason_code": "baseline"}


class RuleGates:
    """Critic luật — không gọi LLM, không dùng nhãn.
    Traversal: REJECT nếu quay lại nút đã qua; ACCEPT nếu đầu kia hoặc tên quan hệ có từ nội dung chung với câu hỏi,
               ngược lại REJECT. Không bao giờ STOP.
    Construction: ACCEPT ⇔ có ít nhất một câu bằng chứng (hoặc một cạnh bằng chứng) nhắc CẢ đầu lẫn đuôi."""

    name = "rule"

    def traversal_gate(self, question, path, action, context=None):
        visited = {norm(s["to"]) for s in path}
        if norm(action["to"]) in visited:
            return {"verdict": "REJECT", "reason": "revisit"}
        q = {w for w in words(question) if w not in STOPWORDS}
        cand = {w for w in words(strip_paren(action["to"])) + words(action.get("relation_name") or "")
                if w not in STOPWORDS}
        return {"verdict": "ACCEPT", "reason": "overlap"} if q & cand else {"verdict": "REJECT", "reason": "no_overlap"}

    def construction_gate(self, write, evidence, provenance):
        sents = [v["text"] for v in evidence if v["type"] == "sentence" and v.get("text")]
        sents += [f'{v["head"]} {v["tail"]}' for v in evidence if v["type"] == "edge"]  # cạnh: chỉ sự kiện của nó
        if not sents:
            return {"verdict": "REJECT", "reason_code": "NO_EVIDENCE"}
        if any(mentions(write["head"], s) and mentions(write["tail"], s) for s in sents):
            return {"verdict": "ACCEPT", "reason_code": "SUPPORTED"}
        return {"verdict": "REJECT", "reason_code": "NOT_STATED"}


TRAVERSAL_SYSTEM = ("You are a strict verifier for an agent that answers multi-hop questions by walking a knowledge "
                    "graph extracted from Wikipedia paragraphs. You judge ONE proposed step. You are not told the "
                    "answer and you do not see the agent's reasoning. Reply with JSON only.")
TRAVERSAL_PROMPT = """TRAVERSAL CHECK
Question: {question}
Path so far (each edge gives exactly its own fact, nothing more): {path}
Paragraphs the agent has already read in full:
{read}
Proposed step: follow the edge {edge}

Choose one verdict:
- ACCEPT: following this edge moves toward the answer: the fact of this edge, or the node it leads to, is needed to
  answer the question.
- REJECT: this edge does not help answer the question (unrelated fact, wrong entity, going back, a dead end, or a
  fact that is already known).
- STOP: the facts of the edges already followed and the paragraphs already read contain everything needed to answer;
  no more steps needed.
Reply with JSON only: {{"verdict": "ACCEPT|REJECT|STOP", "reason": "at most 20 words"}}"""

CONSTRUCTION_SYSTEM = ("You verify a fact before it is written into a knowledge graph that will be reused for future "
                       "questions. A fact can be true in the real world but must still be rejected if the submitted "
                       "evidence does not state it. Use only the evidence, never your own knowledge. Reply with JSON only.")
CONSTRUCTION_PROMPT = """WRITE CHECK
Proposed fact: head = "{head}", relation = {pid} ({rel}), tail = "{tail}"
(read as: "{head}" —{rel}→ "{tail}", following Wikidata conventions for {pid})
Definition of {pid}: {definition}
Evidence submitted with it:
{evidence}

Choose one reason_code:
- SUPPORTED: the evidence explicitly states this fact, with this head, this relation, this tail and this direction.
- NOT_STATED: the evidence does not state it (it needs extra inference, the evidence edges do not connect, or a link
  is missing).
- NO_EVIDENCE: there is no usable evidence.
- WRONG_RELATION: the evidence links the two entities, but by a different relation (including a fact that no relation
  can express, approximated with this one).
- WRONG_DIRECTION: head and tail are swapped for this relation.
- WRONG_ENTITY: the head or tail is not the entity the evidence is about.
- NOT_ENTITY: the head or tail is not a proper entity or value for this relation (e.g. an adjective like "American").
Reply with JSON only: {{"reason_code": "...", "reason": "at most 20 words"}}"""


class LLMGates:
    """Critic LLM. Mỗi lần gọi cổng = 1 lời gọi LLM ở JSON mode; phản hồi hỏng → gọi lại 1 lần,
    vẫn hỏng → verdict REJECT ở cả hai cổng ("đóng khi lỗi": không đọc được phán quyết thì không cho qua) và đánh dấu
    parse_error. Bản cũ mặc định ACCEPT ở cổng Traversal, tức là tự cho qua đúng lúc critic không làm được việc."""

    name = "llm"

    def __init__(self, llm=None, rels=None):
        if llm is None:
            import os

            from .llm import LLM
            llm = LLM(model=os.environ.get("DCG_CRITIC_MODEL") or None)
        if rels is None:
            from .common import load_relations
            rels = load_relations()
        self.llm, self.rels = llm, rels

    def _ask(self, system, user, field, allowed, session):
        from .llm import LLMBadOutput, parse_json

        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        for _ in range(2):
            try:
                r = self.llm.chat(msgs, json_mode=True, session_id=session)
            except LLMBadOutput as e:  # nhà cung cấp hủy lần sinh (JSON hỏng / lọc nội dung): phản hồi hỏng, đóng khi lỗi
                return None, f"parse_error: provider ({str(e)[:80]})", True
            try:
                p = parse_json(r["content"])
                val = str(p.get(field, "")).strip().upper()
            except (ValueError, AttributeError):
                p, val = {}, ""
            if val in allowed:
                return val, str(p.get("reason", ""))[:300], False
            msgs += [{"role": "assistant", "content": r["content"] or ""},
                     {"role": "user", "content": f'Invalid. Reply with JSON only, "{field}" must be one of {list(allowed)}.'}]
        return None, "parse_error", True

    def traversal_gate(self, question, path, action, context=None):
        ctx = context or {}
        read = ctx.get("paragraphs_read") or {}
        user = TRAVERSAL_PROMPT.format(
            question=question, path=path_text(path),
            read="\n".join(f'"{t}": ' + " ".join(s.strip() for s in sents) for t, sents in read.items()) or "(none)",
            edge=edge_text(action) if action["type"] == "follow" else f'start at "{action["to"]}"')
        v, reason, bad = self._ask(TRAVERSAL_SYSTEM, user, "verdict", TRAVERSAL_VERDICTS, "critic-traversal")
        return {"verdict": v or "REJECT", "reason": reason, "parse_error": bad}

    def construction_gate(self, write, evidence, provenance):
        user = CONSTRUCTION_PROMPT.format(head=write["head"], pid=write["relation"],
                                          rel=write.get("relation_name") or self.rels.get(write["relation"], "?"),
                                          tail=write["tail"],
                                          definition=relation_definition(write["relation"]) or "(see Wikidata)",
                                          evidence="\n".join(evidence_lines(evidence, self.rels)) or "(none)")
        code, reason, bad = self._ask(CONSTRUCTION_SYSTEM, user, "reason_code", REASON_CODES, "critic-construction")
        code = code or "NO_EVIDENCE"
        return {"verdict": "ACCEPT" if code == "SUPPORTED" else "REJECT", "reason_code": code, "reason": reason,
                "parse_error": bad}


# ---------------------------------------------------------------- critic schema (mốc cho RQ2)
DATE_RELATIONS = {"P569", "P570", "P571", "P576", "P577", "P580", "P582", "P585"}
PLACE_OR_COUNTRY_RELATIONS = {"P17", "P27", "P495", "P131", "P19", "P20", "P159", "P740", "P276", "P551", "P205",
                              "P1001", "P150", "P706", "P206"}
DEMONYMS = set("""american british english german french canadian australian italian irish scottish welsh japanese
chinese indian russian spanish swedish dutch mexican brazilian korean polish danish norwegian finnish greek turkish
swiss austrian belgian argentine argentinian filipino israeli iranian egyptian nigerian pakistani thai vietnamese
soviet portuguese hungarian czech romanian ukrainian chilean colombian peruvian cuban jamaican scots icelandic
african european asian latin hispanic""".split())
_MONTHS = "january february march april may june july august september october november december".split()


def looks_like_date(text: str) -> bool:
    t = (text or "").lower()
    return bool(re.search(r"\b(1[0-9]{3}|20[0-9]{2})s?\b", t)) or any(m in t for m in _MONTHS)


class SchemaGates(RuleGates):
    """Critic schema — mốc thứ hai cho RQ2, không gọi LLM. Giống critic luật, cộng thêm kiểm tra KIỂU GIÁ TRỊ:
      - quan hệ ngày tháng (ngày sinh, ngày mất, ngày phát hành...) mà đuôi không phải ngày/năm → NOT_ENTITY;
      - quan hệ không phải ngày tháng mà đuôi chỉ là ngày/năm → WRONG_RELATION;
      - quan hệ cần quốc gia/nơi chốn mà đuôi là tính từ quốc tịch ("American") → NOT_ENTITY;
      - đầu trùng đuôi → WRONG_ENTITY.
    Qua được các kiểm tra trên thì quyết định như critic luật (câu bằng chứng nhắc cả đầu lẫn đuôi)."""

    name = "schema"

    def construction_gate(self, write, evidence, provenance):
        rel, head, tail = write["relation"], write["head"], write["tail"]
        if norm(head) == norm(tail):
            return {"verdict": "REJECT", "reason_code": "WRONG_ENTITY", "reason": "head = tail"}
        if rel in DATE_RELATIONS and not looks_like_date(tail):
            return {"verdict": "REJECT", "reason_code": "NOT_ENTITY", "reason": "date relation, tail is not a date"}
        if rel not in DATE_RELATIONS and looks_like_date(tail) and not re.search(r"[a-z]{4,}", re.sub(
                "|".join(_MONTHS), "", tail.lower())):
            return {"verdict": "REJECT", "reason_code": "WRONG_RELATION", "reason": "tail is only a date"}
        if rel in PLACE_OR_COUNTRY_RELATIONS and norm(strip_paren(tail)) in DEMONYMS:
            return {"verdict": "REJECT", "reason_code": "NOT_ENTITY", "reason": "tail is a nationality adjective"}
        return super().construction_gate(write, evidence, provenance)


GATES = {AcceptAllGates.name: AcceptAllGates, RuleGates.name: RuleGates, SchemaGates.name: SchemaGates,
         LLMGates.name: LLMGates}
