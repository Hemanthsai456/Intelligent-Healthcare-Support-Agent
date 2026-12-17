"""IHSA 2.0 Phase 5: query rewriting, the optional reranker and policy version comparison (pure functions)."""

import pytest

from app.rag import policy_diff as pd
from app.rag.query import correct, rewrite
from app.rag.rerank import CrossEncoderReranker, NoReranker

VOCAB = frozenset("specialist visit physical therapy emergency appeal deductible copay resolved packet".split())
KNOWN = frozenset("dental charge pocket included there".split())


@pytest.mark.parametrize(("word", "fixed"), [
    ("specailist", "specialist"), ("emergancy", "emergency"), ("apeal", "appeal"), ("dedutible", "deductible"),
])
def test_misspellings_are_corrected_to_a_document_word(word, fixed):
    assert correct(word, VOCAB, KNOWN) == fixed


@pytest.mark.parametrize("word", [
    "chiropractic",  # unknown and not close to anything: stays, so an uncovered topic still finds nothing
    "dental",        # a real word (would otherwise become "denial"-like neighbours)
    "visits",        # only plural differs
    "copy",          # too short to correct safely
    "there",         # common word
    "M2-04",         # not alphabetic
])
def test_real_short_or_unknown_words_are_left_alone(word):
    assert correct(word, VOCAB | {"dentist", "visit"}, KNOWN) is None


def test_ambiguous_corrections_are_skipped():
    assert correct("bating", frozenset({"baking", "baring"})) is None  # both one edit away


def test_abbreviations_are_expanded_but_kept():
    r = rewrite("What's the PCP copay and my OOP max?", [], VOCAB, KNOWN)
    assert "PCP primary care provider" in r.search_text and "OOP out-of-pocket" in r.search_text
    assert "max maximum" in r.search_text and len(r.changes) == 3


def test_case_sensitive_abbreviations_dont_match_ordinary_words():
    r = rewrite("can a pa help me in the er hallway", [], VOCAB, KNOWN)
    assert "prior authorization" not in r.search_text and "emergency room" not in r.search_text


def test_a_follow_up_is_searched_with_the_previous_question():
    history = [("user", "What is the specialist copay?"), ("assistant", "It is $40.")]
    r = rewrite("and for the ER?", history, VOCAB, KNOWN)
    assert r.search_text.startswith("What is the specialist copay?") and "emergency room" in r.search_text
    assert any("previous question" in c for c in r.changes)


def test_a_standalone_question_is_not_joined_to_history():
    history = [("user", "What is the specialist copay?"), ("assistant", "It is $40.")]
    r = rewrite("How do I appeal a denied claim?", history, VOCAB, KNOWN)
    assert r.search_text.startswith("How do I appeal") and not r.changes


def test_no_reranker_and_a_missing_model_fall_back():
    assert NoReranker().score("q", ["a"]) is None
    broken = CrossEncoderReranker("not/a-real-model", cache_dir="does-not-exist")
    assert broken.score("q", ["a", "b"]) is None and broken.score("q", ["a"]) is None  # fails once, then skips


OLD = [
    pd.Section("Imaging Guide (Version 1.0)", "SYNTHETIC DOCUMENT. This version has been replaced."),
    pd.Section("Lumbar spine MRI", "- The member number.\n- Documentation of at least four weeks of therapy."),
    pd.Section("Submission timeline", "Requests should be submitted at least 5 business days before the date."),
    pd.Section("Fax numbers", "Fax requests to the old number."),
]
NEW = [
    pd.Section("Imaging Guide (Version 2.0)", "SYNTHETIC DOCUMENT."),
    pd.Section("Lumbar spine MRI", "- The member number.\n- Documentation of at least six weeks of therapy.\n"
                                   "- A referral letter from the referring provider."),
    pd.Section("Submission timeline", "Requests should be submitted at least 7 business days before the date."),
    pd.Section("After submission", "Packets are reviewed by an authorized reviewer."),
]


def test_sections_match_across_version_labels_and_changes_are_classified():
    by = {c.heading: c for c in pd.compare(OLD, NEW)}
    assert by["Imaging Guide (Version 2.0)"].status == "CHANGED"  # matched despite the version label
    mri = by["Lumbar spine MRI"]
    assert mri.status == "CHANGED"
    assert [c.op for c in mri.changes] == ["REWORDED", "ADDED"]
    assert "four weeks" in mri.changes[0].before and "six weeks" in mri.changes[0].after
    assert by["Submission timeline"].changes[0].op == "REWORDED"
    assert by["After submission"].status == "ADDED" and by["Fax numbers"].status == "REMOVED"


def test_unrelated_statements_are_a_removal_and_an_addition_not_a_rewording():
    changes = pd.diff_statements("Fax requests to the old number.", "Packets are reviewed by an authorized reviewer.")
    assert [c.op for c in changes] == ["REMOVED", "ADDED"]


def test_identical_versions_have_no_changes():
    assert all(c.status == "UNCHANGED" for c in pd.compare(NEW, NEW))


def test_requirement_impact():
    changes = pd.compare(OLD, NEW)
    rows = [("R1", "P", "Member number", "member number"),
            ("R2", "P", "Referral letter", "referral letter"),
            ("R3", "P", "Fax", "fax requests"),
            ("R4", "P", "Reviewer", "authorized reviewer")]
    status = {i.requirement_code: i.status for i in pd.requirement_impact(rows, OLD, NEW, changes)}
    assert status == {"R1": "IN_CHANGED_SECTION", "R2": "NEW_IN_VERSION", "R3": "NOT_FOUND_IN_NEW_VERSION",
                      "R4": "NEW_IN_VERSION"}
    same = pd.compare(NEW, NEW)
    assert pd.requirement_impact(rows[:1], NEW, NEW, same)[0].status == "UNCHANGED"
