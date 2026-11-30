import { useEffect, useState } from 'react';
import { Bot, Loader2, Send, Sparkles, User, Volume2 } from 'lucide-react';
import { orchestrateInstruction, synthesizeLocalSpeech } from '@/services/aiService';
import type { AssistantMessage, BusinessSnapshot, VoiceLanguage } from '@/types/domain';
import { uid } from '@/utils/format';

interface AssistantPanelProps {
  snapshot: BusinessSnapshot;
  language: VoiceLanguage;
  pendingQuestion?: string | null;
  onClearPendingQuestion?: () => void;
}

const SUGGESTED_QUESTIONS = [
  'How much stock of rice is remaining?',
  'चावल का कितना स्टॉक बचा है?',
  'How much money do my customers owe me?',
  'मेरे ग्राहकों पर कितना पैसा बकाया है?',
  'How much did I earn today?',
];

export function AssistantPanel({
  snapshot,
  language,
  pendingQuestion,
  onClearPendingQuestion,
}: AssistantPanelProps) {
  const [messages, setMessages] = useState<AssistantMessage[]>([
    {
      id: 'welcome-msg',
      role: 'assistant',
      text: `Namaste! I am your SunoDesk AI Business Assistant for ${snapshot.business.name}. Ask me anything about today's earnings, pending customer udhaar, low-stock items, or monthly sales — all answers come directly from your stored records.`,
      timestamp: new Date().toISOString(),
    },
  ]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);

  async function sendQuestion(text: string) {
    const trimmed = text.trim();
    if (!trimmed || loading) return;

    const userMsg: AssistantMessage = {
      id: uid('msg'),
      role: 'user',
      text: trimmed,
      timestamp: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setLoading(true);

    try {
      const reply = await orchestrateInstruction(trimmed, language, snapshot);
      const assistantMsg: AssistantMessage = {
        id: uid('msg'),
        role: 'assistant',
        text: reply.final_response,
        timestamp: new Date().toISOString(),
        metricsUsed: reply.metrics_used,
        agents: reply.active_agents,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: uid('msg'),
          role: 'assistant',
          text:
            err instanceof Error
              ? `Could not answer query: ${err.message}`
              : 'Failed to query business records.',
          timestamp: new Date().toISOString(),
        },
      ]);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (pendingQuestion && pendingQuestion.trim()) {
      void sendQuestion(pendingQuestion);
      onClearPendingQuestion?.();
    }
  }, [pendingQuestion]);

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-slate-200/90 bg-white shadow-sm">
      <div className="flex items-center justify-between border-b border-slate-100 bg-slate-50/70 px-5 py-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#0B162C] text-blue-400">
            <Bot className="h-5 w-5" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-[#0B162C]">Conversational Business Assistant</h3>
            <p className="text-xs text-slate-500">
              Grounded strictly in live database records · Zero hallucinated numbers
            </p>
          </div>
        </div>
        <span className="inline-flex items-center gap-1 rounded-full bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700">
          <Sparkles className="h-3 w-3" />
          Data-Grounded
        </span>
      </div>

      {/* Messages */}
      <div className="flex-1 space-y-4 overflow-y-auto p-5" style={{ maxHeight: '420px' }}>
        {messages.map((m) => (
          <div
            key={m.id}
            className={`flex gap-3 ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            {m.role === 'assistant' && (
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#0B162C] text-blue-300">
                <Bot className="h-4 w-4" />
              </div>
            )}
            <div
              className={`max-w-[82%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                m.role === 'user'
                  ? 'bg-blue-600 text-white'
                  : 'border border-slate-200 bg-slate-50 text-slate-800'
              }`}
            >
              <p>{m.text}</p>
              {m.role === 'assistant' && m.id !== 'welcome-msg' && (
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      const hasHindi = /[\u0900-\u097f]/.test(m.text);
                      const blob = await synthesizeLocalSpeech(m.text, hasHindi ? 'hi' : 'en');
                      const url = URL.createObjectURL(blob);
                      const audio = new Audio(url);
                      audio.onended = () => URL.revokeObjectURL(url);
                      await audio.play();
                    } catch {
                      // Non-fatal
                    }
                  }}
                  className="mt-2 inline-flex items-center gap-1 rounded-lg bg-white px-2 py-1 text-[10px] font-semibold text-slate-600 ring-1 ring-slate-200 hover:text-blue-700"
                >
                  <Volume2 className="h-3 w-3" />
                  <span>Speak</span>
                </button>
              )}
              {m.metricsUsed && m.metricsUsed.length > 0 && (
                <div className="mt-2.5 flex flex-wrap gap-1.5 border-t border-slate-200/80 pt-2">
                  {m.metricsUsed.map((chip) => (
                    <span
                      key={chip.label}
                      className="rounded-lg bg-white px-2 py-1 text-[11px] font-semibold text-slate-700 ring-1 ring-slate-200"
                    >
                      {chip.label}: <span className="text-blue-700">{chip.value}</span>
                    </span>
                  ))}
                </div>
              )}
            </div>
            {m.role === 'user' && (
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-blue-100 text-blue-700">
                <User className="h-4 w-4" />
              </div>
            )}
          </div>
        ))}
        {loading && (
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
            <span>Querying business records...</span>
          </div>
        )}
      </div>

      {/* Quick Suggestions & Input */}
      <div className="border-t border-slate-100 bg-slate-50/50 p-4">
        <div className="mb-3 flex flex-wrap gap-1.5">
          {SUGGESTED_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => void sendQuestion(q)}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 transition-colors hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700"
            >
              {q}
            </button>
          ))}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sendQuestion(input);
          }}
          className="flex gap-2"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask in English, Hindi, or Hinglish (e.g., 'Aaj kitni kamai hui?')"
            className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-[#0B162C] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#122240] disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            <span className="hidden sm:inline">Ask</span>
          </button>
        </form>
      </div>
    </div>
  );
}
