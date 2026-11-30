import type { VoiceLanguage } from '@/types/domain';

export interface SpeechCallbacks {
  onInterimResult: (transcript: string) => void;
  onFinalResult: (transcript: string) => void;
  onError: (message: string, code?: string) => void;
  onEnd: () => void;
}

export interface SpeechAdapter {
  readonly id: string;
  readonly isSupported: boolean;
  start(language: VoiceLanguage, callbacks: SpeechCallbacks): Promise<void>;
  stop(): void;
}

interface SpeechRecognitionAlternativeLike {
  transcript: string;
  confidence: number;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  length: number;
  [index: number]: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: {
    length: number;
    [index: number]: SpeechRecognitionResultLike;
  };
}

interface SpeechRecognitionErrorEventLike {
  error: string;
  message?: string;
}

interface SpeechRecognitionInstance {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  maxAlternatives: number;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: ((ev: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionInstance;

function getSpeechCtor(): SpeechRecognitionCtor | null {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as Record<string, unknown>;
  return (w.SpeechRecognition || w.webkitSpeechRecognition || null) as SpeechRecognitionCtor | null;
}

export function mapVoiceLanguageToBcp47(lang: VoiceLanguage): string {
  if (lang === 'hi' || lang === 'hi-IN') return 'hi-IN';
  return 'en-IN';
}

export class WebSpeechAdapter implements SpeechAdapter {
  readonly id = 'web-speech-api';
  private recognition: SpeechRecognitionInstance | null = null;
  private accumulatedFinal = '';

  get isSupported(): boolean {
    return getSpeechCtor() !== null;
  }

  async start(language: VoiceLanguage, callbacks: SpeechCallbacks): Promise<void> {
    const Ctor = getSpeechCtor();
    if (!Ctor) {
      callbacks.onError(
        'Browser SpeechRecognition API is unavailable here. Use Local Whisper recording or type below.',
        'not-supported'
      );
      return;
    }

    if (navigator.mediaDevices?.getUserMedia) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        stream.getTracks().forEach((t) => t.stop());
      } catch (err) {
        const msg =
          err instanceof Error && err.name === 'NotAllowedError'
            ? 'Microphone permission denied. Allow microphone access or use text input.'
            : 'Could not access microphone device. Check audio settings or use text input.';
        callbacks.onError(msg, 'permission-denied');
        return;
      }
    }

    this.accumulatedFinal = '';
    const rec = new Ctor();
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.lang = mapVoiceLanguageToBcp47(language);

    rec.onresult = (event) => {
      let interim = '';
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i];
        const text = result[0]?.transcript || '';
        if (result.isFinal) {
          this.accumulatedFinal = `${this.accumulatedFinal} ${text}`.trim();
          callbacks.onFinalResult(this.accumulatedFinal);
        } else {
          interim = `${interim} ${text}`.trim();
        }
      }
      const combined = `${this.accumulatedFinal} ${interim}`.trim();
      if (combined) {
        callbacks.onInterimResult(combined);
      }
    };

    rec.onerror = (event) => {
      if (event.error === 'aborted' || event.error === 'no-speech') {
        if (event.error === 'no-speech') {
          callbacks.onError('No speech detected. Try speaking closer to the mic or type below.', 'no-speech');
        }
        return;
      }
      const map: Record<string, string> = {
        'not-allowed': 'Microphone access was blocked by the browser.',
        network: 'Browser speech service requires internet — switch to "Local Whisper (Offline)" mode!',
        'audio-capture': 'No working microphone was found.',
      };
      callbacks.onError(map[event.error] || `Speech recognition error: ${event.error}`, event.error);
    };

    rec.onend = () => {
      this.recognition = null;
      callbacks.onEnd();
    };

    this.recognition = rec;
    rec.start();
  }

  stop(): void {
    if (this.recognition) {
      try {
        this.recognition.stop();
      } catch {
        // Ignore already-stopped state
      }
    }
  }
}

/**
 * Phase 2 Offline Voice Recorder — records microphone audio via MediaRecorder
 * and sends it to the local Python faster-whisper endpoint (`/api/voice/transcribe`).
 * Works 100% offline with zero external cloud calls.
 */
export class LocalWhisperRecorder {
  private recorder: MediaRecorder | null = null;
  private stream: MediaStream | null = null;
  private chunks: BlobPart[] = [];

  get isSupported(): boolean {
    return typeof window !== 'undefined' && typeof MediaRecorder !== 'undefined' && Boolean(navigator.mediaDevices?.getUserMedia);
  }

  async start(): Promise<void> {
    if (!this.isSupported) {
      throw new Error('Browser MediaRecorder is unavailable in this environment.');
    }
    this.chunks = [];
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
      ? 'audio/webm;codecs=opus'
      : MediaRecorder.isTypeSupported('audio/webm')
        ? 'audio/webm'
        : '';

    this.recorder = mimeType ? new MediaRecorder(this.stream, { mimeType }) : new MediaRecorder(this.stream);
    this.recorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) {
        this.chunks.push(ev.data);
      }
    };
    this.recorder.start(250);
  }

  async stopAndTranscribe(language: VoiceLanguage): Promise<{
    transcript: string;
    detected_language: string;
    duration_sec: number;
    engine: string;
    model: string;
  }> {
    if (!this.recorder) {
      throw new Error('Recorder is not active.');
    }

    const blob: Blob = await new Promise((resolve) => {
      const rec = this.recorder!;
      rec.onstop = () => {
        const mime = rec.mimeType || 'audio/webm';
        resolve(new Blob(this.chunks, { type: mime }));
      };
      rec.stop();
    });

    if (this.stream) {
      this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
    }
    this.recorder = null;

    const formData = new FormData();
    formData.append('audio', blob, 'voice-command.webm');
    formData.append('language', language);

    const res = await fetch('/api/voice/transcribe', {
      method: 'POST',
      body: formData,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Local Whisper transcription failed.' }));
      throw new Error(err.detail || 'Local Whisper transcription failed.');
    }
    return res.json();
  }

  cancel(): void {
    if (this.recorder && this.recorder.state !== 'inactive') {
      try {
        this.recorder.stop();
      } catch {
        // Ignore
      }
    }
    if (this.stream) {
      this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
    }
    this.recorder = null;
  }
}

export class MicrophoneAudioMeter {
  private ctx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private stream: MediaStream | null = null;
  private rafId: number | null = null;
  private dataArray: Uint8Array | null = null;

  async start(onBars: (bars: number[]) => void, barCount = 24): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia) return;
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const AudioCtx =
        window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.ctx = new AudioCtx();
      const source = this.ctx.createMediaStreamSource(this.stream);
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 64;
      source.connect(this.analyser);
      this.dataArray = new Uint8Array(this.analyser.frequencyBinCount);

      const tick = () => {
        if (!this.analyser || !this.dataArray) return;
        this.analyser.getByteFrequencyData(this.dataArray);
        const bars: number[] = [];
        const step = Math.max(1, Math.floor(this.dataArray.length / barCount));
        for (let i = 0; i < barCount; i++) {
          const val = this.dataArray[Math.min(i * step, this.dataArray.length - 1)] || 0;
          bars.push(Math.max(0.12, Math.min(1, val / 190)));
        }
        onBars(bars);
        this.rafId = requestAnimationFrame(tick);
      };
      this.rafId = requestAnimationFrame(tick);
    } catch {
      // Non-fatal
    }
  }

  stop(): void {
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    if (this.stream) {
      this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
    }
    if (this.ctx) {
      void this.ctx.close();
      this.ctx = null;
    }
    this.analyser = null;
    this.dataArray = null;
  }
}

export const defaultSpeechAdapter: SpeechAdapter = new WebSpeechAdapter();
