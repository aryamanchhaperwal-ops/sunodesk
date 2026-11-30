import { useMemo } from 'react';
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Boxes,
  Clock,
  IndianRupee,
  TrendingUp,
  Users,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { computeBusinessMetrics } from '../../shared/analyticsCore.mjs';
import { VoiceEnginePanel } from '@/components/VoiceEnginePanel';
import type { RecordTransactionInput } from '@/services/dataService';
import type {
  BusinessSnapshot,
  NavSection,
  Product,
  SystemHealth,
  VoiceLanguage,
} from '@/types/domain';
import { formatINR, formatTimeAgo } from '@/utils/format';

interface DashboardViewProps {
  snapshot: BusinessSnapshot;
  language: VoiceLanguage;
  onLanguageChange: (lang: VoiceLanguage) => void;
  onConfirmTransaction: (input: RecordTransactionInput) => Promise<void>;
  onWorkflowCommitted?: () => Promise<void>;
  health?: SystemHealth | null;
  whisperAvailable?: boolean;
  onRouteToAssistant: (question: string) => void;
  onNavigate: (section: NavSection) => void;
}

export function DashboardView({
  snapshot,
  language,
  onLanguageChange,
  onConfirmTransaction,
  onWorkflowCommitted,
  health,
  whisperAvailable,
  onRouteToAssistant,
  onNavigate,
}: DashboardViewProps) {
  const metrics = useMemo(() => computeBusinessMetrics(snapshot), [snapshot]);
  const recentTxns = snapshot.transactions.slice(0, 7);

  const kpiCards = [
    {
      label: 'Total Sales Today',
      value: formatINR(metrics.todaySales),
      sub: `7-day sales: ${formatINR(metrics.weekSales)}`,
      icon: IndianRupee,
      accent: 'bg-blue-50 text-blue-600 ring-blue-100',
      onClick: () => onNavigate('sales'),
    },
    {
      label: 'Total Expenses',
      value: formatINR(metrics.totalExpensesAll),
      sub: `Today's expense: ${formatINR(metrics.todayExpenses)}`,
      icon: ArrowDownRight,
      accent: 'bg-rose-50 text-rose-600 ring-rose-100',
      onClick: () => onNavigate('expenses'),
    },
    {
      label: 'Estimated Profit',
      value: formatINR(metrics.estimatedProfit),
      sub: `Sales minus expenses & purchases`,
      icon: TrendingUp,
      accent:
        metrics.estimatedProfit >= 0
          ? 'bg-emerald-50 text-emerald-600 ring-emerald-100'
          : 'bg-rose-50 text-rose-600 ring-rose-100',
      onClick: () => onNavigate('analytics'),
    },
    {
      label: 'Outstanding Payments',
      value: formatINR(metrics.totalOutstanding),
      sub: `${metrics.outstandingCustomers.length} customers pending`,
      icon: Users,
      accent: 'bg-amber-50 text-amber-600 ring-amber-100',
      onClick: () => onNavigate('customers'),
    },
  ];

  return (
    <div className="space-y-6">
      {/* Prominent Voice-First Command Bar */}
      <VoiceEnginePanel
        snapshot={snapshot}
        language={language}
        onLanguageChange={onLanguageChange}
        onConfirmTransaction={onConfirmTransaction}
        onWorkflowCommitted={onWorkflowCommitted}
        health={health}
        whisperAvailable={whisperAvailable}
        onRouteToAssistant={onRouteToAssistant}
        compact
      />

      {/* Primary KPI Grid */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpiCards.map((card) => {
          const Icon = card.icon;
          return (
            <button
              key={card.label}
              type="button"
              onClick={card.onClick}
              className="group rounded-2xl border border-slate-200/80 bg-white p-5 text-left shadow-xs transition-all hover:-translate-y-0.5 hover:border-blue-200 hover:shadow-md"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  {card.label}
                </span>
                <span
                  className={`flex h-9 w-9 items-center justify-center rounded-xl ring-1 ${card.accent}`}
                >
                  <Icon className="h-4 w-4" />
                </span>
              </div>
              <p className="mt-3 text-2xl font-bold tracking-tight tabular-nums text-[#0B162C]">
                {card.value}
              </p>
              <p className="mt-1 text-xs text-slate-500">{card.sub}</p>
            </button>
          );
        })}
      </div>

      {/* Inventory Summary + Low-Stock Alerts Strip */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="flex items-center justify-between rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Total Inventory Items
            </p>
            <p className="mt-2 text-2xl font-bold tabular-nums text-[#0B162C]">
              {metrics.totalProductsCount}{' '}
              <span className="text-sm font-medium text-slate-500">
                SKUs ({metrics.totalStockUnits} units)
              </span>
            </p>
          </div>
          <button
            type="button"
            onClick={() => onNavigate('inventory')}
            className="inline-flex items-center gap-1.5 rounded-xl bg-slate-100 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-200"
          >
            <Boxes className="h-4 w-4 text-blue-600" />
            Manage
          </button>
        </div>

        <div className="lg:col-span-2 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <AlertTriangle
                className={`h-4 w-4 ${
                  metrics.lowStockProducts.length > 0 ? 'text-amber-500' : 'text-emerald-500'
                }`}
              />
              <h3 className="text-sm font-bold text-[#0B162C]">
                Low-Stock Alerts ({metrics.lowStockProducts.length})
              </h3>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('inventory')}
              className="text-xs font-semibold text-blue-600 hover:text-blue-700"
            >
              Restock items →
            </button>
          </div>

          {metrics.lowStockProducts.length === 0 ? (
            <p className="mt-2 text-xs text-slate-500">
              All products are stocked above their alert thresholds.
            </p>
          ) : (
            <div className="mt-3 flex flex-wrap gap-2">
              {metrics.lowStockProducts.map((item: Product) => (
                <div
                  key={item.id}
                  className="inline-flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50/70 px-3 py-1.5 text-xs"
                >
                  <span className="font-semibold text-slate-900">{item.name}</span>
                  <span className="rounded-md bg-amber-200/70 px-1.5 py-0.5 font-semibold tabular-nums text-amber-950">
                    {item.stock_quantity} {item.unit} left
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Weekly Revenue Chart + Recent Transactions */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="xl:col-span-7 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs sm:p-6">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-base font-bold text-[#0B162C]">Weekly Revenue & Outflow</h3>
              <p className="text-xs text-slate-500">Last 7 days sales vs expenses & purchases</p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('analytics')}
              className="rounded-lg bg-slate-100 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-200"
            >
              Full Analytics
            </button>
          </div>

          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={metrics.weeklySeries} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                <XAxis
                  dataKey="day"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: '#64748B', fontSize: 12 }}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: '#64748B', fontSize: 12 }}
                  tickFormatter={(v) => `₹${v}`}
                />
                <Tooltip
                  formatter={(value: number) => formatINR(value)}
                  contentStyle={{
                    borderRadius: '12px',
                    border: '1px solid #E2E8F0',
                    boxShadow: '0 10px 25px rgba(15, 23, 42, 0.08)',
                    fontSize: '12px',
                  }}
                />
                <Bar dataKey="sales" name="Sales" fill="#2563EB" radius={[6, 6, 0, 0]} />
                <Bar dataKey="expenses" name="Expenses/Stock" fill="#94A3B8" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="xl:col-span-5 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs sm:p-6">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-base font-bold text-[#0B162C]">Recent Transactions</h3>
              <p className="text-xs text-slate-500">Real user records vs seeded demo entries</p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('sales')}
              className="text-xs font-semibold text-blue-600 hover:text-blue-700"
            >
              View all →
            </button>
          </div>

          {recentTxns.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-xs text-slate-500">
              No transactions yet. Speak or type a command above to record your first entry.
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {recentTxns.map((txn) => {
                const isInflow = txn.type === 'sale' || txn.type === 'credit_sale' || txn.type === 'payment_received';
                return (
                  <div key={txn.id} className="flex items-center justify-between gap-3 py-3">
                    <div className="flex min-w-0 items-center gap-3">
                      <div
                        className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${
                          isInflow ? 'bg-blue-50 text-blue-600' : 'bg-rose-50 text-rose-600'
                        }`}
                      >
                        {isInflow ? (
                          <ArrowUpRight className="h-4 w-4" />
                        ) : (
                          <ArrowDownRight className="h-4 w-4" />
                        )}
                      </div>
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <p className="truncate text-sm font-semibold text-slate-900">
                            {txn.description}
                          </p>
                          <span
                            className={`shrink-0 rounded px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wider ${
                              txn.is_demo
                                ? 'bg-slate-100 text-slate-500'
                                : 'bg-emerald-100 text-emerald-700'
                            }`}
                          >
                            {txn.is_demo ? 'DEMO' : 'LIVE'}
                          </span>
                        </div>
                        <div className="mt-0.5 flex items-center gap-2 text-[11px] text-slate-500">
                          <Clock className="h-3 w-3" />
                          <span>{formatTimeAgo(txn.transaction_date)}</span>
                          {txn.customer_name && <span>· {txn.customer_name}</span>}
                          {txn.payment_status !== 'paid' && (
                            <span className="rounded bg-amber-100 px-1.5 py-0.2 font-semibold text-amber-800">
                              {txn.payment_status}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                    <p
                      className={`shrink-0 text-sm font-bold tabular-nums ${
                        isInflow ? 'text-slate-900' : 'text-rose-600'
                      }`}
                    >
                      {isInflow ? '+' : '-'}
                      {formatINR(txn.amount)}
                    </p>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
