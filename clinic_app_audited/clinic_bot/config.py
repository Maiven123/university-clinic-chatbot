"""File names, thresholds and data-directory resolution."""
from __future__ import annotations

import os
from pathlib import Path

DB_NAME = "clinic_dataset.sqlite"
FAQ_CSV_NAME = "clinic_dataset_faq.csv"
MEDICATION_CSV_NAME = "clinic_medication_reference_review.csv"

# Inherited from the original app. Heuristic: NOT calibrated on labelled data.
FAQ_MIN_SCORE = 0.30
FAQ_MIN_MARGIN = 0.055
WORD_WEIGHT = 0.58  # the character n-gram score receives 1 - WORD_WEIGHT
MAX_QUERY_CHARS = 500  # applies to FAQ retrieval only, never to safety checks

APP_DIR = Path(__file__).resolve().parents[1]  # folder containing main.py


def resolve_data_dir() -> Path:
    """CLINIC_DATA_DIR if set, else the first of app folder / its parent with data."""
    override = os.environ.get("CLINIC_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    for folder in (APP_DIR, APP_DIR.parent):
        if (folder / DB_NAME).exists() or (folder / FAQ_CSV_NAME).exists():
            return folder
    return APP_DIR
