import { useMemo, useState } from 'react';
import { AlertTriangle, Edit2, Plus, Search, Trash2, X } from 'lucide-react';
import type { BusinessSnapshot, Product } from '@/types/domain';
import { formatINR } from '@/utils/format';

interface InventoryModuleProps {
  snapshot: BusinessSnapshot;
  onSaveProduct: (
    payload: Partial<Product> & {
      name: string;
      category: string;
      unit: string;
      stock_quantity: number;
      low_stock_threshold: number;
      purchase_price: number;
      selling_price: number;
    }
  ) => Promise<void>;
  onDeleteProduct: (productId: string) => Promise<void>;
}

export function InventoryModule({
  snapshot,
  onSaveProduct,
  onDeleteProduct,
}: InventoryModuleProps) {
  const [search, setSearch] = useState('');
  const [onlyLowStock, setOnlyLowStock] = useState(false);
  const [editing, setEditing] = useState<Partial<Product> | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<Product | null>(null);
  const [saving, setSaving] = useState(false);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return snapshot.products.filter((p) => {
      if (onlyLowStock && p.stock_quantity > p.low_stock_threshold) return false;
      if (!q) return true;
      return (
        p.name.toLowerCase().includes(q) ||
        p.category.toLowerCase().includes(q) ||
        (p.sku || '').toLowerCase().includes(q)
      );
    });
  }, [snapshot.products, search, onlyLowStock]);

  const lowStockCount = snapshot.products.filter(
    (p) => p.stock_quantity <= p.low_stock_threshold
  ).length;

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!editing?.name?.trim()) return;
    setSaving(true);
    try {
      await onSaveProduct({
        id: editing.id,
        name: editing.name.trim(),
        sku: editing.sku || undefined,
        category: editing.category || 'General',
        unit: editing.unit || 'pcs',
        stock_quantity: Math.max(0, Number(editing.stock_quantity ?? 0)),
        low_stock_threshold: Math.max(0, Number(editing.low_stock_threshold ?? 5)),
        purchase_price: Math.max(0, Number(editing.purchase_price ?? 0)),
        selling_price: Math.max(0, Number(editing.selling_price ?? 0)),
      });
      setEditing(null);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-xl font-bold text-[#0B162C]">Inventory & Stock Control</h2>
          <p className="text-xs text-slate-500">
            {snapshot.products.length} products ·{' '}
            <span className={lowStockCount > 0 ? 'font-semibold text-amber-700' : 'text-emerald-600'}>
              {lowStockCount} low-stock alerts
            </span>
          </p>
        </div>

        <button
          type="button"
          onClick={() =>
            setEditing({
              name: '',
              category: 'Staples & Grains',
              unit: 'pcs',
              stock_quantity: 10,
              low_stock_threshold: 5,
              purchase_price: 0,
              selling_price: 0,
            })
          }
          className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-blue-700"
        >
          <Plus className="h-4 w-4" />
          <span>Add Product</span>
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
            placeholder="Search products by name, SKU, or category..."
            className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-sm focus:border-blue-500 focus:bg-white focus:outline-none"
          />
        </div>

        <button
          type="button"
          onClick={() => setOnlyLowStock(!onlyLowStock)}
          className={`inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2 text-xs font-semibold transition-colors ${
            onlyLowStock
              ? 'border-amber-300 bg-amber-50 text-amber-800'
              : 'border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100'
          }`}
        >
          <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
          <span>Low-Stock Only ({lowStockCount})</span>
        </button>
      </div>

      {/* Products Table */}
      <div className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-xs">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-100 bg-slate-50/80 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-5 py-3.5">Product</th>
                <th className="px-5 py-3.5">Category</th>
                <th className="px-5 py-3.5 text-right">Stock</th>
                <th className="px-5 py-3.5 text-right">Purchase Price</th>
                <th className="px-5 py-3.5 text-right">Selling Price</th>
                <th className="px-5 py-3.5 text-right">Margin</th>
                <th className="px-5 py-3.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.map((p) => {
                const isLow = p.stock_quantity <= p.low_stock_threshold;
                const margin = p.selling_price - p.purchase_price;
                return (
                  <tr key={p.id} className="hover:bg-slate-50/60">
                    <td className="px-5 py-3.5">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-slate-900">{p.name}</span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[9px] font-bold uppercase ${
                            p.is_demo
                              ? 'bg-slate-100 text-slate-500'
                              : 'bg-emerald-100 text-emerald-700'
                          }`}
                        >
                          {p.is_demo ? 'DEMO' : 'LIVE'}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-400">{p.sku || 'No SKU'}</p>
                    </td>
                    <td className="px-5 py-3.5 text-xs text-slate-600">{p.category}</td>
                    <td className="px-5 py-3.5 text-right">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold tabular-nums ${
                          isLow
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-emerald-50 text-emerald-700'
                        }`}
                      >
                        {isLow && <AlertTriangle className="h-3 w-3" />}
                        {p.stock_quantity} {p.unit}
                      </span>
                    </td>
                    <td className="px-5 py-3.5 text-right text-xs tabular-nums text-slate-600">
                      {formatINR(p.purchase_price)}
                    </td>
                    <td className="px-5 py-3.5 text-right font-semibold tabular-nums text-slate-900">
                      {formatINR(p.selling_price)}
                    </td>
                    <td className="px-5 py-3.5 text-right text-xs font-semibold tabular-nums text-emerald-600">
                      +{formatINR(margin)}
                    </td>
                    <td className="px-5 py-3.5 text-right">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => setEditing(p)}
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-blue-600"
                          aria-label={`Edit ${p.name}`}
                        >
                          <Edit2 className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDelete(p)}
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                          aria-label={`Delete ${p.name}`}
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Add/Edit Product Modal */}
      {editing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-xs">
          <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="text-base font-bold text-[#0B162C]">
                {editing.id ? 'Edit Product' : 'Add Product'}
              </h3>
              <button
                type="button"
                onClick={() => setEditing(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleSave} className="mt-4 space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div className="col-span-2">
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Product Name *
                  </label>
                  <input
                    type="text"
                    required
                    value={editing.name || ''}
                    onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Category
                  </label>
                  <input
                    type="text"
                    value={editing.category || ''}
                    onChange={(e) => setEditing({ ...editing, category: e.target.value })}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">Unit</label>
                  <input
                    type="text"
                    value={editing.unit || ''}
                    onChange={(e) => setEditing({ ...editing, unit: e.target.value })}
                    placeholder="pcs / kg / bags"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Stock Quantity
                  </label>
                  <input
                    type="number"
                    min="0"
                    value={editing.stock_quantity ?? 0}
                    onChange={(e) =>
                      setEditing({ ...editing, stock_quantity: Number(e.target.value) })
                    }
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm tabular-nums"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Low-Stock Alert Threshold
                  </label>
                  <input
                    type="number"
                    min="0"
                    value={editing.low_stock_threshold ?? 5}
                    onChange={(e) =>
                      setEditing({ ...editing, low_stock_threshold: Number(e.target.value) })
                    }
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm tabular-nums"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Purchase Price (₹)
                  </label>
                  <input
                    type="number"
                    min="0"
                    step="any"
                    value={editing.purchase_price ?? 0}
                    onChange={(e) =>
                      setEditing({ ...editing, purchase_price: Number(e.target.value) })
                    }
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm tabular-nums"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">
                    Selling Price (₹)
                  </label>
                  <input
                    type="number"
                    min="0"
                    step="any"
                    value={editing.selling_price ?? 0}
                    onChange={(e) =>
                      setEditing({ ...editing, selling_price: Number(e.target.value) })
                    }
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm tabular-nums"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditing(null)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
                >
                  {saving ? 'Saving...' : 'Save Product'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Confirmation Dialog */}
      {confirmDelete && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-xs">
          <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
            <h3 className="text-base font-bold text-slate-900">Delete Product?</h3>
            <p className="mt-2 text-xs text-slate-600">
              Are you sure you want to remove <strong>{confirmDelete.name}</strong> from inventory?
              Past transactions will remain intact.
            </p>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmDelete(null)}
                className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={async () => {
                  await onDeleteProduct(confirmDelete.id);
                  setConfirmDelete(null);
                }}
                className="rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-700"
              >
                Delete
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
