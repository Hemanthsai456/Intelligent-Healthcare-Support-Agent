"""IHSA 2.0 Phase 9: similar-case scoring and handoff statement rules (no database)."""

from app.cases import handoff, similar
from app.cases.similar import CaseText
from app.rag.embeddings import HashEmbedder
from app.schemas.support_case import HandoffSource, HandoffStatement

EMBED = HashEmbedder().embed_documents


def case(key, summary, category="CLAIM_INQUIRY", claim=None):
    return CaseText(key=key, summary=summary, category=category, claim_number=claim)


def test_chat_boilerplate_is_removed_before_comparing():
    a = case("a", "Support requested from the assistant. User's question: Why was my claim denied?")
    assert a.text == "Why was my claim denied?"
    b = case("b", "Support requested from the assistant. User's question: How do I reset my password?")
    # Without the boilerplate, two unrelated chat cases no longer look alike.
    assert similar.jaccard(a.keywords, b.keywords) == 0.0


def test_light_stemming_matches_plurals_only():
    assert similar._stem("visits") == "visit" and similar._stem("therapies") == "therapy"
    assert similar._stem("class") == "class" and similar._stem("bus") == "bus"


def test_rank_orders_by_score_explains_and_excludes_the_target():
    target = case("t", "Orthotic insoles reimbursement form rejected twice by the podiatrist office")
    related = case("r", "Second call: orthotic insoles reimbursement form rejected again")
    other = case("o", "Password reset email never arrives", "TECHNICAL_ISSUE")
    out = similar.rank(target, [target, related, other], EMBED, min_score=0.0)
    assert [m.case.key for m in out] == ["r", "o"]
    assert out[0].reasons[0].startswith("similar wording") and "same category (claim inquiry)" in out[0].reasons
    assert any(r.startswith("shared words:") for r in out[0].reasons)


def test_shared_claim_number_adds_the_bonus_and_a_reason():
    target = case("t", "Pending claim needs records", claim="SYN-CLM-2026-000101")
    with_id = case("a", "Records still missing on SYN-CLM-2026-000101")
    without = case("b", "Records still missing on a claim")
    out = {m.case.key: m for m in similar.rank(target, [with_id, without], EMBED, min_score=0.0, keyword_weight=0)}
    assert "same claim SYN-CLM-2026-000101" in out["a"].reasons
    assert round(out["a"].score - out["a"].cosine, 3) == similar.ID_BONUS
    assert out["b"].score == out["b"].cosine


def test_rank_hides_weak_matches_and_caps_the_list():
    target = case("t", "alpha beta gamma delta")
    pool = [case(str(i), "alpha beta gamma delta epsilon") for i in range(6)] + [case("x", "zeta eta theta")]
    out = similar.rank(target, pool, EMBED, min_score=0.5)
    assert len(out) == similar.TOP_K and "x" not in {m.case.key for m in out}


def test_embedding_cache_embeds_each_summary_once():
    calls = []

    def embed(texts):
        calls.append(len(texts))
        return EMBED(texts)

    cache = similar.EmbeddingCache(size=10)
    items = [case("a", "one two"), case("b", "three four")]
    cache.vectors(items, embed)
    cache.vectors(items, embed)
    assert calls == [2]


def test_handoff_sections_keep_only_sourced_statements():
    src = HandoffSource(kind="CASE", ref="CASE-2026-000001", label="Case")
    section = handoff._section("check", "Worth checking", [None, handoff._say("Kept.", src)])
    assert [s.text for s in section.statements] == ["Kept."]
    assert handoff._section("check", "Worth checking", [None]) is None
    try:
        HandoffStatement(text="No source", sources=[])
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("a statement without a source must be rejected")


def test_handoff_quotes_are_trimmed_and_codes_read_as_words():
    assert handoff.words("PA_READINESS_REVIEW") == "pa readiness review"
    q = handoff._quote("word " * 100, 20)
    assert len(q) <= 20 and q.endswith("…")
