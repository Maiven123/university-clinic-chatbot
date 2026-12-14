"""SQLite access, schema validation and first-run database construction."""
from __future__ import annotations
import csv
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from clinic_bot import config

REQUIRED_COLUMNS = {
    "faqs": {"faq_id", "canonical_en", "canonical_ar", "answer_en", "answer_ar"},
    "question_variants": {"faq_id", "variant_text"},
}
FAQ_COLUMNS = ("category", "canonical_en", "canonical_ar", "answer_en",
               "answer_ar", "source_ref", "last_verified")
MEDICATION_COLUMNS = ("complaint_raw_ar", "tablets_raw_ar",
                      "ampoules_raw_ar", "source_note")

SCHEMA = """
CREATE TABLE faqs(faq_id INTEGER PRIMARY KEY, category TEXT, canonical_en TEXT,
    canonical_ar TEXT, answer_en TEXT, answer_ar TEXT, source_ref TEXT,
    last_verified TEXT);
CREATE TABLE question_variants(variant_id INTEGER PRIMARY KEY, faq_id INTEGER NOT NULL,
    variant_lang TEXT, variant_text TEXT,
    FOREIGN KEY(faq_id) REFERENCES faqs(faq_id) ON DELETE CASCADE);
"""
MEDICATION_SCHEMA = """
CREATE TABLE IF NOT EXISTS medication_reference(med_ref_id INTEGER PRIMARY KEY,
    complaint_raw_ar TEXT, tablets_raw_ar TEXT, ampoules_raw_ar TEXT,
    source_note TEXT)
"""


class KnowledgeBaseError(RuntimeError):
    """The clinic data is missing, unreadable or has the wrong shape."""


def connect(db_path: Path, read_only: bool = False) -> sqlite3.Connection:
    """Open an existing database; never creates an empty one by accident."""
    path = Path(db_path).resolve()
    if not path.is_file():
        raise KnowledgeBaseError(f"Database not found: {path.name}")
    mode = "ro" if read_only else "rw"
    con = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def validate_schema(con: sqlite3.Connection) -> None:
    try:
        for table, required in REQUIRED_COLUMNS.items():
            found = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
            if required - found:
                raise KnowledgeBaseError(
                    f"Table '{table}' is missing: {sorted(required - found)}")
    except sqlite3.DatabaseError as exc:
        raise KnowledgeBaseError(f"Unreadable database: {exc}") from exc


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _load_medications(con: sqlite3.Connection, csv_path: Path) -> None:
    """Copy the reviewed CSV verbatim, only into an absent or empty table."""
    con.execute(MEDICATION_SCHEMA)
    if con.execute("SELECT COUNT(*) FROM medication_reference").fetchone()[0]:
        return
    con.executemany(
        f"INSERT INTO medication_reference({','.join(MEDICATION_COLUMNS)}) "
        "VALUES(?,?,?,?)",
        [[row.get(c) or "" for c in MEDICATION_COLUMNS]
         for row in read_csv_rows(csv_path)],
    )


def _load_faqs(con: sqlite3.Connection, rows: list[dict[str, str]]) -> None:
    ids: dict[str, int] = {}
    for number, row in enumerate(rows, 1):
        key = str(row.get("faq_id") or row.get("intent_id") or number)
        if key not in ids:
            ids[key] = len(ids) + 1
            values = [row.get(c) or "" for c in FAQ_COLUMNS]
            values[0] = values[0] or "general"
            con.execute("INSERT INTO faqs VALUES(?,?,?,?,?,?,?,?)",
                        [ids[key], *values])
        variants = [(row.get("variant_lang") or "", row.get("variant_text") or "")]
        for lang in ("en", "ar"):  # compact CSV: pipe-delimited columns
            variants += [(lang, v) for v in (row.get(f"variants_{lang}") or "").split("|")]
        con.executemany(
            "INSERT INTO question_variants(faq_id,variant_lang,variant_text) "
            "VALUES(?,?,?)",
            [(ids[key], lang, v.strip()) for lang, v in variants if v.strip()],
        )


def ensure_database(data_dir: Path) -> Path:
    """Return the database path, building it from the curated CSVs if absent."""
    data_dir = Path(data_dir)
    db_path = data_dir / config.DB_NAME
    faq_csv = data_dir / config.FAQ_CSV_NAME
    medication_csv = data_dir / config.MEDICATION_CSV_NAME

    if db_path.exists():
        if medication_csv.exists():
            with closing(connect(db_path)) as con, con:
                _load_medications(con, medication_csv)
        return db_path

    if not faq_csv.exists():
        raise KnowledgeBaseError(
            f"Neither {config.DB_NAME} nor {config.FAQ_CSV_NAME} was found.")
    rows = read_csv_rows(faq_csv)
    if not rows:
        raise KnowledgeBaseError(f"{faq_csv.name} has no data rows.")

    # Build beside the target, then rename: a failure leaves no partial database.
    handle, temp_name = tempfile.mkstemp(suffix=".sqlite", dir=data_dir)
    os.close(handle)
    try:
        with closing(sqlite3.connect(temp_name)) as con:
            con.executescript(SCHEMA + MEDICATION_SCHEMA)
            with con:
                _load_faqs(con, rows)
                if medication_csv.exists():
                    _load_medications(con, medication_csv)
        os.replace(temp_name, db_path)
    finally:
        Path(temp_name).unlink(missing_ok=True)
    return db_path
