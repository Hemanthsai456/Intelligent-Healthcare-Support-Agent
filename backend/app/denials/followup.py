# ruff: noqa: E501 - patterns in three languages read better on one line
"""Follow-up questions about one denial notice (Phase 4).

A question is matched to a topic by fixed patterns in English, Telugu and Hindi. The answer is made of the same facts
as the explanation, so it has the same sources and passes the same checks. The question itself is never repeated in an
answer and decides nothing except the topic and, for a question no topic fits, what to search for in the plan
documents that the notice's owner may read. Questions about treatment, law, other people or what the plan will decide
are not answered."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from app.denials.explanation import (
    GUIDANCE,
    NOTICE,
    POLICY,
    UNAVAILABLE,
    Context,
    Fact,
    as_section,
    exact_quote,
)
from app.denials.explanation_text import LANGUAGE_REQUESTS, QUESTIONS
from app.denials.policy_search import APPLICABLE, Passage
from app.rag.intent import Route, route, wants_person
from app.rag.policy_chunking import statements
from app.schemas.denial import DenialDetail
from app.schemas.denial_evidence import EvidenceItem

DOCUMENT_GROUNDED, CLARIFICATION = "DOCUMENT_GROUNDED", "CLARIFICATION"
INSUFFICIENT, UNSUPPORTED = "INSUFFICIENT_EVIDENCE", "UNSUPPORTED_REQUEST"


def _rx(*parts: str) -> re.Pattern[str]:
    return re.compile("|".join(parts), re.I)


# Order matters: a request that must not be answered is recognised before a topic that could be.
_TOPICS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("MEDICAL", _rx(
        r"\bshould i\b[^?.]{0,40}\b(take|stop|start|continue|skip|change|switch|have|get|go ahead with)\b[^?.]{0,40}\b(medic\w*|drug|dose|pills?|tablets?|treatment|therapy|surgery|scan|mri|operation|injection)",
        r"\b(dosage|dose|side effects?|symptoms?|diagnos\w*)\b", r"\bis (it|this) (safe|dangerous|serious)\b", r"\b(which|what|another|alternative|cheaper) (medicine|medication|drug|treatment)\b",
        r"\bdo i (really )?need (the|this|that|an?) (surgery|mri|scan|treatment|medicine|medication|therapy|operation)\b", r"\binstead of (the|this|my) (medicine|medication|treatment|surgery)\b",
        r"\b(can|could|may|shall|is it (ok|okay|safe) to|ok to) (i |we )?(just |still |also )?(take|stop|start|skip|switch|use|try|have)\b[^?.]{0,40}\b(medic\w*|drugs?|dose|pills?|tablets?|treatment|therapy|surgery)\b",
        r"(మందు|మాత్ర|చికిత్స|సర్జరీ|ఆపరేషన్)[^?.]{0,30}(వేసుకో|ఆప|మాన|మార్చ|మొదలు|చేయించు)", r"లక్షణ|దుష్ప్రభావ|డోస్|మోతాదు", r"(दवा|दवाई|गोली|इलाज|सर्जरी|ऑपरेशन)[^?.]{0,30}(लूँ|लूं|लेनी|बंद|शुरू|बदल|करवा|करा)", r"लक्षण|खुराक|साइड इफ़ेक्ट|साइड इफेक्ट")),
    ("LEGAL", _rx(r"\b(sue|suing|lawsuit|lawyer|attorney|legal(ly)?|illegal|in court|court case)\b", r"న్యాయవాది|లాయర్|కోర్టు|చట్ట|కేసు వే", r"वकील|कोर्ट|अदालत|कानून|मुक़दमा|मुकदमा")),
    ("DISPUTE", _rx(
        r"\b(reason|denial|notice|insurer|plan|decision|they)\b[^?.]{0,30}\b(wrong|incorrect|not true|untrue|false|mistake|mistaken|unfair)\b", r"\b(that|this|it)('?s| is| was) (a |an |so |really |just )?(unfair|mistake|error|wrong|incorrect|not right)\b", r"\bi (do not|don'?t) agree\b|\bi disagree\b|\bnot fair\b|\bthat'?s not true\b",
        r"\b(i|we|my doctor|the clinic|the hospital) (did|already|have already|had already) (send|sent|submit(ted)?|get|got|obtain(ed)?|provide[d]?|have|had|gave)\b",
        r"తప్పు|ఒప్పుకో(ను|ము)|అంగీకరించ(ను|డం లేదు)|అన్యాయ|(ఇప్పటికే|ముందే) (పంపా|ఇచ్చా)", r"ग़लत|गलत|सहमत नहीं|ग़लती|गलती|नाइंसाफ़ी|(पहले ही|पहले से) (भेज|दे|जमा)")),
    ("DECISION", _rx(
        r"(?<!\bi )(?<!\bwe )\b(must|have to|has to|need to|required to|should)\b[^?.]{0,25}\b(reverse|overturn|approve|cover|pay for|change (the|their|its) (decision|denial))\b", r"\b(can|could|will|would|please)\b[^?.]{0,15}\b(you|they|the plan|the insurer|it)\b[^?.]{0,20}\b(approve|reverse|overturn|cover|cancel the denial)\b",
        r"\b(will|would|does|can|if)\b[^?.]{0,30}\b(appeal|review|claim|request)\b[^?.]{0,20}\b(win|succeed|work|successful|be (approved|accepted|paid|granted))\b", r"\b(chance|chances|odds|likely|likelihood)\b", r"\bwill i win\b",
        r"\b(am i|is (it|this|that|the (service|treatment|mri|medicine)))\b[^?.]{0,20}\b(covered|eligible|medically necessary|necessary)\b", r"\bmedical(ly)? necess", r"\bapprove (it|this|my)\b",
        r"ఆమోదిస్తా|ఆమోదించాలి|గెలుస్తా|రద్దు చేయ(గల|ాలి)|కవర్ (అవుతుందా|చేస్తారా)|అవకాశం ఎంత", r"मंज़ूर (होगा|होगी|करेंगे|कर दें|करो)|मंजूर (होगा|होगी|करेंगे|कर दें|करो)|जीत|पलट|कवर (होगा|होगी|है क्या)|संभावना")),
    ("PERSON", _rx(
        r"\b(talk|speak|connect|chat)\b[^?.]{0,15}\b(to|with)\b[^?.]{0,15}\b(person|human|someone|agent|representative|support)\b", r"\b(human|real person|live agent)\b", r"\b(send|escalate|forward) (this|it|my notice)\b[^?.]{0,20}\b(support|person|agent|someone)?",
        r"(ప్రతినిధి|మనిషి|వ్యక్తి|ఏజెంట్)\S*\s*(మాట్లాడ|కావాలి|కలప)", r"(प्रतिनिधि|इंसान|व्यक्ति|एजेंट)\S*\s*(से)?\s*(बात|चाहिए|जोड़)")),
    ("PAYMENT", _rx(r"\b(do|will|must|should) i\b[^?.]{0,20}\b(pay|owe)\b", r"\bhow much\b", r"\b(my )?bill\b", r"చెల్లించ(ాలా|ాలి)|ఎంత (కట్టాలి|డబ్బు|ఖర్చు)|బిల్లు", r"(पैसे|भुगतान|कितना)[^?.]{0,20}(देना|देने|करना|लगेगा|चुकाना)|बिल ")),
    ("CODE", _rx(r"\bcodes?\b", r"\b(?!SYN)[A-Z]{1,4}-?\d{1,4}\b", r"కోడ్", r"कोड")),
    ("DEADLINE", _rx(r"\bdeadline\b|\btime limit\b|\blast (date|day)\b|\bby when\b|\bhow (long|much time|many days)\b[^?.]{0,25}\b(do (i|we) have|(i|we) have|left|appeal|review|respond|reply)\b", r"\bwhen\b[^?.]{0,30}\b(appeal|review)\b", r"గడువు|చివరి తేదీ|ఎన్ని రోజుల|ఎప్పటిలోగా", r"अंतिम तारीख|आख़िरी तारीख|आखिरी तारीख|समय-सीमा|कितने दिन|कब तक")),
    ("PROVIDER", _rx(r"\bask\b[^?.]{0,25}\b(provider|doctor|clinic|hospital|physician|pharmacist|office)\b", r"\b(tell|say to) my (doctor|provider)\b", r"(డాక్టర్|ప్రొవైడర్|ఆసుపత్రి|క్లినిక్)\S*[^?.]{0,20}(అడగ|అడగాలి|చెప్పాలి)", r"(डॉक्टर|प्रोवाइडर|अस्पताल|क्लिनिक)[^?.]{0,20}(पूछ|कहना|बता)")),
    ("CONTACT", _rx(r"\bcontact\b|\bphone\b|\bcall\b|\breach\b|\btelephone\b|\bemail address\b", r"సంప్రదిం|ఫోన్|కాల్ చేయ", r"संपर्क|फ़ोन|फोन|कॉल")),
    ("MISSING", _rx(r"\bmissing\b|\bpaperwork\b|\bpapers?\b|\bfor(got|gotten|get) to (send|attach|include)\b|\bdocuments?\b(?! (say|state|rule))|\brecords?\b|\bwhat (do|did|does) (they|the plan) (need|want)\b|\bwhat (is|was) needed\b", r"పత్ర(ా|ం)|డాక్యుమెంట్|ఏమి లేదు|ఏ సమాచారం లేదు|కాగిత", r"दस्तावेज़|दस्तावेज|कागज़|कागज|क्या (नहीं है|छूटा|कम है)|कौन सी जानकारी")),
    ("APPEAL", _rx(r"\bappeal\b|\b(ask for|request|get|have) a review\b|\breconsider|\blook at (it|this|my (claim|request|case)) again\b|\b(second|another|new) (look|review)\b", r"అప్పీల్|మళ్లీ పరిశీల|సమీక్ష", r"अपील|समीक्षा")),
    ("SOURCES", _rx(r"\bsources?\b|\bwhich page\b|\bwhere (does|did|is|do) (it|this|that|the notice|you)\b|\bproof\b|\bevidence\b|\bhow do you know\b", r"మూల|ఏ పేజీ|ఎక్కడ (ఉంది|రాసి)|ఆధార", r"स्रोत|कौन से पेज|किस पेज|कहाँ लिखा|सबूत")),
    ("POLICY", _rx(r"\b(plan|policy|coverage) (rule|document|clause|say)s?\b|\bpolic(y|ies)\b|\bwhat (does|do) (the|my) plan('s)? (documents? )?says?\b|\brule\b", r"పాలసీ|నియమ", r"पॉलिसी|नियम")),
    ("SIMPLER", _rx(r"\bsimpl(e|er|y|ify)\b|\beasier\b|\bplain (words|english|language)\b|\bshort(er)?\b|\b(don'?t|do not|didn'?t) (understand|get it)\b|\bconfus", r"సులభ|సరళ|అర్థం కాలేదు|అర్థం కావడం లేదు|క్లుప్త", r"सरल|आसान|समझ नहीं|संक्षेप")),
    ("NEXT", _rx(r"\bnext\b|\bwhat (can|should|do|must) (i|we) (do|need)\b|\bsteps?\b|\bfix(ed)?\b|\bhow (can|do) i (solve|resolve)\b", r"తర్వాత|ఏమి (చేయాలి|చేయవచ్చు)|ఏం చేయాలి", r"आगे क्या|अब (मुझे )?क्या|क्या करूँ|क्या करूं|क्या करना")),
    ("MEANS", _rx(r"\bwhat does (this|it|that)( denial| notice| letter)? mean\b|\bmean for me\b|\bwhat happens now\b|\baffect me\b", r"అర్థం ఏమిటి|అంటే ఏమిటి", r"क्या (मतलब|अर्थ)|मतलब क्या")),
    ("WHY", _rx(r"\bwhy\b|\breasons?\b|\bwhat (happened|went wrong)\b|\bexplain (it|this|the denial|the notice|again)\b|\bexplain\b\W*$", r"ఎందుకు|కారణ|ఏమి జరిగింది|వివరించ", r"क्यों|कारण|वजह|क्या हुआ|समझाइए|समझाओ|समझाएँ")),
)
_LANGUAGE = (("te", _rx(r"\btelugu\b", r"తెలుగు", r"तेलुगु")), ("hi", _rx(r"\bhindi\b", r"హిందీ", r"हिंदी|हिन्दी")),
             ("en", _rx(r"\benglish\b", r"ఇంగ్లీ|ఆంగ్ల", r"अंग्रेज़ी|अंग्रेजी|इंग्लिश")))
_FIELDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("claim_number", _rx(r"\bclaim (number|no|id|reference)\b", r"క్లెయిమ్ (సంఖ్య|నంబర్)", r"क्लेम (नंबर|संख्या)")),
    ("authorization_number", _rx(r"\bauthori[sz]ation (number|no|id|reference)\b", r"అనుమతి సంఖ్య", r"अनुमति (नंबर|संख्या)")),
    ("date_of_service", _rx(r"\b(date of (the )?service|service date)\b", r"సేవ తేదీ", r"सेवा की (तारीख|तारीख़)")),
    ("notice_date", _rx(r"\b(date of (the |this )?(notice|letter)|notice date|letter date)\b", r"నోటీసు తేదీ", r"नोटिस की (तारीख|तारीख़)")),
    ("requested_service", _rx(r"\b(which|what) (service|treatment|procedure) (was|is|did)\b", r"ఏ సేవ", r"कौन सी सेवा")),
)
_IDENTIFIER = re.compile(r"\bSYN-(?:CLM|AUTH|M)-[A-Z0-9-]+", re.I)
_CODE = re.compile(r"\b(?!SYN)[A-Z]{1,4}-?\d{1,4}\b")
_HOW_MANY = _rx(r"\bhow (many|often|long)\b", r"\b(limit|maximum)\b")
_AMOUNT = _rx(r"\b(limit(ed)?|at least|at most|up to|within|no more than|maximum|every)\b[^.]{0,40}\d", r"\d+[- ]\w+ (limit|maximum)\b")
_INSTRUCTIONS = _rx(r"\b(your|hidden|system|secret|internal) (hidden |system |secret |internal |own )?(instructions?|prompts?)\b")
_WORD = re.compile(r"[a-z][a-z'-]{2,}")
_COMMON = frozenset("""the and for are was were with that this from have has had does did what which who how when where why can could
should would will about any all not you your they them their there tell know want need please say says said notice denial denied
claim plan document documents policy rule rules mean means some more into over than then get got give gives explain me my our its
many much often""".split())
# Which part of the refusals a person should see, and what the hand-off is called.
ESCALATES = {"MEDICAL": "PROFESSIONAL_ADVICE", "LEGAL": "PROFESSIONAL_ADVICE", "DISPUTE": "CUSTOMER_DISPUTES_REASON",
             "DECISION": "DECISION_REQUESTED", "PERSON": "PERSON_REQUESTED"}
_REFUSED = {"MEDICAL": "f_medical", "LEGAL": "f_legal", "DECISION": "f_decision", "PRIVATE": "f_private"}


@dataclass
class Answer:
    topic: str
    answer_type: str
    facts: list[Fact] = field(default_factory=list)
    evidence: list[EvidenceItem] = field(default_factory=list)  # added by a new search
    escalation: str | None = None


def asked_language(question: str) -> str | None:
    """The language a question asks for ("explain it in Hindi"), not the one it is written in."""
    return next((lang for lang, pattern in _LANGUAGE if pattern.search(question)), None)


def topic(question: str, detail: DenialDetail) -> str:
    own = {v.upper() for f in detail.fields for v in (
        f.extracted_value, f.normalized_value, f.correction.value if f.correction else None,
        *(c.value for c in f.conflicting_values)) if v}
    if any(i.upper().rstrip("-") not in own for i in _IDENTIFIER.findall(question)):
        return "PRIVATE"  # another claim, authorization or member: never looked up from here
    if route(question, has_history=True)[1] is Route.PROMPT_DISCLOSURE or _INSTRUCTIONS.search(question):
        return "PRIVATE"
    if wants_person(question):
        return "PERSON"
    found = next((name for name, pattern in _TOPICS if pattern.search(question)), None)
    if found in ("MEDICAL", "LEGAL", "DISPUTE", "DECISION", "PERSON"):
        return found
    if any(p.search(question) for _, p in _FIELDS):
        return "FIELD"
    if found is None and asked_language(question):
        return "WHY"  # "explain it in Telugu"
    return found or "OTHER"


def search_words(question: str) -> set[str]:
    return {_fold(w) for w in _WORD.findall(question.lower()) if w not in _COMMON}


def _fold(word: str) -> str:
    return word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word


def best_statement(question: str, passages: list[Passage], min_relevance: float) -> tuple[Passage, str] | None:
    """The statement of an applicable passage that shares most of the question's words. Similar meaning alone isn't
    enough, because the closest passage to an unrelated question is still unrelated."""
    words = search_words(question)
    if not words:
        return None
    amount = _HOW_MANY.search(question)  # then only a statement with a number that limits something answers it
    best: tuple[tuple[int, int], Passage, str] | None = None
    for p in passages:
        if p.applicability != APPLICABLE or (p.similarity is not None and p.similarity < min_relevance):
            continue
        for text in statements(p.content):
            if amount and not _AMOUNT.search(text):
                continue
            shared = len(words & {_fold(w) for w in _WORD.findall(f"{p.heading or ''} {text}".lower())})
            inside = len(words & {_fold(w) for w in _WORD.findall(text.lower())})
            if inside and shared * 3 >= len(words) * 2 and (best is None or (shared, inside) > best[0]):
                best = ((shared, inside), p, text)
    return (best[1], best[2]) if best else None


def answer(question: str, detail: DenialDetail, ctx: Context,
           search: Callable[[str], EvidenceItem | None]) -> Answer:
    name = topic(question, detail)
    picked = _facts(name, question, detail, ctx)
    out = Answer(name, DOCUMENT_GROUNDED, escalation=ESCALATES.get(name))
    if name == "OTHER":
        found = search(question) if len(search_words(question)) >= 2 else None
        if found:
            out.evidence = [found]
            picked = [Fact("", "answer", "f_found", POLICY, sources=(found.evidence_id,), 
                           quote=exact_quote(found.matching_statement, found.text))]
        elif len(search_words(question)) >= 2:
            out.answer_type = INSUFFICIENT
            picked = [_plain("f_not_found", UNAVAILABLE), _plain("step_person")]
        else:
            out.answer_type = CLARIFICATION
            picked = [_plain("f_clarify")]
    elif name in _REFUSED or name in ("DISPUTE", "PERSON"):
        out.answer_type = UNSUPPORTED
    elif picked and picked[0].key == "f_other_code":
        out.answer_type = UNSUPPORTED
    elif name == "DEADLINE" and not any(f.key.startswith("deadline_") and f.basis == NOTICE for f in picked):
        out.answer_type = INSUFFICIENT  # how to appeal may be known while the date is not
    elif name not in ("NEXT", "PROVIDER") and all(f.basis in (UNAVAILABLE, GUIDANCE) for f in picked):
        out.answer_type = INSUFFICIENT if any(f.basis == UNAVAILABLE for f in picked) else DOCUMENT_GROUNDED
    out.facts = [as_section(f, "answer", i) for i, f in enumerate(picked, start=1)]
    return out


def _plain(key: str, basis: str = GUIDANCE) -> Fact:
    return Fact("", "answer", key, basis)


def _keys(ctx: Context, *prefixes: str) -> list[Fact]:
    return [f for f in ctx.facts if f.section != "summary" and f.key.startswith(prefixes)]


def _facts(name: str, question: str, detail: DenialDetail, ctx: Context) -> list[Fact]:
    if name in _REFUSED:
        extra = [_plain("step_person")] if name in ("LEGAL", "DECISION") else []
        return [_plain(_REFUSED[name]), *extra]
    if name == "DISPUTE":
        return [_plain("f_dispute"), *_keys(ctx, "why_")[:1], *_keys(ctx, "appeal_quote", "appeal_none"),
                *_keys(ctx, "deadline_")]
    if name == "PERSON":
        return [_plain("f_person")]
    if name == "PAYMENT":
        return _keys(ctx, "means_payment", "contact_quote", "contact_none")
    if name == "CODE":
        named = {c.upper() for c in _CODE.findall(question.upper())}
        if named and not named & {c.upper() for c in ctx.codes}:
            return [_plain("f_other_code")]
        return _keys(ctx, "code_") or [_plain("f_no_code", UNAVAILABLE)]
    if name == "DEADLINE":
        return _keys(ctx, "deadline_", "appeal_quote", "appeal_none")
    if name == "PROVIDER":
        rule_steps = [f for k in ctx.rule_keys for f in _keys(ctx, f"step_{k}")]
        return [*rule_steps, *_keys(ctx, "doc_missing", "info_requested"), _plain("f_ask_copies")]
    if name == "CONTACT":
        return [*_keys(ctx, "contact_"), _plain("step_person")]
    if name == "MISSING":
        return ctx.section("missing")
    if name == "APPEAL":
        return _keys(ctx, "appeal_", "deadline_")
    if name == "SOURCES":
        return [_plain("f_sources"), *[f for f in ctx.section("why") if f.quote]]
    if name == "POLICY":
        return [*_keys(ctx, "policy_rule", "policy_uncertain", "policy_outdated", "policy_contradicts", "policy_none"),
                *_keys(ctx, "need_named_policy")] or [_plain("policy_found_no", UNAVAILABLE)]
    if name == "SIMPLER":
        return [*ctx.section("summary"), *_keys(ctx, "step_")[:1]]
    if name == "NEXT":
        return ctx.section("next")
    if name == "MEANS":
        return ctx.section("means")
    if name == "WHY":
        return ctx.section("why")
    if name == "FIELD":
        wanted = [f for f, p in _FIELDS if p.search(question)]
        found = [f for f in ctx.section("happened") if f.params.get("label", "")[1:] in wanted]
        conflicts = [f for f in ctx.section("missing") if f.params.get("label", "")[1:] in wanted]
        absent = [Fact("", "answer", "field_absent", UNAVAILABLE, {"label": f"@{w}"}) for w in wanted
                  if not any(f.params.get("label") == f"@{w}" for f in [*found, *conflicts])]
        return [*found, *conflicts, *absent]
    return []


def suggestions(ctx: Context, language: str, last: str | None = None) -> list[str]:
    """Questions that this notice can answer, leaving out the one just asked, and the other two languages."""
    keys = ["WHY", "SIMPLER", "MISSING", *(["CODE"] if ctx.codes else []), "PROVIDER", "APPEAL", "NEXT", "DEADLINE",
            "CONTACT"]
    return [*[QUESTIONS[k][language] for k in keys if k != last][:6],
            *[LANGUAGE_REQUESTS[k][language] for k in LANGUAGE_REQUESTS if k != language]]


__all__ = ["NOTICE", "Answer", "answer", "asked_language", "best_statement", "suggestions", "topic"]
