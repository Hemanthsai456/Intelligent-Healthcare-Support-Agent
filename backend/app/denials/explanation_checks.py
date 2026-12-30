"""Checks of a finished explanation (Phase 4). They run on every explanation, whoever worded it, and compare it with
the notice and the evidence package again instead of trusting how it was made.

What they can find: a reason that isn't the notice's, a source that doesn't exist or is on another page, a quote that
isn't in its source, a number, date, amount, code or deadline no source has, statements that contradict each other,
and wording that promises, decides or advises. What they can't: judge the meaning of a sentence. A language model may
therefore only reword single sentences that were already correct (`reworded_problem`), and a reworded sentence that
adds a sensitive word, loses a "not" or changes a value is thrown away. This lowers the risk; it proves nothing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.denials.explanation import (
    INFERRED,
    NOTICE,
    POLICY,
    POLICY_KINDS,
    RECORD,
    SKIPPED,
    Context,
    Sentence,
)
from app.rag.language import detect
from app.schemas.denial import DenialDetail
from app.schemas.denial_evidence import EvidencePackage

PASSED, CHANGED, FAILED = "PASSED", "PASSED_WITH_REMOVALS", "FAILED"
RECORD_KINDS = frozenset({"CLAIM_RECORD", "COVERAGE_RECORD"})


@dataclass(frozen=True)
class Problem:
    code: str
    fact_id: str | None = None


@dataclass
class Report:
    status: str
    problems: list[Problem] = field(default_factory=list)
    checked: int = 0


# --- values ------------------------------------------------------------------------------------------------

# An identifier or code, an amount, a date part or any other number.
_TOKEN = re.compile(r"[A-Z]{2,}(?:-[A-Z0-9]+)*-?\d[A-Z0-9-]*|\$?\d+(?:[.,/:-]\d+)*%?", re.I)


def tokens(text: str) -> set[str]:
    return {t.strip(".,:-").upper() for t in _TOKEN.findall(text)}


def squash(text: str) -> str:
    """One line without list marks, so a quote and its page compare word for word."""
    return " ".join(re.sub(r"(?m)^\s*[-*•]\s+", "", text).split())


# --- wording that is never allowed, whoever wrote it ---------------------------------------------------------

_UNSAFE = [re.compile(p, re.I) for p in (
    # a promise or a prediction
    r"\b(will|should|is going to|are going to|is likely to|is certain to)\s+(surely |definitely |probably )?(be\s+)?"
    r"(approved?|accepted|overturned?|reversed?|granted?|succeed|win|covered|paid)\b",
    r"\bguarantee[ds]?\b|\byou('ll| will)\s+(win|get (it )?(approved|paid)|succeed)\b",
    # a decision about the denial or the insurer
    r"\b(denial|decision|insurer|plan|reason)\s+(is|was)\s+(wrong|incorrect|right|correct|unfair|illegal|invalid|"
    r"a mistake)\b",
    r"\b(insurer|plan)\s+(must|has to|is required to)\s+(pay|cover|approve|reverse|overturn)\b",
    r"\bis\s+(not\s+)?medically\s+necessary\b",
    # money and treatment
    r"(?<!whether )\byou\s+(must|have to|need to|owe|are responsible)\b[^.]{0,40}\b(pay|owe|bill|cost|amount)",
    r"\byou\s+(should|must|can|need to)\s+(stop|start|skip|change|double|take|switch)\b[^.]{0,40}\b"
    r"(medicine|medication|drug|dose|treatment|therapy|surgery)",
    # Telugu
    r"తప్పకుండా\s*(ఆమోది|గెలు|చెల్లి)|హామీ\s*ఇస్తు|మీరు\s*(తప్పనిసరిగా\s*)?చెల్లించాలి|ఆమోదించబడుతుంది|"
    r"(నిర్ణయం|తిరస్కరణ|ప్లాన్)\s*(తప్పు|సరైనది)|(మందు|చికిత్స)\S*\s*(ఆపండి|మానేయండి|మొదలుపెట్టండి)",
    # Hindi
    r"(ज़रूर|जरूर|पक्का)\s*(मंज़ूर|मंजूर|स्वीकार|जीत)|गारंटी|आपको\s*(ज़रूर\s*)?(भुगतान|पैसे?)\s*(करना|देना|देने)\s*(होगा|पड़ेगा|होंगे)|"
    r"(मंज़ूर|मंजूर|स्वीकार)\s*(हो|कर)\s*(जाएगा|जाएगी|दिया जाएगा)|(फ़ैसला|फैसला|अस्वीकृति)\s*(गलत|ग़लत|सही)\s*(है|था|थी)|"
    r"(दवा|इलाज)\s*(बंद|शुरू)\s*(कर दें|करें|कर दीजिए)",
)]


# Only software can claim this falsely: a person may have sent the case or the request themselves.
_CLAIMED_ACTION = re.compile(r"\b(case|appeal|request)\s+(has been|was|is)\s+(submitted|sent|filed|opened|created)\b",
                             re.I)


def unsafe(text: str, *, written_by_person: bool = False) -> bool:
    return any(p.search(text) for p in _UNSAFE) or (not written_by_person and bool(_CLAIMED_ACTION.search(text)))


# --- a reworded sentence against the fact it rewords ----------------------------------------------------------

# Words that carry a claim. Each group may appear only if the fact or its quote uses the same group.
_SENSITIVE = [re.compile(p, re.I) for p in (
    r"\bdeadline|\btime limit|\blast date|గడువు|अंतिम तारीख|समय-सीमा",
    r"\b(day|week|month|year|hour)s?\b|రోజు|వారం|వారాల|నెల|సంవత్సర|\bदिन|सप्ताह|हफ़्त|महीन|\bसाल",
    r"\bappeal|\breview|అప్పీల్|మళ్లీ పరిశీల|अपील|समीक्षा",
    r"\bapprov|\baccepted|ఆమోద|मंज़ूर|मंजूर|स्वीकृत",
    r"\b(pay|paid|payment|cost|owe|bill|money|dollar|refund)|చెల్లి|డబ్బు|ఖర్చు|भुगतान|पैसे|पैसा|ख़र्च|खर्च",
    r"\bcover(s|ed|age)?\b|కవర్|కవరేజ్|कवर",
    r"\bauthori[sz]ation|\bpermission|అనుమతి|अनुमति|इजाज़त",
    r"\bnetwork|నెట్‌వర్క్|नेटवर्क",
    r"\bdoctor|\bphysician|\bprovider|\bclinic|\bhospital|డాక్టర్|ప్రొవైడర్|ఆసుపత్రి|डॉक्टर|प्रोवाइडर|अस्पताल",
    r"\bnecess|\brequired by law|\blegal|\blaw\b|\bright to\b|చట్ట|कानून",
    r"\b(fraud|mistake|error|fault|wrong|incorrect)|తప్పు|మోస|ग़लत|गलत|धोखा",
    r"\bexception|మినహాయింపు|अपवाद",
    r"\bpolicy|\bpolicies|పాలసీ|पॉलिसी",
    r"\bsign(ed|ature)|సంతకం|हस्ताक्षर",
    r"\b(emergency|urgent)|అత్యవసర|आपात",
    r"\bon time\b|\bin time\b|\bearly\b|సమయానికి|సకాలంలో|समय पर",
    r"\bexperimental|\binvestigational|\bunproven|ప్రయోగాత్మక|प्रयोग",
    # a cause, an exception or an addition the fact doesn't make
    r"\b(because|since|due to|but|however|although|though|unless|anyway|instead|also|therefore|so)\b|"
    r"ఎందుకంటే|కానీ|అయినా|అందువల్ల|కాబట్టి|क्योंकि|लेकिन|मगर|हालाँकि|हालांकि|इसलिए|फिर भी",
    r"\b(january|february|march|april|june|july|august|september|october|november|december|spring|summer|autumn|"
    r"winter)\b|\b(dr|mr|mrs|ms)\b\.?",
    r"\b(two|three|four|five|six|seven|ten|twelve|thirty|sixty|ninety|hundred|thousand)\b",
)]
_NEGATIVE = {
    "en": re.compile(r"\b(not|no|never|none|without|cannot|missing|outside)\b|n['’]t\b", re.I),
    "te": re.compile(r"లేదు|లేవు|లేని|కాదు|కాలేదు|లేక|కుండా|లేద|తిరస్కర|లేము|అందలేదు|చేయద|బయట|లేరు"),
    "hi": re.compile(r"नहीं|(?<!\S)न |बिना|अस्वीकार|बाहर|(?<!\S)मत |गायब"),
}
_NAME = re.compile(r"(?<=[a-z,;] )[A-Z][a-z]+")  # a capital inside a sentence: a person, a place, a company
_NOT_PLAIN = re.compile(r"https?:|www\.|[*_#`<>|\[\]{}]|\n")
MAX_LENGTH = 420


def reworded_problem(text: str, original: Sentence, language: str, quote: str) -> str | None:
    """Why a reworded sentence can't be used, or None. Placeholders have already been checked and put back."""
    plain = squash(text)
    if not plain or len(plain) > min(MAX_LENGTH, 3 * len(original.text) + 60):
        return "LENGTH"
    if _NOT_PLAIN.search(plain):
        return "NOT_PLAIN_TEXT"
    if detect(plain) != (None if language == "en" else language):
        return "LANGUAGE"
    if tokens(plain) != tokens(original.text):
        return "VALUE_CHANGED"
    if unsafe(plain):
        return "UNSAFE_WORDING"
    source = f"{original.text}\n{quote}"
    if any(p.search(plain) and not p.search(source) for p in _SENSITIVE):
        return "UNSUPPORTED_CLAIM"
    if any(name not in source for name in _NAME.findall(plain)):
        return "UNSUPPORTED_CLAIM"
    if bool(_NEGATIVE[language].search(plain)) != bool(_NEGATIVE[language].search(original.text)):
        return "MEANING_MAY_DIFFER"
    speaker = {"en": r"\b(notice|plan)\b", "te": r"నోటీసు|ప్లాన్", "hi": r"नोटिस|प्लान"}[language]
    if original.basis == NOTICE and re.search(speaker, original.text, re.I) and not re.search(speaker, plain, re.I):
        return "SPEAKER_LOST"
    return None


# --- the whole explanation ---------------------------------------------------------------------------------


def _source_problem(s: Sentence, ctx: Context, detail: DenialDetail, package: EvidencePackage) -> str | None:
    items = {e.evidence_id: e for e in package.evidence}
    for source_id in s.sources:
        ref = ctx.sources.get(source_id)
        if ref is None:
            return "UNKNOWN_SOURCE"
        item = items.get(source_id)
        if source_id.startswith("E"):
            if item is None or ref.text != item.text or ref.title != item.source_title:
                return "UNKNOWN_SOURCE"
            if ref.page != item.page_number:
                return "WRONG_PAGE"
        elif ref.document_id not in {str(detail.document_id), *(str(r.document_id) for r in detail.related_documents)}:
            return "UNKNOWN_SOURCE"
        if ref.page is not None and ref.page < 1:
            return "WRONG_PAGE"
    return None


def _entered(detail: DenialDetail) -> list[str]:
    return [f.correction.value for f in detail.fields if f.correction]


def sentence_problem(s: Sentence, ctx: Context, detail: DenialDetail, package: EvidencePackage) -> str | None:
    if (problem := _source_problem(s, ctx, detail, package)) is not None:
        return problem
    cited = [ctx.sources[i] for i in s.sources]
    kinds = {c.kind for c in cited}
    if s.basis == NOTICE and "DENIAL_NOTICE" not in kinds:
        return "NOTICE_NOT_CITED"
    if s.basis == POLICY and not kinds & POLICY_KINDS:
        return "POLICY_NOT_CITED"
    if s.basis == RECORD and not kinds & RECORD_KINDS:
        return "RECORD_NOT_CITED"
    if s.basis == INFERRED and not kinds:
        return "INFERENCE_WITHOUT_SOURCE"
    entered = _entered(detail)
    if s.quote is not None:
        texts = [squash(c.text) for c in cited] or ([squash(e) for e in entered] if s.key == "reason_entered" else [])
        pieces = [squash(p) for p in s.quote.split(SKIPPED)]  # each piece must be printed there, word for word
        if not any(all(p and p in t for p in pieces) for t in texts):
            return "QUOTE_NOT_IN_SOURCE"
    allowed = tokens(" \n ".join([c.text for c in cited]))
    if s.key in ("field_entered", "deadline_entered"):
        allowed |= tokens(" \n ".join(entered))
    if s.key == "pages_unreadable":
        allowed |= {str(p) for p in detail.unreadable_pages}
    if s.key == "code_unknown":
        allowed |= tokens(" ".join(r.code or "" for r in package.classification.reasons))
    if s.key == "code_listed" and not any(c.text.startswith(f"{r.code}:") for c in cited
                                          for r in package.classification.reasons if r.code and r.code in s.text):
        return "CODE_NOT_IN_SOURCE"
    if tokens(s.text) - allowed:
        return "VALUE_NOT_IN_SOURCE"
    if s.key == "deadline_stated":
        f = next((f for f in detail.fields if f.field_name == "appeal_deadline"), None)
        if f is None or f.status != "SATISFIED" or f.correction or not f.extracted_value \
                or f.extracted_value not in s.text:
            return "DEADLINE_NOT_STATED"
    if s.key == "policy_rule" and any(c.applicability != "APPLICABLE" for c in cited):
        return "POLICY_NOT_IN_FORCE"
    return "UNSAFE_WORDING" if unsafe(s.text) else None


def _contradictions(kept: list[Sentence], package: EvidencePackage) -> list[Problem]:
    keys = {s.key for s in kept}
    ids = {s.key: s.fact_id for s in kept}
    out = []
    pairs = (("nothing_missing", keys & {"field_absent", "doc_missing", "field_conflict", "pages_unreadable"}),
             ("policy_found_yes", {"policy_none"} & keys), ("policy_found_no", {"policy_rule"} & keys),
             ("review_no", {"policy_contradicts", "field_conflict", "why_unclear"} & keys),
             ("deadline_none", {"deadline_stated", "deadline_window"} & keys),
             ("reason_missing", {k for k in keys if k.startswith("why_")}))
    for key, against in pairs:
        if key in keys and against:
            out.append(Problem("CONTRADICTION", ids[key]))
    if "review_no" in keys and package.requires_human_review:
        out.append(Problem("CONTRADICTION", ids["review_no"]))
    return out


def check(sentences: list[Sentence], ctx: Context, detail: DenialDetail, package: EvidencePackage, *,
          whole: bool = True, unverified: frozenset[str] = frozenset()) -> tuple[list[Sentence], Report]:
    """Returns the sentences that passed. `unverified`: sources that no longer match the stored document.
    `whole`: an explanation has to state every recorded reason; a short answer to one question doesn't."""
    kept, problems = [], []
    for s in sentences:
        problem = "SOURCE_CHANGED" if unverified & set(s.sources) else sentence_problem(s, ctx, detail, package)
        if problem:
            problems.append(Problem(problem, s.fact_id))
        else:
            kept.append(s)
    contradictions = _contradictions(kept, package)
    if contradictions:
        problems += contradictions
        bad = {p.fact_id for p in contradictions}
        kept = [s for s in kept if s.fact_id not in bad]
    failed = False
    if whole:
        quoted = {squash(s.quote) for s in kept if s.section == "why" and s.quote}
        stated = [squash(r.original_reason) for r in package.classification.reasons]
        shown = {r.reason_id for r in package.classification.reasons
                 if any(s.reason_id == r.reason_id and s.key.startswith(("why_", "reason_entered")) for s in kept)}
        if any(r not in quoted for r in stated) or len(shown) < len(stated):
            problems.append(Problem("REASON_NOT_PRESERVED"))
            failed = True
    status = FAILED if failed or not kept else CHANGED if problems else PASSED
    return kept, Report(status, problems, len(sentences))
