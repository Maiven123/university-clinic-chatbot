"""Read-only data-quality checks. They report problems and never edit records."""
from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import combinations

from clinic_bot.retrieval import load_questions
from clinic_bot.safety import medication_lookup, is_ambiguous_record
from clinic_bot.text import normalize

_DOSE = re.compile(r"\d+ ?(mg|ml|مجم|ملجم|مل)\b|كل \d+ ?ساع|every \d+ ?hours")
_MOJIBAKE = re.compile("\ufffd|[ØÙÃ][\u0080-\u00ff]")


def audit_database(con: sqlite3.Connection) -> list[tuple[str, str, str]]:
    """Return (severity, check, detail) findings."""
    found: list[tuple[str, str, str]] = []
    add = lambda *finding: found.append(finding)

    status = con.execute("PRAGMA integrity_check").fetchone()[0]
    add("info" if status == "ok" else "error", "integrity_check", status)
    for row in con.execute("PRAGMA foreign_key_check"):
        add("error", "foreign_key_check", str(tuple(row)))
    if not con.execute("PRAGMA foreign_key_list(question_variants)").fetchall():
        add("warning", "schema", "question_variants.faq_id has no foreign key")

    faqs = [dict(r) for r in con.execute("SELECT * FROM faqs")]
    add("info", "faq_count", str(len(faqs)))
    for faq in faqs:
        ref = f"faq_id={faq['faq_id']}"
        for column in ("canonical_en", "canonical_ar", "answer_en", "answer_ar",
                       "source_ref", "last_verified"):
            if column in faq and not str(faq[column] or "").strip():
                add("warning", "missing_value", f"{ref} {column}")
        for column in ("answer_en", "answer_ar"):
            if _DOSE.search(normalize(faq[column])):
                add("error", "dose_like_text_in_answer", f"{ref} {column}: clinical review")
        if _MOJIBAKE.search(" ".join(str(v) for v in faq.values())):
            add("error", "encoding", ref)

    orphans = con.execute(
        "SELECT COUNT(*) FROM question_variants WHERE faq_id IS NULL OR "
        "faq_id NOT IN (SELECT faq_id FROM faqs)").fetchone()[0]
    if orphans:
        add("error", "orphan_variants", str(orphans))
    variants = [(r[0], normalize(r[1])) for r in
                con.execute("SELECT faq_id, variant_text FROM question_variants")]
    for (faq_id, text), count in Counter(variants).items():
        if count > 1:
            add("warning", "duplicate_variant", f"faq_id={faq_id} x{count}: {text}")

    questions = [(i, normalize(t)) for i, t in load_questions(con)]
    owners = defaultdict(set)
    for faq_id, text in questions:
        owners[text].add(faq_id)
    for text, ids in owners.items():
        if len(ids) > 1:
            add("error", "same_question_different_faq", f"{sorted(ids)}: {text}")
    if len(questions) <= 2000:
        for (a, x), (b, y) in combinations(questions, 2):
            if a != b and x != y and SequenceMatcher(None, x, y).ratio() >= 0.9:
                add("warning", "near_duplicate_across_faqs", f"{a}/{b}: {x} | {y}")
    else:
        add("info", "near_duplicate_across_faqs", "skipped: more than 2000 questions")
    if questions:
        sizes = Counter(i for i, _ in questions)
        add("info", "questions_per_faq", f"min={min(sizes.values())} max={max(sizes.values())}")

    try:
        records = [dict(r) for r in con.execute("SELECT * FROM medication_reference")]
    except sqlite3.OperationalError:
        add("warning", "medication_reference", "table is absent")
        return found
    add("info", "medication_records", str(len(records)))
    complaints_by_name = defaultdict(set)
    for record in records:
        ref = f"med_ref_id={record['med_ref_id']}"
        for column in ("complaint_raw_ar", "source_note"):
            if not str(record.get(column) or "").strip():
                add("warning", "missing_value", f"{ref} {column}")
        text = " ".join(str(v) for v in record.values())
        if _MOJIBAKE.search(text):
            add("error", "encoding", ref)
        if _DOSE.search(normalize(text)):
            add("warning", "dose_like_text_in_reference", f"{ref}: clinical review")
        if is_ambiguous_record(record["complaint_raw_ar"], record["tablets_raw_ar"]):
            add("warning", "ambiguous_record_withheld", ref)
        raw = f"{record['tablets_raw_ar'] or ''} {record['ampoules_raw_ar'] or ''}"
        for hit in medication_lookup(raw, con):
            complaints_by_name[normalize(hit.name)].add(hit.complaint)
    for name, complaints in complaints_by_name.items():
        if len(complaints) > 1:
            add("info", "medicine_in_several_records", f"{name}: {len(complaints)}")
    return found
