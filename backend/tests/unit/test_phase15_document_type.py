"""IHSA 2.0 Phase 15: document type under new titles.

- Rule labels may run on ("Total due:") but not into an identifier ("Plan member:", "Clinician NPI:").
- The similarity text drops name lines (clinic, signature) after the heading.
- The heading is compared on its own too (HEADING_WEIGHT)."""

from __future__ import annotations

from app.documents import classifier, similarity
from app.documents.extraction import PageText
from app.documents.similarity import HEADING_WEIGHT, SimilarityClassifier, heading, shape
from tests.unit.test_phase13_similarity import FakeEmbedder


def _page(*lines: str) -> list[PageText]:
    return [PageText(1, "\n".join(lines), "TEXT_LAYER", "OK")]


def test_identifier_labels_do_not_count_as_note_labels():
    # final_v5 P-03: "Plan member:" and "Clinician NPI:" made a request form a clinical note.
    pages = _page("Request to Extend Therapy Benefit", "Plan member: SYN-M-000003", "Responsible clinician: Dr. A B",
                  "Clinician NPI: 4418820391", "Date of request: 2027-05-18")
    got = classifier.classify(pages, similarity=None)
    assert got.document_type != "CLINICAL_NOTE_SUMMARY"
    assert not any(sig in ("label: plan", "label: clinician") for sig in got.signals)


def test_a_label_may_still_run_on():
    assert classifier._has_label("total", "Total due: $10.00")
    assert classifier._has_label("referring", "Referring cardiologist: Dr. A B")
    assert classifier._has_label("plan", "Plan: continue therapy")
    assert not classifier._has_label("plan", "Plan member: SYN-M-000001")
    assert not classifier._has_label("clinician", "Clinician NPI: 1234567890")


def test_name_lines_after_the_heading_are_dropped():
    text = ("Patient Account Detail\nElm Park Primary Care (synthetic)\nMember number: SYN-M-000002\n"
            "Please evaluate this patient.\nDr. Ruth Adeyemi, Cardiologist (synthetic)")
    got = shape(text).splitlines()
    assert got[0] == "Patient Account Detail"  # the heading stays even though it is title case
    assert "Elm Park Primary Care" not in "\n".join(got)
    assert "Member number:" in got and "Please evaluate this patient" in got
    assert not any("Cardiologist" in line for line in got)


def test_heading_is_the_first_non_empty_line():
    assert heading("\n  \nConsultation Request\nMember number:") == "Consultation Request"
    assert heading("") == ""


def test_heading_breaks_a_tie_between_two_bodies():
    examples = [{"id": "ex:lab", "type": "LAB_REPORT", "text": "Laboratory results\nSpecimen collected:\nTest: blood"},
                {"id": "ex:bill", "type": "ITEMIZED_BILL", "text": "Statement of charges\nCharges:\nTotal due:"}]
    c = SimilarityClassifier(FakeEmbedder(), examples, descriptions={})
    body = "Specimen test result\nCharges total due today"
    assert c.classify(f"Patient page\n{body}").document_type == "UNRECOGNIZED"  # neutral heading: too close
    assert c.classify(f"Blood specimen results\n{body}").document_type == "LAB_REPORT"
    assert c.classify(f"Statement of charges\n{body}").document_type == "ITEMIZED_BILL"


def test_heading_weight_and_versions():
    assert HEADING_WEIGHT == 0.5
    assert classifier.CLASSIFIER_VERSION == "3.2"
    assert similarity.MIN_SIMILARITY == 0.70 and similarity.MIN_MARGIN == 0.02  # thresholds unchanged
