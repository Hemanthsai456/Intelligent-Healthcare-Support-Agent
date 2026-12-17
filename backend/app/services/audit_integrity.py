"""Audit chain verification (IHSA 2.0 Phase 6).

Recomputes every event's hash with the database function the insert trigger uses and checks that each
event points at the one before it. What this detects: an event edited, deleted from the middle or inserted
out of order after the fact (all need the append-only trigger disabled). What it does not detect on its own:
someone with database owner rights rewriting the *whole* chain consistently. Compare the reported head hash
with a copy kept outside the database (an "anchor") to catch that. Deleting the oldest events (the
retention purge) is reported as a chain that starts later, not as tampering."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.orm import Session

_VERIFY = text(
    """
    SELECT chain_position, id, prev_hash, entry_hash,
           audit_entry_hash(prev_hash, chain_position, id, occurred_at, request_id, actor_user_id, actor_role,
                            action, resource_type, resource_ref, outcome, reason_code, metadata) AS computed,
           lag(entry_hash) OVER (ORDER BY chain_position) AS before_hash,
           lag(chain_position) OVER (ORDER BY chain_position) AS before_position
      FROM audit_logs
     ORDER BY chain_position
    """
)


@dataclass
class ChainReport:
    ok: bool
    events_checked: int
    first_position: int | None
    last_position: int | None
    head_hash: str | None
    starts_after_purge: bool
    problems: list[str] = field(default_factory=list)  # at most MAX_PROBLEMS, positions and kinds only


MAX_PROBLEMS = 20


def verify(db: Session) -> ChainReport:
    checked, first, last, head = 0, None, None, None
    problems: list[str] = []
    for row in db.execute(_VERIFY).yield_per(2000):
        checked += 1
        if first is None:
            first = row.chain_position
        last, head = row.chain_position, row.entry_hash
        issue = None
        if row.computed != row.entry_hash:
            issue = f"position {row.chain_position}: content does not match its hash (edited)"
        elif row.before_position is not None and row.chain_position != row.before_position + 1:
            issue = f"positions {row.before_position}..{row.chain_position}: events missing (deleted)"
        elif row.before_hash is not None and row.prev_hash != row.before_hash:
            issue = f"position {row.chain_position}: does not link to the previous event"
        if issue and len(problems) < MAX_PROBLEMS:
            problems.append(issue)
        elif issue:
            problems[-1] = f"{problems[-1]} (and more)"
    return ChainReport(ok=not problems, events_checked=checked, first_position=first, last_position=last,
                       head_hash=head, starts_after_purge=bool(first and first > 1), problems=problems)
