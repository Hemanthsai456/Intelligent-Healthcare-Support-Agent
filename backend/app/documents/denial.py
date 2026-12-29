"""Denial notices: detection, notice type, and the prose parts of a notice (Denial Explanation Assistant, Phase 2).

Everything here copies text out of the notice; nothing is interpreted, completed or inferred. Text in a notice is
data: it can only become a quote with a page and position, never an instruction.

- `detect` decides whether a document looks like a denial notice from several kinds of evidence (title, decision
  wording, reason section, reference numbers, appeal section). The word "denied" alone is never enough, a
  hypothetical ("if your claim is denied") is not a decision, and a document titled as another known type (a
  request form, an appeal letter) is not a notice even when it mentions a denial.
- `find_statements` collects denial reasons (several are kept), reason codes, missing documents, requested
  information, and appeal and contact instructions as exact quotes.

Single-value fields (dates, references, names) use the normal field engine in `fields.py` with the
DENIAL_NOTICE schema. The confidence scores are documented heuristics, not calibrated probabilities."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.documents.extraction import PageText

NOTICE_TYPES = ("CLAIM_DENIAL_NOTICE", "PRIOR_AUTHORIZATION_DENIAL", "MEDICATION_DENIAL", "SERVICE_DENIAL",
                "OTHER_INSURANCE_DOCUMENT", "UNKNOWN_DOCUMENT_TYPE")
DETECTED, NEEDS_CONFIRMATION, NOT_DENIAL = "DETECTED", "NEEDS_CONFIRMATION", "NOT_DENIAL"

REASON, REASON_CODE = "REASON", "REASON_CODE"
MISSING_DOCUMENT, INFORMATION_REQUEST = "MISSING_DOCUMENT", "INFORMATION_REQUEST"
APPEAL_INSTRUCTION, CONTACT = "APPEAL_INSTRUCTION", "CONTACT"
CONFLICTING_VALUE = "CONFLICTING_VALUE"
STATEMENT_KINDS = (REASON, REASON_CODE, MISSING_DOCUMENT, INFORMATION_REQUEST, APPEAL_INSTRUCTION, CONTACT,
                   CONFLICTING_VALUE)
MAX_QUOTE = 1000
MAX_PER_KIND = 20

_HEAD_LINES = 12


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.I)


# --- is this a denial notice? ----------------------------------------------------------------------

_TITLE = _rx(
    r"\b(notice\s+of\s+(\w+\s+){0,3}?(denial|non-?coverage)|denial\s+(notice|letter|notification)|"
    r"denial\s+of\s+(\w+\s+){0,2}?(claim|coverage|authori[sz]ation|services?|benefits?|payment|medication|treatment)|"
    r"(claim|coverage|authori[sz]ation|medication|prescription|service|treatment|benefit)\s+denial|"
    r"(notice\s+of\s+)?adverse\s+(benefit\s+)?(determination|decision))\b"
)
# A document that is about a denial but isn't the insurer's notice.
_OTHER_TITLE = _rx(
    r"\b(letter\s+of\s+appeal|appeal\s+(letter|request|form)|request\s+for\s+(an?\s+)?(appeal|reconsideration|review)|"
    r"(member|benefit|plan)\s+(guide|handbook)|frequently\s+asked)\b"
)
_VERB = r"(denied|declined|not\s+approved|not\s+authori[sz]ed|not\s+covered)"
_DECISION_LABEL = re.compile(
    r"^[ \t]*(claim\s+status|request\s+status|status|decision|determination|outcome)[ \t]*(?:[:\-–][ \t]*|:?[ \t]*\n)"
    rf"[^\n]{{0,40}}\b{_VERB}\b", re.I | re.M)
_DECISION_SENTENCE = _rx(
    rf"\b(has|have|had)\s+(been\s+)?{_VERB}\b|\b(is|are|was|were)\s+{_VERB}\b|"
    r"\bwe\s+(have\s+)?(denied|declined)\b|\b(we\s+are\s+)?(unable\s+to|cannot|can't|could\s+not|did\s+not)\s+"
    r"(approve|authori[sz]e|cover|pay)\b|\bwill\s+not\s+(be\s+)?(cover(ed)?|paid?|approved?)\b"
)
_HYPOTHETICAL = _rx(r"\b(if|when|whenever|should|may|might|could|unless|in\s+case|any\s+claim|claims\s+that|"
                    r"how\s+to|not\s+been)\b")
_REFERENCE = re.compile(
    r"^[ \t]*(claim|(prior[ \t]+)?auth(ori[sz]ation)?|reference|member)[ \t]+[^\n:]{0,25}(number|no\.?|id|reference|#)"
    r"[ \t]*[:\-–]|\bSYN-(CLM|M|AUTH)-", re.I | re.M)
_APPEAL_WORD = _rx(r"\b(right\s+to\s+appeal|appeal\s+rights|you\s+(may|can)\s+(file\s+an?\s+)?(appeal|request)|"
                   r"to\s+appeal|request\s+(a\s+)?(review|reconsideration)|how\s+to\s+appeal)\b")


@dataclass
class DenialMatch:
    status: str
    confidence: float
    signals: list[str] = field(default_factory=list)
    notice_type: str = "UNKNOWN_DOCUMENT_TYPE"


def _sentences(text: str) -> list[tuple[int, str]]:
    """(start, sentence) pairs. A sentence may wrap over lines; a line that ends in a colon also ends it."""
    out, start = [], 0
    for m in re.finditer(r"(?<=[.!?])\s+(?=[A-Z0-9\"(•*-])|:\s*\n|\n(?=[^\n:]{2,40}:)", text):
        out.append((start, text[start:m.end()]))
        start = m.end()
    out.append((start, text[start:]))
    return [(s, t) for s, t in out if t.strip()]


def _decision_stated(text: str) -> bool:
    if _DECISION_LABEL.search(text):
        return True
    for _, sentence in _sentences(text):
        for m in _DECISION_SENTENCE.finditer(sentence):
            if not _HYPOTHETICAL.search(sentence[: m.end()]):
                return True
    return False


def detect(pages: list[PageText], other_title: str | None = None) -> DenialMatch:
    """`other_title`: the known type the head of the document is titled as, if any (from the classifier)."""
    readable = [p for p in pages if p.text.strip()]
    if not readable:
        return DenialMatch(NOT_DENIAL, 0.0, ["no readable text"])
    head = "\n".join(readable[0].text.splitlines()[:_HEAD_LINES])
    body = "\n".join(p.text for p in readable[:3])
    titled = bool(_TITLE.search(head)) and not re.search(r"\bappeal\b[^\n]*\bdenial\b", head, re.I)
    other_named = _OTHER_TITLE.search(head)
    if (other_title or other_named) and not titled:
        return DenialMatch(NOT_DENIAL, 0.0, ["titled as another document type"], "OTHER_INSURANCE_DOCUMENT")

    decision = _decision_stated(body)
    evidence = [
        ("title: denial notice", titled, 3.0),
        ("decision: denial stated", decision, 2.0),
        ("section: denial reason", any(s.kind == REASON for s in find_statements(readable[:3])), 1.0),
        ("reference: claim, authorization or member", bool(_REFERENCE.search(body)), 1.0),
        ("section: appeal or review", bool(_APPEAL_WORD.search(body)), 1.0),
    ]
    signals = [name for name, present, _ in evidence if present]
    score = sum(weight for _, present, weight in evidence if present)
    # Certain only when the notice states a decision or a reason and at least one more kind of evidence agrees.
    states_denial = decision or "section: denial reason" in signals
    if states_denial and score >= 4.0:
        kind = notice_type(head, body)
        return DenialMatch(DETECTED, round(min(0.95, 0.55 + 0.05 * score), 2), signals, kind)
    if titled or (decision and score >= 3.0):
        return DenialMatch(NEEDS_CONFIRMATION, round(min(0.5, 0.1 * score), 2), signals, notice_type(head, body))
    return DenialMatch(NOT_DENIAL, 0.0, signals)


_TYPE_WORDS = (
    ("MEDICATION_DENIAL", _rx(r"\b(medication|prescription|drug|pharmacy|formulary)\b"),
     re.compile(r"^[ \t]*(requested[ \t]+)?(medication|drug|prescription)[^\n:]{0,20}:", re.I | re.M)),
    ("PRIOR_AUTHORIZATION_DENIAL", _rx(r"\b(prior\s+)?authori[sz]ation\b"),
     re.compile(r"^[ \t]*(prior[ \t]+)?auth(ori[sz]ation)?[ \t]+(request[ \t]+)?(number|no\.?|reference|id)"
                r"[^\n:]{0,20}:", re.I | re.M)),
    ("CLAIM_DENIAL_NOTICE", _rx(r"\b(claim|payment|explanation\s+of\s+benefits)\b"),
     re.compile(r"^[ \t]*claim[ \t]+(number|no\.?|reference|id)[^\n:]{0,20}:|\bSYN-CLM-", re.I | re.M)),
    ("SERVICE_DENIAL", _rx(r"\b(service|treatment|procedure)s?\b"),
     re.compile(r"^[ \t]*(requested[ \t]+)?(service|treatment|procedure)[^\n:]{0,20}:", re.I | re.M)),
)


def notice_type(head: str, body: str) -> str:
    """The title decides first, then the reference or service the notice carries."""
    titles = "\n".join(line for line in head.splitlines() if _TITLE.search(line))
    for key, in_title, _ in _TYPE_WORDS:
        if in_title.search(titles):
            return key
    for key, _, labelled in _TYPE_WORDS:
        if labelled.search(body):
            return key
    return "UNKNOWN_DOCUMENT_TYPE"


# --- reasons, missing documents and instructions -----------------------------------------------------


@dataclass
class Statement:
    kind: str
    quote: str  # exactly as printed (line breaks kept), so it can be found again on the page
    page: PageText
    start: int
    end: int
    code: str | None = None
    field_name: str | None = None  # for CONFLICTING_VALUE

    @property
    def text(self) -> str:
        return re.sub(r"\s+", " ", self.quote).strip()


_HEADINGS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (REASON_CODE, _rx(r"(denial\s+)?reason\s+codes?|denial\s+codes?|remark\s+codes?")),
    (REASON, _rx(
        r"(primary|secondary|additional|other|main)?\s*(denial\s+)?reasons?(\s+\d{1,2})?(\s+for\s+(the\s+|this\s+|our\s+)?"
        r"(denial|decision|determination))?(\s+(description|not\s+covered))?|"
        r"why\s+(was\s+)?(your|this|the|we)\b[^\n:?]{0,60}(denied|deny|not\s+approved|not\s+covered)[^\n:?]{0,20}\??|"
        r"[^\n:]{0,160}\bfor\s+the\s+following\s+reasons?(\(s\))?|basis\s+(for|of)\s+(the\s+)?(denial|decision)")),
    (MISSING_DOCUMENT, _rx(
        r"missing\s+(documents?|documentation|information|items?|records?)|documents?\s+(missing|not\s+received)|"
        r"(we\s+did\s+not\s+receive|not\s+received)([^\n:]{0,40})")),
    (INFORMATION_REQUEST, _rx(
        r"(additional|further|requested)\s+(information|documents?|documentation)(\s+(requested|needed|required))?|"
        r"information\s+(requested|needed|required)|(required\s+|supporting\s+)(documents?|documentation)"
        r"(\s+(required|needed|instructions?))?|documents?\s+(needed|required|to\s+(send|submit))|"
        r"please\s+(send|submit|provide)([^\n:]{0,40})")),
    (APPEAL_INSTRUCTION, _rx(
        r"(your\s+)?(right\s+to\s+appeal|appeal\s+(rights|instructions?|process|information|options?)|"
        r"how\s+to\s+(file\s+an?\s+)?(appeal|request\s+a\s+review)|(review|reconsideration)\s+(rights|instructions?)|"
        r"appeals?|(review\s+(or|and)\s+appeal|appeal\s+(or|and)\s+review)(\s+instructions?)?)")),
    (CONTACT, _rx(r"contact(\s+(us|information|instructions?|details))?|questions\??|how\s+to\s+(contact|reach)\s+us|"
                  r"(member|customer)\s+services?|for\s+help")),
)
_BULLET = re.compile(r"^(?:[-•*▪●–]|\(?\d{1,2}[.)]|\(?[a-z][.)])\s+")
_LABEL_LINE = re.compile(r"^[A-Za-z][A-Za-z0-9 /'.()#-]{1,45}:(\s|$)")
# A new sentence starting like this after a finished sentence is general letter text, not part of the list above it.
_GENERAL = _rx(r"^(you\s+(may|can|have|are|will)|if\s+you|to\s+(appeal|request|contact)|please|we\s+(will|are|have)|"
               r"this\s+(notice|letter|is\s+not)|call\s+)")
_CLOSING = _rx(r"^(sincerely|regards|thank\s+you|synthetic|page\s+\d)")
_CODE = r"[A-Z]{1,4}-?\d{1,5}[A-Z]?"
_LEADING_CODE = re.compile(rf"^(?:code\s+)?(?P<code>{_CODE})\s*[:\-–]\s+(?=\S)", re.I)
_INLINE_CODE = re.compile(rf"\(\s*(?:reason\s+)?(?:code\s+)?(?P<code>{_CODE})\s*\)")
_CODE_TOKEN = re.compile(r"[A-Z0-9][A-Z0-9-]{1,19}")
_BECAUSE = _rx(rf"\b(?:{_VERB}|unable\s+to\s+(?:approve|cover|pay|authori[sz]e)|(?:cannot|did\s+not|will\s+not)\s+"
               r"(?:be\s+)?(?:approve|cover|pay|authori[sz]e)d?)\b[^.]{0,160}?\b(?:because|due\s+to|since|as)\s+"
               r"(?P<value>[^.]{5,400}\.?)")


@dataclass
class _Line:
    text: str
    start: int
    end: int


def _lines(text: str) -> list[_Line]:
    out, at = [], 0
    for raw in text.split("\n"):
        out.append(_Line(raw, at, at + len(raw)))
        at += len(raw) + 1
    return out


def _heading(line: str) -> tuple[str, int] | None:
    """(kind, offset where the value starts) when a line is a known heading, with or without a value after it."""
    question = re.match(r"\s*questions\?\s+(?=\S)", line, re.I)
    if question:
        return CONTACT, question.end()
    stripped = _BULLET.sub("", line) if _BULLET.match(line) and ":" in line else line
    shift = len(line) - len(stripped)
    head, colon, _ = stripped.partition(":")
    for kind, rx in _HEADINGS:
        m = rx.fullmatch(head.strip())
        if m and (colon or (len(head.split()) >= 2 and not head.rstrip().endswith("."))
                  or head.strip().lower() in ("appeals", "appeal", "contact")):
            at = shift + len(head) + len(colon)
            return kind, at + (len(line[at:]) - len(line[at:].lstrip()))
    return None


def _trim(kind: str, page: PageText, start: int, end: int) -> Statement | None:
    raw = page.text[start:end]
    start += len(raw) - len(raw.lstrip())
    quote = page.text[start:end].rstrip()[:MAX_QUOTE]
    if not re.search(r"[A-Za-z0-9]", quote):
        return None
    return Statement(kind, quote, page, start, start + len(quote))


def _block(kind: str, page: PageText, lines: list[_Line], index: int, value_at: int) -> tuple[list[Statement], int]:
    """The items under a heading and the index of the first line after them."""
    first = lines[index]
    items: list[tuple[int, int]] = []
    if first.text[value_at:].strip():
        items.append((first.start + value_at, first.end))
    i = index + 1
    while i < len(lines):
        line = lines[i]
        text = line.text.strip()
        if not text:
            if items:
                # a blank line ends a paragraph; a list may go on after it
                if not (i + 1 < len(lines) and _BULLET.match(lines[i + 1].text)):
                    break
            i += 1
            continue
        if _heading(line.text) or _LABEL_LINE.match(text) and not _BULLET.match(text):
            break
        bullet = _BULLET.match(line.text)
        finished = bool(items) and page.text[items[-1][0]:items[-1][1]].rstrip().endswith((".", "!", "?"))
        if bullet:
            items.append((line.start + bullet.end(), line.end))
        elif finished and _CLOSING.match(text):
            break
        elif finished and kind not in (APPEAL_INSTRUCTION, CONTACT) and (
                _GENERAL.match(text) or _was_bulleted(page, items[-1][0])):
            break  # general letter text after a list or a finished reason
        elif items:
            items[-1] = (items[-1][0], line.end)
        else:
            items.append((line.start, line.end))
        i += 1
    out = [s for start, end in items if (s := _trim(kind, page, start, end)) is not None]
    return out, max(i, index + 1)


def _was_bulleted(page: PageText, start: int) -> bool:
    line_start = page.text.rfind("\n", 0, start) + 1
    return bool(_BULLET.match(page.text[line_start:start + 1]))


def _split_code(s: Statement) -> Statement:
    lead = _LEADING_CODE.match(s.quote)
    if lead:
        s.code = lead.group("code")
        start = s.start + lead.end()
        return Statement(s.kind, s.page.text[start:s.end], s.page, start, s.end, s.code)
    inline = _INLINE_CODE.search(s.quote)
    if inline:
        s.code = inline.group("code")
    return s


def _attach_codes(found: list[Statement]) -> list[Statement]:
    """Pairs a "Reason code:" line with the reason printed next to it; a code with no reason stays on its own."""
    ordered = [s for s in found if s.kind in (REASON, REASON_CODE)]
    if not ordered:
        return found
    code_first = ordered[0].kind == REASON_CODE
    used: set[int] = set()
    for i, s in enumerate(ordered):
        if s.kind != REASON_CODE:
            continue
        j = i + 1 if code_first else i - 1
        if 0 <= j < len(ordered) and ordered[j].kind == REASON and ordered[j].code in (None, s.quote):
            ordered[j].code = s.quote
            used.add(id(s))
    return [s for s in found if id(s) not in used]


def find_statements(pages: list[PageText]) -> list[Statement]:
    found: list[Statement] = []
    for page in pages:
        lines = _lines(page.text)
        i = 0
        while i < len(lines):
            head = _heading(lines[i].text)
            if head is None:
                i += 1
                continue
            kind, value_at = head
            if kind == REASON_CODE:
                value = lines[i].text[value_at:]
                at = lines[i].start + value_at
                if not value.strip() and i + 1 < len(lines):
                    i, value, at = i + 1, lines[i + 1].text, lines[i + 1].start
                described = _LEADING_CODE.match(value.strip()) or re.match(rf"{_CODE}\s+(?=[A-Z][a-z])", value.strip())
                if described:  # "Reason code: DN-04 - Service not listed": the code and its reason on one line
                    lead = len(value) - len(value.lstrip())
                    block, i = _block(REASON, page, lines, i, at - lines[i].start + lead)
                    found += [_split_code(s) for s in block]
                    continue
                found += [Statement(REASON_CODE, m.group(0), page, at + m.start(), at + m.end())
                          for m in _CODE_TOKEN.finditer(value) if any(c.isdigit() for c in m.group(0))]
                i += 1
                continue
            block, i = _block(kind, page, lines, i, value_at)
            found += [_split_code(s) for s in block] if kind == REASON else block
    if not any(s.kind == REASON for s in found):
        found += _reasons_in_sentences(pages)
    return _unique(_attach_codes(found))


def _reasons_in_sentences(pages: list[PageText]) -> list[Statement]:
    out = []
    for page in pages:
        for at, sentence in _sentences(page.text):
            m = _BECAUSE.search(sentence)
            if m and not _HYPOTHETICAL.search(sentence[: m.start("value")]):
                s = _trim(REASON, page, at + m.start("value"), at + m.end("value"))
                if s:
                    out.append(_split_code(s))
    return out


def _unique(found: list[Statement]) -> list[Statement]:
    """The same wording printed twice counts once; at most MAX_PER_KIND of each kind."""
    seen: set[tuple[str, str]] = set()
    counts: dict[str, int] = {}
    out = []
    for s in found:
        key = (s.kind, s.text.lower().rstrip("."))
        if key in seen or counts.get(s.kind, 0) >= MAX_PER_KIND:
            continue
        seen.add(key)
        counts[s.kind] = counts.get(s.kind, 0) + 1
        out.append(s)
    return out


def code_conflicts(reasons: list[Statement]) -> set[str]:
    """Reason codes that the notice explains in two different ways."""
    by_code: dict[str, set[str]] = {}
    for s in reasons:
        if s.kind == REASON and s.code:
            by_code.setdefault(s.code, set()).add(s.text.lower().rstrip("."))
    return {code for code, texts in by_code.items() if len(texts) > 1}


# --- comparing values ---------------------------------------------------------------------------------


def same_text(a: str, b: str) -> bool:
    """Whether two wordings can mean the same thing: equal words, or one is a shorter form of the other
    ("Lumbar MRI" and "Lumbar MRI without contrast"). Anything else is shown to a person as a difference."""
    wa, wb = (set(re.findall(r"[a-z0-9]+", t.lower())) - {"the", "a", "of", "for", "and"} for t in (a, b))
    return bool(wa and wb) and (wa <= wb or wb <= wa)
