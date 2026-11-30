import { useState } from 'react';
import {
  BookOpen,
  FileText,
  Loader2,
  Search,
  Sparkles,
  Upload,
} from 'lucide-react';
import {
  ingestRagText,
  queryRagKnowledge,
  uploadRagFile,
} from '@/services/aiService';
import type { RagSource, SystemHealth } from '@/types/domain';

interface KnowledgeRagModuleProps {
  health: SystemHealth | null;
  onRefreshHealth: () => Promise<void>;
  onNotify: (type: 'success' | 'error' | 'info', title: string, message?: string) => void;
}

export function KnowledgeRagModule({
  health,
  onRefreshHealth,
  onNotify,
}: KnowledgeRagModuleProps) {
  const [query, setQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const [answer, setAnswer] = useState<string | null>(null);
  const [sources, setSources] = useState<RagSource[]>([]);
  const [embedEngine, setEmbedEngine] = useState<string | null>(null);

  const [docTitle, setDocTitle] = useState('');
  const [docContent, setDocContent] = useState('');
  const [ingesting, setIngesting] = useState(false);

  async function handleQuery(e?: React.FormEvent, overrideQ?: string) {
    e?.preventDefault();
    const q = (overrideQ ?? query).trim();
    if (!q) return;
    setSearching(true);
    try {
      const res = await queryRagKnowledge(q, 4);
      setAnswer(res.answer);
      setSources(res.sources);
      setEmbedEngine(res.embedding_engine);
    } catch (err) {
      onNotify('error', 'RAG Query Failed', err instanceof Error ? err.message : 'Error');
    } finally {
      setSearching(false);
    }
  }

  async function handleIngestText(e: React.FormEvent) {
    e.preventDefault();
    if (!docTitle.trim() || !docContent.trim()) return;
    setIngesting(true);
    try {
      const res = await ingestRagText(docTitle.trim(), docContent.trim());
      setDocTitle('');
      setDocContent('');
      await onRefreshHealth();
      onNotify(
        'success',
        'Document Indexed in FAISS',
        `Added ${res.chunks_indexed} chunks using ${res.embedding_engine}.`
      );
    } catch (err) {
      onNotify('error', 'Ingestion Failed', err instanceof Error ? err.message : 'Error');
    } finally {
      setIngesting(false);
    }
  }

  async function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setIngesting(true);
    try {
      const res = await uploadRagFile(file);
      await onRefreshHealth();
      onNotify(
        'success',
        'File Indexed Locally',
        `${res.title} split into ${res.chunks_indexed} semantic chunks in FAISS.`
      );
    } catch (err) {
      onNotify('error', 'File Upload Failed', err instanceof Error ? err.message : 'Error');
    } finally {
      setIngesting(false);
      e.target.value = '';
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-xl font-bold text-[#0B162C]">
            Offline FAISS Knowledge & RAG Retrieval
          </h2>
          <p className="text-xs text-slate-500">
            Vector DB: {health?.rag.vector_db || 'FAISS'} · {health?.rag.indexed_chunks || 0} chunks indexed · Embeddings: {health?.rag.embedding_engine || 'local'}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Semantic Search & Grounded Q&A */}
        <div className="lg:col-span-7 space-y-4 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <div className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-blue-600" />
            <h3 className="text-base font-bold text-[#0B162C]">Ask Business Knowledge Base</h3>
          </div>

          <form onSubmit={(e) => void handleQuery(e)} className="flex gap-2">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Ask about store credit policies, supplier contacts, products, or uploaded docs..."
                className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2.5 pl-9 pr-3 text-sm focus:border-blue-500 focus:bg-white focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={searching || !query.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#0B162C] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#122240] disabled:opacity-50"
            >
              {searching ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4 text-blue-400" />}
              <span>Retrieve</span>
            </button>
          </form>

          <div className="flex flex-wrap gap-1.5">
            {[
              'What is our credit limit policy?',
              'Who supplies mustard oil and dairy?',
              'Which customer runs a tiffin center?',
            ].map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => {
                  setQuery(q);
                  void handleQuery(undefined, q);
                }}
                className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:border-blue-300 hover:bg-blue-50"
              >
                {q}
              </button>
            ))}
          </div>

          {answer && (
            <div className="space-y-3 rounded-2xl border border-blue-200 bg-blue-50/40 p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-blue-800">
                  Grounded Answer
                </span>
                {embedEngine && (
                  <span className="font-mono text-[10px] text-slate-500">{embedEngine}</span>
                )}
              </div>
              <p className="text-sm leading-relaxed text-slate-900">{answer}</p>

              {sources.length > 0 && (
                <div className="space-y-2 border-t border-blue-200/70 pt-3">
                  <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                    Retrieved FAISS Source Chunks ({sources.length})
                  </p>
                  {sources.map((src, i) => (
                    <div
                      key={src.chunk_id}
                      className="rounded-xl border border-slate-200 bg-white p-3 text-xs"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-[#0B162C]">
                          [{i + 1}] {src.title} ({src.source_type})
                        </span>
                        <span className="font-mono text-[10px] text-blue-700">
                          score {src.score}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-600">{src.snippet}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Upload / Ingest Business Documents */}
        <div className="lg:col-span-5 space-y-4 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <div className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-blue-600" />
            <h3 className="text-base font-bold text-[#0B162C]">Ingest Business Documents</h3>
          </div>

          <label className="flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed border-slate-200 bg-slate-50 p-5 text-center transition-colors hover:border-blue-400 hover:bg-blue-50/40">
            <Upload className="h-6 w-6 text-blue-600" />
            <span className="mt-2 text-xs font-semibold text-slate-800">
              Upload PDF, TXT, MD, or CSV price list / policy
            </span>
            <span className="mt-0.5 text-[11px] text-slate-500">
              Extracted & embedded locally via Ollama + FAISS
            </span>
            <input
              type="file"
              accept=".txt,.md,.csv,.pdf"
              onChange={(e) => void handleFileUpload(e)}
              className="hidden"
            />
          </label>

          <form onSubmit={(e) => void handleIngestText(e)} className="space-y-3 border-t border-slate-100 pt-4">
            <p className="text-xs font-semibold text-slate-700">Or paste notes / policy text directly:</p>
            <input
              type="text"
              required
              placeholder="Document Title (e.g. Festival Discount Policy)"
              value={docTitle}
              onChange={(e) => setDocTitle(e.target.value)}
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
            />
            <textarea
              rows={4}
              required
              placeholder="Paste supplier terms, credit rules, or catalog notes..."
              value={docContent}
              onChange={(e) => setDocContent(e.target.value)}
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={ingesting}
              className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
            >
              {ingesting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
              <span>Index in Local FAISS</span>
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
