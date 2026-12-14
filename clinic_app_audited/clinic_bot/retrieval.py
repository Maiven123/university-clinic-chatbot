"""Lexical FAQ retrieval: blended word and character TF-IDF."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from clinic_bot import config
from clinic_bot.text import STOP_WORDS, normalize


@dataclass(frozen=True)
class FaqIndex:
    ids: tuple[int, ...]
    word_vectorizer: TfidfVectorizer
    char_vectorizer: TfidfVectorizer
    word_matrix: object
    char_matrix: object


@dataclass(frozen=True)
class Decision:
    status: str  # "answer" | "clarify" | "reject"
    faq_id: int | None
    score: float
    margin: float


def load_questions(con: sqlite3.Connection) -> list[tuple[int, str]]:
    """(faq_id, question) pairs; orphan variants are excluded by the join."""
    rows = con.execute(
        "SELECT faq_id, canonical_en FROM faqs "
        "UNION ALL SELECT faq_id, canonical_ar FROM faqs "
        "UNION ALL SELECT v.faq_id, v.variant_text FROM question_variants v "
        "JOIN faqs f ON f.faq_id = v.faq_id").fetchall()
    pairs = {(int(i), normalize(t)): t for i, t in rows if normalize(t)}
    return [(faq_id, text) for (faq_id, _), text in pairs.items()]


def build_index(con: sqlite3.Connection) -> FaqIndex:
    pairs = load_questions(con)
    if not pairs:
        raise ValueError("FAQ database contains no indexable question text.")
    ids, texts = zip(*pairs)
    word = TfidfVectorizer(preprocessor=normalize, stop_words=STOP_WORDS,
                           ngram_range=(1, 2), sublinear_tf=True)
    char = TfidfVectorizer(preprocessor=normalize, analyzer="char_wb",
                           ngram_range=(3, 5), sublinear_tf=True,
                           max_features=120_000)
    word_matrix = word.fit_transform(texts)
    char_matrix = char.fit_transform(texts)
    return FaqIndex(ids, word, char, word_matrix, char_matrix)


def rank(query: str, index: FaqIndex) -> list[tuple[int, float]]:
    """FAQ ids by best-matching question, highest first."""
    scores = (
        config.WORD_WEIGHT * linear_kernel(
            index.word_vectorizer.transform([query]), index.word_matrix)[0]
        + (1 - config.WORD_WEIGHT) * linear_kernel(
            index.char_vectorizer.transform([query]), index.char_matrix)[0])
    best: dict[int, float] = {}
    for faq_id, score in zip(index.ids, scores):
        best[faq_id] = max(best.get(faq_id, 0.0), float(score))
    return sorted(best.items(), key=lambda item: (-item[1], item[0]))


def decide(ranked: list[tuple[int, float]],
           min_score: float = config.FAQ_MIN_SCORE,
           min_margin: float = config.FAQ_MIN_MARGIN) -> Decision:
    """Abstain on weak evidence; ask for clarification on near-ties."""
    if not ranked:
        return Decision("reject", None, 0.0, 0.0)
    faq_id, score = ranked[0]
    margin = score - ranked[1][1] if len(ranked) > 1 else score
    if score < min_score:
        return Decision("reject", None, score, margin)
    if len(ranked) > 1 and margin < min_margin:
        return Decision("clarify", None, score, margin)
    return Decision("answer", faq_id, score, margin)
