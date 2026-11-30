import { useState } from 'react';
import { Eye, FileText, Plus, Printer, Trash2, X } from 'lucide-react';
import type { CreateInvoiceInput } from '@/services/dataService';
import type { BusinessSnapshot, Invoice } from '@/types/domain';
import { formatINR, formatShortDate } from '@/utils/format';

interface InvoicesModuleProps {
  snapshot: BusinessSnapshot;
  onCreateInvoice: (input: CreateInvoiceInput) => Promise<void>;
}

interface DraftLineItem {
  productId: string;
  description: string;
  quantity: number;
  unitPrice: number;
}

export function InvoicesModule({ snapshot, onCreateInvoice }: InvoicesModuleProps) {
  const [previewInvoice, setPreviewInvoice] = useState<Invoice | null>(
    snapshot.invoices[0] || null
  );
  const [showCreate, setShowCreate] = useState(false);

  const [customerId, setCustomerId] = useState('');
  const [customerName, setCustomerName] = useState('');
  const [customerPhone, setCustomerPhone] = useState('');
  const [dueDate, setDueDate] = useState('');
  const [taxPercent, setTaxPercent] = useState('0');
  const [status, setStatus] = useState<'paid' | 'pending'>('pending');
  const [notes, setNotes] = useState('Thank you for your business!');
  const [items, setItems] = useState<DraftLineItem[]>([
    { productId: '', description: '', quantity: 1, unitPrice: 0 },
  ]);
  const [saving, setSaving] = useState(false);

  function handleSelectCustomer(id: string) {
    setCustomerId(id);
    const c = snapshot.customers.find((cust) => cust.id === id);
    if (c) {
      setCustomerName(c.name);
      setCustomerPhone(c.phone);
    }
  }

  function handleSelectProduct(idx: number, prodId: string) {
    const p = snapshot.products.find((pr) => pr.id === prodId);
    setItems((prev) =>
      prev.map((it, i) =>
        i === idx
          ? {
              ...it,
              productId: prodId,
              description: p ? p.name : it.description,
              unitPrice: p ? p.selling_price : it.unitPrice,
            }
          : it
      )
    );
  }

  const draftSubtotal = items.reduce(
    (s, it) => s + Number(it.quantity || 0) * Number(it.unitPrice || 0),
    0
  );
  const draftTax = (draftSubtotal * Number(taxPercent || 0)) / 100;
  const draftTotal = draftSubtotal + draftTax;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const validItems = items.filter(
      (it) => it.description.trim() && Number(it.quantity) > 0 && Number(it.unitPrice) >= 0
    );
    if (!customerName.trim() || validItems.length === 0) return;

    setSaving(true);
    try {
      await onCreateInvoice({
        customerId: customerId || null,
        customerName: customerName.trim(),
        customerPhone: customerPhone.trim(),
        dueDate: dueDate || null,
        taxPercent: Number(taxPercent || 0),
        status,
        notes,
        items: validItems.map((it) => ({
          productId: it.productId || null,
          description: it.description.trim(),
          quantity: Number(it.quantity),
          unitPrice: Number(it.unitPrice),
        })),
      });
      setShowCreate(false);
      setCustomerId('');
      setCustomerName('');
      setCustomerPhone('');
      setItems([{ productId: '', description: '', quantity: 1, unitPrice: 0 }]);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-xl font-bold text-[#0B162C]">Invoices & Billing</h2>
          <p className="text-xs text-slate-500">
            Generate GST/retail invoices with printable previews and automatic balance sync
          </p>
        </div>

        <button
          type="button"
          onClick={() => setShowCreate(true)}
          className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-blue-700"
        >
          <Plus className="h-4 w-4" />
          <span>Create Invoice</span>
        </button>
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* Invoice List */}
        <div className="xl:col-span-5 space-y-3">
          {snapshot.invoices.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
              No invoices created yet. Click &ldquo;Create Invoice&rdquo; to generate one.
            </div>
          ) : (
            snapshot.invoices.map((inv) => {
              const active = previewInvoice?.id === inv.id;
              return (
                <button
                  key={inv.id}
                  type="button"
                  onClick={() => setPreviewInvoice(inv)}
                  className={`flex w-full items-center justify-between rounded-2xl border p-4 text-left transition-all ${
                    active
                      ? 'border-blue-500 bg-blue-50/40 shadow-sm'
                      : 'border-slate-200/80 bg-white hover:border-blue-200'
                  }`}
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <FileText className="h-4 w-4 text-blue-600" />
                      <span className="font-mono text-xs font-bold text-[#0B162C]">
                        {inv.invoice_number}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold capitalize ${
                          inv.status === 'paid'
                            ? 'bg-emerald-100 text-emerald-700'
                            : inv.status === 'overdue'
                              ? 'bg-rose-100 text-rose-700'
                              : 'bg-amber-100 text-amber-700'
                        }`}
                      >
                        {inv.status}
                      </span>
                    </div>
                    <p className="mt-1 text-sm font-semibold text-slate-900">
                      {inv.customer_name}
                    </p>
                    <p className="text-[11px] text-slate-500">
                      Issued {formatShortDate(inv.issue_date)}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="text-base font-bold tabular-nums text-[#0B162C]">
                      {formatINR(inv.total_amount)}
                    </p>
                    <span className="inline-flex items-center gap-1 text-[11px] font-medium text-blue-600">
                      <Eye className="h-3 w-3" />
                      Preview
                    </span>
                  </div>
                </button>
              );
            })
          )}
        </div>

        {/* Printable Invoice Preview */}
        <div className="xl:col-span-7">
          {previewInvoice ? (
            <div className="rounded-2xl border border-slate-200/80 bg-white shadow-sm">
              <div className="flex items-center justify-between border-b border-slate-100 px-6 py-3.5">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Printable Invoice Preview
                </span>
                <button
                  type="button"
                  onClick={() => window.print()}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-[#0B162C] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[#122240]"
                >
                  <Printer className="h-3.5 w-3.5" />
                  <span>Print / Save PDF</span>
                </button>
              </div>

              <div id="printable-invoice" className="p-6 sm:p-8">
                <div className="flex flex-col justify-between gap-4 border-b border-slate-200 pb-6 sm:flex-row">
                  <div>
                    <h3 className="text-xl font-extrabold text-[#0B162C]">
                      {snapshot.business.name}
                    </h3>
                    <p className="mt-1 text-xs text-slate-500">
                      {snapshot.business.address || 'India'}
                    </p>
                    <p className="text-xs text-slate-500">
                      {snapshot.business.phone || ''}
                      {snapshot.business.gstin ? ` · GSTIN: ${snapshot.business.gstin}` : ''}
                    </p>
                  </div>
                  <div className="sm:text-right">
                    <span className="inline-block rounded-lg bg-[#0B162C] px-3 py-1 font-mono text-xs font-bold text-white">
                      {previewInvoice.invoice_number}
                    </span>
                    <p className="mt-2 text-xs text-slate-500">
                      Issue Date: <strong>{formatShortDate(previewInvoice.issue_date)}</strong>
                    </p>
                    {previewInvoice.due_date && (
                      <p className="text-xs text-slate-500">
                        Due Date: <strong>{formatShortDate(previewInvoice.due_date)}</strong>
                      </p>
                    )}
                  </div>
                </div>

                <div className="mt-5 flex flex-wrap justify-between gap-4">
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      Billed To
                    </p>
                    <p className="mt-0.5 text-sm font-bold text-slate-900">
                      {previewInvoice.customer_name}
                    </p>
                    {previewInvoice.customer_phone && (
                      <p className="text-xs text-slate-500">{previewInvoice.customer_phone}</p>
                    )}
                  </div>
                  <div className="text-right">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      Payment Status
                    </p>
                    <p className="mt-0.5 text-sm font-bold uppercase text-blue-700">
                      {previewInvoice.status}
                    </p>
                  </div>
                </div>

                <table className="mt-6 w-full text-left text-sm">
                  <thead className="border-y border-slate-200 bg-slate-50 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    <tr>
                      <th className="px-3 py-2.5">Item Description</th>
                      <th className="px-3 py-2.5 text-right">Qty</th>
                      <th className="px-3 py-2.5 text-right">Unit Price</th>
                      <th className="px-3 py-2.5 text-right">Total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {previewInvoice.items.map((it) => (
                      <tr key={it.id}>
                        <td className="px-3 py-2.5 font-medium text-slate-900">
                          {it.description}
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-slate-600">
                          {it.quantity}
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-slate-600">
                          {formatINR(it.unit_price)}
                        </td>
                        <td className="px-3 py-2.5 text-right font-semibold tabular-nums text-slate-900">
                          {formatINR(it.line_total)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                <div className="mt-6 flex flex-col items-end border-t border-slate-200 pt-4 text-sm">
                  <div className="w-full max-w-xs space-y-1.5">
                    <div className="flex justify-between text-slate-600">
                      <span>Subtotal</span>
                      <span className="tabular-nums">{formatINR(previewInvoice.subtotal)}</span>
                    </div>
                    <div className="flex justify-between text-slate-600">
                      <span>Tax / GST</span>
                      <span className="tabular-nums">{formatINR(previewInvoice.tax_amount)}</span>
                    </div>
                    <div className="flex justify-between border-t border-slate-200 pt-2 text-base font-extrabold text-[#0B162C]">
                      <span>Grand Total</span>
                      <span className="tabular-nums">{formatINR(previewInvoice.total_amount)}</span>
                    </div>
                  </div>
                </div>

                {previewInvoice.notes && (
                  <p className="mt-6 rounded-xl bg-slate-50 p-3 text-xs text-slate-600">
                    <strong>Note:</strong> {previewInvoice.notes}
                  </p>
                )}
              </div>
            </div>
          ) : (
            <div className="rounded-2xl border border-dashed border-slate-200 bg-white p-12 text-center text-xs text-slate-500">
              Select an invoice on the left to preview and print.
            </div>
          )}
        </div>
      </div>

      {/* Create Invoice Modal */}
      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-xs">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="text-base font-bold text-[#0B162C]">Create New Invoice</h3>
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleSubmit} className="mt-4 space-y-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Saved Customer
                  </label>
                  <select
                    value={customerId}
                    onChange={(e) => handleSelectCustomer(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  >
                    <option value="">Custom / Walk-in</option>
                    {snapshot.customers.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Customer Name *
                  </label>
                  <input
                    type="text"
                    required
                    value={customerName}
                    onChange={(e) => setCustomerName(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">Phone</label>
                  <input
                    type="text"
                    value={customerPhone}
                    onChange={(e) => setCustomerPhone(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Line Items
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      setItems((prev) => [
                        ...prev,
                        { productId: '', description: '', quantity: 1, unitPrice: 0 },
                      ])
                    }
                    className="text-xs font-semibold text-blue-600 hover:text-blue-700"
                  >
                    + Add Item
                  </button>
                </div>

                {items.map((it, idx) => (
                  <div
                    key={idx}
                    className="grid grid-cols-12 items-center gap-2 rounded-xl border border-slate-100 bg-slate-50 p-2.5"
                  >
                    <div className="col-span-12 sm:col-span-4">
                      <select
                        value={it.productId}
                        onChange={(e) => handleSelectProduct(idx, e.target.value)}
                        className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
                      >
                        <option value="">Custom Item</option>
                        {snapshot.products.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name} (₹{p.selling_price})
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="col-span-6 sm:col-span-4">
                      <input
                        type="text"
                        required
                        placeholder="Item description"
                        value={it.description}
                        onChange={(e) =>
                          setItems((prev) =>
                            prev.map((row, i) =>
                              i === idx ? { ...row, description: e.target.value } : row
                            )
                          )
                        }
                        className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
                      />
                    </div>
                    <div className="col-span-2 sm:col-span-1">
                      <input
                        type="number"
                        min="1"
                        value={it.quantity}
                        onChange={(e) =>
                          setItems((prev) =>
                            prev.map((row, i) =>
                              i === idx ? { ...row, quantity: Number(e.target.value) } : row
                            )
                          )
                        }
                        className="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs tabular-nums"
                      />
                    </div>
                    <div className="col-span-3 sm:col-span-2">
                      <input
                        type="number"
                        min="0"
                        step="any"
                        value={it.unitPrice}
                        onChange={(e) =>
                          setItems((prev) =>
                            prev.map((row, i) =>
                              i === idx ? { ...row, unitPrice: Number(e.target.value) } : row
                            )
                          )
                        }
                        className="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs tabular-nums"
                      />
                    </div>
                    <div className="col-span-1 text-right">
                      {items.length > 1 && (
                        <button
                          type="button"
                          onClick={() => setItems((prev) => prev.filter((_, i) => i !== idx))}
                          className="rounded p-1 text-slate-400 hover:text-rose-600"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Status
                  </label>
                  <select
                    value={status}
                    onChange={(e) => setStatus(e.target.value as 'paid' | 'pending')}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  >
                    <option value="pending">Pending (Credit)</option>
                    <option value="paid">Paid</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    GST / Tax (%)
                  </label>
                  <input
                    type="number"
                    min="0"
                    max="28"
                    value={taxPercent}
                    onChange={(e) => setTaxPercent(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm tabular-nums"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Due Date
                  </label>
                  <input
                    type="date"
                    value={dueDate}
                    onChange={(e) => setDueDate(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-600">Notes</label>
                <input
                  type="text"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                />
              </div>

              <div className="flex items-center justify-between border-t border-slate-100 pt-3">
                <p className="text-sm font-bold text-[#0B162C]">
                  Total: <span className="text-blue-600">{formatINR(draftTotal)}</span>
                </p>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setShowCreate(false)}
                    className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={saving}
                    className="rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
                  >
                    {saving ? 'Generating...' : 'Generate Invoice'}
                  </button>
                </div>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
