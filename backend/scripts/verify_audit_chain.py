"""Verify the hash-chained audit log (IHSA 2.0 Phase 6).

    python -m scripts.verify_audit_chain                 # exit code 0 = intact, 1 = problems found
    python -m scripts.verify_audit_chain --expect-head <hash-from-an-earlier-run>

Keep the printed head hash somewhere outside the database (a ticket, a signed file): a later run that
reports a different chain up to that point means the history was rewritten."""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import text

from app.db.session import get_session_factory
from app.services.audit_integrity import verify


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--expect-head", help="a head hash recorded earlier; it must still be in the chain")
    args = parser.parse_args()
    with get_session_factory()() as db:
        report = verify(db)
        anchored = None
        if args.expect_head:
            anchored = db.scalar(text("SELECT chain_position FROM audit_logs WHERE entry_hash = :h"),
                                 {"h": args.expect_head})
    print(f"events checked: {report.events_checked}")
    print(f"positions: {report.first_position} .. {report.last_position}"
          + ("  (older events were purged; the chain starts later)" if report.starts_after_purge else ""))
    print(f"head hash: {report.head_hash}")
    for problem in report.problems:
        print(f"PROBLEM: {problem}")
    ok = report.ok
    if args.expect_head:
        if anchored is None:
            print("PROBLEM: the expected head hash is not in the chain (history rewritten or purged past it)")
            ok = False
        else:
            print(f"anchor found at position {anchored}")
    print("result: intact" if ok else "result: PROBLEMS FOUND")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
