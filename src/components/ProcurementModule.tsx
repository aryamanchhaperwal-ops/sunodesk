import { useState } from 'react';
import {
  AlertTriangle,
  Bot,
  Check,
  Loader2,
  PackagePlus,
  Phone,
  Truck,
} from 'lucide-react';
import {
  confirmWorkflow,
  rejectWorkflow,
  triggerReplenishmentCheck,
} from '@/services/aiService';
import type { BusinessSnapshot, OrchestrationResult } from '@/types/domain';
import { formatINR, formatShortDate } from '@/utils/format';

interface ProcurementModuleProps {
  snapshot: BusinessSnapshot;
  onRefresh: () => Promise<void>;
  onNotify: (type: 'success' | 'error' | 'info', title: string, message?: string) => void;
}

export function ProcurementModule({
  snapshot,
  onRefresh,
  onNotify,
}: ProcurementModuleProps) {
  const [checking, setChecking] = useState(false);
  const [approving, setApproving] = useState(false);
  const [plan, setPlan] = useState<OrchestrationResult | null>(null);

  const suppliers = snapshot.suppliers || [];
  const purchases = snapshot.purchases || [];
  const lowStock = snapshot.products.filter(
    (p) => p.stock_quantity <= p.low_stock_threshold
  );

  async function handleRunReplenish() {
    setChecking(true);
    try {
      const res = await triggerReplenishmentCheck();
      setPlan(res);
    } catch (err) {
      onNotify('error', 'Replenishment Check Failed', err instanceof Error ? err.message : 'Error');
    } finally {
      setChecking(false);
    }
  }

  async function handleApprovePlan() {
    if (!plan?.proposed_action) return;
    setApproving(true);
    try {
      await confirmWorkflow(plan.workflow_id, plan.proposed_action);
      await onRefresh();
      onNotify(
        'success',
        'Replenishment Recorded',
        `Stock updated and purchase of ${formatINR(plan.proposed_action.amount)} saved to SQLite.`
      );
      setPlan(null);
    } catch (err) {
      onNotify('error', 'Purchase Failed', err instanceof Error ? err.message : 'Error');
    } finally {
      setApproving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-xl font-bold text-[#0B162C]">
            Procurement & Supplier Automation
          </h2>
          <p className="text-xs text-slate-500">
            Coordinated by InventoryAgent + ProcurementAgent · {lowStock.length} items below threshold
          </p>
        </div>

        <button
          type="button"
          disabled={checking}
          onClick={() => void handleRunReplenish()}
          className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white shadow-sm hover:bg-blue-700 disabled:opacity-60"
        >
          {checking ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <PackagePlus className="h-4 w-4" />
          )}
          <span>Run AI Replenishment Agent</span>
        </button>
      </div>

      {/* Suggested AI Replenishment Plan */}
      {plan && (
        <div className="rounded-2xl border border-blue-200 bg-blue-50/50 p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Bot className="h-4 w-4 text-blue-700" />
              <span className="text-xs font-bold text-[#0B162C]">
                {plan.active_agents.join(' → ')}
              </span>
            </div>
            <span className="rounded-full bg-[#0B162C] px-2.5 py-0.5 text-[10px] font-semibold uppercase text-blue-200">
              {plan.status.replace('_', ' ')}
            </span>
          </div>
          <p className="text-sm font-semibold text-slate-900">{plan.final_response}</p>

          {plan.proposed_action?.items && plan.proposed_action.items.length > 0 && (
            <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[10px] font-semibold uppercase text-slate-500">
                  <tr>
                    <th className="px-4 py-2.5">Product</th>
                    <th className="px-4 py-2.5 text-right">Current Stock</th>
                    <th className="px-4 py-2.5 text-right">Suggested Order</th>
                    <th className="px-4 py-2.5 text-right">Unit Cost</th>
                    <th className="px-4 py-2.5 text-right">Est. Cost</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {plan.proposed_action.items.map((it, idx) => (
                    <tr key={idx}>
                      <td className="px-4 py-2.5 font-semibold text-slate-900">{it.productName}</td>
                      <td className="px-4 py-2.5 text-right text-amber-700 tabular-nums">
                        {it.currentStock} {it.unit}
                      </td>
                      <td className="px-4 py-2.5 text-right font-bold tabular-nums text-blue-700">
                        +{it.quantity} {it.unit}
                      </td>
                      <td className="px-4 py-2.5 text-right tabular-nums">
                        {formatINR(it.unitCost ?? 0)}
                      </td>
                      <td className="px-4 py-2.5 text-right font-bold tabular-nums">
                        {formatINR(it.lineTotal ?? 0)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {plan.status === 'awaiting_confirmation' && (
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={async () => {
                  await rejectWorkflow(plan.workflow_id);
                  setPlan(null);
                }}
                className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-700"
              >
                Dismiss
              </button>
              <button
                type="button"
                disabled={approving}
                onClick={() => void handleApprovePlan()}
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
              >
                {approving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}
                <span>Approve & Restock ({formatINR(plan.proposed_action?.amount || 0)})</span>
              </button>
            </div>
          )}
        </div>
      )}

      {/* Low Stock Watchlist + Suppliers */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="lg:col-span-5 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-amber-500" />
            <h3 className="text-sm font-bold text-[#0B162C]">
              Items Needing Replenishment ({lowStock.length})
            </h3>
          </div>
          <div className="mt-3 divide-y divide-slate-100">
            {lowStock.length === 0 ? (
              <p className="py-6 text-center text-xs text-slate-500">All items well-stocked.</p>
            ) : (
              lowStock.map((p) => (
                <div key={p.id} className="flex items-center justify-between py-2.5 text-xs">
                  <div>
                    <p className="font-semibold text-slate-900">{p.name}</p>
                    <p className="text-slate-500">
                      Threshold: {p.low_stock_threshold} {p.unit} · Cost {formatINR(p.purchase_price)}
                    </p>
                  </div>
                  <span className="rounded-full bg-amber-100 px-2.5 py-0.5 font-bold tabular-nums text-amber-900">
                    {p.stock_quantity} {p.unit}
                  </span>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="lg:col-span-7 space-y-4">
          <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
            <h3 className="text-sm font-bold text-[#0B162C]">Wholesale Suppliers ({suppliers.length})</h3>
            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
              {suppliers.map((s) => (
                <div key={s.id} className="rounded-xl border border-slate-100 bg-slate-50 p-3.5">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-bold text-slate-900">{s.name}</p>
                      <p className="text-[11px] text-slate-500">{s.category}</p>
                    </div>
                    <Truck className="h-4 w-4 text-blue-600" />
                  </div>
                  <p className="mt-2 flex items-center gap-1 text-xs text-slate-600">
                    <Phone className="h-3 w-3" />
                    {s.phone}
                  </p>
                  <p className="mt-2 text-xs font-semibold text-slate-700">
                    Payable Balance:{' '}
                    <span className="tabular-nums text-[#0B162C]">
                      {formatINR(s.outstanding_balance)}
                    </span>
                  </p>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
            <h3 className="text-sm font-bold text-[#0B162C]">Purchase Orders History ({purchases.length})</h3>
            {purchases.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">
                No purchase orders recorded yet. Run the AI Replenishment Agent or speak a purchase command.
              </p>
            ) : (
              <div className="mt-3 divide-y divide-slate-100">
                {purchases.map((pur) => (
                  <div key={pur.id} className="flex items-center justify-between py-2.5 text-xs">
                    <div>
                      <p className="font-semibold text-slate-900">{pur.supplier_name}</p>
                      <p className="text-slate-500">
                        {formatShortDate(pur.created_at)} · {pur.notes || 'Stock purchase'}
                      </p>
                    </div>
                    <span className="font-bold tabular-nums text-[#0B162C]">
                      {formatINR(pur.total_amount)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
