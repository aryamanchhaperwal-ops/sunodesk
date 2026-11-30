import { parseVoiceTranscriptDeterministic } from '../../shared/parserCore.mjs';
import { answerBusinessQueryDeterministic } from '../../shared/analyticsCore.mjs';
import type {
  BusinessSnapshot,
  OrchestrationResult,
  ParsedVoiceOperation,
  ProposedAction,
  RagSource,
  SystemHealth,
  VoiceLanguage,
  WorkflowOverview,
} from '@/types/domain';

export async function fetchSystemHealth(): Promise<SystemHealth | null> {
  try {
    const res = await fetch('/api/health');
    if (!res.ok) return null;
    const data = (await res.json()) as SystemHealth;
    if (data?.service?.startsWith('sunodesk-phase2')) {
      return data;
    }
  } catch {
    // Local Python AI backend offline
  }
  return null;
}

export async function fetchWorkflowOverview(): Promise<WorkflowOverview | null> {
  try {
    const res = await fetch('/api/workflows?limit=30');
    if (!res.ok) return null;
    return (await res.json()) as WorkflowOverview;
  } catch {
    return null;
  }
}

export async function orchestrateInstruction(
  instruction: string,
  language: VoiceLanguage,
  snapshot: BusinessSnapshot,
  selectedCustomerId?: string,
  whisperDetectedLang?: string
): Promise<OrchestrationResult> {
  try {
    const res = await fetch('/api/orchestrate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        instruction,
        language,
        selected_customer_id: selectedCustomerId || null,
        whisper_detected_lang: whisperDetectedLang || null,
      }),
    });
    if (res.ok) {
      return (await res.json()) as OrchestrationResult;
    }
  } catch {
    // Fall back to deterministic local JS parser if Python LangGraph backend is unreachable
  }

  const parsed = parseVoiceTranscriptDeterministic(instruction, {
    customers: snapshot.customers,
    products: snapshot.products,
  }) as ParsedVoiceOperation;

  if (parsed.intent === 'analytics_query') {
    const ans = answerBusinessQueryDeterministic(instruction, snapshot);
    return {
      workflow_id: `local-${Date.now()}`,
      thread_id: 'fallback',
      intent: 'financial_query',
      status: 'answered',
      final_response: ans.text,
      proposed_action: null,
      clarification_question: null,
      disambiguation_options: [],
      metrics_used: ans.metricsUsed,
      rag_sources: [],
      active_agents: ['SupervisorAgent', 'FinancialAgent'],
      agent_logs: [],
    };
  }

  if (parsed.intent === 'clarification_needed' || parsed.amount === null) {
    return {
      workflow_id: `local-${Date.now()}`,
      thread_id: 'fallback',
      intent: 'record_transaction',
      status: 'clarification_needed',
      final_response: parsed.clarificationQuestion || 'Please clarify the missing transaction details.',
      proposed_action: null,
      clarification_question: parsed.clarificationQuestion,
      disambiguation_options: [],
      metrics_used: [],
      rag_sources: [],
      active_agents: ['SupervisorAgent'],
      agent_logs: [],
    };
  }

  return {
    workflow_id: `local-${Date.now()}`,
    thread_id: 'fallback',
    intent: 'record_transaction',
    status: 'awaiting_confirmation',
    final_response: parsed.summaryEnglish,
    proposed_action: {
      workflowType: parsed.transactionType,
      type: parsed.transactionType,
      amount: parsed.amount,
      customerName: parsed.customerName,
      items: parsed.productName
        ? [{ productName: parsed.productName, quantity: parsed.quantity, unitPrice: parsed.amount / Math.max(1, parsed.quantity) }]
        : [],
      quantity: parsed.quantity,
      paymentStatus: parsed.paymentStatus,
      dueDate: parsed.dueDate,
      dueDateLabel: parsed.dueDateLabel,
      category: parsed.category,
      description: parsed.description,
      voiceTranscript: instruction,
      voiceLanguage: language,
    },
    clarification_question: null,
    disambiguation_options: [],
    metrics_used: [],
    rag_sources: [],
    active_agents: ['SupervisorAgent', 'SalesAgent'],
    agent_logs: [],
  };
}

export async function confirmWorkflow(
  workflowId: string,
  editedPayload?: ProposedAction
): Promise<{
  ok: boolean;
  workflow_id: string;
  final_response?: string;
  response_language?: 'en' | 'hi';
  executed_operations?: string[];
  invoice?: unknown;
  snapshot?: BusinessSnapshot;
}> {
  const res = await fetch(`/api/workflows/${encodeURIComponent(workflowId)}/confirm`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ edited_payload: editedPayload || null }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Workflow confirmation failed' }));
    throw new Error(err.detail || 'Workflow confirmation failed');
  }
  return (await res.json()) as {
    ok: boolean;
    workflow_id: string;
    final_response?: string;
    response_language?: 'en' | 'hi';
    executed_operations?: string[];
    invoice?: unknown;
    snapshot?: BusinessSnapshot;
  };
}

export async function rejectWorkflow(workflowId: string): Promise<void> {
  await fetch(`/api/workflows/${encodeURIComponent(workflowId)}/reject`, {
    method: 'POST',
  }).catch(() => undefined);
}

export async function triggerReplenishmentCheck(): Promise<OrchestrationResult> {
  const res = await fetch('/api/procurement/replenish', { method: 'POST' });
  if (!res.ok) {
    throw new Error('Could not reach Procurement Agent.');
  }
  return (await res.json()) as OrchestrationResult;
}

export async function queryRagKnowledge(
  query: string,
  topK = 4
): Promise<{ answer: string; sources: RagSource[]; embedding_engine: string; llm_used: boolean }> {
  const res = await fetch('/api/rag/query', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, top_k: topK }),
  });
  if (!res.ok) throw new Error('RAG query failed');
  return res.json();
}

export async function ingestRagText(
  title: string,
  content: string,
  sourceType = 'business_document'
): Promise<{ chunks_indexed: number; embedding_engine: string }> {
  const res = await fetch('/api/rag/ingest-text', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title, content, source_type: sourceType }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Ingest failed' }));
    throw new Error(err.detail || 'Document ingestion failed');
  }
  return res.json();
}

export async function uploadRagFile(
  file: File,
  title?: string
): Promise<{ title: string; chunks_indexed: number; embedding_engine: string }> {
  const fd = new FormData();
  fd.append('file', file);
  if (title) fd.append('title', title);
  const res = await fetch('/api/rag/upload', { method: 'POST', body: fd });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'File upload failed' }));
    throw new Error(err.detail || 'File upload failed');
  }
  return res.json();
}

export async function synthesizeLocalSpeech(
  text: string,
  language: 'en' | 'hi'
): Promise<Blob> {
  const res = await fetch('/api/tts/speak', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, language }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Local TTS synthesis failed.' }));
    throw new Error(err.detail || 'Local TTS synthesis failed.');
  }
  return res.blob();
}

export interface ModelsStatusPayload {
  whisper: {
    available: boolean;
    model: string;
    engine: string;
    models: Array<{
      id: string;
      repo: string;
      label: string;
      approx_mb: number;
      installed: boolean;
      size_mb: number;
      active: boolean;
    }>;
  };
  tts: {
    engine: string;
    available: boolean;
    voices: Record<
      string,
      { id: string; label: string; installed: boolean; size_mb: number; path: string; error?: string | null }
    >;
    indic_tts_evaluation: { selected: boolean; reason: string };
  };
  ollama: {
    available: boolean;
    active_model: string | null;
    installed_models: string[];
  };
  translation: {
    indictrans2_installed: boolean;
    reason: string;
    fallback_engine: string;
  };
  downloads: Record<
    string,
    { key: string; kind: string; model_id: string; status: string; progress: number; message: string }
  >;
}

export async function fetchModelsStatus(): Promise<ModelsStatusPayload | null> {
  try {
    const res = await fetch('/api/models/status');
    if (!res.ok) return null;
    return (await res.json()) as ModelsStatusPayload;
  } catch {
    return null;
  }
}

export async function downloadLocalModel(kind: 'tts' | 'whisper', modelId: string): Promise<void> {
  const res = await fetch('/api/models/download', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ kind, model_id: modelId }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Download failed' }));
    throw new Error(err.detail || 'Download failed');
  }
}

export async function selectWhisperModel(model: string): Promise<void> {
  const res = await fetch('/api/models/whisper/select', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Model switch failed' }));
    throw new Error(err.detail || 'Model switch failed');
  }
}

export async function switchLocalModel(model: string): Promise<SystemHealth['ollama']> {
  const res = await fetch('/api/llm/model', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model }),
  });
  if (!res.ok) throw new Error('Failed to switch Ollama model');
  return res.json();
}

export async function runCloudSync(): Promise<{
  synced: number;
  failed: number;
  skipped: boolean;
  reason?: string;
  message?: string;
}> {
  const res = await fetch('/api/sync/run', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({}),
  });
  if (!res.ok) throw new Error('Sync trigger failed');
  return res.json();
}

// Legacy compatibility helpers preserved from Phase 1
export async function parseVoiceCommand(
  transcript: string,
  language: VoiceLanguage,
  snapshot: BusinessSnapshot
): Promise<ParsedVoiceOperation> {
  try {
    const res = await fetch('/api/parse-voice', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        transcript,
        language,
        customers: snapshot.customers.map((c) => ({ name: c.name })),
        products: snapshot.products.map((p) => ({
          name: p.name,
          selling_price: p.selling_price,
          purchase_price: p.purchase_price,
        })),
      }),
    });

    if (res.ok) {
      const data = (await res.json()) as ParsedVoiceOperation;
      if (data && data.intent) return data;
    }
  } catch {
    // Fallback
  }
  return parseVoiceTranscriptDeterministic(transcript, {
    customers: snapshot.customers,
    products: snapshot.products,
  }) as ParsedVoiceOperation;
}

export async function askBusinessAssistant(
  question: string,
  language: VoiceLanguage,
  snapshot: BusinessSnapshot
): Promise<{
  text: string;
  metricsUsed: Array<{ label: string; value: string }>;
  engine: 'llm' | 'deterministic';
}> {
  try {
    const res = await fetch('/api/assistant', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, language, snapshot }),
    });
    if (res.ok) {
      const data = await res.json();
      if (data?.text) return data;
    }
  } catch {
    // Fallback
  }
  const local = answerBusinessQueryDeterministic(question, snapshot);
  return { ...local, engine: 'deterministic' };
}
