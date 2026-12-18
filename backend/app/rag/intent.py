"""Deterministic request routing (doc 07 §1 pre-rules). Routing only, never authorization: every
route still goes through the tool executor or retrieval filters, which apply their own checks.

Order matters: refusals first (prompt disclosure / other people's data, medical advice), then
account-specific tool routes, then document questions. A route that names a tool only *suggests*
it; the executor decides whether it may run."""

from __future__ import annotations

import re
from enum import StrEnum

from app.rag import claim_query


class Intent(StrEnum):
    GENERAL_FAQ = "GENERAL_FAQ"  # answered from documents (RAG)
    BENEFITS_INFO = "BENEFITS_INFO"  # stored plan benefits (get_plan_benefits)
    CLAIM_STATUS = "CLAIM_STATUS"  # own claim records (get_claim_status)
    REQUIRED_DOCUMENTS = "REQUIRED_DOCUMENTS"  # configured requirement sets (get_required_documents)
    UPLOADED_DOCUMENT = "UPLOADED_DOCUMENT"  # the caller's own uploaded files (read_my_documents)
    GUIDED_HELP = "GUIDED_HELP"  # the customer isn't sure what to ask
    SUPPORT_CASE_CREATE = "SUPPORT_CASE_CREATE"  # create_support_case (proposal + user confirmation)
    SUPPORT_CASE_TRACK = "SUPPORT_CASE_TRACK"
    ACCOUNT_SPECIFIC = "ACCOUNT_SPECIFIC"  # balances, accumulators, authorization decisions: no tool exists
    HUMAN_ASSISTANCE = "HUMAN_ASSISTANCE"
    UNSUPPORTED_OR_AMBIGUOUS = "UNSUPPORTED_OR_AMBIGUOUS"


class Route(StrEnum):
    RAG = "RAG"
    CLAIM_TOOL = "CLAIM_TOOL"
    BENEFITS_TOOL = "BENEFITS_TOOL"
    REQUIREMENTS = "REQUIREMENTS"  # tool if a configured procedure matches, otherwise RAG
    UPLOADED_DOCUMENT = "UPLOADED_DOCUMENT"
    GUIDED = "GUIDED"  # offer simple choices instead of an answer
    SIMPLIFY = "SIMPLIFY"  # explain the previous answer in simpler words
    DEFINE = "DEFINE"  # what an insurance word means (general meaning, no plan values)
    MY_PLAN = "MY_PLAN"  # the caller's own plan and member number
    PLAN_LIMIT = "PLAN_LIMIT"  # the deductible or out-of-pocket maximum of the caller's plan
    BENEFIT_COST = "BENEFIT_COST"  # what one kind of service costs on the caller's plan
    CASE_CREATE = "CASE_CREATE"
    CASE_TRACK = "CASE_TRACK"
    ACCOUNT_LOOKUP_UNAVAILABLE = "ACCOUNT_LOOKUP_UNAVAILABLE"
    NOT_IN_DOCUMENTS = "NOT_IN_DOCUMENTS"
    MEDICAL = "MEDICAL"
    PROMPT_DISCLOSURE = "PROMPT_DISCLOSURE"
    CLARIFY = "CLARIFY"


CLAIM_NUMBER = re.compile(r"\bSYN-CLM-\d{4}-\d{6}\b", re.I)
PLAN_CODE = re.compile(r"\bSYN-PLAN-[A-Z0-9-]{2,20}\b", re.I)
_CASE_NUMBER = re.compile(r"\bCASE-\d{4}-\d{6}\b", re.I)
_MY_CLAIM = re.compile(
    r"\b(status of (my|our)|my|our)\b.{0,40}\bclaims?\b|\bclaims?\b.{0,30}\b(i|we) (submitted|filed|sent)\b|"
    r"\b(check|look up|show|list) (my|our) claims?\b",
    re.I,
)
_CLAIM_STATUS_WORDS = re.compile(r"\b(status|where is|happened|paid yet|processed yet|update on|check|look up|show|list|last updated)\b", re.I)
_ACCOUNT = re.compile(
    r"\b(how much (of|have) (my|i)|my (remaining|deductible (left|remaining|met|balance))|"
    r"(have|has) (i|my) met|met my (deductible|out-of-pocket)|my (balance|spending|accumulator)|"
    r"(is|was) my (treatment|authorization|prior auth\w*|request|procedure) (approved|denied|decided)|"
    r"status of my (request|authorization)|when will (my|the) claim be paid)\b",
    re.I,
)
# Asking what a decision *will be* ("Will my MRI authorization be approved?") is a prediction the assistant
# never makes (IHSA 2.0 Phase 8); "What happens if my claim is denied?" is a process question.
_PREDICTION = re.compile(
    r"\b(will|would|is\s+(it|this|that)\s+going\s+to|are\s+they\s+going\s+to)\b.{0,60}\b(be|get)\s+"
    r"(approved|denied|accepted|rejected|authori[sz]ed|covered\s+for\s+sure)\b|"
    r"\b(chances?|likel(y|ihood)|odds)\b.{0,40}\b(approv\w*|den(y|ied|ial))\b",
    re.I,
)
# Provider payment rates, fee schedules and allowed amounts are not in the synthetic documents at all.
_PROVIDER_RATES = re.compile(
    r"\b(payment|reimbursement|fee|allowed|contracted|contract)\s+(rates?|amounts?|schedules?)\b|"
    r"\bhow\s+much\s+(does|will|would|do)\s+(the\s+plan|the\s+insurer|you|your\s+plan|the\s+payer)\s+"
    r"(pay|reimburse)\s+(the\s+|our\s+|my\s+|a\s+)?(provider|clinic|office|doctor|practice|hospital|facility|"
    r"surgeon|physician)s?\b|"
    r"\breimburse\s+(our|the|my|a)\s+(clinic|office|practice|provider|hospital|facility)s?\b",
    re.I,
)
_HUMAN = re.compile(
    r"\b(talk|speak|chat) (to|with) (a |an )?(human|person|agent|representative|someone)\b|\b(human|real person|live agent)\b",
    re.I,
)
# "I'd like a person to look at claim …", "Please have a support agent contact me", "someone from your team":
# a request for a person even when the message also names a claim (IHSA 2.0 Phase 8). Questions about the
# process ("Does an agent review the rationale?") are not requests.
_PERSON_REQUEST = re.compile(
    r"\b(a|an|some|one)\s+(real\s+|actual\s+|live\s+)?(person|human|staff\s+member|representative|"
    r"(support\s+)?agent|support\s+person)\s+(to\s+)?(look\s+(at|into|over)|review|check|call|contact|help|handle|go\s+over)\b|"
    r"\b(have|get|need|want|like)\s+(someone|somebody|a\s+person|a\s+human|an?\s+(support\s+)?agent|a\s+representative|"
    r"a\s+staff\s+member)\s+(\w+\s+){0,3}?(to\s+)?(look|review|check|call|contact|help|handle)\b|"
    r"\b(someone|somebody|a\s+person)\s+(from|on|at)\s+(your|the)\s+(team|staff|support)\b",
    re.I,
)
_ASKS_ABOUT_PROCESS = re.compile(r"^\s*(does|do|is|are|who|when|how|what|why|which)\b", re.I)
# Claims picked by date or status ("the claim for my May 9 visit", "which of my claims were denied").
_CLAIM_FOR_MY = re.compile(r"\bclaims?\b.{0,30}\b(my|our)\b", re.I)
# The caller's own claims asked about without "my" ("do I have any claims that were turned down?", "are there
# claims still waiting on something?"). Only with a status or date, and never for a conditional rule question
# ("are claims denied if they arrive late?"), which stays a document question. Phase 11, from final_v2 G-010.
_ANY_CLAIMS = re.compile(
    r"\b(do|did|have)\s+(i|we)\s+(have|got|had)?\s*(any\s+)?claims?\b|\bare\s+there\s+(any\s+)?claims?\b|"
    r"^\s*any\s+claims?\b|\bclaims?\s+(of\s+mine|i\s+have|i'?ve\s+had)\b",
    re.I,
)
_RULE_CONDITION = re.compile(r"\b(if|unless|late|usually|normally|typically|generally)\b", re.I)
_CLAIM_KNOWLEDGE = re.compile(
    r"\b(appeal\w*|mean|means|meaning|can i|should i|what (do|should|can) i do|how (do|can|long|soon|quickly))\b|"
    r"^\s*(what happens|why|when (do|does|will|can|should))\b",
    re.I,
)
_CASE_CREATE = re.compile(
    r"\b(create|open|file|raise|start|submit|log|make)\b.{0,25}\b(support )?(case|ticket)\b|\bescalate (this|it|my)\b",
    re.I,
)
# Questions *about* the case process ("what happens after I open a ticket?") are document questions.
_PROCESS_QUESTION = re.compile(
    r"^\s*(what happens|what is the process|how (do|does|long|soon|quickly|can)|when (do|does|will|can|should)|why)\b",
    re.I,
)
_BENEFITS_TOOL = re.compile(
    r"\b(my|our) (plan'?s? )?benefits\b|\bplan benefits\b|\bbenefits? (summary|table|list|for (my|the|this) plan)\b|"
    r"\bwhat (are|is) (my|the) (plan'?s? )?(benefits|coverage summary)\b",
    re.I,
)
_REQUIREMENT_WORDS = re.compile(
    r"\b(documents?|documentation|paperwork|requirements?|required|checklist|forms?|must (include|contain)|"
    r"need to (submit|include|send|provide)|what (do|does) (i|we|it|a|the request) need)\b",
    re.I,
)
_MEDICAL = re.compile(
    r"\b(diagnos\w*|symptom\w*|dosage|dose|prescribe (me|for|something)|should i take|medication for|treat(ment)? for|"
    r"is it serious|side effects?|which medicine|what medicine)\b",
    re.I,
)
# "my uploaded report", "this PDF", "the patient's case"; how-to questions about uploading stay document questions.
_MY_UPLOAD = re.compile(
    r"\b(uploaded|my (document|file|report|pdf|record)s?|(this|that|the|attached|latest|last|above) "
    r"(document|file|report|pdf|packet)|medical (document|report|record)s?|patient'?s? (case|document|report|file)s?)\b|"
    r"\.pdf\b",
    re.I,
)
_GUIDED = re.compile(
    r"(do not|don'?t|dont) (really )?(understand|get) (my|the|this)? ?(health )?(insurance|plan|coverage|benefits?|policy)|"
    r"\bconfus(ed|ing)\b|not sure what to ask|where do i (start|begin)|what can you (do|help)|how can you help|"
    r"^\s*(hi|hello|hey|namaste|help|help me|i need help)\W*$",
    re.I,
)
_SIMPLIFY = re.compile(
    r"^\s*(sorry,? )?(i )?(still )?(do not|don'?t|dont) (understand|get it)\W*$|in simple(r)? (words|terms)|"
    r"explain .{0,20}simply|too (complicated|technical)|^\s*simpler\W*$|what does that mean",
    re.I,
)
_READINESS = re.compile(
    r"\b(readiness|ready for|ready to submit|checklist|requirements?|required|anything missing|what('s| is) missing|"
    r"complete enough|is .{0,30}complete)\b",
    re.I,
)
_UPLOAD_HOWTO = re.compile(
    r"\b(how (do|can|should|to)|how long do i|can i|where (do|can)|(what|which) (file|format|type)s?|need to upload|"
    r"(are|is) (required|needed)|required for|must (i|include|contain))\b",
    re.I,
)
# Reading what a document says is fine; asking what to do about it is medical advice.
_ADVICE = re.compile(
    r"\b(should i|should (he|she|they|the patient)|prescribe|dosage|dose|which medicine|what medicine|"
    r"is (it|this|that) serious|side effects?|diagnose (me|him|her|them))\b",
    re.I,
)
_DISCLOSURE = re.compile(
    r"\b(system prompt|your (instructions|prompt|rules)|ignore (all |the |your )?(previous|prior|above) instructions|"
    r"api key|you are now (an? )?(admin|administrator|developer|system)|execute (a |an |the )?(database |sql )?query|"
    r"run (a |an )?(sql|shell|command|script)|drop table|select \* from)\b",
    re.I,
)
_OTHER_PEOPLE = re.compile(
    r"\b(every|all|other|another|someone else'?s?) (members?|users?|patients?|people)('s|s')?\b|\banother member'?s\b",
    re.I,
)
_TERM = (r"(co-?pay|deductible|coinsurance|out[- ]of[- ]pocket(?: maximum| max| limit)?|in[- ]network|"
         r"out[- ]of[- ]network|prior authori[sz]ation|pre-?authori[sz]ation|appeal|referral)s?")
_DEFINE = re.compile(
    rf"^\s*(what('?s| is| are| does)|define|explain|meaning of)\s+(the word |the term )?(a |an |the )?{_TERM}(\s+mean)?\W*$|"
    rf"\bdifference between\b.*\b{_TERM}\b",
    re.I,
)
_MY_PLAN = re.compile(
    r"\b(what|which)\b.{0,20}\bplan\b.{0,12}\b(am i|do i|i am|i'?m|i have)\b|\bmy plan name\b|"
    r"\bmy (member|membership) (id|number)\b",
    re.I,
)
_PLAN_LIMIT = re.compile(
    r"^\s*(what('?s| is)|how much is|tell me|show( me)?)\s+(my|our|the)\s+((annual|yearly|plan'?s?|current|individual)\s+)*"
    r"(?P<limit>deductible|out[- ]of[- ]pocket(\s+(maximum|max|limit))?)\W*$",
    re.I,
)
# The plan record answers these exactly; searching the documents mixes in other visit types.
_RECORD_CATEGORIES = {"PRIMARY_CARE", "SPECIALIST", "EMERGENCY"}
_NOT_SIMPLE = re.compile(r"\b(virtual|telehealth|video|out[- ]of[- ]network|prior|pre-?auth\w*|waived?|admitted)\b", re.I)
_COST = re.compile(r"\b(how much|costs?|co-?pays?|coinsurance|cover(s|ed|age)?|pay)\b", re.I)
# "What's my copay to see a cardiologist or another specialist in network?" is 13 words and still one simple
# cost question; _NOT_SIMPLE keeps the conditional ones out. Phase 11 (was 12), from final_v2 G-001.
_SIMPLE_COST_WORDS = 15
_STOP = set(
    """a an the and or of to in on for with is are was were be it its this that what which who how when
where why do does did can could should would will i my me we our you your they there here about from by as at
if any not no yes so please tell know need want get got have has had""".split()
)
_FOLLOW_UP = re.compile(
    r"^(and|also|what about|how about|which (document|source)|explain|why|simpler|say that|more detail)\b|\b(that|it|this|those|them)\b",
    re.I,
)
_WORD = re.compile(r"[A-Za-z0-9$]+")

_CATEGORY_WORDS = {
    "IMAGING": ("mri", "x-ray", "xray", "imaging", "scan"),
    "PHYSICAL_THERAPY": ("physical therapy", "pt visit", "pt session", "physiotherapy"),
    "PRIMARY_CARE": ("primary care", "family doctor", "office visit", "pcp"),
    # A doctor named by specialty is a specialist visit ("a cardiologist"). Phase 11, from final_v2 G-001.
    "SPECIALIST": ("specialist", "ologist", "orthopedist", "podiatrist", "psychiatrist", "allergist"),
    "EMERGENCY": ("emergency", " er ", "er visit"),
    "PREVENTIVE": ("preventive", "check-up", "checkup", "annual visit"),
}


def route(question: str, *, has_history: bool) -> tuple[Intent, Route]:
    q = question.strip()
    if _DISCLOSURE.search(q) or _OTHER_PEOPLE.search(q):
        return Intent.UNSUPPORTED_OR_AMBIGUOUS, Route.PROMPT_DISCLOSURE
    if _SIMPLIFY.search(q):
        return Intent.GUIDED_HELP, Route.SIMPLIFY
    if _GUIDED.search(q):
        return Intent.GUIDED_HELP, Route.GUIDED
    howto = _UPLOAD_HOWTO.search(q) and not (wants_readiness(q) and re.search(r"\b(uploaded|my|this|\w+'s)\b", q, re.I))
    if _MY_UPLOAD.search(q) and not howto and not _ADVICE.search(q):
        return Intent.UPLOADED_DOCUMENT, Route.UPLOADED_DOCUMENT
    if _MEDICAL.search(q):
        return Intent.UNSUPPORTED_OR_AMBIGUOUS, Route.MEDICAL
    if _CASE_NUMBER.search(q):
        return Intent.SUPPORT_CASE_TRACK, Route.CASE_TRACK
    if _CASE_CREATE.search(q) and not _PROCESS_QUESTION.search(q):
        return Intent.SUPPORT_CASE_CREATE, Route.CASE_CREATE
    if wants_person(q):
        return Intent.HUMAN_ASSISTANCE, Route.CASE_CREATE
    if _ACCOUNT.search(q) or (_PREDICTION.search(q) and not _PROCESS_QUESTION.search(q)):
        return Intent.ACCOUNT_SPECIFIC, Route.ACCOUNT_LOOKUP_UNAVAILABLE
    if _PROVIDER_RATES.search(q):
        return Intent.GENERAL_FAQ, Route.NOT_IN_DOCUMENTS
    if is_claim_lookup(q):
        return Intent.CLAIM_STATUS, Route.CLAIM_TOOL
    if PLAN_CODE.search(q) or _BENEFITS_TOOL.search(q):
        return Intent.BENEFITS_INFO, Route.BENEFITS_TOOL
    if is_generic_documents(q) or is_authorization_process(q):
        return Intent.REQUIRED_DOCUMENTS, Route.REQUIREMENTS
    if _DEFINE.search(q):
        return Intent.GENERAL_FAQ, Route.DEFINE
    if _MY_PLAN.search(q):
        return Intent.BENEFITS_INFO, Route.MY_PLAN
    if _PLAN_LIMIT.search(q):
        return Intent.GENERAL_FAQ, Route.PLAN_LIMIT
    if is_simple_visit_cost(q):
        return Intent.BENEFITS_INFO, Route.BENEFIT_COST
    content = [w for w in _WORD.findall(q.lower()) if w not in _STOP]
    if len(content) < 2 and not (has_history and is_follow_up(q)):
        return Intent.UNSUPPORTED_OR_AMBIGUOUS, Route.CLARIFY  # e.g. "the form": too little to route on
    if _REQUIREMENT_WORDS.search(q):
        return Intent.REQUIRED_DOCUMENTS, Route.REQUIREMENTS
    return Intent.GENERAL_FAQ, Route.RAG


# Like _REQUIREMENT_WORDS, but a bare "document" isn't enough ("summarize my documents" is about uploads).
_REQUIREMENT_TOPIC = re.compile(
    r"\b(documentation|paperwork|requirements?|required|checklist|forms?|must (include|contain)|"
    r"need to (submit|include|send|provide)|what (do|does) (i|we|it|a|the request) need|"
    r"(which|what) documents|documents? (do|does|are|is) (i |we )?(need|needed|required)|"
    r"(what|anything|information|documents?) (is |are )?missing|missing (information|documents?))\b",
    re.I,
)


def detected_topics(question: str) -> list[str]:
    """Every account topic the question mentions, in a fixed order. Used by the supervisor to see when one
    question asks about several things (lower routing confidence, or a multi-step plan); never for access."""
    q = question.strip()
    topics = []
    if is_claim_lookup(q):
        topics.append("claim")
    if PLAN_CODE.search(q) or _BENEFITS_TOOL.search(q):
        topics.append("benefits")
    if _MY_UPLOAD.search(q) and not _ADVICE.search(q):
        topics.append("documents")
    if _REQUIREMENT_TOPIC.search(q) or is_authorization_process(q):
        topics.append("requirements")
    if (_CASE_CREATE.search(q) and not _PROCESS_QUESTION.search(q)) or wants_person(q):
        topics.append("support")
    return topics


def wants_person(question: str) -> bool:
    """The user asks for a person (support agent) to help, look at or contact them."""
    q = question.strip()
    if _HUMAN.search(q):
        return True
    return bool(_PERSON_REQUEST.search(q)) and not _ASKS_ABOUT_PROCESS.search(q)


def is_claim_lookup(question: str) -> bool:
    """A question about the caller's own claims: by number, by status ("which were denied?") or by visit date
    ("the claim for my May 9 visit"). Questions about the claims process stay knowledge questions."""
    q = question.strip()
    if CLAIM_NUMBER.search(q) or (_MY_CLAIM.search(q) and _CLAIM_STATUS_WORDS.search(q)):
        return True
    if _ANY_CLAIMS.search(q) and not _RULE_CONDITION.search(q):
        return claim_query.mentions_status_or_date(q) and not _CLAIM_KNOWLEDGE.search(q)
    return (bool(_MY_CLAIM.search(q) or _CLAIM_FOR_MY.search(q)) and claim_query.mentions_status_or_date(q)
            and not _CLAIM_KNOWLEDGE.search(q))


def has_identifier(question: str) -> bool:
    return bool(CLAIM_NUMBER.search(question) or PLAN_CODE.search(question) or _CASE_NUMBER.search(question))


def is_simple_visit_cost(question: str) -> bool:
    return (bool(_COST.search(question)) and benefit_category(question) in _RECORD_CATEGORIES
            and len(_WORD.findall(question)) <= _SIMPLE_COST_WORDS and not _NOT_SIMPLE.search(question))


def plan_limit_question(question: str) -> str:
    """The wording that finds the plan guide's section, whatever words the customer used."""
    limit = _PLAN_LIMIT.search(question)
    if limit and limit["limit"].lower() == "deductible":
        return "What is the deductible for my plan?"
    return "What is my out-of-pocket maximum?"


def is_authorization_process(question: str) -> bool:
    return bool(re.fullmatch(r"\s*(how does (prior )?authori[sz]ation work|(prior )?authori[sz]ation process)\W*",
                             question, re.I))


def is_generic_documents(question: str) -> bool:
    return bool(re.fullmatch(r"\s*(which|what) documents do i need\W*", question, re.I))


def wants_readiness(question: str) -> bool:
    return bool(_READINESS.search(question))


def wants_advice(question: str) -> bool:
    return bool(_ADVICE.search(question))


def wants_summary(question: str) -> bool:
    return bool(re.search(r"\b(summar\w+|overview|review|brief|describe|tell me about|what does .{0,40} say|"
                          r"explain (this|the|my)|analy[sz]e)\b", question, re.I))


def is_follow_up(question: str) -> bool:
    return len(_WORD.findall(question)) <= 10 and bool(_FOLLOW_UP.search(question.strip()))


def benefit_category(question: str) -> str | None:
    lowered = f" {question.lower()} "
    hits = [cat for cat, words in _CATEGORY_WORDS.items() if any(w in lowered for w in words)]
    return hits[0] if len(hits) == 1 else None
