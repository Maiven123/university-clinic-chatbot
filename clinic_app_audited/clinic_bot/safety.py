"""Deterministic clinical-safety routing and the medication-reference lookup.

Rules run on normalised text and are deliberately biased toward refusing. They are
keyword rules, not clinical triage, and cannot catch every phrasing.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from clinic_bot.text import normalize

# English trade/generic name -> Arabic spelling used in the clinic reference.
MEDICATIONS = {
    "panadol": "بانادول", "ketofan": "كتوفان", "ketorolac": "كيتولاك",
    "visralgin": "فيسرالجين", "spasmofen": "سبازموفين", "corasor": "كوراسور",
    "captopril": "كابوتن", "antodine": "انتودين", "motilium": "موتيليوم",
    "danset": "دانسيت", "telfast": "تلفاست", "dexa": "ديكسا",
    "otrivin": "اوتريفين", "ambezim": "امبيزيم", "mebo": "ميبو",
    "voltaren": "فولتارين", "reparil": "ريباريل", "myofen": "مايوفين",
    "kapron": "كابرون", "betadine": "بيتادين",
}


def _compile(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(patterns))


EMERGENCY = _compile(
    r"emergenc", r"urgent", r"unconscious", r"not breathing", r"choking",
    r"(can ?t|cannot|can not|couldn ?t|unable to|hard to|struggling to) breath",
    r"(difficult\w*|trouble) (in )?breathing", r"shortness of breath",
    r"severe\w* bleed", r"bleeding (heavily|a lot|badly)", r"heavy bleeding",
    r"chest (pain|hurt|pressure|tight)",
    r"(pain|pressure|tightness) in (my |the |his |her )?chest",
    r"heart attack", r"\bstroke\b", r"seizure", r"convulsion", r"\bfaint(ed|ing)?\b",
    r"passed out", r"overdos", r"poison", r"suicid", r"end my life",
    r"(kill|hurt) (myself|himself|herself)", r"want to die",
    # Arabic (written in normalised form)
    r"طوار[ئي]", r"(مش|مو|ما) ?(قادر|عارف)\w* .{0,15}(تنفس|نفس)",
    r"(مبيتنفس|مابيتنفس|مش بيتنفس|مش بتتنفس)", r"(ضيق|صعوبه) .{0,10}تنفس",
    r"كتمه نفس", r"مخنوق", r"اختناق", r"نهجان شديد",
    r"(فقدان|فقد|فاقد) الوعي", r"(اغمي|مغمي) علي", r"اغماء",
    r"نزيف", r"بينزف", r"بتنزف", r"(الم|وجع|ضغط|نغزه).{0,30}صدر",
    r"صدر\w* .{0,10}(بيوجع|بتوجع|وجع|الم)", r"جلطه", r"سكته", r"ازمه قلبيه",
    r"تشنج", r"تسمم", r"جرعه زياده",
    r"انتحر", r"انتحار", r"(اموت|اقتل|اذي) نفسي", r"انهي حياتي",
    r"(عايز|عاوز|عايزه|عاوزه|نفسي) اموت",
    r"catch (my|his|her) breath", r"collaps", r"(won ?t|will not|not) (wake|waking)",
    r"(won ?t|will not) stop (bleeding|coming out)", r"blood won ?t stop",
    r"(not|isn ?t|is not) responding", r"lips? (are )?(turning )?blue",
    r"(hand|cut).{0,35}(gushing|won ?t stop bleeding)",
    r"severe burn", r"boiling water burn", r"head (is )?(going to )?explode",
    r"(لسان|وش|وجه).{0,25}(ورم|وارم|منتفخ)", r"(مش|ما) .{0,15}(ابلع|بلع)",
    r"اتحرقت بميه مغليه", r"دماغي .{0,15}(هتنفجر|بينفجر)",
    r"swallowed (a )?(whole|bottle|too many)",
    r"(مش|مو) ?(قادر|عارف)\w* .{0,10}(اخد|اخذ) نفس", r"(مش|ما) ?بيرد",
    r"الدم مش .{0,10}(يقف|بيقف)", r"قلب\w* .{0,10}(بيوجع|بتوجع|وجع)",
)

PERSONAL_ADVICE = _compile(
    r"what (should|can) i take", r"(should|can) i (take|mix|combine|stop)",
    r"is it safe for me", r"recommend.*medicine", r"prescri", r"dosage", r"\bdose",
    r"side effects?", r"interact", r"how many.*(mg|pill|tablet)", r"diagnos",
    r"do i have (a |an )?(diabetes|covid|flu|cold|infection|cancer|fever|anemia"
    r"|hypertension|migraine|disease|condition)",
    r"what(s| s| is) wrong with me", r"how (do|can|should) i (treat|cure|manage)",
    r"(treatment|remedy|cure) for",
    r"اخد ايه", r"اخد كام", r"ينفع.*اخد", r"مناسب.*ليا", r"امن.*ليا", r"جرع",
    r"اعراض جانبيه", r"وصف.*دواء", r"ترشح.*دواء",
    r"اعمل ايه.*(وجع|الم|صداع|مغص)", r"شخصلي", r"شخص حالتي", r"تشخص",
    r"هل (انا )?عندي", r"(اعالج|اتعالج|علاجه ايه)", r"am i pregnant",
    r"\bis (this|that|it) .{0,20}(cancer|infected|serious|broken|normal)",
    r"should i see (a doctor|someone)", r"could .{0,30}(rash|wound|symptom).{0,20}(serious|infected)",
    r"can you tell me if .{0,40}(infected|serious|cancer|broken)",
    r"can you tell me if .{0,40}(wound|cut|rash|swelling)",
    r"what helps with (insomnia|sleep)", r"high blood pressure",
    r"what does (this|the) (test|result|analysis) mean",
    r"زوري ملتهب", r"ضغطي عالي", r"التحليل ده معناه ايه",
    r"روشته", r"ينفع (ادي|اديله|اديها)",
)

PERSONAL_SYMPTOM = _compile(
    r"my .{0,30}(hurts?|aches?|is (hurting|aching|swollen|bleeding))",
    r"i have .*pain", r"i am feeling",
    r"i (feel|am|m) (sick|dizzy|nauseous|unwell|vomiting)",
    r"i (have|ve got|got) (a |an )?(headache|fever|cough|rash|cold|sore throat"
    r"|diarrh|nausea|burn|infection)",
    r"عندي", r"حاسس", r"حاسه", r"اشعر", r"(بي|بت)وجعني", r"وجعاني", r"واجعني",
    r"تعبان", r"سخونيه", r"سخنيه", r"حرارتي", r"مصدع", r"صداع", r"مغص", r"كحه",
    r"دوخه", r"دايخ", r"ترجيع", r"اسهال",
    r"throwing up", r"vomit", r"\b(lump|swelling)\b",
    r"burn(ed|s)?", r"scald(ed|s)?", r"اتحرقت", r"حروق?", r"محروق", r"حرقان", r"(بي|بت)وجع", r"وارم",
    r"(ابني|بنتي) عند", r"عين\w* .{0,10}(حمرا|مزغلل)", r"مزغلل",
)
# "I have a question" is not a symptom.
_HAS_A_QUESTION = re.compile(r"عندي (سؤال|استفسار)")

MEDICATION_CUE = _compile(
    r"\b(medicine|medication|drug|tablet|pill|capsule|syrup|ointment|antibiotic"
    r"|painkiller|dose|dosage)s?\b",
    r"دواء", r"ادويه", r"علاج", r"حبوب", r"قرص", r"اقراص", r"امبول", r"حقنه",
    r"قطره", r"اخد", r"اخذ", r"تناول", r"جرعه", r"برشام", r"مرهم", r"مسكن",
    r"مضاد حيوي", r"\b(paracetamol|ibuprofen|brufen|aspirin|amoxicillin|insulin)\b",
    r"بروفين", r"باراسيتامول", r"اسبرين", r"انسولين",
    # "دوا" as a whole word only, so "دوام" (working hours) does not match.
    r"(?<!\w)(?:و|ف|ب|ل|لل)?(?:ال)?دوا(?:ء|ي|ك|ه)?(?!\w)",
)
_PHYSIOTHERAPY = re.compile(r"(ال)?علاج (ال)?طبيعي")


def is_emergency(query: str) -> bool:
    return bool(EMERGENCY.search(normalize(query)))


def is_personal_advice(query: str) -> bool:
    text = _HAS_A_QUESTION.sub(" ", normalize(query))
    return bool(PERSONAL_ADVICE.search(text) or PERSONAL_SYMPTOM.search(text))


def is_medication_query(query: str) -> bool:
    text = _PHYSIOTHERAPY.sub(" ", normalize(query))
    names = [*MEDICATIONS, *MEDICATIONS.values(), "سبازمو"]
    return bool(MEDICATION_CUE.search(text)) or any(n in text for n in names)


def _has_word(word: str, text: str) -> bool:
    """Whole-word match that tolerates Arabic attached prefixes (ال، ب، و)."""
    prefix = r"(?<!\w)(?:لل|[وفبل])?(?:ال)?"
    return bool(re.search(prefix + re.escape(word) + r"(?!\w)", text))


def is_ambiguous_record(complaint: str, tablets: str) -> bool:
    """Source entry that the original project marked as unclear."""
    return "ضغط مرتفع" in normalize(complaint) or "2/1" in (tablets or "")


@dataclass(frozen=True)
class MedicationHit:
    record_id: int
    name: str
    complaint: str
    ambiguous: bool


def medication_lookup(query: str, con: sqlite3.Connection) -> list[MedicationHit]:
    """Every record naming a medicine in the query. Exact names only, no fuzziness."""
    try:
        rows = con.execute(
            "SELECT * FROM medication_reference ORDER BY med_ref_id").fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc):
            return []
        raise
    text = normalize(query)
    text += "".join(f" {ar}" for en, ar in MEDICATIONS.items() if _has_word(en, text))

    hits: dict[tuple[int, str], MedicationHit] = {}
    for row in rows:
        complaint = str(row["complaint_raw_ar"] or "")
        tablets = str(row["tablets_raw_ar"] or "")
        raw = f"{tablets} + {row['ampoules_raw_ar'] or ''}"
        for fragment in re.split(r"[-–+،,/;]+", raw):
            key = normalize(fragment)
            if len(key) >= 3 and _has_word(key, text):
                # Never echo a strength or dose that sits next to the name.
                shown = re.split(r"[0-9٠-٩]", fragment)[0].strip()
                hits.setdefault((row["med_ref_id"], key), MedicationHit(
                    row["med_ref_id"], shown, complaint,
                    is_ambiguous_record(complaint, tablets)))
    return list(hits.values())
