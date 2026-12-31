# ruff: noqa: E501 - table texts read better on one line
"""Writes the generated parts of docs/api-reference.md and docs/database-design.md from the code itself (Phase 8).
Run: python -m scripts.build_reference_docs          (--check: only report whether they are up to date)

Endpoints, fields and errors come from the OpenAPI description, permissions from the route dependencies, tables from the
SQLAlchemy models. Only the text between the two markers is replaced. No database connection is needed."""

from __future__ import annotations

import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://nobody@127.0.0.1:1/reference")
os.environ.setdefault("JWT_SECRET", "only-used-to-import-the-application-0000")

from app.api.v1.router import api_router
from app.authz.dependencies import get_current_principal
from app.authz.permissions import ROLE_PERMISSIONS, Permission
from app.core.config import get_settings
from app.main import app
from app.models.enums import Role
from app.models.user import User

DOCS = Path(__file__).resolve().parents[2] / "docs"
START, END = "<!-- generated: start -->", "<!-- generated: end -->"
ROLES = {Role.MEMBER: "Member", Role.PROVIDER: "Provider", Role.SUPPORT_AGENT: "Agent", Role.CLAIMS_PROCESSOR: "Claims processor", Role.ADMIN: "Admin"}
SECTIONS = {"auth": "Authentication", "documents": "Documents and extraction", "document reviews": "Document review (staff)",
            "denials": "Denials: intake, classification, evidence, explanation, conversation", "denial reviews": "Denials: human review",
            "chat": "Assistant conversation", "knowledge": "Plan documents and search", "claims": "Claims", "claim operations": "Claim submission and processing",
            "prior authorizations": "Prior authorization requests and decisions",
            "appeals": "Appeals against a denied claim",
            "notifications": "Notifications of the signed-in user",
            "fhir": "Health standard format (HL7 FHIR R4)",
            "benefits": "Benefits",
            "requirements": "Authorization requirements and readiness", "support cases": "Support cases",
            "administration": "Administration", "monitoring": "Monitoring", "system": "Health"}
ERRORS = {"400": "bad request", "401": "not signed in", "403": "role not allowed", "404": "not found or not yours", "409": "conflict",
          "410": "link expired", "411": "length missing", "413": "too large", "415": "wrong type", "422": "invalid input", "429": "limit reached",
          "500": "internal error", "503": "unavailable"}
GROUPS: dict[str, dict[str, str]] = {
    "People and organisations": {
        "organizations": "Payer and provider organisations", "users": "Accounts, password hash, role and status",
        "members": "Insured members: number, plan, coverage dates; at most one account each", "revoked_tokens": "Tokens ended by signing out"},
    "Plans and claims": {
        "plans": "Fictional plans and their dates", "plan_benefits": "Cost share, limits and authorization need per service",
        "claims": "Synthetic claims: service, amounts, status and version",
        "claim_events": "Every step of a claim, with who took it. Can't be changed",
        "claim_documents": "Files attached to a claim; the insurer can open these",
        "notifications": "One line per person per change: a number and what happened. Deleted after 90 days",
        "claim_appeals": "Appeals: who filed, why, status and version. One per claim unless withdrawn",
        "claim_appeal_events": "Every step of an appeal, with who took it. Can't be changed",
        "claim_appeal_documents": "Files attached to an appeal; the insurer can open these",
        "prior_authorizations": "Requests: service, date, status, validity period and version",
        "prior_authorization_events": "Every step of a request, with who took it. Can't be changed",
        "prior_authorization_documents": "Files attached to a request; the insurer can open these"},
    "Plan documents for retrieval": {
        "knowledge_documents": "One row per document version: audience, plan, dates, content hash, lifecycle. `collection` separates general documents from denial policies",
        "document_chunks": "Passages with page and character position, embedding and full-text vector"},
    "Uploaded documents": {
        "uploaded_documents": "File metadata, owner, random storage key, scan result, expiry date. The file itself is in private storage",
        "document_processing_jobs": "Each reading of a document: status, page details, type, quality", "extracted_fields": "Values read, with page, position, method and confidence",
        "document_review_items": "Values a person has to check, with the decision beside the value that was read"},
    "Denial notices": {
        "denial_notices": "A document its owner treats as a denial notice, and the confirmation", "denial_analyses": "Whether a reading looks like a denial, and which kind",
        "denial_statements": "Quotes from the notice (reasons, conflicts and so on) with their place", "denial_corrections": "Corrections by the owner beside the value read",
        "denial_related_documents": "Other documents compared with the notice", "denial_evidence_packages": "Reason categories, passages, ranking and assessment for one reading",
        "denial_explanations": "Explanations per language with method, checks and sources", "denial_review_entries": "What a support agent found, asked or wrote. Can't be changed"},
    "Conversations": {
        "conversation_sessions": "One conversation of one user, optionally about one notice", "conversation_messages": "Questions and answers with evidence state",
        "message_citations": "Passages an answer cites, with title and version at that time", "user_feedback": "Helpful or not, one per message and user",
        "tool_invocations": "Which tool ran, with which safe arguments and result"},
    "Authorization readiness": {
        "pa_requirement_sets": "Versioned requirement sets per fictional procedure", "pa_requirements": "The single requirements and their rule",
        "authorization_checklists": "One checklist run with its counts", "authorization_checklist_items": "Result per requirement",
        "checklist_documents": "Documents used, with the reading used", "checklist_evidence_links": "Where the evidence for an item stands", "checklist_item_reviews": "A person's check of an item"},
    "Support cases": {
        "support_cases": "Case, status, assignee, links and version number", "support_case_events": "History of a case; some notes are for staff only",
        "support_case_documents": "Documents the customer shared with the case"},
    "Operation and audit": {
        "audit_logs": "Append-only, hash-chained record of actions", "background_jobs": "Queue for document reading, with retries", "worker_heartbeats": "Which workers are alive"},
}


def _type(spec: dict[str, Any]) -> str:
    if "$ref" in spec:
        name = spec["$ref"].rsplit("/", 1)[1]
        return f"[{name}](#{name.lower()})"
    if "anyOf" in spec:
        return " or ".join(dict.fromkeys(_type(s) for s in spec["anyOf"]))
    if "enum" in spec:
        return " / ".join(f"`{v}`" for v in spec["enum"])
    if "const" in spec:
        return f"`{spec['const']}`"
    if spec.get("type") == "array":
        return f"list of {_type(spec.get('items', {}))}"
    kind = spec.get("type", "any")
    return f"{kind} ({spec['format']})" if "format" in spec else str(kind)


def _routes(router: Any) -> list[Any]:
    """Every endpoint, also inside included routers (which this FastAPI version keeps nested)."""
    found = []
    for r in router.routes:
        nested = getattr(r, "original_router", None)
        found += _routes(nested) if nested else [r] if hasattr(r, "dependant") else []
    return found


def _permissions(route: Any) -> tuple[bool, frozenset[Permission]]:
    signed_in, needed, open_ = False, frozenset(), [route.dependant]
    while open_:
        dep = open_.pop()
        signed_in |= dep.call is get_current_principal
        needed |= getattr(dep.call, "required_permissions", frozenset())
        open_ += dep.dependencies
    return signed_in, needed


def _refs(spec: Any) -> set[str]:
    if isinstance(spec, dict):
        found = {spec["$ref"].rsplit("/", 1)[1]} if isinstance(spec.get("$ref"), str) else set()
        return found.union(*(_refs(v) for v in spec.values()))
    return set().union(*(_refs(v) for v in spec)) if isinstance(spec, list) else set()


def _body(op: dict[str, Any]) -> str:
    content = op.get("requestBody", {}).get("content", {})
    return "; ".join(f"{_type(c['schema'])}{'' if kind == 'application/json' else f' ({kind})'}" for kind, c in content.items())


def _answer(op: dict[str, Any]) -> str:
    out: dict[str, list[str]] = defaultdict(list)
    for status, r in op["responses"].items():
        if status[0] == "2":
            schema = r.get("content", {}).get("application/json", {}).get("schema")
            out[_type(schema) if schema else "no JSON body" if status != "204" else "empty"].append(status)
    return "; ".join(f"{' / '.join(sorted(s, reverse=True))}: {t}" for t, s in out.items())


def api() -> str:
    spec, lines = app.openapi(), []
    schemas = spec["components"]["schemas"]
    routes = {(m, get_settings().api_v1_prefix + r.path): r for r in _routes(api_router) for m in r.methods}
    by_tag: dict[str, list[tuple[str, str, dict[str, Any]]]] = defaultdict(list)
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            by_tag[op["tags"][0]].append((method.upper(), path, op))
    if set(by_tag) != set(SECTIONS):
        raise SystemExit(f"Name these API sections: {set(by_tag) ^ set(SECTIONS)}")
    lines += [f"{sum(map(len, by_tag.values()))} operations on {len(spec['paths'])} paths.", ""]
    used: set[str] = set()
    for tag, title in SECTIONS.items():
        lines += [f"### {title}", ""]
        for method, path, op in by_tag[tag]:
            signed_in, needed = _permissions(routes[(method, path)])
            who = [label for role, label in ROLES.items() if needed & ROLE_PERMISSIONS[role]]
            access = "none (public)" if not signed_in else "bearer token" + (f"; {' or '.join(f'`{p}`' for p in sorted(needed))} ({', '.join(who)})" if needed else "; any role")
            if path.endswith("/download/{token}"):
                access = "the signed token in the address; access is checked again"
            lines += [f"#### `{method} {path}`", "", f"{op['summary']}.", "", f"- **Access:** {access}"]
            query = [f"`{p['name']}`{' (required)' if p.get('required') and p['in'] != 'path' else ''}: {_type(p['schema'])}{'' if p['in'] == 'query' else ' in ' + p['in']}"
                     for p in op.get("parameters", [])]
            if query:
                lines.append(f"- **Parameters:** {'; '.join(query)}")
            if _body(op):
                lines.append(f"- **Request body:** {_body(op)}")
            lines.append(f"- **Response:** {_answer(op)}")
            errors = [f"{s} {ERRORS[s]}" for s in sorted(op["responses"]) if s[0] in "45"]
            lines += [f"- **Errors:** {', '.join(errors) or 'none declared'}", ""]
            used |= _refs(op)
    seen: set[str] = set()
    while used - seen:
        name = (used - seen).pop()
        seen.add(name)
        used |= _refs(schemas[name])
    lines += ["### Schemas", "", "Fields marked * are required.", ""]
    for name in sorted(seen):
        s = schemas[name]
        lines += [f"#### {name}", ""]
        if "properties" in s:
            must = s.get("required", [])
            lines.append("; ".join(f"`{f}`{'*' if f in must else ''}: {_type(v)}" for f, v in s["properties"].items()) + ".")
        else:
            lines.append(_type(s) + ".")
        lines.append("")
    lines += ["### Permissions per role", "", "| Permission | " + " | ".join(ROLES.values()) + " |", "|---|" + "---|" * len(ROLES)]
    lines += [f"| `{p}` | " + " | ".join("yes" if p in ROLE_PERMISSIONS[r] else "" for r in ROLES) + " |" for p in Permission]
    return "\n".join(lines).rstrip()


def database() -> str:
    tables = User.metadata.tables
    named = [t for g in GROUPS.values() for t in g]
    if set(named) != set(tables):
        raise SystemExit(f"Describe these tables: {set(named) ^ set(tables)}")
    lines = [f"{len(tables)} tables.", ""]
    for title, group in GROUPS.items():
        lines += [f"### {title}", "", "```mermaid", "erDiagram"]
        for name in group:
            for c in tables[name].columns:
                for fk in c.foreign_keys:
                    one = "|o" if c.nullable else "||"
                    lines.append(f"  {fk.column.table.name} {one}--o{{ {name} : {c.name}")
        for name in group:
            keys = [c for c in tables[name].columns if c.primary_key or c.foreign_keys]
            lines.append(f"  {name} {{")
            for c in keys:
                mark = "PK, FK" if c.primary_key and c.foreign_keys else "PK" if c.primary_key else "FK"
                lines.append(f"    {str(c.type.compile(postgresql.dialect())).split('(')[0].lower()} {c.name} {mark}")
            lines.append("  }")
        lines += ["```", ""]
        for name, purpose in group.items():
            t = tables[name]
            fks = [f"`{c.name}` → `{fk.target_fullname}`" + (f" ({fk.ondelete.lower()})" if fk.ondelete else "") for c in t.columns for fk in c.foreign_keys]
            unique = ["`" + ", ".join(c.name for c in k.columns) + "`" for k in t.constraints if isinstance(k, UniqueConstraint)]
            indexes = [f"`{i.name}`{' (unique)' if i.unique else ''}" for i in sorted(t.indexes, key=lambda i: str(i.name))]
            checks = sorted(str(k.name).removeprefix(f"ck_{name}_") for k in t.constraints if isinstance(k, CheckConstraint))
            lines += [f"#### {name}", "", f"{purpose}.", "",
                      "- **Columns:** " + ", ".join(f"`{c.name}`{'?' if c.nullable else ''}" for c in t.columns),
                      "- **Primary key:** " + ", ".join(f"`{c.name}`" for c in t.primary_key)]
            for label, items in (("Foreign keys", fks), ("Unique", sorted(unique)), ("Indexes", indexes), ("Checks", checks)):
                if items:
                    lines.append(f"- **{label}:** {', '.join(items)}")
            lines.append("")
    return "\n".join(lines).rstrip()


def outdated(write: bool) -> list[str]:
    changed = []
    for name, build in (("api-reference.md", api), ("database-design.md", database)):
        path = DOCS / name
        text = path.read_text(encoding="utf-8")
        head, rest = text.split(START)
        new = f"{head}{START}\n\n{build()}\n\n{END}{rest.split(END)[1]}"
        if new != text:
            changed.append(name)
            if write:
                path.write_text(new, encoding="utf-8", newline="\n")
    return changed


if __name__ == "__main__":
    check = "--check" in sys.argv
    stale = outdated(write=not check)
    print(("out of date: " if check else "written: ") + ", ".join(stale) if stale else "up to date")
    raise SystemExit(1 if check and stale else 0)
