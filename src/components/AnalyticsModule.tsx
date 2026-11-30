import { useMemo } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { computeBusinessMetrics } from '../../shared/analyticsCore.mjs';
import { AssistantPanel } from '@/components/AssistantPanel';
import type { BusinessSnapshot, VoiceLanguage } from '@/types/domain';
import { formatINR } from '@/utils/format';

interface AnalyticsModuleProps {
  snapshot: BusinessSnapshot;
  language: VoiceLanguage;
}

const PIE_COLORS = ['#2563EB', '#0B162C', '#10B981', '#F59E0B', '#64748B'];

export function AnalyticsModule({ snapshot, language }: AnalyticsModuleProps) {
  const metrics = useMemo(() => computeBusinessMetrics(snapshot), [snapshot]);

  const categoryBreakdown = useMemo(() => {
    const map = new Map<string, number>();
    for (const t of snapshot.transactions) {
      if (t.type === 'sale' || t.type === 'credit_sale') {
        map.set(t.category, (map.get(t.category) || 0) + Number(t.amount));
      }
    }
    return Array.from(map.entries()).map(([name, value]) => ({ name, value }));
  }, [snapshot.transactions]);

  const monthDiff = metrics.thisMonthSales - metrics.lastMonthSales;

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-[#0B162C]">Business Analytics & AI Insights</h2>
        <p className="text-xs text-slate-500">
          Real-time performance metrics and conversational analytics powered by stored records
        </p>
      </div>

      {/* Month Comparison Summary */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            This Month Sales
          </p>
          <p className="mt-2 text-2xl font-bold tabular-nums text-[#0B162C]">
            {formatINR(metrics.thisMonthSales)}
          </p>
        </div>
        <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Last Month Sales
          </p>
          <p className="mt-2 text-2xl font-bold tabular-nums text-[#0B162C]">
            {formatINR(metrics.lastMonthSales)}
          </p>
        </div>
        <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Month-over-Month Delta
          </p>
          <p
            className={`mt-2 text-2xl font-bold tabular-nums ${
              monthDiff >= 0 ? 'text-emerald-600' : 'text-rose-600'
            }`}
          >
            {monthDiff >= 0 ? '+' : '-'}
            {formatINR(Math.abs(monthDiff))}
          </p>
        </div>
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-7 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <h3 className="text-base font-bold text-[#0B162C]">7-Day Revenue Trend</h3>
          <p className="mb-4 text-xs text-slate-500">Daily sales vs expenses/purchases</p>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={metrics.weeklySeries}>
                <defs>
                  <linearGradient id="salesGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#2563EB" stopOpacity={0.28} />
                    <stop offset="95%" stopColor="#2563EB" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                <XAxis dataKey="day" axisLine={false} tickLine={false} tick={{ fontSize: 12 }} />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  tick={{ fontSize: 12 }}
                  tickFormatter={(v) => `₹${v}`}
                />
                <Tooltip formatter={(val: number) => formatINR(val)} />
                <Area
                  type="monotone"
                  dataKey="sales"
                  name="Sales"
                  stroke="#2563EB"
                  strokeWidth={2.5}
                  fill="url(#salesGrad)"
                />
                <Area
                  type="monotone"
                  dataKey="expenses"
                  name="Expenses"
                  stroke="#64748B"
                  strokeWidth={2}
                  fill="transparent"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="lg:col-span-5 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <h3 className="text-base font-bold text-[#0B162C]">Sales Mix by Category</h3>
          <p className="mb-4 text-xs text-slate-500">Distribution across cash, credit & wholesale</p>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={categoryBreakdown}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  innerRadius={52}
                  outerRadius={84}
                  paddingAngle={3}
                >
                  {categoryBreakdown.map((_, index) => (
                    <Cell key={index} fill={PIE_COLORS[index % PIE_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip formatter={(val: number) => formatINR(val)} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Embedded Grounded AI Assistant */}
      <AssistantPanel snapshot={snapshot} language={language} />
    </div>
  );
}
