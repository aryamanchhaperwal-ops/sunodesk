import { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  Check,
  Edit3,
  HelpCircle,
  Languages,
  Loader2,
  Mic,
  MicOff,
  Pause,
  Play,
  Radio,
  RotateCcw,
  Sparkles,
  Users,
  Volume2,
  VolumeX,
} from 'lucide-react';
import {
  confirmWorkflow,
  orchestrateInstruction,
  rejectWorkflow,
  synthesizeLocalSpeech,
} from '@/services/aiService';
import {
  LocalWhisperRecorder,
  MicrophoneAudioMeter,
  defaultSpeechAdapter,
} from '@/services/speechAdapter';
import type { RecordTransactionInput } from '@/services/dataService';
import type {
  BusinessSnapshot,
  OrchestrationResult,
  ProposedAction,
  SystemHealth,
  TransactionType,
  VoiceLanguage,
} from '@/types/domain';
import { formatINR } from '@/utils/format';

interface VoiceEnginePanelProps {
  snapshot: BusinessSnapshot;
  language: VoiceLanguage;
  onLanguageChange: (lang: VoiceLanguage) => void;
  onConfirmTransaction: (input: RecordTransactionInput) => Promise<void>;
  onWorkflowCommitted?: () => Promise<void>;
  onRouteToAssistant: (question: string) => void;
  health?: SystemHealth | null;
  whisperAvailable?: boolean;
  compact?: boolean;
}

const SAMPLE_PROMPTS: Array<{ label: string; text: string }> = [
  {
    label: 'HI उधार बिक्री (राहुल)',
    text: 'राहुल को दो किलो चावल और एक किलो आटा 250 रुपये में उधार बेचने का रिकॉर्ड बनाओ।',
  },
  {
    label: 'EN Cash Sale',
    text: 'Record a cash sale of 3 kg Refined Sugar for ₹135.',
  },
  {
    label: 'Add Customer',
    text: 'Add a new customer named Vikram Singh with phone number 9876543210.',
  },
  {
    label: 'HI स्टॉक अपडेट',
    text: 'चावल का स्टॉक 20 किलो बढ़ा दो।',
  },
  {
    label: 'HI भुगतान दर्ज',
    text: 'राहुल को 250 रुपये का भुगतान दर्ज करो।',
  },
  {
    label: 'HI बिजली खर्च',
    text: 'आज बिजली के लिए 1200 रुपये का खर्च दर्ज करो।',
  },
  {
    label: 'Shop Overview',
    text: 'मेरे दुकान की स्थिति बताओ और किन बातों पर ध्यान देना चाहिए?',
  },
];

const LANGUAGE_OPTIONS: Array<{ id: VoiceLanguage; label: string }> = [
  { id: 'auto', label: 'Auto Detect' },
  { id: 'en', label: 'English' },
  { id: 'hi', label: 'हिंदी' },
];

export function VoiceEnginePanel({
  snapshot,
  language,
  onLanguageChange,
  onConfirmTransaction,
  onWorkflowCommitted,
  onRouteToAssistant,
  health,
  whisperAvailable = false,
  compact = false,
}: VoiceEnginePanelProps) {
  const [speechEngine, setSpeechEngine] = useState<'whisper' | 'browser'>(
    whisperAvailable ? 'whisper' : 'browser'
  );
  const [isListening, setIsListening] = useState(false);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const [transcript, setTranscript] = useState('');
  const [detectedInputLang, setDetectedInputLang] = useState<'en' | 'hi' | null>(null);
  const [speechError, setSpeechError] = useState<string | null>(null);
  const [whisperMeta, setWhisperMeta] = useState<string | null>(null);
  const [waveformBars, setWaveformBars] = useState<number[]>(() => Array(24).fill(0.16));
  const [isProcessing, setIsProcessing] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [orchestration, setOrchestration] = useState<OrchestrationResult | null>(null);

  // Local TTS Playback state
  const [ttsEnabled, setTtsEnabled] = useState(true);
  const [ttsLoading, setTtsLoading] = useState(false);
  const [isPlayingAudio, setIsPlayingAudio] = useState(false);
  const [ttsNotice, setTtsNotice] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const audioUrlRef = useRef<string | null>(null);

  // Editable confirmation fields
  const [editType, setEditType] = useState<TransactionType>('sale');
  const [editAmount, setEditAmount] = useState<string>('');
  const [editCustomer, setEditCustomer] = useState<string>('');
  const [editDescription, setEditDescription] = useState<string>('');
  const [editDueDate, setEditDueDate] = useState<string>('');

  const audioMeterRef = useRef<MicrophoneAudioMeter | null>(null);
  const whisperRecorderRef = useRef<LocalWhisperRecorder | null>(null);
  const isBrowserSpeechSupported = useMemo(() => defaultSpeechAdapter.isSupported, []);

  useEffect(() => {
    if (whisperAvailable) setSpeechEngine('whisper');
  }, [whisperAvailable]);

  useEffect(() => {
    return () => {
      defaultSpeechAdapter.stop();
      whisperRecorderRef.current?.cancel();
      audioMeterRef.current?.stop();
      stopAudioPlayback();
    };
  }, []);

  function stopAudioPlayback() {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }
    if (audioUrlRef.current) {
      URL.revokeObjectURL(audioUrlRef.current);
      audioUrlRef.current = null;
    }
    setIsPlayingAudio(false);
  }

  async function speakResponse(text: string, lang: 'en' | 'hi') {
    if (!ttsEnabled || !text.trim()) return;
    stopAudioPlayback();
    setTtsNotice(null);
    setTtsLoading(true);
    try {
      const wavBlob = await synthesizeLocalSpeech(text, lang);
      const url = URL.createObjectURL(wavBlob);
      audioUrlRef.current = url;
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => setIsPlayingAudio(false);
      audio.onpause = () => setIsPlayingAudio(false);
      audio.onplay = () => setIsPlayingAudio(true);
      await audio.play();
    } catch (err) {
      setTtsNotice(
        err instanceof Error
          ? `Local speech unavailable (${err.message}). Written response is shown below.`
          : 'Local speech synthesis unavailable. Written response preserved.'
      );
    } finally {
      setTtsLoading(false);
    }
  }

  function togglePlayPause(text: string, lang: 'en' | 'hi') {
    if (audioRef.current) {
      if (isPlayingAudio) {
        audioRef.current.pause();
      } else {
        void audioRef.current.play();
      }
      return;
    }
    void speakResponse(text, lang);
  }

  function syncEditableFields(action: ProposedAction) {
    setEditType(action.type || 'sale');
    setEditAmount(action.amount !== undefined ? String(action.amount) : '0');
    setEditCustomer(action.customerName || action.supplierName || '');
    setEditDescription(action.description || '');
    setEditDueDate(action.dueDate || '');
  }

  async function handleOrchestrate(
    textOverride?: string,
    selectedCustomerId?: string,
    whisperLangOverride?: string
  ) {
    const text = (textOverride ?? transcript).trim();
    if (!text) {
      setSpeechError('Speak into the microphone or type an instruction first.');
      return;
    }
    setSpeechError(null);
    setTtsNotice(null);
    setIsProcessing(true);
    try {
      const result = await orchestrateInstruction(
        text,
        language,
        snapshot,
        selectedCustomerId,
        whisperLangOverride || detectedInputLang || undefined
      );
      setOrchestration(result);
      if (result.detected_language) {
        setDetectedInputLang(result.detected_language);
      }
      if (result.proposed_action) {
        syncEditableFields(result.proposed_action);
      }
      if (ttsEnabled && result.final_response) {
        const respLang = result.response_language || (language === 'hi' ? 'hi' : 'en');
        void speakResponse(result.final_response, respLang);
      }
      if (result.status === 'answered' && result.intent === 'financial_query' && !compact) {
        onRouteToAssistant(text);
      }
    } finally {
      setIsProcessing(false);
    }
  }

  async function startListening() {
    stopAudioPlayback();
    setSpeechError(null);
    setWhisperMeta(null);
    setOrchestration(null);
    setIsListening(true);

    const meter = new MicrophoneAudioMeter();
    audioMeterRef.current = meter;
    void meter.start((bars) => setWaveformBars(bars), 24);

    if (speechEngine === 'whisper') {
      try {
        const rec = new LocalWhisperRecorder();
        whisperRecorderRef.current = rec;
        await rec.start();
      } catch (err) {
        setSpeechError(err instanceof Error ? err.message : 'Microphone access failed.');
        setIsListening(false);
        audioMeterRef.current?.stop();
      }
      return;
    }

    await defaultSpeechAdapter.start(language, {
      onInterimResult: (text) => setTranscript(text),
      onFinalResult: (text) => setTranscript(text),
      onError: (msg) => {
        setSpeechError(msg);
        setIsListening(false);
        audioMeterRef.current?.stop();
        setWaveformBars(Array(24).fill(0.16));
      },
      onEnd: () => {
        setIsListening(false);
        audioMeterRef.current?.stop();
        setWaveformBars(Array(24).fill(0.16));
      },
    });
  }

  async function stopListening() {
    audioMeterRef.current?.stop();
    setWaveformBars(Array(24).fill(0.16));
    setIsListening(false);

    if (speechEngine === 'whisper' && whisperRecorderRef.current) {
      setIsTranscribing(true);
      try {
        const res = await whisperRecorderRef.current.stopAndTranscribe(language);
        if (res.transcript) {
          setTranscript(res.transcript);
          const det = res.detected_language === 'hi' ? 'hi' : 'en';
          setDetectedInputLang(det);
          setWhisperMeta(
            `Offline ${res.engine} (${res.model}) · detected ${det === 'hi' ? 'हिंदी' : 'English'} · ${res.duration_sec}s`
          );
        } else {
          setSpeechError('No speech detected in audio. Try speaking closer to the mic or type below.');
        }
      } catch (err) {
        setSpeechError(err instanceof Error ? err.message : 'Local Whisper transcription failed.');
      } finally {
        setIsTranscribing(false);
        whisperRecorderRef.current = null;
      }
      return;
    }

    defaultSpeechAdapter.stop();
  }

  async function handleConfirmWorkflow() {
    if (!orchestration?.proposed_action) return;
    const action = orchestration.proposed_action;
    const isStockUpdate = action.workflowType === 'update_inventory';
    const parsedAmount = Number(editAmount || 0);
    if (!isStockUpdate && (!Number.isFinite(parsedAmount) || parsedAmount <= 0)) {
      setSpeechError('Please enter a valid amount greater than ₹0.');
      return;
    }

    setSpeechError(null);
    setIsSaving(true);
    try {
      const editableTxTypes = ['sale', 'credit_sale', 'purchase', 'expense', 'payment_received'];
      const editedPayload: ProposedAction = {
        ...action,
        workflowType: editableTxTypes.includes(action.workflowType) ? editType : action.workflowType,
        type: editType,
        amount: isStockUpdate ? Math.max(0, parsedAmount) : parsedAmount,
        customerName: editCustomer.trim() || action.customerName || null,
        description: editDescription.trim() || action.description,
        paymentStatus: editType === 'credit_sale' ? 'pending' : 'paid',
        dueDate: editDueDate.trim() || null,
        voiceTranscript: transcript.trim(),
        voiceLanguage: language,
      };

      let confirmedFinalMsg: string | undefined;
      let confirmedOps: string[] = [];
      let respLang: 'en' | 'hi' =
        action.responseLanguage ||
        orchestration.response_language ||
        (language === 'hi' ? 'hi' : 'en');

      if (orchestration.thread_id !== 'fallback') {
        const confirmRes = await confirmWorkflow(orchestration.workflow_id, editedPayload);
        confirmedFinalMsg = confirmRes.final_response;
        confirmedOps = confirmRes.executed_operations || [];
        if (confirmRes.response_language) {
          respLang = confirmRes.response_language;
        }
        await onWorkflowCommitted?.();
      } else {
        await onConfirmTransaction({
          type: editedPayload.type,
          amount: editedPayload.amount,
          customerName: editedPayload.customerName,
          customerId: editedPayload.customerId,
          productName: editedPayload.items?.[0]?.productName || null,
          productId: editedPayload.items?.[0]?.productId || null,
          quantity: editedPayload.quantity || 1,
          category: editedPayload.category || 'General',
          description: editedPayload.description,
          paymentStatus: editedPayload.paymentStatus || 'paid',
          dueDate: editedPayload.dueDate || null,
          voiceTranscript: transcript.trim(),
          voiceLanguage: language,
        });
      }

      const doneMsg =
        confirmedFinalMsg ||
        (respLang === 'hi'
          ? 'कार्यवाही सफलतापूर्वक पूरी और सेव हो गई है।'
          : 'Workflow executed and saved successfully.');

      if (ttsEnabled) {
        void speakResponse(doneMsg, respLang);
      }

      setOrchestration({
        ...orchestration,
        status: 'answered',
        response_language: respLang,
        final_response: doneMsg,
        proposed_action: null,
        metrics_used:
          confirmedOps.length > 0
            ? confirmedOps.map((op, i) => ({
                label: respLang === 'hi' ? `अपडेट ${i + 1}` : `Step ${i + 1}`,
                value: op,
              }))
            : orchestration.metrics_used,
      });
      setTranscript('');
    } catch (err) {
      setSpeechError(err instanceof Error ? err.message : 'Workflow execution failed.');
    } finally {
      setIsSaving(false);
    }
  }

  async function handleCancelWorkflow() {
    stopAudioPlayback();
    if (orchestration?.workflow_id && orchestration.thread_id !== 'fallback') {
      await rejectWorkflow(orchestration.workflow_id);
    }
    setOrchestration(null);
  }

  function handleReset() {
    stopAudioPlayback();
    defaultSpeechAdapter.stop();
    whisperRecorderRef.current?.cancel();
    audioMeterRef.current?.stop();
    setIsListening(false);
    setWaveformBars(Array(24).fill(0.16));
    setTranscript('');
    setDetectedInputLang(null);
    setOrchestration(null);
    setSpeechError(null);
    setWhisperMeta(null);
    setTtsNotice(null);
  }

  const whisperModelLabel = health?.whisper.model || 'small';
  const ttsReady = Boolean(health?.tts?.available);

  return (
    <div className="overflow-hidden rounded-2xl border border-slate-200/90 bg-white shadow-sm">
      {/* Dark Navy Voice Header */}
      <div className="bg-gradient-to-r from-[#0B162C] via-[#122240] to-[#172B50] px-5 py-4 text-white sm:px-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-500/20 px-2.5 py-0.5 text-[11px] font-semibold text-blue-200 ring-1 ring-blue-400/30">
                <Languages className="h-3 w-3" />
                Bilingual Voice OS (EN + हिंदी)
              </span>
              <span className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] font-medium text-slate-200">
                <Radio className="h-3 w-3 text-emerald-400" />
                STT: {speechEngine === 'whisper' ? `Whisper (${whisperModelLabel})` : 'Web Speech'}
              </span>
              <span className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] font-medium text-slate-200">
                <Volume2 className={`h-3 w-3 ${ttsReady ? 'text-emerald-400' : 'text-amber-400'}`} />
                TTS: {ttsReady ? 'Piper Local Ready' : 'Not Downloaded'}
              </span>
            </div>
            <h2 className="mt-1.5 text-base font-bold tracking-tight sm:text-lg">
              Speak in English or हिंदी — offline recognition, reasoning & voice reply
            </h2>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {/* TTS Enable / Disable Switch */}
            <button
              type="button"
              onClick={() => {
                if (ttsEnabled) stopAudioPlayback();
                setTtsEnabled(!ttsEnabled);
              }}
              title={ttsEnabled ? 'Disable spoken replies' : 'Enable spoken replies'}
              className={`inline-flex items-center gap-1 rounded-xl px-2.5 py-1.5 text-xs font-semibold transition-all ${
                ttsEnabled
                  ? 'bg-emerald-600/90 text-white'
                  : 'bg-white/10 text-slate-300'
              }`}
            >
              {ttsEnabled ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
              <span>{ttsEnabled ? 'Voice On' : 'Muted'}</span>
            </button>

            {/* English / हिंदी / Auto Selector */}
            <div className="flex rounded-xl bg-white/10 p-0.5">
              {LANGUAGE_OPTIONS.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => onLanguageChange(opt.id)}
                  className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition-all ${
                    language === opt.id
                      ? 'bg-blue-600 text-white shadow-sm'
                      : 'text-slate-300 hover:text-white'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Microphone + Live Audio Waveform */}
        <div className="mt-4 flex flex-col items-center gap-4 rounded-2xl bg-white/5 p-4 ring-1 ring-white/10 sm:flex-row">
          <div className="relative flex shrink-0 items-center justify-center">
            {isListening && (
              <span className="animate-pulse-ring absolute h-16 w-16 rounded-full bg-blue-500/40" />
            )}
            <button
              type="button"
              disabled={isTranscribing}
              onClick={isListening ? () => void stopListening() : () => void startListening()}
              aria-label={isListening ? 'Stop voice recording' : 'Start voice recording'}
              className={`relative flex h-14 w-14 items-center justify-center rounded-full font-semibold shadow-lg transition-all active:scale-95 disabled:opacity-60 ${
                isListening
                  ? 'bg-rose-500 text-white hover:bg-rose-600'
                  : 'bg-blue-600 text-white hover:bg-blue-500'
              }`}
            >
              {isTranscribing ? (
                <Loader2 className="h-6 w-6 animate-spin" />
              ) : isListening ? (
                <MicOff className="h-6 w-6" />
              ) : (
                <Mic className="h-6 w-6" />
              )}
            </button>
          </div>

          <div className="flex h-12 flex-1 items-center justify-center gap-1 px-2" aria-hidden="true">
            {waveformBars.map((bar, idx) => (
              <div
                key={idx}
                className={`w-1.5 rounded-full transition-all duration-100 ${
                  isListening ? 'bg-blue-400' : 'bg-slate-500/40'
                }`}
                style={{ height: `${Math.round(bar * 44)}px` }}
              />
            ))}
          </div>

          <div className="text-center sm:text-right">
            <div className="flex items-center justify-center gap-2 sm:justify-end">
              <button
                type="button"
                onClick={() => setSpeechEngine('whisper')}
                className={`rounded-md px-2 py-0.5 text-[10px] font-semibold ${
                  speechEngine === 'whisper' ? 'bg-emerald-600 text-white' : 'bg-white/10 text-slate-300'
                }`}
              >
                Offline Whisper
              </button>
              <button
                type="button"
                onClick={() => setSpeechEngine('browser')}
                className={`rounded-md px-2 py-0.5 text-[10px] font-semibold ${
                  speechEngine === 'browser' ? 'bg-blue-600 text-white' : 'bg-white/10 text-slate-300'
                }`}
              >
                Web Speech
              </button>
            </div>
            <p className="mt-1 text-xs font-semibold text-white">
              {isTranscribing
                ? 'Transcribing offline via faster-whisper...'
                : isListening
                  ? 'Tap mic to stop & transcribe'
                  : speechEngine === 'whisper'
                    ? 'Tap mic for Offline Whisper'
                    : isBrowserSpeechSupported
                      ? 'Tap mic for Browser Speech'
                      : 'Text Input Ready'}
            </p>
            <p className="mt-0.5 text-[11px] text-slate-300">
              {whisperMeta || `Mode: ${language === 'hi' ? 'हिंदी' : language === 'auto' ? 'Auto Detect' : 'English'}`}
            </p>
          </div>
        </div>
      </div>

      {/* Transcript & Bilingual Workflow Body */}
      <div className="space-y-4 p-5 sm:p-6">
        {speechError && (
          <div className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
            <span>{speechError}</span>
          </div>
        )}

        {ttsNotice && (
          <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <span>{ttsNotice}</span>
          </div>
        )}

        <div>
          <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
            <label
              htmlFor={compact ? 'voice-transcript-compact' : 'voice-transcript-main'}
              className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500"
            >
              <Edit3 className="h-3.5 w-3.5" />
              Recognised Transcript (Editable)
            </label>
            <div className="flex items-center gap-2">
              {detectedInputLang && (
                <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-[11px] font-semibold text-blue-700">
                  Input Detected: {detectedInputLang === 'hi' ? 'हिंदी (hi)' : 'English (en)'}
                </span>
              )}
              {transcript && (
                <button
                  type="button"
                  onClick={handleReset}
                  className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-800"
                >
                  <RotateCcw className="h-3 w-3" />
                  Clear
                </button>
              )}
            </div>
          </div>

          <div className="flex flex-col gap-2 sm:flex-row">
            <textarea
              id={compact ? 'voice-transcript-compact' : 'voice-transcript-main'}
              rows={2}
              value={transcript}
              onChange={(e) => setTranscript(e.target.value)}
              placeholder='Speak or type in English or हिंदी (e.g. "250 रुपये में दो किलो चावल की बिक्री दर्ज करो।")'
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-blue-500/20"
            />
            <button
              type="button"
              disabled={isProcessing || !transcript.trim()}
              onClick={() => void handleOrchestrate()}
              className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-[#0B162C] px-4 py-2.5 text-sm font-semibold text-white transition-all hover:bg-[#122240] disabled:opacity-50"
            >
              {isProcessing ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Processing...</span>
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4 text-blue-400" />
                  <span>Execute</span>
                </>
              )}
            </button>
          </div>
        </div>

        {/* Bilingual Test Samples */}
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Quick Tests:
          </span>
          {SAMPLE_PROMPTS.map((sample) => (
            <button
              key={sample.label}
              type="button"
              onClick={() => {
                setTranscript(sample.text);
                void handleOrchestrate(sample.text);
              }}
              className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 transition-colors hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700"
            >
              {sample.label}
            </button>
          ))}
        </div>

        {/* Orchestration Result & Audio Playback */}
        {orchestration && (
          <div className="space-y-3 rounded-2xl border border-blue-200 bg-blue-50/40 p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <Bot className="h-4 w-4 text-blue-700" />
                <span className="text-[11px] font-bold uppercase tracking-wider text-blue-900">
                  Agents:
                </span>
                {orchestration.active_agents.map((ag, idx) => (
                  <span
                    key={`${ag}-${idx}`}
                    className="rounded-lg bg-white px-2 py-0.5 text-[11px] font-semibold text-[#0B162C] ring-1 ring-blue-200"
                  >
                    {ag}
                  </span>
                ))}
              </div>

              <div className="flex items-center gap-2">
                {orchestration.response_language && (
                  <span className="rounded-full bg-white px-2.5 py-0.5 text-[10px] font-bold text-blue-700 ring-1 ring-blue-200">
                    Reply: {orchestration.response_language === 'hi' ? 'हिंदी' : 'English'}
                  </span>
                )}
                <button
                  type="button"
                  disabled={ttsLoading}
                  onClick={() =>
                    togglePlayPause(
                      orchestration.final_response,
                      orchestration.response_language || (language === 'hi' ? 'hi' : 'en')
                    )
                  }
                  className="inline-flex items-center gap-1 rounded-full bg-[#0B162C] px-3 py-1 text-[11px] font-semibold text-white hover:bg-[#122240] disabled:opacity-60"
                >
                  {ttsLoading ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : isPlayingAudio ? (
                    <Pause className="h-3 w-3" />
                  ) : (
                    <Play className="h-3 w-3" />
                  )}
                  <span>{isPlayingAudio ? 'Pause' : 'Play Reply'}</span>
                </button>
              </div>
            </div>

            {orchestration.status === 'answered' && (
              <div className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-800">
                <p>{orchestration.final_response}</p>
                {orchestration.metrics_used.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {orchestration.metrics_used.map((m) => (
                      <span
                        key={m.label}
                        className="rounded-lg bg-slate-50 px-2.5 py-1 text-xs font-semibold text-slate-700 ring-1 ring-slate-200"
                      >
                        {m.label}: <span className="text-blue-700">{m.value}</span>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}

            {orchestration.status === 'clarification_needed' && (
              <div className="space-y-3 rounded-xl border border-amber-300 bg-amber-50 p-4 text-xs text-amber-950">
                <div className="flex items-start gap-2">
                  <HelpCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                  <div>
                    <p className="font-bold">Input Required Before Execution</p>
                    <p className="mt-0.5">{orchestration.clarification_question || orchestration.final_response}</p>
                  </div>
                </div>
                {orchestration.disambiguation_options.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {orchestration.disambiguation_options.map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => void handleOrchestrate(transcript, opt.id)}
                        className="inline-flex items-center gap-2 rounded-xl border border-amber-300 bg-white px-3 py-2 text-xs font-semibold text-slate-900 hover:border-blue-500 hover:bg-blue-50"
                      >
                        <Users className="h-3.5 w-3.5 text-blue-600" />
                        <span>{opt.name}</span>
                        <span className="text-slate-500">({formatINR(opt.outstanding_balance)} due)</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {orchestration.status === 'awaiting_confirmation' && orchestration.proposed_action && (
              <div className="space-y-3">
                <p className="text-sm font-semibold text-slate-900">
                  {orchestration.final_response}
                </p>

                {orchestration.proposed_action.items &&
                  orchestration.proposed_action.items.length > 0 && (
                    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
                      <table className="w-full text-left text-xs">
                        <thead className="bg-slate-50 text-[10px] font-semibold uppercase text-slate-500">
                          <tr>
                            <th className="px-3 py-2">Matched Item</th>
                            <th className="px-3 py-2 text-right">Qty</th>
                            <th className="px-3 py-2 text-right">Unit Price/Cost</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {orchestration.proposed_action.items.map((it, idx) => (
                            <tr key={idx}>
                              <td className="px-3 py-2 font-semibold text-slate-900">
                                {it.productName}
                              </td>
                              <td className="px-3 py-2 text-right tabular-nums">
                                {it.quantity} {it.unit || ''}
                              </td>
                              <td className="px-3 py-2 text-right tabular-nums">
                                {formatINR(it.unitCost ?? it.unitPrice ?? 0)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <div>
                    <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                      Action Type
                    </label>
                    <select
                      value={editType}
                      onChange={(e) => setEditType(e.target.value as TransactionType)}
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-900"
                    >
                      <option value="sale">Cash / UPI Sale</option>
                      <option value="credit_sale">Credit Sale (Udhaar)</option>
                      <option value="purchase">Stock Purchase</option>
                      <option value="expense">Expense</option>
                      <option value="payment_received">Payment Received</option>
                    </select>
                  </div>

                  <div>
                    <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                      {orchestration.proposed_action.workflowType === 'update_inventory' ? 'Est. Value (₹)' : 'Amount (₹) *'}
                    </label>
                    <input
                      type="number"
                      min="0"
                      step="any"
                      value={editAmount}
                      onChange={(e) => setEditAmount(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-bold tabular-nums text-slate-900"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                      Customer / Party
                    </label>
                    <input
                      type="text"
                      value={editCustomer}
                      onChange={(e) => setEditCustomer(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                      Due Date
                    </label>
                    <input
                      type="date"
                      value={editDueDate}
                      onChange={(e) => setEditDueDate(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900"
                    />
                  </div>

                  <div className="sm:col-span-2 lg:col-span-4">
                    <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                      Summary
                    </label>
                    <input
                      type="text"
                      value={editDescription}
                      onChange={(e) => setEditDescription(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900"
                    />
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-end gap-2 border-t border-blue-200/70 pt-3">
                  <button
                    type="button"
                    onClick={() => void handleCancelWorkflow()}
                    className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Reject
                  </button>
                  <button
                    type="button"
                    disabled={isSaving}
                    onClick={() => void handleConfirmWorkflow()}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-blue-700 disabled:opacity-60"
                  >
                    {isSaving ? (
                      <>
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        <span>Saving...</span>
                      </>
                    ) : (
                      <>
                        <Check className="h-3.5 w-3.5" />
                        <span>Confirm & Execute</span>
                      </>
                    )}
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
