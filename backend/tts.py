"""
SunoDesk Phase 3 — Offline Local Text-to-Speech Engine (Piper ONNX).
Synthesizes Hindi (Devanagari via hi_IN-rohan-medium) and English (en_US-lessac-medium)
completely offline without external cloud APIs.
"""

from __future__ import annotations

import io
import re
import wave
from pathlib import Path
from typing import Any, Dict, Optional

TTS_BASE_DIR = Path(__file__).resolve().parent / "models" / "tts"

TTS_VOICES = {
    "hi": {
        "id": "hi_IN-rohan-medium",
        "label": "Hindi (Rohan Medium)",
        "model_path": TTS_BASE_DIR / "hi" / "hi_IN-rohan-medium.onnx",
        "config_path": TTS_BASE_DIR / "hi" / "hi_IN-rohan-medium.onnx.json",
        "model_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx",
        "config_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx.json",
    },
    "en": {
        "id": "en_US-lessac-medium",
        "label": "English (Lessac Medium)",
        "model_path": TTS_BASE_DIR / "en" / "en_US-lessac-medium.onnx",
        "config_path": TTS_BASE_DIR / "en" / "en_US-lessac-medium.onnx.json",
        "model_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx",
        "config_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json",
    },
}


def _clean_text_for_speech(text: str, lang: str) -> str:
    cleaned = (text or "").strip()
    if lang == "hi":
        cleaned = cleaned.replace("₹", " रुपये ").replace("—", ", ")
    else:
        cleaned = cleaned.replace("₹", " rupees ").replace("—", ", ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


class LocalTTSEngine:
    def __init__(self):
        self._voices: Dict[str, Any] = {}
        self._errors: Dict[str, str] = {}

    def _get_voice(self, lang: str):
        code = "hi" if lang in ("hi", "hi-IN") else "en"
        if code in self._voices:
            return self._voices[code]

        meta = TTS_VOICES[code]
        model_path: Path = meta["model_path"]
        if not model_path.exists():
            raise FileNotFoundError(
                f"Local TTS voice '{meta['id']}' is not downloaded at {model_path}."
            )
        try:
            from piper import PiperVoice

            voice = PiperVoice.load(str(model_path))
            self._voices[code] = voice
            self._errors.pop(code, None)
            return voice
        except Exception as exc:
            self._errors[code] = str(exc)
            raise RuntimeError(f"Failed to load local TTS voice '{meta['id']}': {exc}") from exc

    def synthesize_wav(self, text: str, language: str = "en") -> bytes:
        code = "hi" if language in ("hi", "hi-IN") else "en"
        voice = self._get_voice(code)
        spoken_text = _clean_text_for_speech(text, code)
        if not spoken_text:
            raise ValueError("Cannot synthesize empty text.")
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            voice.synthesize_wav(spoken_text, wf)
        return buf.getvalue()

    def get_status(self) -> Dict[str, Any]:
        voices_status: Dict[str, Any] = {}
        for code, meta in TTS_VOICES.items():
            mp: Path = meta["model_path"]
            cp: Path = meta["config_path"]
            installed = mp.exists() and cp.exists() and mp.stat().st_size > 1000
            voices_status[code] = {
                "id": meta["id"],
                "label": meta["label"],
                "installed": installed,
                "size_mb": round(mp.stat().st_size / (1024 * 1024), 1) if mp.exists() else 0.0,
                "path": str(mp),
                "error": self._errors.get(code),
            }
        return {
            "engine": "piper-tts (local ONNX)",
            "available": voices_status["en"]["installed"] or voices_status["hi"]["installed"],
            "voices": voices_status,
            "indic_tts_evaluation": {
                "selected": False,
                "reason": "AI4Bharat Indic-Parler-TTS requires ~2.5GB PyTorch/transformers weights and runs slowly on CPU; Piper ONNX hi_IN-rohan-medium runs locally at >15x real-time on CPU.",
            },
        }
