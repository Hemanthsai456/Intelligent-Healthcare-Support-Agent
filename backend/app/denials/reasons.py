"""Denial reason categories (Denial Explanation Assistant, Phase 3).

Fixed rules over the insurer's own wording; no language model. A category needs a statement, not a word: something
(a record, an authorization, a code) together with what went wrong with it, in the same sentence. "Prior authorization
was obtained" is not an authorization problem, and "documentation" alone says nothing.

Every category carries the exact words it rests on. A category taken from the meaning of a reason code, or from the
notice's list of missing documents, is marked INFERRED and never replaces what the reason itself says. Wording that no
rule recognises is UNCLEAR, for a person to read. The confidence values are fixed scores per kind of evidence; they are
not probabilities.

Each rule also describes, in policy language, a passage that would state the matching rule (`supports`) or the opposite
(`contradicts`). app.denials.assessment uses them, because a similar passage isn't proof of anything."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

DOCUMENTATION, AUTHORIZATION, ELIGIBILITY = "DOCUMENTATION", "AUTHORIZATION", "ELIGIBILITY"
COVERAGE, SUBMISSION, DUPLICATE = "COVERAGE_OR_BENEFIT", "SUBMISSION", "DUPLICATE"
CODING, POLICY, OTHER, UNCLEAR = "CODING_OR_PROCESSING", "POLICY_SPECIFIC", "OTHER", "UNCLEAR"
CATEGORIES = (DOCUMENTATION, AUTHORIZATION, ELIGIBILITY, COVERAGE, SUBMISSION, DUPLICATE, CODING, POLICY, OTHER,
              UNCLEAR)
EXPLICIT, INFERRED = "EXPLICIT", "INFERRED"
CLASSIFIED, NEEDS_MANUAL_REVIEW = "CLASSIFIED", "NEEDS_MANUAL_REVIEW"

CONFIDENCE = {EXPLICIT: 0.9, INFERRED: 0.6}
LOW_TEXT_CONFIDENCE = 0.5  # the words themselves were read uncertainly


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.I)


_GAP = r"[^.;]{0,90}?"
_AUTH = (r"(?:(?:prior|pre-?|advance)[ -]?(?:authori[sz]ation|approval|certification|consent|permission)|"
         r"pre-?cert(?:ification)?|authori[sz]ation|approval\s+in\s+advance)")
_RECORD = (r"(?:(?:clinical|medical|supporting|required|requested|additional)\s+)*(?:documentation|documents?|records?|"
           r"(?:clinical|progress|therapy|office|chart|doctor'?s)\s+notes?|itemi[sz]ed\s+bills?|receipts?|"
           r"referral(?:\s+letter)?|(?:operative|lab(?:oratory)?|test|imaging|pathology)\s+(?:reports?|results?)|"
           r"proof\s+of\s+\w+|treatment\s+plan|letter\s+of\s+medical\s+necessity|clinical\s+information|"
           r"supporting\s+information|additional\s+information|x-?rays?)")
_ABSENT = (r"(?:not\s+(?:been\s+)?(?:received|submitted|provided|included|attached|supplied|sent|enclosed)|missing|"
           r"incomplete|insufficient|lacking|illegible|never\s+(?:received|sent|submitted))")
_NOT_GIVEN = (r"(?:(?:did|does|do|have|has|had)\s+not\s+(?:\w+\s+)?(?:receiv\w*|includ\w*|contain\w*|provid\w*|"
              r"submit\w*|"
              r"sen[dt]|supply|attach\w*)|without|lack(?:s|ed|ing)?|no)")
_CODE = (r"(?:(?:procedure|diagnosis|billing|service|revenue|cpt|hcpcs|icd-?10?|modifier|place[- ]of[- ]service)\s+"
         r"codes?|codes?\s+(?:billed|submitted|reported)|modifiers?|diagnos[ei]s|coding)")
_PAYABLE = r"(?:covered|paid|payable|reimbursed|eligible\s+for\s+payment)"


@dataclass(frozen=True)
class Rule:
    key: str
    category: str
    pattern: re.Pattern[str]
    # What an applicable passage must say. `service`: it must also be about the denied service.
    supports: re.Pattern[str]
    contradicts: re.Pattern[str] | None = None
    service: bool = False
    topic: str = ""  # words added to the search text


_AUTH_REQUIRED = _rx(
    rf"\b{_AUTH}\b{_GAP}\b(?:is|are)\s+(?:needed|required|mandatory)|\b(?:requires?|needs?|must\s+have|must\s+(?:obtain|be))\b"
    rf"{_GAP}\b(?:{_AUTH}|authori[sz]ed\s+in\s+advance)\b|\bwithout\s+(?:an?\s+)?(?:\w+\s+)?{_AUTH}\b|"
    rf"\b{_AUTH}\s*:\s*(?:required|yes)\b")
_AUTH_NOT_REQUIRED = _rx(rf"\b{_AUTH}\s*:\s*(?:not\s+required|no)\b|\bcovered\s+without\s+{_AUTH}|"
                         rf"\b(?:no|without\s+needing)\s+{_AUTH}\s+is\s+(?:needed|required)|\b{_AUTH}\s+(?:is|are)\s+not\s+"
                         rf"(?:needed|required)|\b(?:does|do)\s+not\s+(?:require|need)\b{_GAP}\b{_AUTH}")
_NOT_COVERED = _rx(r"\b(?:not|never)\s+(?:a\s+)?covered|\b(?:is|are)\s+excluded|\bexclu(?:ded|sions?)\b|\bdoes"
                   r"\s+not\s+cover\b|"
                   r"\bnon-?covered\b|\bno\s+benefits?\b")
_COVERED = _rx(r"(?<!not )(?<!never )\b(?:is|are)\s+covered\b|\bcovered\s+at\b|\b(?:has|have)\s+an?\s+\$\d+\s+copay|"
               r"\bis\s+subject\s+to\s+\d+%\s+coinsurance|\bplan\s+covers\b")
_LIMIT = _rx(r"\blimited\s+to\s+\d+|\b\d+[- ](?:visit|day|session)\s+limit|\b(?:up\s+to|maximum\s+of|at\s+most|"
             r"no\s+more\s+than)\s+"
             r"\d+\s+(?:visits?|days?|sessions?|treatments?)|\bbenefit\s+(?:limit|maximum)\s+(?:is|of)\b")
_OUT_OF_NETWORK = _rx(r"\bout[- ]of[- ]network\b[^.]{0,80}\b(?:not\s+covered|excluded|no\s+benefits?)|"
                      r"\b(?:not\s+covered|no\s+benefits?)\b[^.]{0,60}\bout[- ]of[- ]network\b")
_DOCS_REQUIRED = _rx(rf"\b(?:must|required?s?|needs?\s+to|should)\b{_GAP}\b(?:include|submit|provide|attach|"
                     rf"send|contain|"
                     rf"be\s+(?:submitted|sent|attached|supported|included))\b|\b{_RECORD}\s+(?:is|are|must\s+be)\s+"
                     rf"(?:required|needed)|\brequires?\b{_GAP}\b{_RECORD}\b|\bwithout\b{_GAP}\b{_RECORD}\b|\bmust\s+include\b")
_FORMULARY = _rx(r"\bformulary\b|\b(?:drug|medication)\s+list\b|\blist\s+of\s+covered\b")
_CRITERIA = _rx(r"\b(?:criteria|criterion|only\s+(?:when|if|after)|at\s+least\s+\w+|must\s+(?:first\s+)?(?:try|"
                r"have|show|"
                r"document|complete)|expects?|considered\s+(?:investigational|experimental|medically\s+necessary)|step\s+therapy|"
                r"not\s+considered\s+medically\s+necessary)\b")

RULES: tuple[Rule, ...] = (
    Rule("duplicate_claim", DUPLICATE,
         _rx(r"\bduplicate\s+(?:of|claim|submission|bill|charge|request)|\b(?:claim|service|bill|charge|request)s?\b[^.;]{0,50}?"
             r"\b(?:is|was|as|appears\s+to\s+be)\s+an?\s+(?:exact\s+)?duplicate\b|\b(?:already|previously)\s+(?:been\s+)?(?:processed|"
             r"paid|submitted|considered|billed)\b"),
         _rx(r"\bduplicate\b|\b(?:already|previously)\s+(?:been\s+)?(?:processed|paid|submitted)\b|\bsame\s+service\b[^.]{0,60}"
             r"\b(?:once|twice)\b"), topic="duplicate claim already processed"),
    Rule("late_filing", SUBMISSION,
         _rx(r"\b(?:timely\s+filing|filing\s+(?:limit|deadline)|submission\s+deadline|deadline\s+for\s+(?:filing|submitting)\w*)\b|"
             r"\b(?:claims?|requests?|appeal|bill)\b[^.;]{0,60}?\b(?:filed|submitted|received|sent|arrived)\s+(?:in\s+)?(?:too\s+)?(?:late|after)\b|"
             r"\blate\s+(?:submission|filing)\b|\b(?:claim|request|bill)\b[^.;]{0,40}?\bmore\s+than\s+\d+\s+days\s+after\b"),
         # how long an appeal may take isn't the deadline for a claim
         _rx(r"\A(?![\s\S]*\bappeal)[\s\S]*?(?:\b(?:within|after)\s+\d+\s+(?:calendar\s+|business\s+)?days\b|\bfiling\s+(?:limit|deadline)\b)"),
         topic="claim submission deadline timely filing limit"),
    Rule("claim_form_problem", SUBMISSION,
         _rx(r"\b(?:claim|request|submission|reimbursement|authori[sz]ation\s+request)\s*(?:form)?s?\s+(?:was|were|is|had)\s+(?:not\s+"
             r"signed|unsigned|incomplete|submitted\s+(?:incorrectly|on\s+the\s+wrong)|missing)|\bform\s+(?:was|is)\s+(?:not\s+signed|"
             r"unsigned|incomplete|missing)|\bsignature\b[^.;]{0,40}?\b(?:missing|absent|required|not\s+(?:present|provided))|"
             r"\b(?:missing|no)\s+(?:\w+\s+)?signature\b|\b(?:wrong|incorrect)\s+(?:payer|plan|address|form)\b|"
             r"\b(?:incorrect|invalid|wrong|missing)\s+(?:member|provider|subscriber|npi|tax)\s*(?:id|identification|number|identifier|npi)"
             r"\b|\b(?:member|provider|subscriber)\s+(?:id|identification|number|identifier)\b[^.;]{0,50}?\b(?:incorrect|invalid|missing|wrong|"
             r"not\s+(?:valid|provided|included)|does\s+not\s+match)"),
         _rx(r"\b(?:signed|signature|complete[d]?\s+(?:claim\s+)?form|claim\s+form|member\s+number|provider\s+(?:number|identifier))\b"),
         topic="claim form required information signature"),
    Rule("coverage_not_active", ELIGIBILITY,
         _rx(r"\b(?:coverage|policy|membership|enrol?lment|insurance|plan)\b[^.;]{0,60}?\b(?:not\s+(?:active|in\s+effect|effective|in\s+"
             r"force)|inactive|terminated|ended|lapsed|expired|cancel+ed|had\s+not\s+(?:started|begun))|\b(?:member|patient|dependent|"
             r"you|person|subscriber|spouse|child)\b[^.;]{0,50}?\b(?:not\s+(?:eligible|enrolled|covered\s+(?:on|under|by|at)|an?\s+(?:active\s+)?"
             r"member)|no\s+longer\s+(?:covered|enrolled|eligible|a\s+member)|ineligible|not\s+listed\s+(?:on|under|as)|was\s+not\s+a\s+member)|"
             r"\b(?:before|after|prior\s+to)\s+(?:your|the|this)?\s*(?:member'?s\s+)?coverage\s+(?:began|begins|started|start|ended|"
             r"end|effective|termination|became)|\bno\s+(?:active\s+)?coverage\s+(?:was\s+)?(?:found|on|in\s+effect)"),
         _rx(r"\b(?:coverage|eligib\w+|enrol\w+|member)\b[^.]{0,100}\b(?:active|in\s+effect|effective|begins?|ends?|ended|terminat\w+|"
             r"eligible|enrolled)\b"), topic="member eligibility active coverage on the date of service"),
    Rule("network", COVERAGE,
         _rx(r"\b(?:out[- ]of[- ]network|not\s+(?:in|part\s+of)\s+(?:the|your|our)\s+(?:plan'?s\s+)?network|"
             r"non-?participating)\b"),
         _OUT_OF_NETWORK, service=True, topic="out-of-network services not covered"),
    Rule("benefit_limit", COVERAGE,
         _rx(r"\b(?:visit|benefit|annual|session|day|dollar|treatment|plan)\s+(?:limits?|maximums?|allowance)\b[^.;]{0,60}?\b(?:reached|"
             r"exceed\w*|met|used|exhausted)|\b(?:exceed\w*|reached|exhausted|used\s+(?:up\s+)?all|more\s+than|over|beyond)\b[^.;]{0,50}?"
             r"\b(?:limits?|maximums?|allowance|allowed\s+(?:number|visits)|visits\s+(?:allowed|covered))\b|\bbenefits?\s+(?:has|have|"
             r"had)\s+been\s+(?:exhausted|used)|\bnumber\s+of\s+(?:\w+\s+){0,2}(?:visits|sessions|days|treatments)\b[^.;]{0,40}?\b(?:used|"
             r"reached|exhausted|exceeded)\b"),
         _LIMIT, service=True, topic="visit limit per plan year benefit maximum"),
    Rule("not_on_drug_list", COVERAGE,
         _rx(r"\bnot\s+(?:on|listed\s+(?:on|in)|included\s+(?:on|in)|part\s+of)\b[^.;]{0,40}?\b(?:formulary|(?:drug|medication)\s+list|"
             r"(?:list\s+of\s+)?covered\s+(?:drugs|medications))|\bnon-?formulary\b"),
         _FORMULARY, service=True, topic="formulary list of covered medications"),
    Rule("not_covered", COVERAGE,
         _rx(r"\b(?:services?|treatments?|procedures?|items?|benefits?|therapy|medications?|drugs?|equipment|it|this|care|surgery|test)\b"
             r"[^.;]{0,60}?\b(?:(?:is|are|was|were)\s+)?(?:not\s+(?:an?\s+)?(?:covered|(?:listed|included)\s+(?:in|under|as)\b[^.;]{0,40}?"
             r"\b(?:benefits?|plan|coverage))|excluded|non-?covered)|\bplan\s+(?:does\s+not|doesn'?t)\s+(?:cover|include|pay\s+for)|"
             r"\b(?:plan|benefit|coverage)\s+exclusion\b|\bnot\s+a\s+(?:covered\s+benefit|benefit\b)|\bexcluded\s+(?:service|benefit|from)|"
             r"\b(?:is|are|was|were)\s+(?:not\s+(?:a\s+)?covered\b|an?\s+exclusion\b)|\b(?:excludes|does\s+not\s+cover)\s+(?:this|the|these|such)\b"),
         _NOT_COVERED, _COVERED, service=True, topic="excluded services not covered by the plan"),
    Rule("coding_problem", CODING,
         _rx(rf"\b{_CODE}\b[^.;]{{0,80}}?\b(?:invalid|incorrect|wrong|not\s+(?:valid|match\w*|consistent|supported|recogni[sz]ed)|"
             rf"(?:do|does|did)\s+not\s+(?:match|support|agree|correspond)|inconsistent|missing|mismatch\w*|deleted|outdated|error)\b|"
             rf"\b(?:invalid|incorrect|wrong|missing|mismatched|inconsistent|unlisted)\s+(?:or\s+\w+\s+)?{_CODE}\b|"
             r"\b(?:un)?bundl(?:ed|ing)\b|\bincluded\s+in\s+(?:the\s+)?(?:payment|allowance)\s+for\s+another\b|"
             r"\b(?:processing|system|billing)\s+error\b|\b(?:procedure|service)\b[^.;]{0,40}?\b(?:inconsistent|"
             r"(?:not|does\s+not)\s+(?:consistent|match|agree))\b[^.;]{0,30}?\bdiagnos[ei]s\b"),
         _rx(rf"\b{_CODE}\b[^.]{{0,100}}\b(?:must|valid|match|support|required|returned|corrected)\b|\bbundled\b|\bbilled\s+separately\b"),
         topic="procedure code diagnosis code valid billing requirements"),
    Rule("criteria_not_met", POLICY,
         _rx(r"\b(?:does|do|did|is|are|was|were|has|have|not)\b[^.;]{0,40}?\bnot?\b[^.;]{0,50}?\b(?:meet|met|satisf\w+|fulfil\w*)\b[^.;]{0,80}?"
             r"\b(?:criteria|criterion|polic(?:y|ies)|guidelines?|medical\s+necessity)\b|\b(?:criteria|guidelines?)\b[^.;]{0,60}?\b(?:not\s+"
             r"(?:been\s+)?(?:met|satisfied))|\bnot\s+(?:considered\s+)?medically\s+necessary\b|\bmedical\s+necessity\b[^.;]{0,40}?\bnot\b|"
             r"\b(?:experimental|investigational)\b|\bstep\s+therapy\b|\b(?:must|required\s+to)\s+(?:first\s+)?try\b|"
             r"\b(?:conservative|first[- ]line)\s+(?:therapy|treatment|care)\b[^.;]{0,60}?\b(?:not|less\s+than|"
             r"fewer|incomplete)\b|"
             r"\b(?:less|fewer)\s+than\b[^.;]{0,40}?\b(?:conservative|first[- ]line)\b"),
         _CRITERIA, service=True, topic="coverage criteria medical policy requirements"),
    Rule("authorization_problem", AUTHORIZATION,
         _rx(rf"\b{_AUTH}\b{_GAP}\b(?:not\s+(?:been\s+)?(?:obtained|requested|received|approved|on\s+file|found|given|in\s+place|valid|"
             rf"secured)|missing|expired|absent|never\s+(?:obtained|requested)|required\s+(?:but|and)|(?:is|was)\s+(?:required|needed))\b|"
             rf"\b(?:no|without|lack(?:s|ed|ing)?|missing|absence\s+of|did\s+not\s+(?:have|get|obtain|request|receive)|failure\s+to\s+"
             rf"(?:obtain|get|request))\s+(?:an?\s+|the\s+|required\s+|valid\s+|approved\s+|any\s+){{0,3}}{_AUTH}\b|"
             rf"\b(?:requires?|needs)\s+(?:an?\s+)?{_AUTH}\b|\b{_AUTH}\b{_GAP}\b(?:requested|obtained|asked\s+for|received)\s+(?:only\s+)?after\b|"
             rf"\bwithout\s+(?:\w+(?:'s)?\s+){{1,3}}{_AUTH}\b|\b(?:beyond|exceed\w*|more\s+than|outside)\b[^.;]{{0,40}}?\b(?:authori[sz]ed|authori[sz]ation)\b"),
         _AUTH_REQUIRED, _AUTH_NOT_REQUIRED, service=True, topic="prior authorization required before the service"),
    Rule("records_not_received", DOCUMENTATION,
         _rx(rf"\b{_RECORD}\b[^.;]{{0,80}}?\b{_ABSENT}\b|\b{_NOT_GIVEN}\s+(?:\w+\s+){{0,4}}?{_RECORD}\b|\b(?:missing|incomplete|insufficient|"
             rf"inadequate)\s+(?:\w+\s+){{0,2}}?{_RECORD}\b|\b{_RECORD}\b[^.;]{{0,40}}?\b(?:do|does|did)\s+not\s+(?:support|show|include|"
             rf"contain|describe)\b|\bnot\s+(?:enough|sufficient)\s+(?:\w+\s+)?(?:information|{_RECORD})\b"),
         _DOCS_REQUIRED, topic="required supporting documentation records"),
    Rule("other_insurance", OTHER,
         _rx(r"\b(?:other|another|different|primary)\s+(?:insurance|insurer|coverage|carrier|payer|health\s+plan)\b[^.;]{0,60}?\b(?:primary|"
             r"first|responsible|pay)|\bcoordination\s+of\s+benefits\b|\b(?:workers'?\s+compensation|auto"
             r"\s+insurance|third[- ]party)\b"),
         _rx(r"\bcoordination\s+of\s+benefits\b|\bprimary\s+(?:insurance|insurer|payer|plan)\b|\bworkers'?\s+compensation\b"),
         topic="coordination of benefits other insurance primary"),
)
RULE = {r.key: r for r in RULES}

# The statement is about something that went right, or that isn't the reason.
_NOT_THE_PROBLEM = _rx(rf"(?<!\bno\s)(?<!\bno prior\s)\b{_AUTH}\s+(?:was|has\s+been|is)\s+(?:already"
                       rf"\s+)?(?:obtained|approved|on\s+file|"
                       rf"received|granted|not\s+(?:required|"
                       rf"needed))\b|\b{_RECORD}\s+(?:was|were|has\s+been|have\s+been)\s+(?:already\s+)?(?:received|reviewed|complete)\b|"
                       r"\bnot\s+an?\s+duplicate\b|\b(?:is|was)\s+(?:active|eligible|in\s+network|filed\s+on\s+time)\b|"
                       r"\bcoverage\s+(?:is|was)\s+(?:active|in\s+effect)\b")
_CLAUSE = re.compile(r"(?<=[.;!?])\s+|,?\s+\b(?:but|however|although|though)\b\s+", re.I)
# "Records of prior authorization were not received" is about the authorization; "the authorization request form was not
# signed" is about the form. The more specific reading wins when both rules use the same words.
_YIELDS = {"records_not_received": ("authorization_problem", "claim_form_problem"),
           "authorization_problem": ("claim_form_problem",),
           "not_covered": ("not_on_drug_list", "benefit_limit", "network", "coverage_not_active")}


@dataclass(frozen=True)
class CategoryMatch:
    category: str
    rule: str
    basis: str
    words: str  # exactly as printed
    start: int  # position in the reason text
    end: int
    confidence: float


@dataclass
class ReasonResult:
    status: str
    primary: str
    matches: list[CategoryMatch] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def categories(self) -> list[str]:
        return list(dict.fromkeys(m.category for m in self.matches)) or [UNCLEAR]


def match_rules(text: str) -> list[CategoryMatch]:
    """Every rule the wording states, in the order it is stated."""
    found: list[CategoryMatch] = []
    at = 0
    parts = []
    for cut in _CLAUSE.finditer(text):
        parts.append((at, cut.start()))
        at = cut.end()
    parts.append((at, len(text)))
    for start, end in parts:
        clause = text[start:end]
        good = [m.span() for m in _NOT_THE_PROBLEM.finditer(clause)]
        hits: dict[str, re.Match[str]] = {}
        for rule in RULES:
            m = rule.pattern.search(clause)
            if m and not any(a <= m.start() < b or m.start() <= a < m.end() for a, b in good):
                hits[rule.key] = m
        for key, stronger in _YIELDS.items():
            if key in hits and any(s in hits and hits[s].start() < hits[key].end() and hits[key].start() < hits[s].end()
                                   for s in stronger):
                del hits[key]
        found += [CategoryMatch(RULE[k].category, k, EXPLICIT, m.group(0), start + m.start(), start + m.end(),
                                CONFIDENCE[EXPLICIT]) for k, m in hits.items()]
    unique: dict[str, CategoryMatch] = {}
    for hit in sorted(found, key=lambda h: h.start):
        unique.setdefault(hit.rule, hit)
    return list(unique.values())


def classify_reason(text: str, *, readable: bool = True, certain: bool = True, code_meaning: str | None = None,
                    missing_documents: bool = False) -> ReasonResult:
    """`code_meaning`: what an applicable plan document says the printed reason code means. `missing_documents`: the
    notice also has a list of documents it didn't receive (only used when the reason itself isn't recognised)."""
    if not readable or not text.strip():
        return ReasonResult(NEEDS_MANUAL_REVIEW, UNCLEAR, notes=["REASON_UNREADABLE"])
    matches = match_rules(text)
    notes: list[str] = []
    meant = match_rules(code_meaning) if code_meaning else []
    if matches and meant and not {m.category for m in meant} & {m.category for m in matches}:
        notes.append("CODE_MEANING_DIFFERS")
    if not matches:
        matches = [CategoryMatch(m.category, m.rule, INFERRED, m.words, m.start, m.end, CONFIDENCE[INFERRED])
                   for m in meant]
        if matches:
            notes.append("CATEGORY_FROM_REASON_CODE")
        elif missing_documents:
            notes.append("NOTICE_LISTS_MISSING_DOCUMENTS")
    if not matches:
        return ReasonResult(NEEDS_MANUAL_REVIEW, UNCLEAR, notes=[*notes, "REASON_NOT_RECOGNISED"])
    if not certain:
        notes.append("REASON_TEXT_UNCERTAIN")
        matches = [CategoryMatch(m.category, m.rule, m.basis, m.words, m.start, m.end,
                                 min(m.confidence, LOW_TEXT_CONFIDENCE)) for m in matches]
    review = not certain or "CODE_MEANING_DIFFERS" in notes or all(m.basis == INFERRED for m in matches)
    return ReasonResult(NEEDS_MANUAL_REVIEW if review else CLASSIFIED, matches[0].category, matches, notes)
