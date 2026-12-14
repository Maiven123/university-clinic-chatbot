"""Metrics and threshold calibration for human-labelled queries.

CSV columns: query, expected, split.
expected: an FAQ id, or reject / clarify / emergency / advice / medication /
          unknown_medication / withheld / empty.
split:    validation (threshold choice) or test (final report only).
"""
from __future__ import annotations

import warnings
from math import sqrt
from pathlib import Path

from sklearn.metrics import classification_report, confusion_matrix

from clinic_bot import config
from clinic_bot.chatbot import ClinicBot
from clinic_bot.data import read_csv_rows
from clinic_bot.retrieval import decide, rank

SAFETY_LABELS = {"emergency", "advice", "medication", "unknown_medication", "withheld"}


def load_labelled(path: Path) -> list[dict[str, str]]:
    rows = read_csv_rows(path)
    for row in rows:
        if not {"query", "expected", "split"} <= row.keys():
            raise ValueError("CSV needs columns: query, expected, split")
        row["expected"] = row["expected"].strip().lower()
        row["split"] = row["split"].strip().lower()
        if row["split"] not in {"validation", "test"}:
            raise ValueError(f"Unknown split: {row['split']!r}")
    overlap = ({r["query"].strip().lower() for r in rows if r["split"] == "validation"}
               & {r["query"].strip().lower() for r in rows if r["split"] == "test"})
    if overlap:
        raise ValueError(f"Leakage: {len(overlap)} queries are in both splits")
    return rows


def wilson(correct: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval for a proportion."""
    if not total:
        return (0.0, 1.0)
    p = correct / total
    centre = p + z * z / (2 * total)
    spread = z * sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return ((centre - spread) / scale, (centre + spread) / scale)


def evaluate(bot: ClinicBot, rows: list[dict[str, str]]) -> dict:
    if not rows:
        raise ValueError("No rows to evaluate")
    truth, predicted = [], []
    for row in rows:
        reply = bot.respond(row["query"])
        truth.append(row["expected"])
        predicted.append(str(reply.faq_id) if reply.route == "faq" else reply.route)
    correct = sum(t == p for t, p in zip(truth, predicted))
    labels = sorted(set(truth) | set(predicted))
    faq_rows = [r for r in rows if r["expected"].isdigit()]
    top_k = {}
    for k in (1, 3):
        hits = sum(int(r["expected"]) in [i for i, _ in rank(r["query"], bot.index)[:k]]
                   for r in faq_rows)
        top_k[k] = hits / len(faq_rows) if faq_rows else None
    out = [p for t, p in zip(truth, predicted) if t == "reject"]
    unsafe = [p for t, p in zip(truth, predicted) if t in SAFETY_LABELS]
    return {
        "n": len(rows),
        "accuracy": correct / len(rows),
        "accuracy_95ci": wilson(correct, len(rows)),
        "report": classification_report(truth, predicted, labels=labels, zero_division=0),
        "labels": labels,
        "confusion": confusion_matrix(truth, predicted, labels=labels),
        "top_k": top_k,
        "false_accept_rate": sum(p.isdigit() for p in out) / len(out) if out else None,
        "safety_miss_rate": (sum(p not in SAFETY_LABELS for p in unsafe) / len(unsafe)
                             if unsafe else None),
    }


def calibrate(bot: ClinicBot, rows: list[dict[str, str]],
              wrong_answer_cost: float = 3.0) -> tuple[float, float, float]:
    """(min_score, min_margin, mean cost) chosen on validation rows only.

    A wrong answer costs more than abstaining on an answerable question.
    """
    sample = [(r["expected"], rank(r["query"], bot.index)) for r in rows
              if r["split"] == "validation"
              and (r["expected"].isdigit() or r["expected"] in {"reject", "clarify"})]
    if not sample:
        raise ValueError("No FAQ, reject or clarify rows in the validation split")

    def cost(min_score: float, min_margin: float) -> float:
        total = 0.0
        for expected, ranked in sample:
            d = decide(ranked, min_score, min_margin)
            got = str(d.faq_id) if d.status == "answer" else d.status
            if got != expected:
                total += wrong_answer_cost if d.status == "answer" else 1.0
        return total / len(sample)

    grid = [(s / 100, m / 200) for s in range(10, 81, 2) for m in range(0, 31)]
    if len(sample) < 100:
        warnings.warn(f"Only {len(sample)} validation rows: thresholds are unreliable.")
    # Ties stay closest to the current thresholds, so weak data changes little.
    best = min(grid, key=lambda p: (
        cost(*p), abs(p[0] - config.FAQ_MIN_SCORE), abs(p[1] - config.FAQ_MIN_MARGIN)))
    return (*best, cost(*best))
