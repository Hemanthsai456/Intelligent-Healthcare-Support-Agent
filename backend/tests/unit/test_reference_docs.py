"""The generated API and database references describe the current code (Phase 8)."""

from scripts.build_reference_docs import outdated


def test_reference_documents_match_the_code():
    assert outdated(write=False) == [], "run: python -m scripts.build_reference_docs"
