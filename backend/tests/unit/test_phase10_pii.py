"""IHSA 2.0 Phase 10: the rule-based PII helper (no database)."""

import pytest

from app.privacy import pii
from app.rag.pipeline import gap_topic


@pytest.mark.parametrize("text, kind, value", [
    ("email me at a.b@example.test", "EMAIL", "a.b@example.test"),
    ("call (555) 201-3344", "PHONE", "(555) 201-3344"),
    ("SSN 123-45-6789", "SSN", "123-45-6789"),
    ("card 4111 1111 1111 1111", "PAYMENT_CARD", "4111 1111 1111 1111"),
    ("DOB: 04/12/1988", "DATE_OF_BIRTH", "04/12/1988"),
    ("member SYN-M-000001", "MEMBER_ID", "SYN-M-000001"),
    ("MRN: H778812", "MEDICAL_RECORD_NUMBER", "H778812"),
    ("I live at 42 Lake View Road", "STREET_ADDRESS", "42 Lake View Road"),
    ("My name is Priya Sharma", "PERSON_NAME", "Priya Sharma"),
])
def test_each_kind_is_found(text, kind, value):
    assert [(f.kind, f.text) for f in pii.detect(text)] == [(kind, value)]


@pytest.mark.parametrize("text", [
    "How many physical therapy visits are covered per year?",
    "What is the status of claim SYN-CLM-2026-000101?",
    "I am looking for the prior authorization form",
    "The denial date was 2026-03-14 and I paid $1,250.00",
    "Order 4000-1234-5678-9010 shipped",  # fails the card checksum
    "card ending 4242 was declined",
])
def test_ordinary_support_text_is_left_alone(text):
    assert pii.detect(text) == []


def test_mask_replaces_only_the_requested_kinds_and_summary_has_no_values():
    text = "I am Ravi Kumar, SSN 123-45-6789, card 4111111111111111, email r@example.test"
    masked, found = pii.mask(text, pii.NEVER_NEEDED_IN_CHAT)
    assert masked == "I am Ravi Kumar, SSN [SSN], card [PAYMENT_CARD], email r@example.test"
    assert pii.summary(found) == {"PAYMENT_CARD": 1, "SSN": 1}
    everything, _ = pii.mask(text)
    assert "Ravi" not in everything and "r@example.test" not in everything


def test_known_limits_are_real():
    # Names without a cue and lowercase names are missed: a helper, not a guarantee.
    assert pii.detect("My nephew Rohan needs therapy") == []
    assert pii.detect("my name is deepa") == []


def test_gap_topics_drop_personal_details():
    topic = gap_topic("My name is Priya Sharma and I live at 42 Lake View Road, is acupuncture covered?")
    assert "priya" not in topic and "sharma" not in topic and "lake" not in topic
    assert "acupuncture" in topic
