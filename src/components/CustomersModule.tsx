import { useMemo, useState } from 'react';
import {
  CheckCircle2,
  Clock,
  Edit2,
  Phone,
  Plus,
  Search,
  UserCheck,
  X,
} from 'lucide-react';
import type { BusinessSnapshot, Customer, PaymentMethod } from '@/types/domain';
import { formatINR, formatShortDate } from '@/utils/format';

interface CustomersModuleProps {
  snapshot: BusinessSnapshot;
  onSaveCustomer: (payload: Partial<Customer> & { name: string; phone: string }) => Promise<void>;
  onMarkPaymentReceived: (paymentId: string, method: PaymentMethod) => Promise<void>;
}

export function CustomersModule({
  snapshot,
  onSaveCustomer,
  onMarkPaymentReceived,
}: CustomersModuleProps) {
  const [activeTab, setActiveTab] = useState<'ledger' | 'payments'>('ledger');
  const [search, setSearch] = useState('');
  const [selectedCustomer, setSelectedCustomer] = useState<Customer | null>(null);
  const [editingCustomer, setEditingCustomer] = useState<Partial<Customer> | null>(null);
  const [saving, setSaving] = useState(false);
  const [payingId, setPayingId] = useState<string | null>(null);
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>('upi');

  const filteredCustomers = useMemo(() => {
    const q = search.trim().toLowerCase();
    return snapshot.customers.filter(
      (c) =>
        !q ||
        c.name.toLowerCase().includes(q) ||
        (c.phone || '').toLowerCase().includes(q)
    );
  }, [snapshot.customers, search]);

  const totalPending = snapshot.customers.reduce(
    (s, c) => s + Number(c.outstanding_balance || 0),
    0
  );

  const selectedHistory = useMemo(() => {
    if (!selectedCustomer) return [];
    return snapshot.transactions.filter(
      (t) =>
        t.customer_id === selectedCustomer.id ||
        (t.customer_name || '').toLowerCase() === selectedCustomer.name.toLowerCase()
    );
  }, [selectedCustomer, snapshot.transactions]);

  async function handleSaveForm(e: React.FormEvent) {
    e.preventDefault();
    if (!editingCustomer?.name?.trim()) return;
    setSaving(true);
    try {
      await onSaveCustomer({
        id: editingCustomer.id,
        name: editingCustomer.name.trim(),
        phone: editingCustomer.phone?.trim() || '',
        email: editingCustomer.email || null,
        notes: editingCustomer.notes || null,
        next_due_date: editingCustomer.next_due_date || null,
      });
      setEditingCustomer(null);
    } finally {
      setSaving(false);
    }
  }

  async function handleSettlePayment(paymentId: string) {
    setPayingId(paymentId);
    try {
      await onMarkPaymentReceived(paymentId, paymentMethod);
    } finally {
      setPayingId(null);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-xl font-bold text-[#0B162C]">Customer Ledger & Udhaar Payments</h2>
          <p className="text-xs text-slate-500">
            {snapshot.customers.length} customers · Total Receivable:{' '}
            <span className="font-semibold text-amber-700">{formatINR(totalPending)}</span>
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex rounded-xl border border-slate-200 bg-white p-1">
            <button
              type="button"
              onClick={() => setActiveTab('ledger')}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                activeTab === 'ledger'
                  ? 'bg-[#0B162C] text-white'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Customer Profiles
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('payments')}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                activeTab === 'payments'
                  ? 'bg-[#0B162C] text-white'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Payment Tracker ({snapshot.payments.filter((p) => p.status !== 'received').length})
            </button>
          </div>

          <button
            type="button"
            onClick={() => setEditingCustomer({ name: '', phone: '', notes: '' })}
            className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700"
          >
            <Plus className="h-4 w-4" />
            <span>Add Customer</span>
          </button>
        </div>
      </div>

      {activeTab === 'ledger' ? (
        <>
          <div className="relative rounded-2xl border border-slate-200/80 bg-white p-3.5 shadow-xs">
            <Search className="pointer-events-none absolute left-6 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search customer by name or phone number..."
              className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-sm focus:border-blue-500 focus:bg-white focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {filteredCustomers.map((c) => (
              <div
                key={c.id}
                className="flex flex-col justify-between rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs transition-all hover:border-blue-200 hover:shadow-md"
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="text-base font-bold text-[#0B162C]">{c.name}</h3>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[9px] font-bold uppercase ${
                            c.is_demo
                              ? 'bg-slate-100 text-slate-500'
                              : 'bg-emerald-100 text-emerald-700'
                          }`}
                        >
                          {c.is_demo ? 'DEMO' : 'LIVE'}
                        </span>
                      </div>
                      <p className="mt-1 flex items-center gap-1.5 text-xs text-slate-500">
                        <Phone className="h-3.5 w-3.5" />
                        <span>{c.phone || 'No phone'}</span>
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setEditingCustomer(c)}
                      className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                      aria-label={`Edit ${c.name}`}
                    >
                      <Edit2 className="h-4 w-4" />
                    </button>
                  </div>

                  {c.notes && (
                    <p className="mt-3 line-clamp-2 text-xs text-slate-600">{c.notes}</p>
                  )}
                </div>

                <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3.5">
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      Pending Balance
                    </p>
                    <p
                      className={`text-lg font-bold tabular-nums ${
                        c.outstanding_balance > 0 ? 'text-amber-700' : 'text-emerald-600'
                      }`}
                    >
                      {formatINR(c.outstanding_balance)}
                    </p>
                    {c.next_due_date && c.outstanding_balance > 0 && (
                      <p className="flex items-center gap-1 text-[11px] text-slate-500">
                        <Clock className="h-3 w-3" />
                        Due {formatShortDate(c.next_due_date)}
                      </p>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={() => setSelectedCustomer(c)}
                    className="rounded-xl bg-slate-100 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-200"
                  >
                    View Ledger
                  </button>
                </div>
              </div>
            ))}
          </div>
        </>
      ) : (
        <div className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-xs">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 bg-slate-50/70 px-5 py-3">
            <p className="text-xs font-semibold text-slate-600">
              Select settlement method before marking a payment received:
            </p>
            <select
              value={paymentMethod}
              onChange={(e) => setPaymentMethod(e.target.value as PaymentMethod)}
              className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800"
            >
              <option value="upi">UPI (GPay / PhonePe)</option>
              <option value="cash">Cash</option>
              <option value="bank_transfer">Bank Transfer</option>
              <option value="card">Card</option>
            </select>
          </div>

          <div className="divide-y divide-slate-100">
            {snapshot.payments.map((pay) => (
              <div
                key={pay.id}
                className="flex flex-col justify-between gap-3 px-5 py-4 sm:flex-row sm:items-center"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-bold text-slate-900">{pay.customer_name}</span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold capitalize ${
                        pay.status === 'received'
                          ? 'bg-emerald-50 text-emerald-700'
                          : pay.status === 'overdue'
                            ? 'bg-rose-50 text-rose-700'
                            : 'bg-amber-50 text-amber-700'
                      }`}
                    >
                      {pay.status}
                    </span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[9px] font-bold uppercase ${
                        pay.is_demo
                          ? 'bg-slate-100 text-slate-500'
                          : 'bg-emerald-100 text-emerald-700'
                      }`}
                    >
                      {pay.is_demo ? 'DEMO' : 'LIVE'}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    {pay.notes || 'Credit balance'} ·{' '}
                    {pay.status === 'received'
                      ? `Paid on ${formatShortDate(pay.paid_at)} via ${pay.payment_method.toUpperCase()}`
                      : `Due ${formatShortDate(pay.due_date)}`}
                  </p>
                </div>

                <div className="flex items-center gap-4">
                  <span className="text-base font-bold tabular-nums text-[#0B162C]">
                    {formatINR(pay.amount)}
                  </span>
                  {pay.status !== 'received' ? (
                    <button
                      type="button"
                      disabled={payingId === pay.id}
                      onClick={() => void handleSettlePayment(pay.id)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      <span>{payingId === pay.id ? 'Updating...' : 'Mark Received'}</span>
                    </button>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-600">
                      <UserCheck className="h-4 w-4" />
                      Settled
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Customer Ledger Detail Modal */}
      {selectedCustomer && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-xs">
          <div className="max-h-[85vh] w-full max-w-xl overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
            <div className="flex items-start justify-between border-b border-slate-100 pb-4">
              <div>
                <h3 className="text-lg font-bold text-[#0B162C]">{selectedCustomer.name}</h3>
                <p className="text-xs text-slate-500">
                  {selectedCustomer.phone || 'No phone'} · Outstanding:{' '}
                  <strong className="text-amber-700">
                    {formatINR(selectedCustomer.outstanding_balance)}
                  </strong>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedCustomer(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-4 space-y-2.5">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Transaction History ({selectedHistory.length})
              </h4>
              {selectedHistory.length === 0 ? (
                <p className="rounded-xl border border-dashed border-slate-200 p-6 text-center text-xs text-slate-500">
                  No transactions linked to {selectedCustomer.name} yet.
                </p>
              ) : (
                selectedHistory.map((t) => (
                  <div
                    key={t.id}
                    className="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs"
                  >
                    <div>
                      <p className="font-semibold text-slate-900">{t.description}</p>
                      <p className="text-slate-500">
                        {formatShortDate(t.transaction_date)} · {t.type.replace('_', ' ')}
                      </p>
                    </div>
                    <span className="font-bold tabular-nums text-slate-900">
                      {formatINR(t.amount)}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Add/Edit Customer Modal */}
      {editingCustomer && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-xs">
          <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="text-base font-bold text-[#0B162C]">
                {editingCustomer.id ? 'Edit Customer' : 'Add New Customer'}
              </h3>
              <button
                type="button"
                onClick={() => setEditingCustomer(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleSaveForm} className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-600">
                  Full Name *
                </label>
                <input
                  type="text"
                  required
                  value={editingCustomer.name || ''}
                  onChange={(e) =>
                    setEditingCustomer({ ...editingCustomer, name: e.target.value })
                  }
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-600">
                  Phone Number
                </label>
                <input
                  type="text"
                  value={editingCustomer.phone || ''}
                  onChange={(e) =>
                    setEditingCustomer({ ...editingCustomer, phone: e.target.value })
                  }
                  placeholder="+91 98..."
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-600">Notes</label>
                <textarea
                  rows={2}
                  value={editingCustomer.notes || ''}
                  onChange={(e) =>
                    setEditingCustomer({ ...editingCustomer, notes: e.target.value })
                  }
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditingCustomer(null)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  {saving ? 'Saving...' : 'Save Customer'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
