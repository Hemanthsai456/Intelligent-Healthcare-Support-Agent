"""Builds the synthetic PDF policies used as evidence for denial notices, so page citations can be tested.
Run: python -m scripts.build_policy_samples  (writes data/policies/*.pdf)

Everything is fictional. The other policies in that folder are Markdown files written by hand."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parents[1] / "data" / "policies"
BANNER = "SYNTHETIC DEMONSTRATION DOCUMENT. Fictional rules for the IHSA prototype; not a real policy."

# A page is a list of blocks: a string is a paragraph or a heading, a list of rows is a table.
IMAGING_V1 = [
    ["Synthetic Imaging Coverage Policy", BANNER, "Policy SYN-POL-IMG-010, version 1.0.",
     "1 Scope", "1.1 This policy applies to outpatient imaging under every synthetic plan.",
     "2 Coverage criteria for MRI",
     "2.1 A lumbar spine MRI meets the coverage criteria only when the records show at least four weeks of "
     "conservative therapy, such as physical therapy or medication."],
    ["3 Required documentation",
     "3.1 A lumbar spine MRI request must include the therapy notes and the ordering provider's order."],
]
IMAGING_V2 = [
    ["Synthetic Imaging Coverage Policy", BANNER, "Policy SYN-POL-IMG-010, version 2.0.",
     "1 Scope", "1.1 This policy applies to outpatient imaging under every synthetic plan.",
     "2 Coverage criteria for MRI",
     "2.1 A lumbar spine MRI meets the coverage criteria only when the records show at least six weeks of "
     "conservative therapy, such as physical therapy or medication.",
     "2.2 A brain MRI meets the coverage criteria only when a neurological examination is recorded."],
    ["3 Required documentation",
     "3.1 A lumbar spine MRI request must include the physical therapy notes, a referral letter and the ordering "
     "provider's order.",
     "3.2 A request without these records is returned as incomplete.",
     "4 Imaging that is not covered",
     "4.1 Whole-body screening CT is considered investigational and is not covered."],
]


def _authorization(version: str, days: str, late: str) -> list:
    return [
        ["Synthetic Prior Authorization Policy", BANNER, f"Policy SYN-POL-UM-001, version {version}.",
         "1 General rule",
         "1.1 Prior authorization must be approved before the service date for every service listed in section 2.",
         f"1.2 A service listed in section 2 that is provided without prior authorization is not paid. {late}",
         f"1.3 Requests should arrive at least {days} business days before the service."],
        ["2 Services that need authorization",
         [["Service", "Code", "Prior authorization"],
          ["Lumbar spine MRI", "SYN-PROC-MRI-LUMBAR", "Required"],
          ["Physical therapy beyond the visit limit", "SYN-PROC-PT-EXTENDED", "Required"],
          ["Coronary artery bypass surgery", "SYN-PROC-CARDIAC-CABG", "Required"],
          ["Knee replacement surgery", "SYN-PROC-KNEE-TKR", "Required"],
          ["X-ray", "SYN-PROC-XRAY", "Not required"]],
         "2.1 Emergency services do not require prior authorization."],
    ]


CLAIMS = [
    ["Synthetic Claims Processing Policy", BANNER, "Policy SYN-POL-CLM-100, version 1.0.",
     "1 Filing deadlines",
     "1.1 An in-network provider must submit a claim within 90 days of the service date.",
     "1.2 A member must submit a reimbursement claim within 365 days of the service date.",
     "1.3 A claim received after the filing deadline is not paid.",
     "2 Complete claim forms",
     "2.1 A claim form must be signed and must show the member number and the provider identifier.",
     "2.2 A claim form with missing or incorrect information is returned."],
    ["3 Supporting documentation",
     "3.1 A reimbursement claim must include an itemized bill and proof of payment.",
     "3.2 When clinical records are requested, the claim must be supported by the medical records for the service "
     "date.",
     "4 Duplicate claims",
     "4.1 A claim for the same service, provider and date as a claim that was already processed is a duplicate "
     "and is not paid twice.",
     "5 Codes",
     "5.1 The diagnosis code must support the procedure code that is billed.",
     "5.2 A procedure code must be valid on the service date.",
     "5.3 Supplies that are bundled with a procedure are not billed separately."],
    ["6 Other insurance",
     "6.1 Under coordination of benefits, the primary insurer pays first. Its payment statement must be sent with "
     "the claim."],
]
ELIGIBILITY = [
    ["Synthetic Eligibility Policy", BANNER, "Policy SYN-POL-ELG-001, version 1.0.",
     "1 Active coverage",
     "1.1 A service is payable only when the member's coverage is active on the date of service.",
     "1.2 Coverage ends on the last day of the month in which enrollment is terminated.",
     "2 Dependents",
     "2.1 A dependent is eligible from the date the dependent is enrolled in the plan."],
]
FILES = {
    "imaging-coverage-v1.pdf": IMAGING_V1, "imaging-coverage-v2.pdf": IMAGING_V2,
    "authorization-policy-v1.pdf": _authorization("1.0", "5", "An exception can be requested within 30 days."),
    "authorization-policy-v2.pdf": _authorization("2.0", "7", "An exception can be requested within 14 days."),
    "claims-processing.pdf": CLAIMS, "eligibility.pdf": ELIGIBILITY,
}
_COLUMNS = (60, 300, 460, 552)


def build(pages: list, path: Path) -> None:
    doc = pymupdf.open()
    for number, blocks in enumerate(pages, start=1):
        page = doc.new_page(width=612, height=792)
        y = 72.0
        for i, block in enumerate(blocks):
            if isinstance(block, list):
                for r, row in enumerate(block):
                    top = y + r * 22
                    for c, cell in enumerate(row):
                        page.draw_rect(pymupdf.Rect(_COLUMNS[c], top, _COLUMNS[c + 1], top + 22), width=0.6)
                        page.insert_text((_COLUMNS[c] + 4, top + 15), cell, fontsize=9)
                y += len(block) * 22 + 28
                continue
            size = 15 if number == 1 and i == 0 else 11
            lines = textwrap.wrap(block, 88)
            for line in lines:
                page.insert_text((60, y), line, fontsize=size)
                y += 15
            y += 16  # a wide gap, so each paragraph is its own block
    doc.set_metadata({"title": pages[0][0], "subject": "synthetic"})
    doc.save(path, deflate=True, garbage=3)


def main() -> None:
    for name, pages in FILES.items():
        build(pages, OUT / name)
        print(f"wrote {name}")


if __name__ == "__main__":
    main()
