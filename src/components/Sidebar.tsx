import {
  BarChart3,
  BookOpen,
  Bot,
  Boxes,
  FileText,
  LayoutDashboard,
  Mic,
  PackagePlus,
  ReceiptIndianRupee,
  Settings,
  ShoppingBag,
  Users,
  X,
  Database,
  Sparkles,
} from 'lucide-react';
import type { StorageMode } from '@/services/dataService';
import type { NavSection } from '@/types/domain';

interface SidebarProps {
  activeSection: NavSection;
  onSelect: (section: NavSection) => void;
  businessName: string;
  mode: StorageMode;
  lowStockCount: number;
  pendingCount: number;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

const NAV_ITEMS: Array<{
  id: NavSection;
  label: string;
  icon: typeof LayoutDashboard;
  badgeKey?: 'lowStock' | 'pending';
}> = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'voice', label: 'Voice Assistant', icon: Mic },
  { id: 'sales', label: 'Sales', icon: ShoppingBag },
  { id: 'expenses', label: 'Expenses', icon: ReceiptIndianRupee },
  { id: 'customers', label: 'Customers', icon: Users, badgeKey: 'pending' },
  { id: 'inventory', label: 'Inventory', icon: Boxes, badgeKey: 'lowStock' },
  { id: 'procurement', label: 'Procurement', icon: PackagePlus },
  { id: 'invoices', label: 'Invoices', icon: FileText },
  { id: 'analytics', label: 'Analytics', icon: BarChart3 },
  { id: 'agents', label: 'AI Agents', icon: Bot },
  { id: 'knowledge', label: 'Knowledge RAG', icon: BookOpen },
  { id: 'settings', label: 'Settings', icon: Settings },
];

export function Sidebar({
  activeSection,
  onSelect,
  businessName,
  mode,
  lowStockCount,
  pendingCount,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const navContent = (
    <div className="flex h-full flex-col bg-[#0B162C] text-slate-100">
      {/* Brand */}
      <div className="flex items-center justify-between border-b border-white/10 px-5 py-5">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-blue-700 shadow-lg shadow-blue-950/50">
            <Mic className="h-5 w-5 text-white" />
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <span className="text-lg font-bold tracking-tight text-white">SunoDesk</span>
              <span className="rounded-md bg-blue-500/20 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-blue-300">
                AI
              </span>
            </div>
            <p className="max-w-[140px] truncate text-xs text-slate-400">{businessName}</p>
          </div>
        </div>
        <button
          type="button"
          onClick={onCloseMobile}
          className="rounded-lg p-1.5 text-slate-400 hover:bg-white/10 hover:text-white lg:hidden"
          aria-label="Close navigation menu"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* Prominent Voice Quick-Launch */}
      <div className="px-4 pt-4">
        <button
          type="button"
          onClick={() => {
            onSelect('voice');
            onCloseMobile();
          }}
          className="group flex w-full items-center justify-between rounded-xl bg-blue-600 px-3.5 py-2.5 text-left text-sm font-semibold text-white shadow-md shadow-blue-950/40 transition-all hover:bg-blue-500 active:scale-[0.99]"
        >
          <span className="flex items-center gap-2.5">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-white/15">
              <Mic className="h-4 w-4" />
            </span>
            <span>Speak Command</span>
          </span>
          <Sparkles className="h-4 w-4 text-blue-200 transition-transform group-hover:scale-110" />
        </button>
      </div>

      {/* Navigation Links */}
      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4" aria-label="Primary Navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const isActive = activeSection === item.id;
          const badgeValue =
            item.badgeKey === 'lowStock'
              ? lowStockCount
              : item.badgeKey === 'pending'
                ? pendingCount
                : 0;

          return (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                onSelect(item.id);
                onCloseMobile();
              }}
              className={`flex w-full items-center justify-between rounded-xl px-3.5 py-2.5 text-sm font-medium transition-all ${
                isActive
                  ? 'bg-white/10 text-white shadow-xs ring-1 ring-white/15'
                  : 'text-slate-300 hover:bg-white/5 hover:text-white'
              }`}
            >
              <span className="flex items-center gap-3">
                <Icon className={`h-4 w-4 ${isActive ? 'text-blue-400' : 'text-slate-400'}`} />
                <span>{item.label}</span>
              </span>
              {badgeValue > 0 && (
                <span
                  className={`rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums ${
                    item.badgeKey === 'lowStock'
                      ? 'bg-amber-500/20 text-amber-300'
                      : 'bg-blue-500/20 text-blue-300'
                  }`}
                >
                  {badgeValue}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Connection Status Footer */}
      <div className="border-t border-white/10 p-4">
        <div className="rounded-xl bg-[#122240] p-3 ring-1 ring-white/10">
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 text-blue-400" />
            <span className="text-xs font-semibold text-white">
              {mode === 'local-sqlite'
                ? 'Offline-First SQLite'
                : mode === 'supabase'
                  ? 'Supabase Connected'
                  : 'Demo Mode Active'}
            </span>
          </div>
          <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
            {mode === 'local-sqlite'
              ? 'Local SQLite + LangGraph + FAISS RAG + Whisper running locally.'
              : mode === 'supabase'
                ? 'Live PostgreSQL persistence with Row-Level Security.'
                : 'Persisted locally in browser storage. Start Python backend for SQLite & AI agents.'}
          </p>
        </div>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 lg:block">{navContent}</aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-950/60 backdrop-blur-xs"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-50 w-72 max-w-[85vw]">{navContent}</aside>
        </div>
      )}
    </>
  );
}
