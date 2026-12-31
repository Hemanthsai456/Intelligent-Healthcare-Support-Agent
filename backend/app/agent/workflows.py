"""Bounded multi-step workflows (IHSA 2.0 Phase 2).

A compound question such as "Why is my request still pending, and what information is missing?" is
answered by a fixed plan template: each step is run by one specialist with only its own tools, and a
later step uses only the verified output of an earlier one (a claim's status and reason code, a
configured procedure code, the caller's own document ids), never free text from a model.

Limits: at most MAX_STEPS steps per plan, the executor's per-message tool budget still applies, and a
step that fails stops the plan. The answer then reports what was found so far and marks the remaining
steps as skipped. Nothing is created: a support case is only offered, and creating it still needs the
user's confirmed POST /support-cases."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.agent.models import IntentDecision, StepStatus
from app.cases import escalation
from app.rag import pipeline as p
from app.rag import uploaded
from app.rag.intent import CLAIM_NUMBER, Intent
from app.rag.prompts import EvidenceItem
from app.services import document_service, requirements_service
from app.tools.executor import ToolResult

MAX_STEPS = 5

# What the claim's reason code asks for, and how to recognise it in an upload: the document type from
# its analysis (IHSA 2.0 Phase 3) or, for uploads not analyzed yet, a phrase in the text. Mirrors the
# reason codes in the claims status guide (data/knowledge/claims-status-guide.md). A code that
# isn't listed here is never guessed: the document step is skipped and the claim's own description is shown.
REQUESTED_ITEMS: dict[str, tuple[str, re.Pattern[str]]] = {
    "PI-01": ("an itemized bill", re.compile(r"\bitemi[sz]ed\s+(bill|statement|invoice)\b", re.I)),
    "PI-02": ("referral documentation", re.compile(r"\breferral\b", re.I)),
}
REQUESTED_TYPES = {"PI-01": "ITEMIZED_BILL", "PI-02": "REFERRAL_LETTER"}

_PENDING = re.compile(
    r"\b(pending|still\s+(waiting|processing|open|not\s+(done|processed|paid))|stuck|delay(ed)?|on\s+hold|"
    r"taking\s+(so\s+|too\s+)?long|why\s+(has|is|was)n'?t|why\s+(has|is|was)\s+not|not\s+moving)\b", re.I)
_MISSING = re.compile(
    r"\b(missing|what\s+(else\s+)?(information|info|documents?|details?)\s+(is|are|do)\b|"
    r"what\s+(else\s+)?do\s+(they|you|i)\s+need|need(ed)?\s+from\s+me|what\s+is\s+needed|what's\s+needed)", re.I)
# A plan is about the asker's own claim or request; "What does pending information mean?" is a knowledge
# question and stays a single cited answer.
_OWN = re.compile(r"\b(my|mine|our)\b|\bfrom\s+me\b", re.I)
_CLAIM_WORD = re.compile(r"\bclaims?\b", re.I)
_REQUEST_WORD = re.compile(r"\b(request|submission|application)\b", re.I)
_AUTHORIZATION = re.compile(r"\b(prior\s+)?auth(ori[sz]ation)?\b|\bpre-?approval\b", re.I)


@dataclass
class StepRun:
    """One step of a plan as it actually ran (or was skipped)."""

    specialist: str
    action: str
    status: StepStatus
    tools: list[ToolResult] = field(default_factory=list)
    evidence: int = 0
    duration_ms: int = 0


@dataclass
class PlanOutcome:
    name: str
    label: str
    planned: int
    steps: list[StepRun]
    result: p.PipelineResult
    stop_reason: str | None = None

    @property
    def stopped_early(self) -> bool:
        return self.stop_reason is not None

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "label": self.label, "planned_steps": self.planned, "max_steps": MAX_STEPS,
                "stopped_early": self.stopped_early, "stop_reason": self.stop_reason}


Scope = Callable[[p.TurnContext, str], p.TurnContext]


def choose(db: Session, ctx: p.TurnContext) -> str | None:
    """The plan template for this question, or None for a single-step answer. Pure rules."""
    q = ctx.question
    if not (_PENDING.search(q) or _MISSING.search(q)):
        return None
    if not (_OWN.search(q) or CLAIM_NUMBER.search(q)):
        return None
    if requirements_service.match_procedures(db, q) and ctx.can_read_documents and _MISSING.search(q):
        return "authorization_readiness"
    about_claim = bool(_CLAIM_WORD.search(q) or CLAIM_NUMBER.search(q))
    if about_claim and ctx.can_view_claims:
        return "claim_follow_up"
    if _AUTHORIZATION.search(q) and ctx.can_read_documents:
        return "authorization_readiness"
    if _REQUEST_WORD.search(q):
        # "my request": a member's requests are claims; other roles' are authorization requests.
        if ctx.can_view_claims:
            return "claim_follow_up"
        if ctx.can_read_documents:
            return "authorization_readiness"
    return None


def plan_decision(original: IntentDecision, plan: PlanOutcome, question: str) -> IntentDecision:
    """Routing confidence for a planned answer: how clearly the question matched the plan's rule (a documented
    heuristic like Phase 1's, not a probability that the answer is right)."""
    named = bool(CLAIM_NUMBER.search(question)) or bool(re.search(r"SYN-PROC-", question, re.I))
    confidence = 0.95 if named else 0.85
    signals = [f"matched the {plan.label.lower()} plan: the question asks what is pending or missing"]
    if named:
        signals.append("names a specific claim or procedure")
    return IntentDecision(plan.result.intent, f"PLAN:{plan.name.upper()}", confidence, signals, original.topics)


class WorkflowRunner:
    def __init__(self, db: Session, settings, embedder, generator, scoped: Scope) -> None:
        self.db, self.settings, self.embedder, self.generator = db, settings, embedder, generator
        self.scoped = scoped

    def run(self, name: str, ctx: p.TurnContext) -> PlanOutcome:
        if name == "claim_follow_up":
            return self._claim_follow_up(ctx)
        return self._authorization_readiness(ctx)

    # --- helpers -----------------------------------------------------------------------------------------

    def _principal(self, ctx: p.TurnContext):
        return getattr(getattr(ctx.executor, "ctx", None), "principal", None)

    def _has_uploads(self, ctx: p.TurnContext) -> bool:
        principal = self._principal(ctx)
        return principal is None or document_service.has_usable_documents(self.db, principal)

    @staticmethod
    def _skip(steps: list[StepRun], remaining: list[tuple[str, str]], reason: str) -> None:
        for specialist, action in remaining:
            steps.append(StepRun(specialist, f"{action} (skipped: {reason})", "SKIPPED"))

    @staticmethod
    def _tool_stop(result: ToolResult, what: str) -> str:
        if result.status == "CALL_LIMIT_REACHED":
            return f"The {what} hit the per-message tool limit"
        if result.status == "PERMISSION_DENIED":
            return f"This account isn't allowed to run the {what}"
        return f"The {what} didn't complete ({result.status.lower().replace('_', ' ')})"

    # --- claim follow-up: claim → status explanation → requested item in uploads → summary ----------------

    _CLAIM_PLAN = [("claims", "Look up the claim record"),
                   ("policy", "Explain the claim status from the claims guide"),
                   ("documents", "Look for the requested item in your uploaded documents"),
                   ("supervisor", "Summarize what is missing and the next steps")]

    def _claim_follow_up(self, ctx: p.TurnContext) -> PlanOutcome:
        intent = Intent.CLAIM_STATUS
        plan = self._CLAIM_PLAN
        steps: list[StepRun] = []

        def outcome(result: p.PipelineResult, stop: str | None = None) -> PlanOutcome:
            return PlanOutcome("claim_follow_up", "Claim follow-up", len(plan), steps, result, stop)

        # 1. Claims specialist: the verified claim record.
        cctx = self.scoped(ctx, "claims")
        number = CLAIM_NUMBER.search(ctx.question)
        lookup = cctx.executor.execute("get_claim_status", {"claim_number": number.group(0).upper()} if number else {})
        view = [p.Action("VIEW_CLAIM", "Open My claims", False, True)] if ctx.can_view_claims else []
        if lookup.status != "SUCCEEDED":
            steps.append(StepRun("claims", "Looked up the claim record", _status(lookup), [lookup],
                                 duration_ms=lookup.latency_ms))
            if lookup.status == "NOT_FOUND":
                text = ("I couldn't find a claim with that number on your account, so there is nothing to check "
                        "yet. Please check the number; your claims are listed on the My claims screen.")
                result = p.PipelineResult(intent, "TOOL_RESULT", "NOT_APPLICABLE", text, actions=view,
                                          tool_results=[lookup])
            elif lookup.status == "PERMISSION_DENIED":
                result = p.PipelineResult(intent, "UNSUPPORTED_REQUEST", "NOT_APPLICABLE",
                                          "Your account can't look up member claims.", tool_results=[lookup])
            else:
                result = p._tool_failure(ctx, intent, lookup, "claim lookup")
            reason = "No claim record to continue from" if lookup.status == "NOT_FOUND" else self._tool_stop(
                lookup, "claim lookup")
            self._skip(steps, plan[1:], reason)
            return outcome(result, reason)

        claims = (lookup.data or {}).get("claims", [])
        tools_used = [lookup]
        chosen: dict[str, Any]
        if number and claims:
            chosen = claims[0]
        else:
            pending = [c for c in claims if c["status"] == "PENDING_INFORMATION"]
            if not pending and len(claims) >= 5:
                # The list holds the newest claims only; an older one may still be waiting.
                older = cctx.executor.execute("get_claim_status", {"waiting_for_information": True, "max_results": 20})
                if older.status != "SUCCEEDED":
                    steps.append(StepRun("claims", "Looked for claims waiting for information", _status(older),
                                         [lookup, older], duration_ms=lookup.latency_ms + older.latency_ms))
                    reason = self._tool_stop(older, "claim lookup")
                    self._skip(steps, plan[1:], reason)
                    return outcome(p._tool_failure(ctx, intent, older, "claim lookup"), reason)
                tools_used.append(older)
                pending = (older.data or {}).get("claims", [])
            if len(pending) > 1:
                steps.append(StepRun("claims", f"Found {len(pending)} claims waiting for information",
                                     "NEEDS_INPUT", list(tools_used), duration_ms=lookup.latency_ms))
                self._skip(steps, plan[1:], "Waiting for you to choose a claim")
                options = [(c["claim_number"], f"Why is claim {c['claim_number']} pending and what is missing?")
                           for c in pending]
                result = p.PipelineResult(
                    intent, "CLARIFICATION", "NOT_APPLICABLE",
                    "Several of your claims are waiting for more information. Which one should I check?",
                    guide="pending_claims", options=options, tool_results=list(tools_used),
                    records=[{"kind": "claims", "data": {"claims": pending}}])
                return outcome(result, "Waiting for you to choose a claim")
            if not pending:
                steps.append(StepRun("claims", "Looked up your recent claims: none is waiting for information",
                                     "COMPLETED", list(tools_used), duration_ms=lookup.latency_ms))
                self._skip(steps, plan[1:], "No claim is waiting for information")
                lines = [f"- {c['claim_number']}: {p.STATUS_LABELS.get(c['status'], c['status'])}" for c in claims]
                text = ("None of your recent claims is waiting for more information, so nothing is missing from "
                        "you right now." + ("\nYour recent claims (from your records):\n" + "\n".join(lines)
                                            if lines else ""))
                result = p.PipelineResult(intent, "TOOL_RESULT", "VERIFIED_RECORD", text, actions=view,
                                          tool_results=list(tools_used), disclaimers=[p.RECORD_NOTE],
                                          records=[{"kind": "claims", "data": lookup.data},
                                                   {"kind": "multi_step", "data": {"plan": "claim_follow_up",
                                                                                   "no_pending": True}}])
                return outcome(result, "No claim is waiting for information")
            chosen = pending[0]
            if not chosen.get("status_description"):
                # The list view has no note; the claim's own record says what was requested.
                detail = cctx.executor.execute("get_claim_status", {"claim_number": chosen["claim_number"]})
                tools_used.append(detail)
                if detail.status == "SUCCEEDED" and (detail.data or {}).get("claims"):
                    chosen = (detail.data or {})["claims"][0]
        label = p.STATUS_LABELS.get(chosen["status"], chosen["status"])
        steps.append(StepRun("claims", f"Looked up claim {chosen['claim_number']}: {label}", "COMPLETED", tools_used,
                             duration_ms=sum(t.latency_ms for t in tools_used)))
        records: list[dict[str, Any]] = [{"kind": "claims", "data": {"claims": [chosen]}}]

        # 2. Policy specialist: what the status (and reason code) means, cited from the claims guide.
        code = chosen.get("status_reason_code")
        query = f"What does the claim status {label} mean and what should I do?"
        if code:
            query += f" What does reason code {code} mean?"
        explain = p._rag_turn(self.db, self.settings, self.embedder, self.generator,
                              p._with_question(self.scoped(ctx, "policy"), query), intent)
        guide_lines: list[str] = []
        cited: list = []
        if explain.answer_type == "DOCUMENT_GROUNDED":
            body = [ln.replace("**", "").strip() for ln in explain.answer_text.split("\n")[1:] if ln.strip()]
            keys = [label.lower()] + ([code.lower()] if code else [])
            guide_lines = [ln for ln in body if any(k in ln.lower() for k in keys)] or body
            used = set(re.findall(r"\[(C\d+)\]", "\n".join(guide_lines)))
            kept = [e for e in explain.cited if e.marker in used]
            # Only some passages are kept, so they are numbered again from C1 in the combined answer.
            renumber = {e.marker: f"C{n}" for n, e in enumerate(kept, start=1)}
            cited = [EvidenceItem(renumber[e.marker], e.candidate) for e in kept]
            guide_lines = [_renumber(str(ln), renumber) for ln in guide_lines]
        steps.append(StepRun("policy", f"Explained the status from the claims guide ({len(cited)} passage(s))"
                             if cited else "Searched the claims guide; no passage explained this status",
                             "COMPLETED" if cited else "NO_RESULT", evidence=len(cited),
                             duration_ms=explain.retrieval_ms + explain.generation_ms))

        # 3. Document specialist: does an upload look like the requested item? (only for pending claims)
        requested = REQUESTED_ITEMS.get(code or "") if chosen["status"] == "PENDING_INFORMATION" else None
        doc_state = "skipped"
        matches: list[uploaded.Statement] = []
        tool_results = list(tools_used)
        stop: str | None = None
        if chosen["status"] != "PENDING_INFORMATION":
            steps.append(StepRun("documents", "Nothing was requested for this claim, so no documents were checked",
                                 "SKIPPED"))
        elif requested is None:
            steps.append(StepRun("documents", "The claim record doesn't name a document I can look for", "SKIPPED"))
        elif not ctx.can_read_documents:
            steps.append(StepRun("documents", "This account has no uploaded documents to check", "SKIPPED"))
        elif not self._has_uploads(ctx):
            doc_state = "no_uploads"
            steps.append(StepRun("documents", "You have no uploaded documents to check", "NO_RESULT"))
        else:
            read = self.scoped(ctx, "documents").executor.execute("read_my_documents", {})
            tool_results.append(read)
            if read.status != "SUCCEEDED":
                doc_state = "failed"
                stop = self._tool_stop(read, "document read")
                steps.append(StepRun("documents", "Tried to read your uploaded documents", "FAILED", [read],
                                     duration_ms=read.latency_ms))
            else:
                documents = (read.data or {}).get("documents", [])
                wanted_type = REQUESTED_TYPES.get(code or "")
                typed = 0
                for d in documents:
                    found = []
                    for page in d["pages"]:
                        if page["readable"] and page["text"]:
                            found += [s for s in uploaded.statements(str(d["document_id"]), d["filename"],
                                                                     page["page_number"], page["text"])
                                      if requested[1].search(s.text)]
                    if not found and wanted_type and d.get("document_type") == wanted_type:
                        # Classified as the requested type without the exact phrase: cite its first statement.
                        first = next((p for p in d["pages"] if p["readable"] and p["text"]), None)
                        found = uploaded.statements(str(d["document_id"]), d["filename"], first["page_number"],
                                                    first["text"])[:1] if first else []
                    typed += bool(found and wanted_type and d.get("document_type") == wanted_type)
                    matches += found
                matches = matches[:3]
                doc_state = "found" if matches else "not_found"
                files = len({m.document_id for m in matches})
                steps.append(StepRun(
                    "documents",
                    f"Read {len(documents)} uploaded document(s); {files} mention {requested[0]}"
                    + (f" ({typed} classified as that document type)" if typed else "")
                    if matches else f"Read {len(documents)} uploaded document(s); none mention "
                                    f"{requested[0]}",
                    "COMPLETED" if matches else "NO_RESULT", [read], evidence=len(matches),
                    duration_ms=read.latency_ms))

        # 4. Supervisor: combine the verified pieces. Upload markers continue after the guide's markers.
        markers, sources = p._sources(matches)
        offset = len(cited)
        shift = {m: f"C{int(m[1:]) + offset}" for m in markers.values()}
        sources = [{**s, "marker": shift[s["marker"]]} for s in sources]
        markers = {k: shift[v] for k, v in markers.items()}
        number_ = chosen["claim_number"]
        record_note = chosen.get("status_description") or ""
        if code and record_note:
            record_note = f"{code}: {record_note}"
        lines = [f"Here is what I checked for claim {number_}:",
                 f"1. Claim record: {label}" + (f" ({record_note})" if record_note else "")
                 + f", last updated {chosen['last_status_change_at'][:10]}."]
        if guide_lines:
            lines.append("2. What this status means (claims guide):\n" + "\n".join(f"   {ln}" for ln in guide_lines))
        else:
            lines.append("2. The claims guide has no passage that explains this status.")
        doc_text = {
            "found": "3. Your uploaded documents: "
                     + "; ".join(f"{m.filename}, page {m.page} mentions {requested[0] if requested else ''} "
                                 f"[{markers[(m.document_id, m.page)]}]" for m in matches)
                     + ". Uploading a document here doesn't attach it to the claim, so it still has to be sent.",
            "not_found": f"3. None of your uploaded documents mention {requested[0] if requested else ''}.",
            "no_uploads": "3. You have no uploaded documents to check.",
            "failed": "3. I couldn't read your uploaded documents, so I can't say whether you already have it.",
            "skipped": "",
        }[doc_state]
        if doc_text:
            lines.append(doc_text)
        pending = chosen["status"] == "PENDING_INFORMATION"
        if pending:
            lines.append(f"What is missing: {chosen.get('status_description') or 'the claim record does not say'}")
        next_steps: list[str] = []
        actions = list(view)
        if pending:
            if chosen.get("filed_by") == "MEMBER":  # the member sent this one, so the insurer waits for them
                next_steps.append("Open My claims, choose this claim, and reply under \"Send the requested "
                                  "information\". You can attach a document there.")
            elif doc_state == "found":
                next_steps.append("Send that document for the claim: the claims guide says it can go through the "
                                  "provider portal or be attached to a support case.")
            else:
                next_steps.append(f"Ask your provider for {requested[0] if requested else 'the requested item'}, "
                                  "then send it through the provider portal or attach it to a support case.")
                if ctx.can_read_documents:
                    actions.append(p.Action("UPLOAD_DOCUMENT", "Upload a document", False, True))
            if ctx.can_create_cases:
                offer = p.case_offer(ctx, "DOCUMENT_REQUIRES_REVIEW", "CLAIM_INQUIRY")
                # Codes and counts only: no document contents or file names go into the case summary.
                offer.prefill["summary"] = (
                    f"Claim {number_} is pending information ({code or 'no reason code'}). Requested: "
                    f"{requested[0] if requested else chosen.get('status_description') or 'not stated'}. "
                    + {"found": f"A possible match was found in {len({m.document_id for m in matches})} uploaded "
                                "document(s).", "not_found": "No uploaded document mentions it."}.get(doc_state, "")
                ).strip()
                actions.append(offer)
                next_steps.append("Ask a support agent to help: you review the details and confirm before a case "
                                  "is created.")
        else:
            next_steps.append("Nothing is being asked of you for this claim; check My claims for updates.")
        lines.append("Next steps:\n" + "\n".join(f"- {s}" for s in next_steps))
        steps.append(StepRun("supervisor", "Combined the verified results into one answer", "COMPLETED"))
        if sources:
            records.append({"kind": "document_sources", "data": {"sources": sources}})
        records.append({"kind": "multi_step", "data": {
            "plan": "claim_follow_up", "claim": chosen, "guide_lines": guide_lines, "reason_code": code,
            "requested": requested[0] if requested else None, "documents": doc_state,
            "matches": [{"filename": m.filename, "page": m.page, "marker": markers[(m.document_id, m.page)]}
                        for m in matches],
            "pending": pending, "case_offered": pending and ctx.can_create_cases,
        }})
        result = p.PipelineResult(
            intent, "TOOL_RESULT", "VERIFIED_RECORD", "\n".join(lines), cited=cited,
            citation_check=explain.citation_check if cited else "NOT_APPLICABLE",
            actions=actions, tool_results=tool_results, records=records,
            retrieval_ms=explain.retrieval_ms, generation_ms=explain.generation_ms,
            disclaimers=[p.RECORD_NOTE] + ([p.DOCUMENT_NOTE] if cited else []),
        )
        return outcome(result, stop)

    # --- authorization readiness: requirements → read uploads → compare → summary ------------------------

    _PA_PLAN = [("readiness", "Load the configured documentation requirements"),
                ("documents", "Read your uploaded documents"),
                ("readiness", "Compare your documents with the requirement checklist"),
                ("supervisor", "Summarize what is missing and the next steps")]

    def _authorization_readiness(self, ctx: p.TurnContext) -> PlanOutcome:
        intent = Intent.REQUIRED_DOCUMENTS
        plan = self._PA_PLAN
        steps: list[StepRun] = []

        def outcome(result: p.PipelineResult, stop: str | None = None) -> PlanOutcome:
            return PlanOutcome("authorization_readiness", "Authorization readiness", len(plan), steps, result, stop)

        matches = requirements_service.match_procedures(self.db, ctx.question)
        if len(matches) != 1:
            sets = requirements_service.active_sets(self.db)
            steps.append(StepRun("readiness", "Asked which procedure the request is for", "NEEDS_INPUT"))
            self._skip(steps, plan[1:], "Waiting for you to choose a procedure")
            options = [(s.display_name,
                        f"What is missing for my {s.display_name} "
                        f"request ({s.procedure_code})?") for s in sets]
            text = ("I can't see the status of authorization requests: no tool for that exists in this prototype, "
                    "and a document checklist is never an approval. I can check which documents are still "
                    "missing for a procedure. Which procedure is the request for?")
            return outcome(p.PipelineResult(intent, "CLARIFICATION", "NOT_APPLICABLE", text,
                                            guide="pa_procedure", options=options),
                           "Waiting for you to choose a procedure")
        code = matches[0].procedure_code

        # 1. Readiness specialist: the configured requirement set, with its cited source passages.
        req = p._requirements_turn(self.db, self.scoped(ctx, "readiness"), intent, code)
        req_tool = req.tool_results[0]
        ok = req.answer_type == "TOOL_RESULT"
        steps.append(StepRun("readiness", f"Loaded the requirements for {matches[0].display_name}"
                             if ok else "Tried to load the configured requirements",
                             "COMPLETED" if ok else _status(req_tool), [req_tool], evidence=len(req.cited),
                             duration_ms=req_tool.latency_ms))
        if not ok:
            reason = self._tool_stop(req_tool, "requirements lookup")
            self._skip(steps, plan[1:], reason)
            return outcome(req, reason)

        # 2. Document specialist: the caller's own uploads.
        def partial(note: str, extra: list[ToolResult], state: str, reason: str | None) -> PlanOutcome:
            req.answer_text += "\n\n" + note
            req.tool_results += extra
            req.actions.append(p.Action("UPLOAD_DOCUMENT", "Upload a document", False, True))
            req.records.append({"kind": "multi_step", "data": {"plan": "authorization_readiness",
                                                               "documents": state}})
            return outcome(req, reason)

        if not self._has_uploads(ctx):
            # Not a failure: the honest answer is the full list, all still needed.
            steps.append(StepRun("documents", "You have no uploaded documents to compare", "NO_RESULT"))
            steps.append(StepRun("readiness", "Nothing to compare yet", "SKIPPED"))
            steps.append(StepRun("supervisor", "Summarized the requirements and what to upload", "COMPLETED"))
            return partial("You haven't uploaded any documents yet, so all of these are still needed. Upload them "
                           "on the Documents screen and ask me again.", [], "no_uploads", None)
        dctx = self.scoped(ctx, "documents")
        read = dctx.executor.execute("read_my_documents", {})
        if read.status != "SUCCEEDED":
            steps.append(StepRun("documents", "Tried to read your uploaded documents", "FAILED", [read],
                                 duration_ms=read.latency_ms))
            reason = self._tool_stop(read, "document read")
            self._skip(steps, plan[2:], reason)
            return partial("I couldn't read your uploaded documents, so I can't say which of these you already have.",
                           [read], "failed", reason)
        chosen, _ = p._choose_documents(ctx.question, (read.data or {}).get("documents", []))
        chosen = chosen[:10]
        steps.append(StepRun("documents", f"Read {len(chosen)} of your uploaded document(s)",
                             "COMPLETED" if chosen else "NO_RESULT", [read], duration_ms=read.latency_ms))
        if not chosen:
            self._skip(steps, plan[2:], "No uploaded documents")
            return partial("None of your uploaded documents could be used for the check.", [read], "no_uploads",
                           "No uploaded documents")

        # 3. Readiness specialist: compare the chosen documents with the same requirement set.
        rctx = p._with_question(self.scoped(ctx, "readiness"), f"{ctx.question} {code}")
        ready = p._readiness_turn(self.db, rctx, intent, chosen, read)
        check = next((t for t in ready.tool_results if t.tool_name == "check_document_readiness"), None)
        if check is None or check.status != "SUCCEEDED":
            failed = check or read
            steps.append(StepRun("readiness", "Tried to compare your documents with the checklist", "FAILED",
                                 [failed] if check else [], duration_ms=failed.latency_ms if check else 0))
            reason = self._tool_stop(failed, "readiness check")
            self._skip(steps, plan[3:], reason)
            return partial("I couldn't compare your documents with the checklist, so I can't say what is "
                           "missing yet.", [check] if check else [], "failed", reason)
        data: dict[str, Any] = check.data or {}
        found = next(r["data"]["sources"] for r in ready.records if r["kind"] == "document_sources")
        steps.append(StepRun("readiness", f"Compared your documents with the checklist: "
                             f"{p._READINESS_LABELS[data['readiness_status']].lower()}", "COMPLETED", [check],
                             evidence=len(found), duration_ms=check.latency_ms))

        # 4. Supervisor: requirements (cited) + readiness (upload citations renumbered after them).
        offset = len(req.cited)
        shift = {s["marker"]: f"C{int(s['marker'][1:]) + offset}" for s in found}
        ready_text = _renumber(ready.answer_text, shift)
        sources = [{**s, "marker": shift[s["marker"]]} for s in found]
        actions = list(ready.actions)
        decision = escalation.readiness_decision(data["readiness_status"])
        if decision is not None and ctx.can_create_cases:
            counts = {s: len([i for i in data["items"] if i["status"] == s])
                      for s in ("SATISFIED", "MISSING", "UNREADABLE", "NEEDS_MANUAL_REVIEW")}
            attention = [i["requirement_code"] for i in data["items"] if i["status"] != "SATISFIED"]
            offer = p.case_offer(ctx, decision.escalation_reason, decision.category)
            offer.prefill["summary"] = escalation.readiness_summary(code, data["readiness_status"], counts, attention)
            actions.append(offer)
        if any(i["status"] in ("MISSING", "UNREADABLE") for i in data["items"]):
            actions.append(p.Action("UPLOAD_DOCUMENT", "Upload a document", False, True))
        text = "\n\n".join([req.answer_text, ready_text,
                            "A document checklist is never an approval or a coverage decision."])
        steps.append(StepRun("supervisor", "Combined the requirements and the readiness check into one answer",
                             "COMPLETED"))
        result = p.PipelineResult(
            intent, "TOOL_RESULT", req.evidence_status, text, cited=req.cited, citation_check=req.citation_check,
            escalation_reason=decision.escalation_reason if decision else None,
            actions=actions, tool_results=[req_tool, read, check],
            records=list(req.records) + [{"kind": "document_sources", "data": {"sources": sources}},
                                                {"kind": "multi_step", "data": {"plan": "authorization_readiness",
                                                                                "documents": "checked"}}],
            disclaimers=list(dict.fromkeys(req.disclaimers + ready.disclaimers)),
        )
        return outcome(result)


def _renumber(text: str, mapping: dict[str, str]) -> str:
    """Rewrite citation markers ([C2] -> [C1]) so markers stay unique in a combined answer."""
    return re.sub(r"\[(C\d+)\]", lambda m: f"[{mapping.get(m.group(1), m.group(1))}]", text)


def _status(result: ToolResult) -> StepStatus:
    return {"NOT_FOUND": "NO_RESULT", "PERMISSION_DENIED": "REFUSED",
            "INVALID_ARGUMENTS": "NEEDS_INPUT"}.get(result.status, "FAILED")  # type: ignore[return-value]
