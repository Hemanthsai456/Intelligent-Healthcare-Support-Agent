"""Customers' everyday words, swapped for the words the plan documents use before searching them.

This changes only what is searched for. Answers are still quoted from the documents, and the customer's
own words are what gets stored and shown. A phrase belongs here only if it means the same thing."""

from __future__ import annotations

import re

_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.I), plain) for pattern, plain in (
        (r"\bhow much do i (owe|pay) before (the|my) plan (starts?|begins?) (paying|to pay)\b",
         "what is my deductible"),
        (r"\b(is there|what is) (a|the) (cap|limit|maximum) on\b", "how many"),
        (r"\b(pt|physio|physiotherapy)\b", "physical therapy"),
        (r"\bsessions?\b", "visits"),
        (r"\bevery year\b|\ba year\b|\bper year\b", "covered per plan year"),
        (r"\b(rejected|turned down|refused)\b", "denied"),
        (r"\b(dispute|challenge|fight)\b", "appeal"),
        (r"\btime limit\b", "deadline"),
        (r"\b(says? )?(they )?needs? more info(rmation)?\b", "pending information"),
        (r"\b(lost|replace|another|new)\b.{0,20}\b(insurance|id|member) card\b",
         "request a replacement printed member ID card"),
        (r"(?<!member )\b(insurance|id) card\b", "member ID card"),
        (r"\bmoney back\b|\bpaid? back\b|\brefund\b", "reimbursement claim"),
        (r"\b(paid|pay) (the|my) doctor myself\b", "paid a provider directly"),
        (r"\bpaperwork\b", "documents"),
        (r"\b(proves?|proof)\b.{0,12}\bpaid\b", "itemized bill or receipt for a reimbursement claim"),
        (r"\b(main|family|regular|usual) doctor\b", "primary care provider"),
        (r"\b(outside|out)\s+(of\s+)?(the|my|your)\s+network\b|\bnot\s+in\s+(the|my|your)\s+network\b|"
         r"\bout\s+of\s+network\b", "out-of-network"),
        (r"\b(inside|within)\s+(the|my|your)\s+network\b", "in-network"),
        (r"\b(what'?s|what\s+is)\s+my\s+share\b|\b(what|which)\s+(part|portion|share|percentage)\s+of\s+the\s+"
         r"(bill|cost)\b", "what coinsurance"),
        (r"\b(how (do|can) i )?(find|choose|pick|select|change|switch)( a| my)? (primary care provider|doctor)\b",
         "a primary care provider can be selected or changed in the member portal"),
        # Phase 11: only when the member is the one filing; "a provider to submit a claim" is a provider rule
        # (final_v2 G-027).
        (r"\b(how (do|can|should) i |can i |i (want|need) to )(file|submit|send in|make) a claim\b",
         "when a member paid a provider directly and asks for reimbursement, the claim must include"),
        (r"\b(ticket|complaint)\b", "support case"),
        # Phase 11: "an interpreter when I call member support" is not a question about the hours (final_v2 G-024).
        (r"\b(phone number|contact number)\b.{0,20}\bsupport\b|\b(when|what time|what hours) (can|do|should) i call\b"
         r".{0,20}\bsupport\b", "member support line hours"),
        (r"\bcontact support\b", "member support line hours"),
        (r"\bpre-?auth\w*|\bprior auth\b", "prior authorization"),
        (r"\bclinics?\b", "providers"),
        (r"\b(when|how) (do|should|can) i escalate( a case)?\b|\bsteps to escalate a case\b",
         "an agent escalates a case to a supervisor when"),
        (r"\b(which|what) cases? (do|should) i (take|pick|handle)( first)?\b",
         "agents take unassigned cases from the queue oldest first"),
        (r"\bback (mri|scan)\b", "lumbar spine MRI"),
        (r"\bvideo (visit|appointment|call with a doctor)\b", "virtual visit"),  # Phase 11, final_v2 G-034
    )
)


def plain_words(question: str) -> str:
    for pattern, plain in _REPLACEMENTS:
        question = pattern.sub(plain, question)
    return question
