"""Deduplication checker — exact match + TF-IDF cosine similarity."""

import logging
import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.state import PostingRecord

logger = logging.getLogger(__name__)


def _normalize(text: str) -> str:
    """Normalize text for comparison: lowercase, collapse whitespace, strip."""
    text = text.lower().strip()
    text = re.sub(r"\s+", " ", text)
    return text


class DuplicationChecker:
    def __init__(self, threshold: float = 0.85):
        self.threshold = threshold

    def is_duplicate(
        self, candidate: str, history: list[PostingRecord]
    ) -> tuple[bool, str]:
        """Check if candidate text is a duplicate of any recent post.

        Returns (is_dup, reason).
        """
        if not history:
            return False, ""

        candidate_norm = _normalize(candidate)
        history_texts = [r.content for r in history if r.content]

        # 1. Exact match
        for record in history:
            if _normalize(record.content) == candidate_norm:
                return True, f"Exact match with post {record.id}"

        if not history_texts:
            return False, ""

        # 2. TF-IDF cosine similarity
        try:
            corpus = history_texts + [candidate]
            vectorizer = TfidfVectorizer(stop_words="english")
            tfidf_matrix = vectorizer.fit_transform(corpus)

            # Compare candidate (last) against all history
            candidate_vec = tfidf_matrix[-1]
            history_vecs = tfidf_matrix[:-1]
            similarities = cosine_similarity(candidate_vec, history_vecs)[0]

            max_sim = float(similarities.max())
            max_idx = int(similarities.argmax())

            if max_sim >= self.threshold:
                return True, (
                    f"Semantic similarity {max_sim:.2f} >= {self.threshold} "
                    f'with: "{history_texts[max_idx][:80]}..."'
                )

        except ValueError:
            # Can happen with very short or empty texts
            logger.debug("TF-IDF comparison failed, treating as non-duplicate")

        return False, ""
