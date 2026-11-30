import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  Loader2,
  Menu,
  Mic,
  RefreshCw,
  ShieldCheck,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { AgentsWorkflowsModule } from '@/components/AgentsWorkflowsModule';
import { AnalyticsModule } from '@/components/AnalyticsModule';
import { AssistantPanel } from '@/components/AssistantPanel';
import { CustomersModule } from '@/components/CustomersModule';
import { DashboardView } from '@/components/DashboardView';
import { InventoryModule } from '@/components/InventoryModule';
import { InvoicesModule } from '@/components/InvoicesModule';
import { KnowledgeRagModule } from '@/components/KnowledgeRagModule';
import { ProcurementModule } from '@/components/ProcurementModule';
import { SettingsModule } from '@/components/SettingsModule';
import { Sidebar } from '@/components/Sidebar';
import { ToastStack, type ToastItem } from '@/components/ToastBanner';
import { TransactionsModule } from '@/components/TransactionsModule';
import { VoiceEnginePanel } from '@/components/VoiceEnginePanel';
import { isSupabaseConfigured, supabase } from '@/lib/supabase';
import { fetchSystemHealth } from '@/services/aiService';
import {
  createInvoice,
  deleteProduct,
  loadDemoIntoSupabase,
  loadSnapshot,
  markPaymentReceived,
  recordTransaction,
  resetDemoSnapshot,
  resetLocalSqliteDemo,
  saveCustomer,
  saveProduct,
  updateBusinessProfile,
  type CreateInvoiceInput,
  type RecordTransactionInput,
  type StorageMode,
} from '@/services/dataService';
import type {
  Business,
  BusinessSnapshot,
  Customer,
  NavSection,
  PaymentMethod,
  Product,
  SystemHealth,
  VoiceLanguage,
} from '@/types/domain';
import { uid } from '@/utils/format';

const SECTION_TITLES: Record<NavSection, string> = {
  dashboard: 'Business Overview',
  voice: 'Voice Assistant & LangGraph OS',
  sales: 'Sales & Credit Ledger',
  expenses: 'Expenses & Purchases',
  customers: 'Customers & Payments',
  inventory: 'Inventory Management',
  procurement: 'Procurement & Suppliers',
  invoices: 'Invoices & Billing',
  analytics: 'Analytics & Insights',
  agents: 'AI Agents & Workflow History',
  knowledge: 'Offline FAISS Knowledge & RAG',
  settings: 'Settings & Connections',
};

export function App() {
  const [activeSection, setActiveSection] = useState<NavSection>('dashboard');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [language, setLanguage] = useState<VoiceLanguage>('auto');
  const [mode, setMode] = useState<StorageMode>('local-sqlite');
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [health, setHealth] = useState<SystemHealth | null>(null);

  const [snapshot, setSnapshot] = useState<BusinessSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [pendingAssistantQuestion, setPendingAssistantQuestion] = useState<string | null>(null);

  const notify = useCallback((type: ToastItem['type'], title: string, message?: string) => {
    const id = uid('toast');
    setToasts((prev) => [...prev, { id, type, title, message }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 5000);
  }, []);

  const refreshHealth = useCallback(async () => {
    const h = await fetchSystemHealth();
    setHealth(h);
    return h;
  }, []);

  const refreshData = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setLoadError(null);
      try {
        const h = await refreshHealth();
        if (h?.sqlite?.ready) {
          setMode('local-sqlite');
          const localSnap = await loadSnapshot('local-sqlite');
          setSnapshot(localSnap);
          setLoading(false);
          return;
        }

        if (isSupabaseConfigured && supabase) {
          const { data } = await supabase.auth.getSession();
          const sessionUser = data.session?.user;
          if (sessionUser) {
            setMode('supabase');
            setUserEmail(sessionUser.email || null);
            const dataSnapshot = await loadSnapshot('supabase', sessionUser.id);
            setSnapshot(dataSnapshot);
            setLoading(false);
            return;
          }
        }
        setMode('demo');
        setUserEmail(null);
        const demoSnapshot = await loadSnapshot('demo');
        setSnapshot(demoSnapshot);
      } catch (err) {
        if (!silent) {
          setLoadError(err instanceof Error ? err.message : 'Failed to load business data.');
        }
      } finally {
        setLoading(false);
      }
    },
    [refreshHealth]
  );

  useEffect(() => {
    void refreshData();
  }, [refreshData]);

  async function handleWorkflowCommitted() {
    await refreshData(true);
    notify(
      'success',
      'Workflow Committed',
      'Atomic SQLite update, inventory sync, ledger update, and audit log recorded.'
    );
  }

  async function handleConfirmTransaction(input: RecordTransactionInput) {
    if (!snapshot) return;
    const updated = await recordTransaction(mode, snapshot, input);
    setSnapshot(updated);
    await refreshHealth();
    notify(
      'success',
      'Transaction Recorded',
      `${input.type.replace('_', ' ').toUpperCase()} of ₹${input.amount.toLocaleString('en-IN')} saved to ${
        mode === 'local-sqlite'
          ? 'Local SQLite'
          : mode === 'supabase'
            ? 'Supabase PostgreSQL'
            : 'local database'
      }.`
    );
  }

  async function handleSaveCustomer(
    payload: Partial<Customer> & { name: string; phone: string }
  ) {
    if (!snapshot) return;
    try {
      const updated = await saveCustomer(mode, snapshot, payload);
      setSnapshot(updated);
      notify('success', 'Customer Saved', `${payload.name} updated in customer ledger.`);
    } catch (err) {
      notify('error', 'Customer Save Failed', err instanceof Error ? err.message : 'Error');
    }
  }

  async function handleMarkPaymentReceived(paymentId: string, method: PaymentMethod) {
    if (!snapshot) return;
    try {
      const updated = await markPaymentReceived(mode, snapshot, paymentId, method);
      setSnapshot(updated);
      notify('success', 'Payment Settled', `Marked received via ${method.toUpperCase()} and updated customer balance.`);
    } catch (err) {
      notify('error', 'Payment Update Failed', err instanceof Error ? err.message : 'Error');
    }
  }

  async function handleSaveProduct(
    payload: Partial<Product> & {
      name: string;
      category: string;
      unit: string;
      stock_quantity: number;
      low_stock_threshold: number;
      purchase_price: number;
      selling_price: number;
    }
  ) {
    if (!snapshot) return;
    try {
      const updated = await saveProduct(mode, snapshot, payload);
      setSnapshot(updated);
      notify('success', 'Inventory Updated', `${payload.name} saved.`);
    } catch (err) {
      notify('error', 'Product Save Failed', err instanceof Error ? err.message : 'Error');
    }
  }

  async function handleDeleteProduct(productId: string) {
    if (!snapshot) return;
    try {
      const updated = await deleteProduct(mode, snapshot, productId);
      setSnapshot(updated);
      notify('info', 'Product Removed', 'Item deleted from inventory.');
    } catch (err) {
      notify('error', 'Delete Failed', err instanceof Error ? err.message : 'Error');
    }
  }

  async function handleCreateInvoice(input: CreateInvoiceInput) {
    if (!snapshot) return;
    try {
      const updated = await createInvoice(mode, snapshot, input);
      setSnapshot(updated);
      notify('success', 'Invoice Generated', `Invoice for ${input.customerName} saved.`);
    } catch (err) {
      notify('error', 'Invoice Failed', err instanceof Error ? err.message : 'Error');
    }
  }

  async function handleUpdateBusiness(updates: Partial<Business>) {
    if (!snapshot) return;
    try {
      const updated = await updateBusinessProfile(mode, snapshot, updates);
      setSnapshot(updated);
      notify('success', 'Profile Saved', 'Business details updated.');
    } catch (err) {
      notify('error', 'Save Failed', err instanceof Error ? err.message : 'Error');
    }
  }

  async function handleResetDemo() {
    if (mode === 'local-sqlite') {
      const fresh = await resetLocalSqliteDemo();
      setSnapshot(fresh);
      await refreshHealth();
    } else {
      const fresh = resetDemoSnapshot();
      setSnapshot(fresh);
    }
    notify('info', 'Demo Data Reset', 'Restored Sharma Kirana & General Store dataset.');
  }

  async function handleSeedSupabaseDemo() {
    if (!snapshot || mode !== 'supabase') return;
    try {
      await loadDemoIntoSupabase(snapshot.business.id);
      await refreshData();
      notify('success', 'Demo Data Loaded', 'Sample Indian retail records added to your Supabase store.');
    } catch (err) {
      notify('error', 'Seed Failed', err instanceof Error ? err.message : 'Error');
    }
  }

  function handleRouteToAssistant(question: string) {
    setPendingAssistantQuestion(question);
    setActiveSection('voice');
  }

  if (loading) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center bg-[#F6F8FB] p-6">
        <Loader2 className="h-9 w-9 animate-spin text-blue-600" />
        <p className="mt-3 text-sm font-semibold text-slate-700">Loading SunoDesk Offline AI OS...</p>
      </div>
    );
  }

  if (loadError || !snapshot) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F6F8FB] p-6">
        <div className="max-w-md rounded-2xl border border-rose-200 bg-white p-6 text-center shadow-sm">
          <AlertCircle className="mx-auto h-8 w-8 text-rose-600" />
          <h1 className="mt-3 text-base font-bold text-slate-900">Unable to load SunoDesk</h1>
          <p className="mt-1 text-xs text-slate-600">{loadError || 'Unknown error'}</p>
          <button
            type="button"
            onClick={() => void refreshData()}
            className="mt-4 inline-flex items-center gap-1.5 rounded-xl bg-[#0B162C] px-4 py-2 text-xs font-semibold text-white"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Retry
          </button>
        </div>
      </div>
    );
  }

  const lowStockCount = snapshot.products.filter(
    (p) => p.stock_quantity <= p.low_stock_threshold
  ).length;
  const pendingPaymentsCount = snapshot.payments.filter((p) => p.status !== 'received').length;

  return (
    <div className="flex min-h-screen bg-[#F6F8FB] text-[#0B162C]">
      <Sidebar
        activeSection={activeSection}
        onSelect={setActiveSection}
        businessName={snapshot.business.name}
        mode={mode}
        lowStockCount={lowStockCount}
        pendingCount={pendingPaymentsCount}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Bar */}
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200/80 bg-white/90 px-4 py-3.5 backdrop-blur-md sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="rounded-xl border border-slate-200 p-2 text-slate-700 hover:bg-slate-50 lg:hidden"
              aria-label="Open menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div>
              <h1 className="text-base font-bold text-[#0B162C] sm:text-lg">
                {SECTION_TITLES[activeSection]}
              </h1>
              <p className="hidden text-xs text-slate-500 sm:block">
                {snapshot.business.name} · {snapshot.business.category}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {health && (
              <button
                type="button"
                onClick={() => setActiveSection('agents')}
                className={`hidden items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold md:inline-flex ${
                  health.sync.online
                    ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200'
                    : 'bg-amber-50 text-amber-800 ring-1 ring-amber-200'
                }`}
              >
                {health.sync.online ? (
                  <Wifi className="h-3.5 w-3.5" />
                ) : (
                  <WifiOff className="h-3.5 w-3.5" />
                )}
                <span>
                  {health.sync.online ? 'Online · Sync Ready' : 'Offline · Local SQLite'}
                  {health.ollama.active_model ? ` · ${health.ollama.active_model}` : ''}
                </span>
              </button>
            )}

            <button
              type="button"
              onClick={() => setActiveSection('settings')}
              className={`hidden items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold sm:inline-flex ${
                mode === 'local-sqlite'
                  ? 'bg-blue-50 text-blue-700 ring-1 ring-blue-200'
                  : mode === 'supabase'
                    ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200'
                    : 'bg-amber-50 text-amber-800 ring-1 ring-amber-200'
              }`}
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              <span>
                {mode === 'local-sqlite'
                  ? 'Local SQLite + LangGraph'
                  : mode === 'supabase'
                    ? `Live · ${userEmail || 'Supabase'}`
                    : 'Demo Mode · Local DB'}
              </span>
            </button>

            {activeSection !== 'voice' && (
              <button
                type="button"
                onClick={() => setActiveSection('voice')}
                className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition-all hover:bg-blue-700"
              >
                <Mic className="h-3.5 w-3.5" />
                <span>Voice Mode</span>
              </button>
            )}
          </div>
        </header>

        {/* Main Workspace */}
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6 lg:p-8">
          {activeSection === 'dashboard' && (
            <DashboardView
              snapshot={snapshot}
              language={language}
              onLanguageChange={setLanguage}
              onConfirmTransaction={handleConfirmTransaction}
              onWorkflowCommitted={handleWorkflowCommitted}
              health={health}
              whisperAvailable={Boolean(health?.whisper.available)}
              onRouteToAssistant={handleRouteToAssistant}
              onNavigate={setActiveSection}
            />
          )}

          {activeSection === 'voice' && (
            <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
              <div className="xl:col-span-7">
                <VoiceEnginePanel
                  snapshot={snapshot}
                  language={language}
                  onLanguageChange={setLanguage}
                  onConfirmTransaction={handleConfirmTransaction}
                  onWorkflowCommitted={handleWorkflowCommitted}
                  health={health}
                  whisperAvailable={Boolean(health?.whisper.available)}
                  onRouteToAssistant={(q) => setPendingAssistantQuestion(q)}
                />
              </div>
              <div className="xl:col-span-5">
                <AssistantPanel
                  snapshot={snapshot}
                  language={language}
                  pendingQuestion={pendingAssistantQuestion}
                  onClearPendingQuestion={() => setPendingAssistantQuestion(null)}
                />
              </div>
            </div>
          )}

          {activeSection === 'sales' && (
            <TransactionsModule
              mode="sales"
              snapshot={snapshot}
              onRecordTransaction={handleConfirmTransaction}
            />
          )}

          {activeSection === 'expenses' && (
            <TransactionsModule
              mode="expenses"
              snapshot={snapshot}
              onRecordTransaction={handleConfirmTransaction}
            />
          )}

          {activeSection === 'customers' && (
            <CustomersModule
              snapshot={snapshot}
              onSaveCustomer={handleSaveCustomer}
              onMarkPaymentReceived={handleMarkPaymentReceived}
            />
          )}

          {activeSection === 'inventory' && (
            <InventoryModule
              snapshot={snapshot}
              onSaveProduct={handleSaveProduct}
              onDeleteProduct={handleDeleteProduct}
            />
          )}

          {activeSection === 'procurement' && (
            <ProcurementModule
              snapshot={snapshot}
              onRefresh={refreshData}
              onNotify={notify}
            />
          )}

          {activeSection === 'invoices' && (
            <InvoicesModule snapshot={snapshot} onCreateInvoice={handleCreateInvoice} />
          )}

          {activeSection === 'analytics' && (
            <AnalyticsModule snapshot={snapshot} language={language} />
          )}

          {activeSection === 'agents' && (
            <AgentsWorkflowsModule
              health={health}
              onRefreshHealth={async () => {
                await refreshHealth();
              }}
              onNotify={notify}
            />
          )}

          {activeSection === 'knowledge' && (
            <KnowledgeRagModule
              health={health}
              onRefreshHealth={async () => {
                await refreshHealth();
              }}
              onNotify={notify}
            />
          )}

          {activeSection === 'settings' && (
            <SettingsModule
              snapshot={snapshot}
              mode={mode}
              userEmail={userEmail}
              language={language}
              onLanguageChange={setLanguage}
              onUpdateBusiness={handleUpdateBusiness}
              onResetDemo={() => void handleResetDemo()}
              onSeedSupabaseDemo={handleSeedSupabaseDemo}
              onAuthChanged={refreshData}
              onRefreshHealth={async () => {
                await refreshHealth();
              }}
              onNotify={notify}
            />
          )}
        </main>
      </div>

      <ToastStack
        toasts={toasts}
        onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))}
      />
    </div>
  );
}

export default App;
