import { useMemo, useState } from 'react';
import {
  ArrowDownRight,
  ArrowUpRight,
  Mic,
  Plus,
  Search,
  X,
} from 'lucide-react';
import type { RecordTransactionInput } from '@/services/dataService';
import type {
  BusinessSnapshot,
  PaymentStatus,
  TransactionType,
} from '@/types/domain';
import { formatINR, formatShortDate } from '@/utils/format';

interface TransactionsModuleProps {
  mode: 'sales' | 'expenses';
  snapshot: BusinessSnapshot;
  onRecordTransaction: (input: RecordTransactionInput) => Promise<void>;
}

export function TransactionsModule({
  mode,
  snapshot,
  onRecordTransaction,
}: TransactionsModuleProps) {
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | PaymentStatus>('all');
  const [typeFilter, setTypeFilter] = useState<'all' | TransactionType>('all');
  const [showModal, setShowModal] = useState(false);

  // Manual fallback form state
  const [txType, setTxType] = useState<TransactionType>(mode === 'sales' ? 'sale' : 'expense');
  const [amount, setAmount] = useState('');
  const [customerName, setCustomerName] = useState('');
  const [productName, setProductName] = useState('');
  const [quantity, setQuantity] = useState('1');
  const [category, setCategory] = useState(mode === 'sales' ? 'Retail Sale' : 'General Expense');
  const [description, setDescription] = useState('');
  const [dueDate, setDueDate] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const relevantTypes: TransactionType[] =
    mode === 'sales' ? ['sale', 'credit_sale', 'payment_received'] : ['expense', 'purchase'];

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return snapshot.transactions.filter((t) => {
      if (!relevantTypes.includes(t.type)) return false;
      if (typeFilter !== 'all' && t.type !== typeFilter) return false;
      if (statusFilter !== 'all' && t.payment_status !== statusFilter) return false;
      if (!q) return true;
      return (
        t.description.toLowerCase().includes(q) ||
        t.category.toLowerCase().includes(q) ||
        (t.customer_name || '').toLowerCase().includes(q) ||
        (t.product_name || '').toLowerCase().includes(q)
      );
    });
  }, [snapshot.transactions, mode, search, statusFilter, typeFilter]);

  const totalSum = filtered.reduce((sum, t) => sum + Number(t.amount || 0), 0);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const numAmount = Number(amount);
    if (!Number.isFinite(numAmount) || numAmount <= 0) {
      setFormError('Please enter a valid positive amount.');
      return;
    }
    if ((txType === 'credit_sale' || txType === 'payment_received') && !customerName.trim()) {
      setFormError('Customer name is required for credit sales and payment receipts.');
      return;
    }
    if (!description.trim()) {
      setFormError('Please provide a short description.');
      return;
    }

    setFormError(null);
    setSubmitting(true);
    try {
      await onRecordTransaction({
        type: txType,
        amount: numAmount,
        customerName: customerName.trim() || null,
        productName: productName.trim() || null,
        quantity: Math.max(1, Number(quantity) || 1),
        category: category.trim() || 'General',
        description: description.trim(),
        paymentStatus: txType === 'credit_sale' ? 'pending' : 'paid',
        dueDate: dueDate || null,
      });
      setShowModal(false);
      setAmount('');
      setCustomerName('');
      setProductName('');
      setQuantity('1');
      setDescription('');
      setDueDate('');
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Failed to save transaction.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-5">
      {/* Header & Summary */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-xl font-bold text-[#0B162C]">
            {mode === 'sales' ? 'Sales & Credit Ledger' : 'Expenses & Purchases'}
          </h2>
          <p className="text-xs text-slate-500">
            Showing {filtered.length} records · Total{' '}
            <span className="font-semibold text-slate-800">{formatINR(totalSum)}</span>
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            setTxType(mode === 'sales' ? 'sale' : 'expense');
            setCategory(mode === 'sales' ? 'Retail Sale' : 'General Expense');
            setFormError(null);
            setShowModal(true);
          }}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#0B162C] px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-[#122240]"
        >
          <Plus className="h-4 w-4" />
          <span>{mode === 'sales' ? 'Manual Sale Entry' : 'Manual Expense / Purchase'}</span>
        </button>
      </div>

      {/* Filters */}
      <div className="flex flex-col gap-3 rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by customer, product, description, or category..."
            className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-sm text-slate-900 focus:border-blue-500 focus:bg-white focus:outline-none"
          />
        </div>

        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value as 'all' | TransactionType)}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700 focus:border-blue-500 focus:outline-none"
        >
          <option value="all">All Types</option>
          {mode === 'sales' ? (
            <>
              <option value="sale">Cash / UPI Sale</option>
              <option value="credit_sale">Credit Sale (Udhaar)</option>
              <option value="payment_received">Payment Received</option>
            </>
          ) : (
            <>
              <option value="expense">Expense</option>
              <option value="purchase">Stock Purchase</option>
            </>
          )}
        </select>

        {mode === 'sales' && (
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as 'all' | PaymentStatus)}
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-700 focus:border-blue-500 focus:outline-none"
          >
            <option value="all">All Statuses</option>
            <option value="paid">Paid</option>
            <option value="pending">Pending</option>
            <option value="overdue">Overdue</option>
          </select>
        )}
      </div>

      {/* Table */}
      <div className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-xs">
        {filtered.length === 0 ? (
          <div className="p-12 text-center">
            <p className="text-sm font-semibold text-slate-700">No matching transactions found</p>
            <p className="mt-1 text-xs text-slate-500">
              Try adjusting your filters or record a transaction using the voice assistant.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-100 bg-slate-50/80 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3.5">Date</th>
                  <th className="px-5 py-3.5">Details</th>
                  <th className="px-5 py-3.5">Category</th>
                  <th className="px-5 py-3.5">Customer / Party</th>
                  <th className="px-5 py-3.5">Status</th>
                  <th className="px-5 py-3.5 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filtered.map((txn) => {
                  const isInflow = txn.type !== 'expense' && txn.type !== 'purchase';
                  return (
                    <tr key={txn.id} className="hover:bg-slate-50/60">
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-600">
                        {formatShortDate(txn.transaction_date)}
                      </td>
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-2">
                          <span
                            className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${
                              isInflow ? 'bg-blue-50 text-blue-600' : 'bg-rose-50 text-rose-600'
                            }`}
                          >
                            {isInflow ? (
                              <ArrowUpRight className="h-3.5 w-3.5" />
                            ) : (
                              <ArrowDownRight className="h-3.5 w-3.5" />
                            )}
                          </span>
                          <div>
                            <div className="flex items-center gap-1.5">
                              <span className="font-semibold text-slate-900">
                                {txn.description}
                              </span>
                              <span
                                className={`rounded px-1.5 py-0.5 text-[9px] font-bold uppercase ${
                                  txn.is_demo
                                    ? 'bg-slate-100 text-slate-500'
                                    : 'bg-emerald-100 text-emerald-700'
                                }`}
                              >
                                {txn.is_demo ? 'DEMO' : 'LIVE'}
                              </span>
                            </div>
                            {txn.voice_transcript && (
                              <p className="mt-0.5 flex items-center gap-1 text-[11px] text-blue-600">
                                <Mic className="h-3 w-3" />
                                <span className="truncate max-w-xs">
                                  “{txn.voice_transcript}”
                                </span>
                              </p>
                            )}
                          </div>
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs font-medium text-slate-600">
                        {txn.category}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-700">
                        {txn.customer_name || '—'}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3.5">
                        <span
                          className={`inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold capitalize ${
                            txn.payment_status === 'paid'
                              ? 'bg-emerald-50 text-emerald-700'
                              : txn.payment_status === 'overdue'
                                ? 'bg-rose-50 text-rose-700'
                                : 'bg-amber-50 text-amber-700'
                          }`}
                        >
                          {txn.payment_status}
                        </span>
                      </td>
                      <td
                        className={`whitespace-nowrap px-5 py-3.5 text-right font-bold tabular-nums ${
                          isInflow ? 'text-slate-900' : 'text-rose-600'
                        }`}
                      >
                        {formatINR(txn.amount)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Manual Entry Modal */}
      {showModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-xs">
          <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="text-base font-bold text-[#0B162C]">
                {mode === 'sales' ? 'Record Manual Sale' : 'Record Expense or Purchase'}
              </h3>
              <button
                type="button"
                onClick={() => setShowModal(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleSubmit} className="mt-4 space-y-3.5">
              {formError && (
                <p className="rounded-xl bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700">
                  {formError}
                </p>
              )}

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">Type</label>
                  <select
                    value={txType}
                    onChange={(e) => setTxType(e.target.value as TransactionType)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                  >
                    {mode === 'sales' ? (
                      <>
                        <option value="sale">Cash / UPI Sale</option>
                        <option value="credit_sale">Credit Sale (Udhaar)</option>
                        <option value="payment_received">Payment Received</option>
                      </>
                    ) : (
                      <>
                        <option value="expense">Expense</option>
                        <option value="purchase">Stock Purchase</option>
                      </>
                    )}
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Amount (₹) *
                  </label>
                  <input
                    type="number"
                    min="1"
                    step="any"
                    required
                    value={amount}
                    onChange={(e) => setAmount(e.target.value)}
                    placeholder="500"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm tabular-nums focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Customer Name
                  </label>
                  <input
                    type="text"
                    value={customerName}
                    onChange={(e) => setCustomerName(e.target.value)}
                    list="manual-cust-list"
                    placeholder="Optional for cash sales"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                  />
                  <datalist id="manual-cust-list">
                    {snapshot.customers.map((c) => (
                      <option key={c.id} value={c.name} />
                    ))}
                  </datalist>
                </div>

                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Category
                  </label>
                  <input
                    type="text"
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div className="col-span-2">
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Product (Sync Inventory)
                  </label>
                  <input
                    type="text"
                    value={productName}
                    onChange={(e) => setProductName(e.target.value)}
                    list="manual-prod-list"
                    placeholder="Optional"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                  />
                  <datalist id="manual-prod-list">
                    {snapshot.products.map((p) => (
                      <option key={p.id} value={p.name} />
                    ))}
                  </datalist>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">Qty</label>
                  <input
                    type="number"
                    min="1"
                    value={quantity}
                    onChange={(e) => setQuantity(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm tabular-nums focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </div>

              {txType === 'credit_sale' && (
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Payment Due Date
                  </label>
                  <input
                    type="date"
                    value={dueDate}
                    onChange={(e) => setDueDate(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                  />
                </div>
              )}

              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-600">
                  Description *
                </label>
                <input
                  type="text"
                  required
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Short note about items or expense"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowModal(false)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
                >
                  {submitting ? 'Saving...' : 'Save Transaction'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
