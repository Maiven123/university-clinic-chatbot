"""Arabic / English normalisation shared by safety rules and retrieval."""
from __future__ import annotations

import re
import unicodedata

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_ALEF = re.compile("[إأآٱ]")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "0123456789" * 2)
_PUNCT = re.compile(r"[^\w\s]|_")
_ELONGATION = re.compile(r"([^\W\d_])\1{2,}")  # "صدااااع" -> "صداع"
_SPACES = re.compile(r"\s+")


def normalize(text: str | None) -> str:
    """Canonical matching form. Never used for text that is shown to the user."""
    text = unicodedata.normalize("NFKC", text or "").lower()
    # Zero-width and direction marks can otherwise split a safety keyword.
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = _DIACRITICS.sub("", text)
    text = _ALEF.sub("ا", text).replace("ى", "ي").replace("ة", "ه")
    text = _PUNCT.sub(" ", text.translate(_DIGITS))
    text = _ELONGATION.sub(r"\1", text)
    return _SPACES.sub(" ", text).strip()


def lang_of(text: str | None) -> str:
    """'ar' or 'en', chosen by the dominant script."""
    text = text or ""
    arabic = len(re.findall(r"[\u0600-\u06FF]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return "ar" if arabic and arabic >= latin else "en"


# sklearn's English list drops words that change the intent of a clinic question
# ("where" vs "when"), negations, and words such as "call" or "find".
_KEEP = {
    "where", "when", "what", "who", "how", "why", "which", "not", "no", "cannot",
    "call", "find", "fill", "bill", "fire", "system", "serious", "full", "front",
    "back", "first", "last", "before", "after",
}
_ARABIC_STOP = "في من على الى عن هو هي ده دي دا انا انت لو يعني ان او مع اللي هذا هذه كل"
STOP_WORDS = sorted(
    (set(ENGLISH_STOP_WORDS) - _KEEP) | {normalize(w) for w in _ARABIC_STOP.split()}
)
