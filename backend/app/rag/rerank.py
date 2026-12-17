"""Cross-encoder reranking of the hybrid candidates (IHSA 2.0 Phase 5).

The hybrid search (vector + full-text, fused by RRF) finds candidates; a cross-encoder then reads the
question and each passage together and scores how well the passage answers it. Only the top
RAG_RERANK_CANDIDATES permitted candidates are scored, so access control is unchanged: a passage the
caller may not see is never a candidate. The model runs locally on CPU (ONNX via fastembed); no text
leaves the machine. If the model can't load, retrieval falls back to the fused order and says so in
the log; it never fails the answer for that.
"""

from __future__ import annotations

import logging
import math
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class Reranker(Protocol):
    name: str

    def score(self, query: str, passages: list[str]) -> list[float] | None:
        """Relevance in [0, 1] per passage, or None when reranking is unavailable."""
        ...


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x)) if x > -60 else 0.0


class CrossEncoderReranker:
    def __init__(self, model_name: str, cache_dir: str) -> None:
        self.name = model_name
        self._cache_dir = str(Path(cache_dir).resolve())
        self._model: Any = None
        self._failed = False
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None and not self._failed:
                try:
                    from fastembed.rerank.cross_encoder import TextCrossEncoder  # heavy import, deferred

                    self._model = TextCrossEncoder(self.name, cache_dir=self._cache_dir)
                except Exception as exc:  # model missing / runtime error: fall back to the fused order
                    self._failed = True
                    logger.error("rerank_model_unavailable", extra={"error_type": type(exc).__name__})
        return self._model

    def score(self, query: str, passages: list[str]) -> list[float] | None:
        if not passages:
            return []
        model = self._load()
        if model is None:
            return None
        try:
            # ms-marco cross-encoders return logits; the sigmoid makes them comparable to a threshold.
            return [_sigmoid(float(s)) for s in model.rerank(query, passages, batch_size=16)]
        except Exception as exc:
            logger.error("rerank_failed", extra={"error_type": type(exc).__name__})
            return None


class NoReranker:
    name = "none"

    def score(self, query: str, passages: list[str]) -> list[float] | None:
        return None


def build_reranker(settings: Settings) -> Reranker:
    if settings.rag_reranker == "none":
        return NoReranker()
    return CrossEncoderReranker(settings.rag_rerank_model, settings.embedding_cache_dir)


@lru_cache
def get_reranker() -> Reranker:
    return build_reranker(get_settings())
