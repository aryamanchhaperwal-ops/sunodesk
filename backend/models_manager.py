"""
SunoDesk Phase 3 — Persistent Local Model Manager.
Checks local installation of multilingual Whisper, Piper Hindi/English TTS,
and Ollama models, and handles one-time persistent downloads with progress tracking.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Dict, List

import httpx

from backend.language import get_translation_status
from backend.llm import LocalLLMClient
from backend.tts import TTS_VOICES, LocalTTSEngine
from backend.voice import MULTILINGUAL_WHISPER_MODELS, LocalWhisperEngine


def _hf_hub_cache_dir() -> Path:
    return Path(os.path.expanduser("~")) / ".cache" / "huggingface" / "hub"


def _is_whisper_cached(repo_id: str) -> tuple[bool, float]:
    folder = _hf_hub_cache_dir() / ("models--" + repo_id.replace("/", "--"))
    if not folder.exists():
        return False, 0.0
    total_bytes = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
    return total_bytes > 10_000_000, round(total_bytes / (1024 * 1024), 1)


class ModelManager:
    def __init__(self, whisper: LocalWhisperEngine, tts: LocalTTSEngine, llm: LocalLLMClient):
        self.whisper = whisper
        self.tts = tts
        self.llm = llm
        self._downloads: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()

    def get_full_status(self) -> Dict[str, Any]:
        whisper_models: List[Dict[str, Any]] = []
        for name, meta in MULTILINGUAL_WHISPER_MODELS.items():
            cached, size_mb = _is_whisper_cached(meta["repo"])
            whisper_models.append(
                {
                    "id": name,
                    "repo": meta["repo"],
                    "label": meta["label"],
                    "approx_mb": meta["approx_mb"],
                    "installed": cached,
                    "size_mb": size_mb,
                    "active": self.whisper.model_name == name,
                }
            )

        tts_status = self.tts.get_status()
        ollama_status = self.llm.get_status()
        with self._lock:
            downloads = dict(self._downloads)

        return {
            "whisper": {
                **self.whisper.get_status(),
                "models": whisper_models,
            },
            "tts": tts_status,
            "ollama": ollama_status,
            "translation": get_translation_status(),
            "downloads": downloads,
        }

    def start_download(self, kind: str, model_id: str) -> Dict[str, Any]:
        key = f"{kind}:{model_id}"
        with self._lock:
            cur = self._downloads.get(key)
            if cur and cur.get("status") == "downloading":
                return cur
            self._downloads[key] = {
                "key": key,
                "kind": kind,
                "model_id": model_id,
                "status": "downloading",
                "progress": 5,
                "message": "Starting local download...",
            }

        t = threading.Thread(target=self._run_download, args=(key, kind, model_id), daemon=True)
        t.start()
        return self._downloads[key]

    def _update_dl(self, key: str, **fields: Any) -> None:
        with self._lock:
            self._downloads.setdefault(key, {}).update(fields)

    def _run_download(self, key: str, kind: str, model_id: str) -> None:
        try:
            if kind == "tts":
                if model_id not in TTS_VOICES:
                    raise ValueError(f"Unknown TTS voice: {model_id}")
                meta = TTS_VOICES[model_id]
                mp: Path = meta["model_path"]
                cp: Path = meta["config_path"]
                if mp.exists() and cp.exists() and mp.stat().st_size > 1000:
                    self._update_dl(key, status="completed", progress=100, message="Already installed locally.")
                    return

                mp.parent.mkdir(parents=True, exist_ok=True)
                with httpx.Client(follow_redirects=True, timeout=180.0) as client:
                    self._update_dl(key, progress=20, message=f"Downloading {meta['id']} config...")
                    cfg = client.get(meta["config_url"])
                    cfg.raise_for_status()
                    cp.write_bytes(cfg.content)

                    self._update_dl(key, progress=35, message=f"Downloading {meta['id']} ONNX weights...")
                    with client.stream("GET", meta["model_url"]) as r:
                        r.raise_for_status()
                        total = int(r.headers.get("content-length", 0))
                        downloaded = 0
                        with open(mp, "wb") as f:
                            for chunk in r.iter_bytes(chunk_size=1024 * 256):
                                f.write(chunk)
                                downloaded += len(chunk)
                                if total > 0:
                                    pct = min(98, 35 + int((downloaded / total) * 60))
                                    self._update_dl(key, progress=pct)
                self._update_dl(key, status="completed", progress=100, message=f"Installed {meta['id']} locally.")
                return

            if kind == "whisper":
                if model_id not in MULTILINGUAL_WHISPER_MODELS:
                    raise ValueError(f"Unsupported multilingual Whisper model: {model_id}")
                meta = MULTILINGUAL_WHISPER_MODELS[model_id]
                cached, _ = _is_whisper_cached(meta["repo"])
                if cached:
                    self.whisper.set_model(model_id)
                    self._update_dl(key, status="completed", progress=100, message="Already cached locally.")
                    return

                self._update_dl(key, progress=30, message=f"Downloading multilingual Whisper '{model_id}'...")
                from faster_whisper import WhisperModel

                WhisperModel(model_id, device="cpu", compute_type="int8", local_files_only=False)
                self.whisper.set_model(model_id)
                self._update_dl(key, status="completed", progress=100, message=f"Installed multilingual '{model_id}'.")
                return

            raise ValueError(f"Unsupported model kind: {kind}")
        except Exception as exc:
            self._update_dl(key, status="failed", progress=0, message=str(exc))
