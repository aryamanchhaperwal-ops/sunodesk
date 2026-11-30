import { useEffect, useState } from 'react';
import {
  Activity,
  Bot,
  Cpu,
  Database,
  Mic,
  RefreshCw,
  ShieldCheck,
  Wifi,
  WifiOff,
} from 'lucide-react';
import {
  fetchWorkflowOverview,
  runCloudSync,
  switchLocalModel,
} from '@/services/aiService';
import type { SystemHealth, WorkflowOverview } from '@/types/domain';
import { formatShortDate } from '@/utils/format';

interface AgentsWorkflowsModuleProps {
  health: SystemHealth | null;
  onRefreshHealth: () => Promise<void>;
  onNotify: (type: 'success' | 'error' | 'info', title: string, message?: string) => void;
}

export function AgentsWorkflowsModule({
  health,
  onRefreshHealth,
  onNotify,
}: AgentsWorkflowsModuleProps) {
  const [overview, setOverview] = useState<WorkflowOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);

  async function loadAll() {
    setLoading(true);
    try {
      const data = await fetchWorkflowOverview();
      setOverview(data);
      await onRefreshHealth();
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadAll();
  }, []);

  async function handleModelChange(model: string) {
    try {
      await switchLocalModel(model);
      await onRefreshHealth();
      onNotify('success', 'Local LLM Switched', `Active Ollama model set to ${model}.`);
    } catch (err) {
      onNotify('error', 'Model Switch Failed', err instanceof Error ? err.message : 'Error');
    }
  }

  async function handleSync() {
    setSyncing(true);
    try {
      const res = await runCloudSync();
      await loadAll();
      if (res.skipped) {
        onNotify('info', 'Offline-First Mode', res.reason || 'Changes remain safely queued in SQLite.');
      } else {
        onNotify('success', 'Cloud Sync Complete', `Synced ${res.synced} records (${res.failed} failed).`);
      }
    } catch (err) {
      onNotify('error', 'Sync Error', err instanceof Error ? err.message : 'Error');
    } finally {
      setSyncing(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-xl font-bold text-[#0B162C]">
            AI Agents, Workflows & Runtime Health
          </h2>
          <p className="text-xs text-slate-500">
            LangGraph execution traces, SQLite ACID audit records, and local model controls
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAll()}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>Refresh Telemetry</span>
        </button>
      </div>

      {/* Local Infrastructure Status Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">SQLite Primary DB</span>
            <Database className="h-4 w-4 text-emerald-600" />
          </div>
          <p className="mt-2 text-sm font-bold text-[#0B162C]">
            {health?.sqlite.ready ? 'Connected (WAL ACID)' : 'Browser Fallback'}
          </p>
          <p className="mt-1 truncate font-mono text-[11px] text-slate-400">
            {health?.sqlite.db_path || 'localStorage'}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Local Ollama LLM</span>
            <Cpu className={`h-4 w-4 ${health?.ollama.available ? 'text-blue-600' : 'text-amber-500'}`} />
          </div>
          <p className="mt-2 text-sm font-bold text-[#0B162C]">
            {health?.ollama.available ? health.ollama.active_model || 'Online' : 'Offline (Rule Fallback)'}
          </p>
          {health?.ollama.installed_models && health.ollama.installed_models.length > 0 && (
            <select
              value={health.ollama.active_model || ''}
              onChange={(e) => void handleModelChange(e.target.value)}
              className="mt-2 w-full rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 text-xs font-medium text-slate-700"
            >
              {health.ollama.installed_models.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Local Whisper STT</span>
            <Mic className={`h-4 w-4 ${health?.whisper.available ? 'text-emerald-600' : 'text-amber-500'}`} />
          </div>
          <p className="mt-2 text-sm font-bold text-[#0B162C]">
            {health?.whisper.available
              ? `Ready (${health.whisper.model})`
              : 'Unavailable Offline'}
          </p>
          <p className="mt-1 text-[11px] text-slate-500">
            {health?.whisper.engine || 'faster-whisper'} · TTS:{' '}
            {health?.tts?.available ? 'Piper EN+HI Ready' : 'Not Installed'}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Cloud Sync Queue</span>
            {health?.sync.online ? (
              <Wifi className="h-4 w-4 text-emerald-600" />
            ) : (
              <WifiOff className="h-4 w-4 text-amber-600" />
            )}
          </div>
          <p className="mt-2 text-sm font-bold text-[#0B162C]">
            {overview?.syncStats.pending ?? health?.sync.queue.pending ?? 0} pending ·{' '}
            {overview?.syncStats.synced ?? health?.sync.queue.synced ?? 0} synced
          </p>
          <button
            type="button"
            disabled={syncing}
            onClick={() => void handleSync()}
            className="mt-2 rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-200"
          >
            {syncing ? 'Syncing...' : 'Attempt Supabase Sync'}
          </button>
        </div>
      </div>

      {/* Workflow History & Agent Logs */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="xl:col-span-7 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
          <div className="mb-3 flex items-center gap-2">
            <Bot className="h-4 w-4 text-blue-600" />
            <h3 className="text-sm font-bold text-[#0B162C]">
              LangGraph Workflow History ({overview?.workflows.length || 0})
            </h3>
          </div>
          {!overview || overview.workflows.length === 0 ? (
            <p className="py-8 text-center text-xs text-slate-500">
              No workflows executed yet. Speak or run a command from the Voice Assistant.
            </p>
          ) : (
            <div className="divide-y divide-slate-100">
              {overview.workflows.map((wf) => (
                <div key={wf.id} className="py-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">“{wf.user_instruction}”</span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                        wf.status === 'completed' || wf.status === 'answered'
                          ? 'bg-emerald-100 text-emerald-700'
                          : wf.status === 'awaiting_confirmation'
                            ? 'bg-blue-100 text-blue-700'
                            : 'bg-amber-100 text-amber-800'
                      }`}
                    >
                      {wf.status}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-600">{wf.final_response}</p>
                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[10px] text-slate-500">
                    <span>{formatShortDate(wf.created_at)}</span>
                    {wf.active_agents.map((ag) => (
                      <span key={ag} className="rounded bg-slate-100 px-1.5 py-0.5 font-semibold text-slate-700">
                        {ag}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="xl:col-span-5 space-y-6">
          <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
            <div className="mb-3 flex items-center gap-2">
              <Activity className="h-4 w-4 text-blue-600" />
              <h3 className="text-sm font-bold text-[#0B162C]">Agent Step Execution Logs</h3>
            </div>
            <div className="max-h-64 space-y-2 overflow-y-auto">
              {(overview?.agentLogs || []).slice(0, 15).map((log, i) => (
                <div key={log.id || i} className="rounded-xl border border-slate-100 bg-slate-50 p-2.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-[#0B162C]">
                      {log.agent_name} · {log.step_name}
                    </span>
                    <span className="font-mono text-[10px] text-slate-500">{log.duration_ms}ms</span>
                  </div>
                  <p className="mt-1 text-slate-600">{log.output_summary}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
            <div className="mb-3 flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-600" />
              <h3 className="text-sm font-bold text-[#0B162C]">Transactional Audit Trail</h3>
            </div>
            <div className="max-h-64 space-y-2 overflow-y-auto">
              {(overview?.auditRecords || []).slice(0, 12).map((aud) => (
                <div key={aud.id} className="rounded-xl border border-slate-100 bg-slate-50 p-2.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-slate-900">
                      {aud.actor_agent} → {aud.action}
                    </span>
                    <span className="font-mono text-[10px] text-slate-400">{aud.entity_type}</span>
                  </div>
                  {aud.after_json && (
                    <p className="mt-1 truncate font-mono text-[10px] text-slate-500">
                      {aud.after_json}
                    </p>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
