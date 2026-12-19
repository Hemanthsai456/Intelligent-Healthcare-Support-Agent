"""IHSA 2.0 Phase 13: document type by similarity, and field labels by meaning.

The real embedding model is not loaded in tests; a small fake embedder places texts on a few "topic" axes so
the decisions (accept, reject as not health, too close to call, too little text) are deterministic."""

from __future__ import annotations

import math

import pytest

from app.documents import classifier, similarity
from app.documents.extraction import PageText
from app.documents.fields import extract_fields
from app.documents.similarity import LabelMatcher, SimilarityClassifier, has_health_content, shape

AXES = {
    "referral": ("referral", "referring", "referred", "specialist", "evaluate"),
    "lab": ("specimen", "laboratory", "test", "result", "reference", "collected", "blood"),
    "bill": ("charges", "charge", "total", "balance", "owed", "due", "statement"),
    "leisure": ("seat", "venue", "tenant", "rent", "garden", "plot", "vehicle", "oil"),
}


class FakeEmbedder:
    model_id = "fake-topics"

    def __init__(self) -> None:
        self.calls = 0

    def _vec(self, text: str) -> list[float]:
        words = text.lower().replace(":", " ").split()
        v = [sum(w.strip(".,") in axis for w in words) for axis in AXES.values()] + [0.2]
        n = math.sqrt(sum(x * x for x in v))
        return [x / n for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


EXAMPLES = [
    {"id": "ex:ref", "type": "REFERRAL_LETTER",
     "text": "Referral\nReferring physician: Dr. A\nReferred to: specialist"},
    {"id": "ex:lab", "type": "LAB_REPORT", "text": "Laboratory results\nSpecimen collected: 2026-01-01\nTest: blood"},
    {"id": "ex:bill", "type": "ITEMIZED_BILL", "text": "Statement\nCharges: $10\nTotal due: $10\nBalance owed"},
    {"id": "ex:other", "type": "OTHER", "text": "Venue: Hall\nSeat: 4\nTenant rent garden plot"},
]


def make(examples=EXAMPLES) -> SimilarityClassifier:
    return SimilarityClassifier(FakeEmbedder(), examples, descriptions={})


def pages(*texts: str) -> list[PageText]:
    return [PageText(i + 1, t, "TEXT_LAYER", "OK") for i, t in enumerate(texts)]


def test_shape_keeps_labels_and_headings_and_drops_values():
    text = ("Consultation Request\nMember: SYN-M-000001\nReferring physician: Dr. Omar Haddad (synthetic)\n"
            "Please see this patient on 03/04/2027 for $250.00 follow-up.")
    out = shape(text)
    assert out.splitlines()[:3] == ["Consultation Request", "Member:", "Referring physician:"]
    assert "SYN-M" not in out and "Haddad" not in out and "2027" not in out and "250" not in out


def test_health_content_gate():
    assert has_health_content("Member: SYN-M-000123")
    assert has_health_content("Reason for referral: knee pain")
    assert not has_health_content("Vehicle Service Invoice\nOil change\nTotal: $80")


def test_similar_document_gets_the_type_with_its_nearest_example_as_reason():
    found = make().classify("Patient referral\nReferring clinician: Dr. B\nReferred for evaluation by a specialist")
    assert found.document_type == "REFERRAL_LETTER"
    assert found.nearest == "ex:ref" and "ex:ref" in found.reason
    assert found.score >= similarity.MIN_SIMILARITY


def test_non_health_document_is_not_labelled_even_if_it_looks_like_a_bill():
    found = make().classify("Vehicle Service Invoice\nOil change charges: $80\nTotal due: $80\nBalance owed today")
    assert found.document_type == "UNRECOGNIZED" and found.reason == "no health content"


def test_closest_to_not_a_health_document_group_is_unrecognized():
    found = make().classify("Member event seat assignment\nVenue: Garden hall\nTenant plot rent and seat number")
    assert found.document_type == "UNRECOGNIZED"
    assert "not health documents" in found.reason


def test_too_close_to_call_is_unrecognized():
    # Neutral heading (Phase 15 also compares the heading): the body is half lab, half bill.
    found = make().classify("Patient page\nSpecimen test result\nCharges total due today")
    assert found.document_type == "UNRECOGNIZED"
    assert "too close" in found.reason or "only" in found.reason


def test_too_little_text_is_unrecognized_without_calling_the_model():
    clf = make()
    found = clf.classify("Member: SYN-M-000001")
    assert found.document_type == "UNRECOGNIZED" and found.reason == "too little text to compare"
    assert clf._embedder.calls == 0


def test_rules_decide_first_and_similarity_is_not_consulted_for_a_known_title():
    class Boom:
        def classify(self, text):
            raise AssertionError("must not be called")

    got = classifier.classify(pages("Prior Authorization Request\nMember: SYN-M-000001\nProcedure code: X"),
                              similarity=Boom())
    assert got.document_type == "PA_REQUEST_FORM" and got.method == "rules"


def test_rules_unrecognized_falls_back_to_similarity_with_capped_confidence():
    text = "Patient letter\nClinician: Dr. B\nPlease evaluate this member; specialist review is requested"
    assert classifier.classify(pages(text), similarity=None).document_type == "UNRECOGNIZED"
    got = classifier.classify(pages(text), similarity=make())
    assert got.document_type == "REFERRAL_LETTER" and got.method == "similarity"
    assert 0.5 <= got.confidence <= 0.85
    assert got.signals[0].startswith("similarity: similar to ex:ref")
    assert got.as_dict()["version"] == classifier.CLASSIFIER_VERSION and got.as_dict()["method"] == "similarity"


def test_conflicting_titles_still_go_to_a_person():
    text = "Prior Authorization Request\nReferral Letter\nReferring physician: Dr. B\nReferred to: specialist"
    got = classifier.classify(pages(text), similarity=make())
    assert got.document_type == "UNRECOGNIZED" and got.signals[0].startswith("conflicting titles")


def test_similarity_failure_keeps_the_rule_result():
    class Broken:
        def classify(self, text):
            raise RuntimeError("model missing")

    got = classifier.classify(pages("Patient referral\nReferred for evaluation by a specialist today"),
                              similarity=Broken())
    assert got.document_type == "UNRECOGNIZED" and got.method == "rules"


def test_unrecognized_similarity_reason_is_added_to_the_signals():
    got = classifier.classify(pages("Vehicle Service Invoice\nOil change\nTotal due today: $80 for the car"),
                              similarity=make())
    assert got.document_type == "UNRECOGNIZED"
    assert got.signals[-1] == "similarity: no health content"


def test_hash_embedder_disables_the_similarity_layer():
    similarity.get_similarity_classifier.cache_clear()
    similarity.get_label_matcher.cache_clear()
    assert similarity.get_similarity_classifier() is None  # tests run with EMBEDDING_PROVIDER=hash
    assert similarity.get_label_matcher() is None


# ------------------------------------------------------------------------------------------- labels by meaning
class FakeMatcher:
    """Scores label-to-field by a hand-written table; unknown pairs score 0.3."""

    def __init__(self, table: dict[tuple[str, str], float]) -> None:
        self.table = table

    def scores(self, doc_type, field_names, labels):
        return [[self.table.get((label.strip(), f), 0.3) for f in field_names] for label in labels]


LAB = ("Blood Chemistry Panel\nMember number: SYN-M-000001\nSample drawn: 2027-03-01\n"
       "Physician requesting test: Dr. Leah Stone\nReport issued: 2027-03-03\n")


def _by_name(results):
    return {r.field_name: r for r in results}


def test_unfamiliar_labels_are_matched_by_meaning_and_marked():
    matcher = FakeMatcher({("Sample drawn", "collection_date"): 0.82, ("Sample drawn", "report_date"): 0.70,
                           ("Physician requesting test", "ordering_provider_name"): 0.80,
                           ("Report issued", "report_date"): 0.78, ("Report issued", "collection_date"): 0.66})
    got = _by_name(extract_fields("LAB_REPORT", pages(LAB), set(), 0.7, label_matcher=matcher))
    assert got["collection_date"].normalized_value == "2027-03-01"
    assert got["collection_date"].engine == "LABEL_MEANING"
    assert got["report_date"].normalized_value == "2027-03-03"
    assert got["ordering_provider_name"].normalized_value.startswith("Dr. Leah Stone")
    assert got["collection_date"].field_confidence < 0.95


def test_rules_only_leaves_unfamiliar_labels_absent():
    got = _by_name(extract_fields("LAB_REPORT", pages(LAB), set(), 0.7, label_matcher=None))
    assert got["collection_date"].validation_status == "ABSENT"


def test_label_meaning_needs_a_clear_lead_and_the_right_value_shape():
    matcher = FakeMatcher({("Sample drawn", "collection_date"): 0.80, ("Sample drawn", "report_date"): 0.79,
                           ("Physician requesting test", "collection_date"): 0.95})
    got = _by_name(extract_fields("LAB_REPORT", pages(LAB), set(), 0.7, label_matcher=matcher))
    assert got["collection_date"].validation_status == "ABSENT"  # too close to report_date; name is not a date
    assert got["report_date"].validation_status == "ABSENT"


def test_label_meaning_below_the_bar_is_ignored():
    matcher = FakeMatcher({("Sample drawn", "collection_date"): similarity.MIN_LABEL_SIMILARITY - 0.01})
    got = _by_name(extract_fields("LAB_REPORT", pages(LAB), set(), 0.7, label_matcher=matcher))
    assert got["collection_date"].validation_status == "ABSENT"


def test_label_meaning_never_overrides_a_rule_match():
    text = "Lab Report\nMember number: SYN-M-000001\nCollection date: 2027-03-01\nSample drawn: 2027-02-01\n"
    matcher = FakeMatcher({("Sample drawn", "collection_date"): 0.95})
    got = _by_name(extract_fields("LAB_REPORT", pages(text), set(), 0.7, label_matcher=matcher))
    assert got["collection_date"].normalized_value == "2027-03-01"
    assert got["collection_date"].engine == "LABEL_RULE"


def test_label_matcher_failure_keeps_rule_results():
    class Broken:
        def scores(self, *a):
            raise RuntimeError("model missing")

    got = _by_name(extract_fields("LAB_REPORT", pages(LAB), set(), 0.7, label_matcher=Broken()))
    assert got["member_number"].normalized_value == "SYN-M-000001"


def test_label_matcher_caches_embeddings():
    emb = FakeEmbedder()
    m = LabelMatcher(emb)
    m.scores("LAB_REPORT", ["collection_date"], ["Specimen collected"])
    m.scores("LAB_REPORT", ["collection_date"], ["Specimen collected"])
    assert emb.calls == 2  # meanings, then labels; the second call is fully cached
    assert m.meaning("MEDICAL_REPORT", "report_date") != m.meaning("LAB_REPORT", "report_date")


@pytest.mark.parametrize("doc_type", ["PA_REQUEST_FORM", "LAB_REPORT", "MEDICAL_REPORT", "INSURANCE_FORM"])
def test_every_schema_field_has_a_meaning(doc_type):
    from app.documents.fields import SCHEMAS

    for spec in SCHEMAS[doc_type]:
        assert spec.name in similarity.FIELD_MEANINGS
