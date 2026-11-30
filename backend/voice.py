"""
SunoDesk Phase 3 — Bilingual Offline Speech Recognition Engine (faster-whisper).
Uses multilingual CTranslate2 Whisper checkpoints (`small`, `base`, `tiny`, `large-v3-turbo`)
with `local_files_only=True`. Never uses English-only `.en` checkpoints.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from backend.language import detect_language, normalize_language_mode

MULTILINGUAL_WHISPER_MODELS = {
    "tiny": {
        "repo": "Systran/faster-whisper-tiny",
        "label": "Tiny Multilingual (~75 MB, fastest CPU)",
        "approx_mb": 75,
    },
    "base": {
        "repo": "Systran/faster-whisper-base",
        "label": "Base Multilingual (~145 MB, light CPU)",
        "approx_mb": 145,
    },
    "small": {
        "repo": "Systran/faster-whisper-small",
        "label": "Small Multilingual (~480 MB, accurate Hindi + English)",
        "approx_mb": 480,
    },
    "large-v3-turbo": {
        "repo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "label": "Large v3 Turbo (~1.6 GB, highest accuracy)",
        "approx_mb": 1600,
    },
}

DEFAULT_WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")

BILINGUAL_RETAIL_PROMPT = (
    "SunoDesk retail shop voice command. "
    "राहुल, सुनीता, इमरान, मीरा, विक्रम, चावल, आटा, दाल, तेल, चीनी, चाय, रुपये, स्टॉक, बकाया, बिक्री, उधार, दर्ज करो। "
    "Rahul, Sunita, rice, flour, oil, rupees, stock, remaining, sale, credit."
)


class LocalWhisperEngine:
    def __init__(self, model_name: str = DEFAULT_WHISPER_MODEL):
        if model_name.endswith(".en"):
            model_name = model_name[:-3]
        if model_name not in MULTILINGUAL_WHISPER_MODELS:
            model_name = "base"
        self.model_name = model_name
        self._model = None
        self._load_error: Optional[str] = None
        self._ffmpeg_path = shutil.which("ffmpeg")

    def set_model(self, model_name: str) -> None:
        if model_name.endswith(".en") or model_name not in MULTILINGUAL_WHISPER_MODELS:
            raise ValueError("Only multilingual Whisper models (tiny, base, small, large-v3-turbo) are permitted.")
        if model_name != self.model_name:
            self.model_name = model_name
            self._model = None
            self._load_error = None

    def _ensure_loaded(self) -> None:
        if self._model is not None or self._load_error is not None:
            return
        try:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.model_name,
                device="cpu",
                compute_type="int8",
                local_files_only=True,
            )
        except Exception as exc:
            self._load_error = str(exc)

    def get_status(self) -> Dict[str, Any]:
        self._ensure_loaded()
        return {
            "available": self._model is not None,
            "engine": "faster-whisper (multilingual CTranslate2)",
            "model": self.model_name,
            "multilingual": True,
            "local_files_only": True,
            "ffmpeg_available": bool(self._ffmpeg_path),
            "error": self._load_error,
        }

    def transcribe_bytes(
        self,
        audio_bytes: bytes,
        filename: str = "audio.webm",
        language_hint: str = "en",
    ) -> Dict[str, Any]:
        self._ensure_loaded()
        if self._model is None:
            raise RuntimeError(
                f"Local faster-whisper model '{self.model_name}' is unavailable offline: {self._load_error}"
            )

        mode = normalize_language_mode(language_hint)
        suffix = Path(filename).suffix or ".webm"

        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / f"input{suffix}"
            wav_path = Path(tmpdir) / "normalized.wav"
            src_path.write_bytes(audio_bytes)

            target_path = src_path
            if suffix.lower() != ".wav" and self._ffmpeg_path:
                proc = subprocess.run(
                    [
                        self._ffmpeg_path,
                        "-y",
                        "-i",
                        str(src_path),
                        "-ar",
                        "16000",
                        "-ac",
                        "1",
                        "-f",
                        "wav",
                        str(wav_path),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                if proc.returncode == 0 and wav_path.exists():
                    target_path = wav_path

            # For 'auto', pass language=None so Whisper auto-detects Hindi or English
            lang_code: Optional[str] = None
            if mode == "hi":
                lang_code = "hi"
            elif mode == "en":
                lang_code = "en"

            segments, info = self._model.transcribe(
                str(target_path),
                language=lang_code,
                beam_size=3,
                vad_filter=True,
                initial_prompt=BILINGUAL_RETAIL_PROMPT,
            )
            text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
            raw_lang = getattr(info, "language", lang_code or "en")
            detected = detect_language(text, whisper_detected_lang=raw_lang)

            return {
                "transcript": text,
                "detected_language": detected,
                "whisper_raw_language": raw_lang,
                "duration_sec": round(float(getattr(info, "duration", 0.0)), 2),
                "engine": "faster-whisper",
                "model": self.model_name,
            }
