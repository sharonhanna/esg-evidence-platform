"""Hybrid RAG engine combining BM25 + TF-IDF cosine similarity with metadata filters and deduplication."""

from __future__ import annotations

import re
from typing import Any

from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class HybridRAGEngine:
    """Hybrid keyword (BM25) + semantic-lexical (TF-IDF) retriever with primary/secondary tiering."""

    def __init__(self, chunks: list[dict[str, Any]]) -> None:
        self.all_chunks = chunks
        # Suppress exact duplicates from acting as independent confirmation
        self.unique_chunks = [c for c in chunks if not c.get("is_duplicate", 0)]
        self.duplicates_filtered = len(chunks) - len(self.unique_chunks)

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        company_filter: str = "",
        year_filter: str = "",
        facility_filter: str = "",
    ) -> list[dict[str, Any]]:
        candidates = self.unique_chunks
        if company_filter:
            filtered = [
                c for c in candidates if not c.get("company") or company_filter.lower() in c["company"].lower()
            ]
            if filtered:
                candidates = filtered
        if year_filter:
            filtered = [
                c for c in candidates if not c.get("reporting_year") or year_filter.lower() in c["reporting_year"].lower()
            ]
            if filtered:
                candidates = filtered
        if facility_filter:
            filtered = [
                c for c in candidates if not c.get("facility") or facility_filter.lower() in c["facility"].lower()
            ]
            if filtered:
                candidates = filtered

        if not candidates:
            return []

        corpus_tokens = [_tokenize(c["text"]) for c in candidates]
        bm25 = BM25Okapi(corpus_tokens)
        bm25_scores = bm25.get_scores(_tokenize(query))
        max_bm25 = max(bm25_scores) if len(bm25_scores) > 0 and max(bm25_scores) > 0 else 1.0
        norm_bm25 = [float(s) / max_bm25 for s in bm25_scores]

        texts = [c["text"] for c in candidates]
        try:
            vec = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
            mat = vec.fit_transform(texts + [query])
            sims = cosine_similarity(mat[-1], mat[:-1]).flatten()
        except ValueError:
            sims = [0.0] * len(candidates)

        scored: list[dict[str, Any]] = []
        for idx, chunk in enumerate(candidates):
            tier_bonus = 0.08 if chunk.get("source_tier", "primary") == "primary" else 0.0
            bm25_val = float(norm_bm25[idx])
            sem_val = float(sims[idx])
            hybrid_score = float(0.55 * bm25_val + 0.45 * sem_val + tier_bonus)
            if hybrid_score <= 0.05:
                continue
            enriched = dict(chunk)
            enriched["bm25_score"] = round(bm25_val, 4)
            enriched["semantic_score"] = round(sem_val, 4)
            enriched["hybrid_score"] = round(hybrid_score, 4)
            scored.append(enriched)

        scored.sort(key=lambda x: x["hybrid_score"], reverse=True)
        return scored[:top_k]
