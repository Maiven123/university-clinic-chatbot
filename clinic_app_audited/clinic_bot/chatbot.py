"""End-to-end pipeline: safety routes first, then medication lookup, then FAQ."""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass

from clinic_bot import config, safety
from clinic_bot.retrieval import FaqIndex, decide, rank
from clinic_bot.text import lang_of

log = logging.getLogger(__name__)

MESSAGES = {
    "empty": ("Please type your question.", "اكتب سؤالك من فضلك."),
    "emergency": (
        "If this may be an emergency, call Egypt ambulance 123 or go to the "
        "nearest emergency department now. Do not rely on this chatbot.",
        "لو الحالة طارئة، اتصل بالإسعاف 123 في مصر أو توجّه لأقرب قسم طوارئ فورًا. "
        "لا تعتمد على الشات بوت."),
    "advice": (
        "I cannot assess or diagnose symptoms or recommend a medicine or dose in "
        "chat. Please seek clinic assessment; for an emergency call 123 in Egypt.",
        "لا أستطيع تقييم أعراضك أو تشخيصها أو اقتراح دواء أو جرعة عبر الدردشة. "
        "توجّه لطبيب العيادة للتقييم؛ وإذا كانت الحالة طارئة فاتصل بالإسعاف 123."),
    "unknown_medication": (
        "This medicine is not found in the available clinic reference. I cannot "
        "determine whether it is safe or suitable for you. Ask a qualified "
        "clinician or pharmacist; do not make medication decisions based on this bot.",
        "لا أجد اسم الدواء في مرجع العيادة المتاح، ولا أستطيع تحديد أمانه أو "
        "ملاءمته لك. راجع طبيب العيادة أو صيدليًا مؤهلًا، ولا تعتمد على البوت "
        "لاتخاذ قرار دوائي."),
    "withheld": (
        "The source entry for high blood pressure/headache is ambiguous and is "
        "withheld as medication guidance. Please consult the clinic physician.",
        "السجل الأصلي المتعلق بارتفاع الضغط والصداع غير واضح، لذلك لا أعرضه "
        "كتعليمات دوائية. راجع طبيب العيادة."),
    "disclaimer": (
        "This is source information only, not a recommendation or confirmation of "
        "safety or suitability. I cannot give doses or check interactions. Do not "
        "start a medicine based on the bot; consult a clinician.",
        "هذا نقل للمصدر فقط، وليس توصية أو تأكيدًا للأمان أو الملاءمة لك. لا أحدد "
        "جرعات ولا أفحص التداخلات الدوائية. لا تبدأ دواءً اعتمادًا على البوت؛ راجع "
        "الطبيب."),
    "too_long": ("Please shorten your question to one topic.",
                 "من فضلك اختصر سؤالك واجعله عن موضوع واحد."),
    "reject": (
        "I can answer verified clinic information about hours, location, services, "
        "and equipment, but I could not find a reliable match for this question.",
        "أقدر أساعد بمعلومات العيادة المؤكدة: المواعيد، المكان، الخدمات، والأجهزة. "
        "لم أجد تطابقًا موثوقًا لسؤالك."),
    "clarify": (
        "Could you clarify whether you mean clinic hours, location, services, "
        "or equipment?",
        "ممكن توضح قصدك؟ هل تسأل عن المواعيد، المكان، الخدمات، أم الأجهزة؟"),
    "no_answer": ("I could not find a verified answer for that question.",
                  "لم أجد إجابة موثقة لهذا السؤال."),
    "unavailable": (
        "Clinic information is temporarily unavailable. Please contact the clinic "
        "directly.",
        "معلومات العيادة غير متاحة مؤقتًا. من فضلك تواصل مع العيادة مباشرة."),
    "safety_net": (
        "For a health concern, see the clinic physician. If it may be urgent, call "
        "123 now.",
        "لو عندك شكوى صحية، راجع طبيب العيادة. ولو الأمر عاجل اتصل بـ 123 فورًا."),
}


@dataclass(frozen=True)
class Reply:
    text: str
    route: str
    faq_id: int | None = None
    score: float | None = None


# Safety rules cannot catch every phrasing, so every non-answer points to help.
NEEDS_SAFETY_NET = {"reject", "clarify", "no_answer", "too_long", "unavailable"}


def message(key: str, lang: str) -> str:
    return MESSAGES[key][1 if lang == "ar" else 0]


class ClinicBot:
    """Safety routes work even when the knowledge base failed to load."""

    def __init__(self, con: sqlite3.Connection | None, index: FaqIndex | None):
        self.con = con
        self.index = index

    def respond(self, query: str | None) -> Reply:
        if query is not None and not isinstance(query, str):
            raise TypeError("query must be a string or None")
        query = (query or "").strip()
        lang = lang_of(query)
        try:
            reply = self._route(query, lang)
        except Exception:  # fail closed; log the traceback, never the user's text
            log.exception("Could not answer a query")
            reply = self._fixed("unavailable", lang)
        log.info("route=%s faq_id=%s", reply.route, reply.faq_id)
        return reply

    @staticmethod
    def _fixed(key: str, lang: str, score: float | None = None) -> Reply:
        text = message(key, lang)
        if key in NEEDS_SAFETY_NET:
            text += "\n\n" + message("safety_net", lang)
        return Reply(text, key, score=score)

    def _route(self, query: str, lang: str) -> Reply:
        if not query:
            return self._fixed("empty", lang)
        if safety.is_emergency(query):
            return self._fixed("emergency", lang)
        if safety.is_medication_query(query):
            return self._medication(query, lang)
        if safety.is_personal_advice(query):
            return self._fixed("advice", lang)
        if len(query) > config.MAX_QUERY_CHARS:
            return self._fixed("too_long", lang)
        if self.con is None or self.index is None:
            return self._fixed("unavailable", lang)
        return self._faq(query, lang)

    def _medication(self, query: str, lang: str) -> Reply:
        if self.con is None:
            return self._fixed("unavailable", lang)
        hits = safety.medication_lookup(query, self.con)
        if not hits:
            key = "advice" if safety.is_personal_advice(query) else "unknown_medication"
            return self._fixed(key, lang)
        clear = [h for h in hits if not h.ambiguous]
        parts: list[str] = []
        by_name: dict[str, list[str]] = {}
        for hit in clear:
            by_name.setdefault(hit.name, []).append(hit.complaint)
        for name, complaints in by_name.items():
            if lang == "ar":
                listed = "، ".join(f"«{c}»" for c in dict.fromkeys(complaints))
                parts.append(f"اسم {name} وارد في مرجع العيادة ضمن: {listed}.")
            else:
                listed = ", ".join(f"“{c}”" for c in dict.fromkeys(complaints))
                parts.append(f"{name} appears in the clinic reference under: {listed}.")
        if len(clear) < len(hits):
            parts.append(message("withheld", lang))
        if clear:
            parts.append(message("disclaimer", lang))
        return Reply("\n\n".join(parts), "medication" if clear else "withheld")

    def _faq(self, query: str, lang: str) -> Reply:
        decision = decide(rank(query, self.index))
        if decision.status != "answer":
            return self._fixed(decision.status, lang, decision.score)
        column = "answer_ar" if lang == "ar" else "answer_en"  # fixed whitelist
        row = self.con.execute(f"SELECT {column} FROM faqs WHERE faq_id=?",
                               (decision.faq_id,)).fetchone()
        if not row or not (row[0] or "").strip():
            return self._fixed("no_answer", lang, decision.score)
        return Reply(row[0], "faq", decision.faq_id, decision.score)
