import { useEffect, useState } from 'react';
import {
  CheckCircle2,
  Cpu,
  Download,
  HardDrive,
  Loader2,
  Mic,
  RefreshCw,
  Volume2,
} from 'lucide-react';
import {
  downloadLocalModel,
  fetchModelsStatus,
  selectWhisperModel,
  synthesizeLocalSpeech,
  type ModelsStatusPayload,
} from '@/services/aiService';

interface ModelManagerPanelProps {
  onStatusUpdated?: () => Promise<void>;
  onNotify?: (type: 'success' | 'error' | 'info', title: string, message?: string) => void;
}

export function ModelManagerPanel({ onStatusUpdated, onNotify }: ModelManagerPanelProps) {
  const [status, setStatus] = useState<ModelsStatusPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [testingVoice, setTestingVoice] = useState<string | null>(null);

  async function refresh() {
    const data = await fetchModelsStatus();
    setStatus(data);
    setLoading(false);
    return data;
  }

  useEffect(() => {
    void refresh();
  }, []);

  // Poll while any download is running
  useEffect(() => {
    const activeDl = Object.values(status?.downloads || {}).some(
      (d) => d.status === 'downloading'
    );
    if (!activeDl) return;
    const id = setInterval(() => {
      void refresh();
    }, 1500);
    return () => clearInterval(id);
  }, [status]);

  async function handleDownload(kind: 'tts' | 'whisper', modelId: string) {
    try {
      await downloadLocalModel(kind, modelId);
      await refresh();
      await onStatusUpdated?.();
      onNotify?.('info', 'Model Download Started', `Installing ${modelId} locally...`);
    } catch (err) {
      onNotify?.('error', 'Download Failed', err instanceof Error ? err.message : 'Error');
    }
  }

  async function handleSelectWhisper(modelId: string) {
    try {
      await selectWhisperModel(modelId);
      await refresh();
      await onStatusUpdated?.();
      onNotify?.('success', 'Whisper Model Active', `Switched local STT to multilingual '${modelId}'.`);
    } catch (err) {
      onNotify?.('error', 'Switch Failed', err instanceof Error ? err.message : 'Error');
    }
  }

  async function handleTestSpeak(lang: 'en' | 'hi') {
    setTestingVoice(lang);
    try {
      const sample =
        lang === 'hi'
          ? 'नमस्ते! सुनोडेस्क हिंदी और अंग्रेज़ी में ऑफ़लाइन काम करने के लिए तैयार है।'
          : 'Hello! SunoDesk offline bilingual voice engine is ready.';
      const blob = await synthesizeLocalSpeech(sample, lang);
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audio.onended = () => URL.revokeObjectURL(url);
      await audio.play();
    } catch (err) {
      onNotify?.('error', 'TTS Test Failed', err instanceof Error ? err.message : 'Error');
    } finally {
      setTestingVoice(null);
    }
  }

  if (loading && !status) {
    return (
      <div className="rounded-2xl border border-slate-200/80 bg-white p-6 text-xs text-slate-500">
        Checking locally installed Whisper, Piper TTS, and Ollama models...
      </div>
    );
  }

  if (!status) {
    return (
      <div className="rounded-2xl border border-amber-200 bg-amber-50 p-5 text-xs text-amber-900">
        Local Python AI backend is not reachable on this origin. Start `npm run dev` to manage offline speech and TTS models.
      </div>
    );
  }

  return (
    <div className="space-y-5 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-4">
        <div className="flex items-center gap-2.5">
          <HardDrive className="h-5 w-5 text-blue-600" />
          <div>
            <h3 className="text-base font-bold text-[#0B162C]">
              Offline Model Manager (Speech, TTS & LLM)
            </h3>
            <p className="text-xs text-slate-500">
              Models persist locally on disk — zero repeated downloads and 100% offline inference
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void refresh()}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {/* 1. Multilingual Whisper STT */}
      <div className="space-y-3">
        <div className="flex items-center gap-2">
          <Mic className="h-4 w-4 text-blue-600" />
          <h4 className="text-sm font-bold text-slate-900">
            Multilingual Speech Recognition ({status.whisper.engine})
          </h4>
        </div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {status.whisper.models.map((m) => {
            const dl = status.downloads[`whisper:${m.id}`];
            const isDl = dl?.status === 'downloading';
            return (
              <div
                key={m.id}
                className={`flex items-center justify-between rounded-xl border p-3.5 text-xs ${
                  m.active
                    ? 'border-blue-500 bg-blue-50/40'
                    : 'border-slate-200 bg-slate-50/70'
                }`}
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-slate-900">{m.id}</span>
                    {m.installed ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                        <CheckCircle2 className="h-3 w-3" />
                        Cached ({m.size_mb} MB)
                      </span>
                    ) : (
                      <span className="rounded-full bg-slate-200 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                        Not Downloaded (~{m.approx_mb} MB)
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-[11px] text-slate-500">{m.label}</p>
                  {isDl && (
                    <p className="mt-1 text-[11px] font-semibold text-blue-600">
                      {dl.message} ({dl.progress}%)
                    </p>
                  )}
                </div>

                <div>
                  {m.active ? (
                    <span className="rounded-lg bg-blue-600 px-2.5 py-1.5 text-[11px] font-semibold text-white">
                      Active
                    </span>
                  ) : m.installed ? (
                    <button
                      type="button"
                      onClick={() => void handleSelectWhisper(m.id)}
                      className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-[11px] font-semibold text-slate-800 hover:border-blue-500 hover:text-blue-700"
                    >
                      Select
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={isDl}
                      onClick={() => void handleDownload('whisper', m.id)}
                      className="inline-flex items-center gap-1 rounded-lg bg-[#0B162C] px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-[#122240] disabled:opacity-50"
                    >
                      {isDl ? <Loader2 className="h-3 w-3 animate-spin" /> : <Download className="h-3 w-3" />}
                      <span>Download</span>
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* 2. Local Piper TTS Voices (Hindi & English) */}
      <div className="space-y-3 border-t border-slate-100 pt-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Volume2 className="h-4 w-4 text-blue-600" />
            <h4 className="text-sm font-bold text-slate-900">
              Offline Text-to-Speech Voices ({status.tts.engine})
            </h4>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {Object.entries(status.tts.voices).map(([code, v]) => {
            const dl = status.downloads[`tts:${code}`];
            const isDl = dl?.status === 'downloading';
            return (
              <div
                key={code}
                className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 text-xs"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-slate-900">{v.label}</span>
                    {v.installed ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                        <CheckCircle2 className="h-3 w-3" />
                        Installed ({v.size_mb} MB)
                      </span>
                    ) : (
                      <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
                        Missing
                      </span>
                    )}
                  </div>
                  <p className="mt-1 font-mono text-[10px] text-slate-500">{v.id}</p>
                  {isDl && (
                    <p className="mt-1 text-[11px] font-semibold text-blue-600">
                      {dl.message} ({dl.progress}%)
                    </p>
                  )}
                </div>

                <div>
                  {v.installed ? (
                    <button
                      type="button"
                      disabled={testingVoice === code}
                      onClick={() => void handleTestSpeak(code as 'en' | 'hi')}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-[11px] font-semibold text-slate-800 hover:border-blue-500 hover:text-blue-700"
                    >
                      {testingVoice === code ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <Volume2 className="h-3 w-3" />
                      )}
                      <span>Test Speak</span>
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={isDl}
                      onClick={() => void handleDownload('tts', code)}
                      className="inline-flex items-center gap-1 rounded-lg bg-[#0B162C] px-3 py-1.5 text-[11px] font-semibold text-white"
                    >
                      <Download className="h-3 w-3" />
                      <span>Download</span>
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* 3. Local LLM & Evaluation Notes */}
      <div className="grid grid-cols-1 gap-3 border-t border-slate-100 pt-4 text-xs md:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
          <div className="flex items-center gap-1.5 font-bold text-slate-900">
            <Cpu className="h-3.5 w-3.5 text-blue-600" />
            <span>Ollama Local Reasoning</span>
          </div>
          <p className="mt-1 text-slate-600">
            {status.ollama.available
              ? `Running locally (${status.ollama.active_model}). Installed: ${status.ollama.installed_models.join(', ')}`
              : 'Ollama unavailable — deterministic bilingual engine active.'}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
          <p className="font-bold text-slate-900">Indic-TTS & IndicTrans2 Evaluation</p>
          <p className="mt-1 text-[11px] text-slate-600">
            {status.tts.indic_tts_evaluation.reason} {status.translation.reason}
          </p>
        </div>
      </div>
    </div>
  );
}
