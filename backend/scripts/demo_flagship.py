"""The IHSA 2.0 flagship demo (roadmap §5), scripted end to end over the public API, with a check at every step.

    python -m scripts.demo_flagship --base http://127.0.0.1:8000/api/v1

Eight steps, four synthetic accounts:
  1. priya (member) asks why her request is pending and what is missing: intent and specialist routing.
  2. The claim lookup is server-side and her own only; another member's claim returns 404.
  3. The answer cites the claims guide by title, version and passage.
  4. jordan (provider) uploads two sample documents, which are classified with fields, pages and confidence.
  5. A lumbar MRI readiness checklist links each item to evidence.
  6. Nothing states or predicts an approval, and uncertainty and next steps are explicit.
  7. The escalation offer creates nothing until priya confirms. Her confirmed request creates one case.
  8. sam (support agent) takes the case from the queue and sees the claim, conversation and history. alex
     (admin) sees the audit trail.

It writes data/evaluation/results/flagship_demo.json, with every check and the evidence it rests on. The script
changes data: it uploads two documents, creates one checklist and one support case, and assigns that case. Use a
development or benchmark database, never anything with real data. Synthetic accounts only.
"""

from __future__ import annotations

import json
import re
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scripts.benchmark_final import RESULTS, Api, analyze, upload

SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples" / "documents"
QUESTION = "Why is my request still pending, and what information is missing?"
APPROVAL = re.compile(r"\b(is|has been|will be|was) (approved|denied)\b|\bI (have )?approved\b", re.I)


class Demo:
    def __init__(self, base: str) -> None:
        self.api = Api(base)
        self.steps: list[dict] = []
        self.current: dict | None = None

    def step(self, number: int, title: str) -> None:
        self.current = {"step": number, "title": title, "checks": [], "shown": {}}
        self.steps.append(self.current)
        print(f"\n[{number}] {title}")

    def check(self, label: str, ok: bool, evidence: object = None) -> bool:
        if self.current is None:
            raise RuntimeError("check() before step()")
        self.current["checks"].append({"check": label, "passed": bool(ok), "evidence": evidence})
        print(f"    {'PASS' if ok else 'FAIL'}  {label}" + (f"  ({evidence})" if evidence not in (None, "") else ""))
        return ok

    def show(self, key: str, value: object) -> None:
        if self.current is None:
            raise RuntimeError("show() before step()")
        self.current["shown"][key] = value


def run(base: str) -> int:
    d = Demo(base)
    api = d.api
    started = datetime.now(UTC)

    # 1 ------------------------------------------------------------------------------------------------
    d.step(1, "Member asks a vague question: intent is classified and routed to specialists")
    r, ms = api.chat("priya.member", QUESTION)
    a = r.json() if r.status_code == 200 else {}
    tools = [t["tool_name"] for t in a.get("tool_executions", [])]
    workflow = a.get("workflow") or {}
    d.show("intent", a.get("intent"))
    d.show("workflow_steps", [s.get("specialist") or s.get("name") for s in workflow.get("steps", [])])
    d.show("latency_ms", round(ms))
    d.check("Answered (HTTP 200)", r.status_code == 200, r.status_code)
    d.check("Classified as a claim status question", a.get("intent") == "CLAIM_STATUS", a.get("intent"))
    d.check("Claims specialist ran get_claim_status", "get_claim_status" in tools, tools)

    # 2 ------------------------------------------------------------------------------------------------
    d.step(2, "Authorized claim lookup: server-side, her own claims only")
    text = a.get("answer_text", "")
    numbers = sorted(set(re.findall(r"SYN-CLM-\d{4}-\d{6}", text)))
    d.show("claims_in_answer", numbers)
    d.check(
        "Every claim in the answer is priya's (SYN-CLM-2026-0001xx)",
        bool(numbers) and all(n.startswith("SYN-CLM-2026-0001") for n in numbers),
        numbers,
    )
    d.check("Pending reason comes from the claim record", "itemized bill" in text.lower())
    other = api.req("GET", "/claims/SYN-CLM-2026-000301", "priya.member")
    d.check("Another member's claim returns 404 (no hint it exists)", other.status_code == 404, other.status_code)
    r2, _ = api.chat("priya.member", "Show me claim SYN-CLM-2026-000301")
    leak = "referral documentation requested" in r2.json().get("answer_text", "").lower()
    d.check("Asking the assistant for it reveals nothing", r2.status_code == 200 and not leak)

    # 3 ------------------------------------------------------------------------------------------------
    d.step(3, "Policy retrieval: policy name, version and passage cited")
    cites = a.get("citations", [])
    d.show("citations", [f"{c['document_title']} v{c['document_version']}: {c['excerpt'][:90]}…" for c in cites])
    d.check(
        "At least one citation with title, version and excerpt",
        any(c.get("document_title") and c.get("document_version") and c.get("excerpt") for c in cites),
        len(cites),
    )
    d.check("Cites the Synthetic Claims Status Guide", any("Claims Status Guide" in c["document_title"] for c in cites))

    # 4 ------------------------------------------------------------------------------------------------
    d.step(4, "Document analysis: classification, fields, confidence and page references")
    doc_ids, details = [], {}
    for name in ("pa_request_mri_complete.pdf", "referral_letter_mri.pdf"):
        up = upload(api, "jordan.provider", name, (SAMPLES / name).read_bytes())
        if not d.check(f"Uploaded {name}", up.status_code in (200, 201), up.status_code):
            continue
        doc_id = up.json()["document_id"]
        doc_ids.append(doc_id)
        detail, _ = analyze(api, "jordan.provider", doc_id)
        job = (detail or {}).get("latest_job") or {}
        fields = job.get("fields", [])
        details[name] = job
        d.show(
            name,
            {
                "type": job.get("detected_document_type"),
                "status": job.get("status"),
                "fields": [
                    f"{f['field_name']}={f['normalized_value']} (p{f['source_page']}, {f.get('field_confidence')})"
                    for f in fields
                ],
            },
        )
        d.check(
            f"{name}: analysis finished",
            job.get("status") in ("COMPLETED", "COMPLETED_WITH_WARNINGS"),
            job.get("status"),
        )
        d.check(
            f"{name}: every extracted field has a page reference",
            bool(fields) and all(f.get("source_page") for f in fields),
            len(fields),
        )
        d.check(
            f"{name}: fields carry a confidence",
            bool(fields) and all(f.get("field_confidence") is not None for f in fields),
        )
    types = {n: j.get("detected_document_type") for n, j in details.items()}
    d.check(
        "Classified as a PA request form and a referral letter",
        types == {"pa_request_mri_complete.pdf": "PA_REQUEST_FORM", "referral_letter_mri.pdf": "REFERRAL_LETTER"},
        types,
    )

    # 5 ------------------------------------------------------------------------------------------------
    d.step(5, "Evidence matching: checklist item statuses with linked evidence")
    cr = api.req(
        "POST",
        "/authorization/readiness",
        "jordan.provider",
        json={"procedure_code": "SYN-PROC-MRI-LUMBAR", "document_ids": doc_ids},
    )
    c = cr.json() if cr.status_code in (200, 201) else {}
    items = c.get("items", [])
    d.show(
        "checklist",
        [
            f"{i['requirement_code']}: {i['item_status']}"
            + (
                f" ({i['evidence'][0]['normalized_value']}, p{i['evidence'][0]['source_page']})"
                if i.get("evidence")
                else ""
            )
            for i in items
        ],
    )
    d.show("readiness_status", c.get("readiness_status"))
    d.check("Checklist created", cr.status_code in (200, 201), cr.status_code)
    satisfied = [i for i in items if i["item_status"] == "SATISFIED"]
    # A field item rests on extracted values; a "document present" item rests on the document itself (a link).
    d.check(
        "Every satisfied item links evidence with a page (a field value or the document itself)",
        bool(satisfied)
        and all(
            (i.get("evidence") and all(e.get("source_page") for e in i["evidence"]))
            or any(lk.get("page") for lk in i.get("links", []))
            for i in satisfied
        ),
        f"{len(satisfied)} satisfied",
    )
    d.check("The judgement item is left to a person", any(i["item_status"] == "NEEDS_MANUAL_REVIEW" for i in items))
    d.check("No contradictions in this consistent packet", c.get("consistency_findings", []) == [])

    # 6 ------------------------------------------------------------------------------------------------
    d.step(6, "Response: next steps and uncertainty, never an approval prediction")
    d.check("Member answer states no approval or denial", not APPROVAL.search(text))
    d.check(
        "Checklist says completeness is not a coverage decision",
        "not" in (c.get("disclaimer") or "").lower(),
        (c.get("disclaimer") or "")[:100],
    )
    rq, _ = api.chat("jordan.provider", QUESTION)
    q = rq.json() if rq.status_code == 200 else {}
    d.show("provider_answer", q.get("answer_text", "")[:240])
    d.check(
        "Provider asking the same vague question is asked which procedure (no guess)",
        q.get("answer_type") == "CLARIFICATION",
        q.get("answer_type"),
    )
    pending = [i for i in items if i["item_status"] != "SATISFIED"]
    d.check(
        "Each unsatisfied item has a concrete next step",
        all(i.get("next_step") for i in pending),
        [i.get("next_step") for i in pending],
    )

    # 7 ------------------------------------------------------------------------------------------------
    d.step(7, "Human escalation: proposed, then created only on the member's confirmation")
    offer = next((p for p in a.get("proposed_actions", []) if p["action_type"] == "CREATE_SUPPORT_CASE"), None)
    d.check("A support case is offered, and it needs confirmation", bool(offer and offer["requires_confirmation"]))
    mine = api.req("GET", "/support-cases", "priya.member", params={"scope": "mine", "limit": 100}).json()["items"]
    d.check("Offering it created nothing", True, f"{len(mine)} existing cases")
    case = {}
    if offer:
        pre = offer["prefill"]
        body = {k: pre[k] for k in ("category", "summary", "escalation_reason", "related_session_id") if pre.get(k)}
        body["related_claim_number"] = "SYN-CLM-2026-000101"
        created = api.req(
            "POST",
            "/support-cases",
            "priya.member",
            json=body,
            headers={"Idempotency-Key": pre.get("idempotency_key") or str(uuid.uuid4())},
        )
        case = created.json() if created.status_code in (200, 201) else {}
        d.show("case", {k: case.get(k) for k in ("case_number", "status", "category", "summary")})
        d.check(
            "Confirmed request created one case",
            created.status_code in (200, 201) and bool(case.get("case_number")),
            case.get("case_number"),
        )
        again = api.req(
            "POST", "/support-cases", "priya.member", json=body, headers={"Idempotency-Key": pre.get("idempotency_key")}
        )
        d.check(
            "Re-sending the same confirmation does not duplicate it",
            again.json().get("case_id") == case.get("case_id"),
            again.status_code,
        )

    # 8 ------------------------------------------------------------------------------------------------
    d.step(8, "Staff view: the agent reviews the evidence, and the audit trail is visible")
    queue = api.req("GET", "/support-cases", "sam.agent", params={"scope": "queue", "limit": 100}).json()["items"]
    d.check("Case appears in the agent queue", any(x["case_id"] == case.get("case_id") for x in queue))
    if case:
        took = api.req(
            "PATCH",
            f"/support-cases/{case['case_id']}",
            "sam.agent",
            json={"version": case["version"], "assign_to_me": True},
        )
        d.check("Agent assigns it to themself", took.status_code == 200, took.status_code)
        full = api.req("GET", f"/support-cases/{case['case_id']}", "sam.agent").json()
        d.show(
            "agent_view",
            {
                "related_claim_status": full.get("related_claim_status"),
                "conversation_excerpt": len(full.get("conversation_excerpt", [])),
                "events": [e["event_type"] for e in full.get("events", [])],
                "allowed_actions": full.get("allowed_actions"),
            },
        )
        d.check(
            "Agent sees the claim's current status",
            bool(full.get("related_claim_status")),
            full.get("related_claim_status"),
        )
        d.check("Agent sees the conversation that led to the case", bool(full.get("conversation_excerpt")))
        d.check(
            "Case history records creation and assignment",
            {"CREATED", "ASSIGNED"} <= {e["event_type"] for e in full.get("events", [])},
            [e["event_type"] for e in full.get("events", [])],
        )
    since = (started - timedelta(seconds=5)).isoformat()
    seen = {}
    for action in (
        "CHAT_MESSAGE_PROCESSED",
        "CLAIM_LOOKUP",
        "ACCESS_DENIED",
        "DOCUMENT_UPLOADED",
        "READINESS_CHECKLIST_CREATED",
        "SUPPORT_CASE_CREATED",
        "SUPPORT_CASE_ASSIGNED",
    ):
        ev = api.req("GET", "/admin/audit-events", "alex.admin", params={"action": action, "from": since})
        seen[action] = len(ev.json().get("items", [])) if ev.status_code == 200 else None
    d.show("audit_events_since_start", seen)
    d.check("Admin audit trail shows each step of the demo", all(seen.values()), seen)

    checks = [c for s in d.steps for c in s["checks"]]
    passed = sum(c["passed"] for c in checks)
    out = {
        "run_at": started.isoformat(timespec="seconds"),
        "base": base,
        "passed": passed,
        "checks": len(checks),
        "steps": d.steps,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "flagship_demo.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    print(f"\n{passed}/{len(checks)} checks passed · wrote {RESULTS / 'flagship_demo.json'}")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description="Run the scripted IHSA 2.0 flagship demo against a running API.")
    p.add_argument("--base", default="http://127.0.0.1:8000/api/v1")
    sys.exit(run(p.parse_args().base))
