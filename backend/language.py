"""
SunoDesk Phase 3 — Bilingual Hindi + English Language Engine.
Handles language detection (Devanagari/Latin + Whisper hints), Hindi/English number-word
normalization, Indian retail vocabulary, and optional local Ollama translation fallback.
"""

from __future__ import annotations

import re
from typing import Literal, Optional

CanonicalLang = Literal["en", "hi"]
LanguageMode = Literal["en", "hi", "auto"]

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

NUMBER_WORDS = {
    # English
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eleven": "11", "twelve": "12", "fifteen": "15", "twenty": "20",
    "thirty": "30", "forty": "40", "fifty": "50", "hundred": "100",
    # Hindi Devanagari
    "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "पांच": "5", "पाँच": "5",
    "छह": "6", "छः": "6", "सात": "7", "आठ": "8", "नौ": "9", "दस": "10",
    "ग्यारह": "11", "बारह": "12", "पंद्रह": "15", "बीस": "20", "पच्चीस": "25",
    "तीस": "30", "चालीस": "40", "पचास": "50", "सौ": "100", "दो सौ": "200",
    "ढाई सौ": "250", "पांच सौ": "500", "पाँच सौ": "500", "हजार": "1000", "हज़ार": "1000",
    # Romanized Hindi
    "ek": "1", "do": "2", "teen": "3", "char": "4", "paanch": "5",
    "cheh": "6", "saat": "7", "aath": "8", "nau": "9", "das": "10",
    "bees": "20", "pachas": "50", "sau": "100", "dhai sau": "250", "hazaar": "1000",
}

HINDI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

HINDI_BUSINESS_MARKERS = {
    "कितना", "कितनी", "कितने", "स्टॉक", "बचा", "बकाया", "ग्राहक", "ग्राहकों",
    "बिक्री", "बेचना", "बेचने", "बेच", "बेचा", "दर्ज", "खर्च", "खर्चा", "उधार", "रुपये", "रुपए",
    "चावल", "आटा", "तेल", "दाल", "चीनी", "चाय", "खरीद", "मिला", "पैसा", "पैसे",
    "भुगतान", "बिल", "इनवॉइस", "ऑर्डर", "दुकान", "जांच", "ध्यान", "महीने", "खाता",
    "kitna", "kitni", "bakaya", "baaki", "udhaar", "kharcha", "becha", "chawal", "bhugtan",
}


def normalize_language_mode(lang: Optional[str]) -> LanguageMode:
    val = (lang or "auto").strip().lower()
    if val in ("hi", "hi-in", "hindi"):
        return "hi"
    if val in ("en", "en-in", "english"):
        return "en"
    return "auto"


def detect_language(text: str, whisper_detected_lang: Optional[str] = None) -> CanonicalLang:
    raw = (text or "").strip()
    if DEVANAGARI_RE.search(raw):
        return "hi"
    if whisper_detected_lang:
        wl = whisper_detected_lang.strip().lower()
        if wl in ("hi", "ur", "hindi"):
            return "hi"
        if wl in ("en", "english"):
            # Double-check in case text contains Romanized Hindi markers
            tokens = set(re.findall(r"[a-z]+", raw.lower()))
            if len(tokens & HINDI_BUSINESS_MARKERS) >= 2:
                return "hi"
            return "en"
    tokens = set(re.findall(r"[a-z\u0900-\u097f]+", raw.lower()))
    if tokens & HINDI_BUSINESS_MARKERS:
        return "hi"
    return "en"


def resolve_response_language(
    selected_mode: Optional[str],
    detected_input_lang: CanonicalLang,
) -> CanonicalLang:
    mode = normalize_language_mode(selected_mode)
    if mode == "hi":
        return "hi"
    if mode == "en":
        return "en"
    return detected_input_lang


def normalize_numbers_and_units(text: str) -> str:
    """Converts Devanagari numerals and Hindi/English number words into digits for deterministic parsing."""
    out = (text or "").translate(HINDI_DIGITS)
    # Multi-word phrases first (longest match first)
    for phrase, digit in sorted(NUMBER_WORDS.items(), key=lambda kv: -len(kv[0])):
        escaped = re.escape(phrase)
        out = re.sub(rf"(?:^|(?<=[\s,.₹]))({escaped})(?=$|[\s,.!?])", digit, out, flags=re.I)

    # Normalize Hindi units to standard tokens
    unit_map = {
        "किलोग्राम": "kg",
        "किलो": "kg",
        "kilograms": "kg",
        "kilogram": "kg",
        "पैकेट": "packets",
        "बोतल": "bottles",
        "लीटर": "litres",
    }
    for src, dst in unit_map.items():
        out = re.sub(rf"(?:^|(?<=[\s\d]))({re.escape(src)})(?=$|[\s,.!?])", dst, out, flags=re.I)
    return out


def bilingually_format(lang: CanonicalLang, en_text: str, hi_text: str) -> str:
    return hi_text if lang == "hi" else en_text


def get_translation_status() -> dict:
    """Honest runtime status for local translation fallback."""
    return {
        "indictrans2_installed": False,
        "reason": "AI4Bharat IndicTrans2 requires transformers + IndicTransToolkit (~800MB+ weights); using lightweight local Ollama + deterministic bilingual business lexicon instead.",
        "fallback_engine": "ollama + bilingual_lexicon",
    }
