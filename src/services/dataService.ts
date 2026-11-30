import { createDemoSnapshot } from '@/data/demoSeed';
import { isSupabaseConfigured, supabase } from '@/lib/supabase';
import type {
  Business,
  BusinessSnapshot,
  Customer,
  Invoice,
  InvoiceItem,
  PaymentMethod,
  PaymentRecord,
  PaymentStatus,
  Product,
  Transaction,
  TransactionType,
  VoiceLanguage,
} from '@/types/domain';
import { todayYmd, uid } from '@/utils/format';

const DEMO_STORAGE_KEY = 'sunodesk_demo_snapshot_v1';

export interface RecordTransactionInput {
  type: TransactionType;
  amount: number;
  customerName?: string | null;
  customerId?: string | null;
  productName?: string | null;
  productId?: string | null;
  quantity: number;
  category: string;
  description: string;
  paymentStatus: PaymentStatus;
  dueDate?: string | null;
  voiceTranscript?: string | null;
  voiceLanguage?: VoiceLanguage | null;
  paymentMethod?: PaymentMethod;
}

export interface CreateInvoiceInput {
  customerId?: string | null;
  customerName: string;
  customerPhone?: string;
  dueDate?: string | null;
  taxPercent: number;
  status: 'paid' | 'pending' | 'overdue' | 'draft';
  notes?: string;
  items: Array<{
    productId?: string | null;
    description: string;
    quantity: number;
    unitPrice: number;
  }>;
}

function readDemoStorage(): BusinessSnapshot {
  try {
    const raw = localStorage.getItem(DEMO_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as BusinessSnapshot;
      if (parsed?.business?.id && Array.isArray(parsed.transactions)) {
        return parsed;
      }
    }
  } catch {
    // Corrupted local cache — re-seed cleanly
  }
  const fresh = createDemoSnapshot();
  writeDemoStorage(fresh);
  return fresh;
}

function writeDemoStorage(snapshot: BusinessSnapshot): void {
  localStorage.setItem(DEMO_STORAGE_KEY, JSON.stringify(snapshot));
}

export function resetDemoSnapshot(): BusinessSnapshot {
  const fresh = createDemoSnapshot();
  writeDemoStorage(fresh);
  return fresh;
}

function findMatchingCustomer(customers: Customer[], name?: string | null, id?: string | null): Customer | undefined {
  if (id) {
    const byId = customers.find((c) => c.id === id);
    if (byId) return byId;
  }
  if (!name) return undefined;
  const target = name.trim().toLowerCase();
  return (
    customers.find((c) => c.name.toLowerCase() === target) ||
    customers.find((c) => c.name.toLowerCase().startsWith(target)) ||
    customers.find((c) => c.name.toLowerCase().split(/\s+/)[0] === target)
  );
}

function findMatchingProduct(products: Product[], name?: string | null, id?: string | null): Product | undefined {
  if (id) {
    const byId = products.find((p) => p.id === id);
    if (byId) return byId;
  }
  if (!name) return undefined;
  const target = name.trim().toLowerCase();
  return (
    products.find((p) => p.name.toLowerCase() === target) ||
    products.find((p) => p.name.toLowerCase().includes(target))
  );
}

export type StorageMode = 'local-sqlite' | 'demo' | 'supabase';

async function apiJson<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(options?.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: `Request failed (${res.status})` }));
    throw new Error(err.detail || err.error || `Request failed (${res.status})`);
  }
  return (await res.json()) as T;
}

export async function loadSnapshot(mode: StorageMode, userId?: string): Promise<BusinessSnapshot> {
  if (mode === 'local-sqlite') {
    return apiJson<BusinessSnapshot>('/api/snapshot');
  }
  if (mode === 'demo' || !isSupabaseConfigured || !supabase || !userId) {
    return readDemoStorage();
  }

  const { data: businesses, error: bizErr } = await supabase
    .from('businesses')
    .select('*')
    .eq('owner_id', userId)
    .order('created_at', { ascending: true })
    .limit(1);

  if (bizErr) throw new Error(bizErr.message);

  let business = businesses?.[0] as Business | undefined;
  if (!business) {
    const { data: inserted, error: insertErr } = await supabase
      .from('businesses')
      .insert({
        owner_id: userId,
        name: 'My SunoDesk Store',
        category: 'Retail & Kirana',
        currency: 'INR',
        is_demo: false,
      })
      .select()
      .single();
    if (insertErr || !inserted) throw new Error(insertErr?.message || 'Failed to initialize business');
    business = inserted as Business;
  }

  const businessId = business.id;

  const [custRes, prodRes, txnRes, invRes, payRes] = await Promise.all([
    supabase.from('customers').select('*').eq('business_id', businessId).order('name'),
    supabase.from('products').select('*').eq('business_id', businessId).order('name'),
    supabase.from('transactions').select('*').eq('business_id', businessId).order('transaction_date', { ascending: false }),
    supabase.from('invoices').select('*, invoice_items(*)').eq('business_id', businessId).order('created_at', { ascending: false }),
    supabase.from('payment_records').select('*').eq('business_id', businessId).order('created_at', { ascending: false }),
  ]);

  if (custRes.error) throw new Error(custRes.error.message);
  if (prodRes.error) throw new Error(prodRes.error.message);
  if (txnRes.error) throw new Error(txnRes.error.message);
  if (invRes.error) throw new Error(invRes.error.message);
  if (payRes.error) throw new Error(payRes.error.message);

  const customers = (custRes.data || []).map((c) => ({
    ...c,
    outstanding_balance: Number(c.outstanding_balance || 0),
  })) as Customer[];

  const products = (prodRes.data || []).map((p) => ({
    ...p,
    stock_quantity: Number(p.stock_quantity || 0),
    low_stock_threshold: Number(p.low_stock_threshold || 0),
    purchase_price: Number(p.purchase_price || 0),
    selling_price: Number(p.selling_price || 0),
  })) as Product[];

  const custById = new Map(customers.map((c) => [c.id, c.name]));
  const prodById = new Map(products.map((p) => [p.id, p.name]));

  const transactions = (txnRes.data || []).map((t) => ({
    ...t,
    amount: Number(t.amount),
    quantity: Number(t.quantity || 1),
    customer_name: t.customer_id ? custById.get(t.customer_id) || null : null,
    product_name: t.product_id ? prodById.get(t.product_id) || null : null,
  })) as Transaction[];

  const invoices = (invRes.data || []).map((inv) => ({
    ...inv,
    subtotal: Number(inv.subtotal),
    tax_amount: Number(inv.tax_amount),
    total_amount: Number(inv.total_amount),
    items: ((inv.invoice_items || []) as InvoiceItem[]).map((it) => ({
      ...it,
      quantity: Number(it.quantity),
      unit_price: Number(it.unit_price),
      line_total: Number(it.line_total),
    })),
  })) as Invoice[];

  const payments = (payRes.data || []).map((p) => ({
    ...p,
    amount: Number(p.amount),
  })) as PaymentRecord[];

  return { business, customers, products, transactions, invoices, payments };
}

export async function loadDemoIntoSupabase(businessId: string): Promise<void> {
  if (!supabase) throw new Error('Supabase is not configured.');
  const { error } = await supabase.rpc('seed_sunodesk_demo', {
    target_business_id: businessId,
  });
  if (error) {
    throw new Error(
      `Could not seed demo data in Supabase (${error.message}). Make sure supabase/seed_demo.sql has been executed.`
    );
  }
}

export async function resetLocalSqliteDemo(): Promise<BusinessSnapshot> {
  const res = await apiJson<{ snapshot: BusinessSnapshot }>('/api/demo/reset', { method: 'POST' });
  return res.snapshot;
}

export async function recordTransaction(
  mode: StorageMode,
  snapshot: BusinessSnapshot,
  input: RecordTransactionInput
): Promise<BusinessSnapshot> {
  if (!Number.isFinite(input.amount) || input.amount <= 0) {
    throw new Error('Transaction amount must be greater than ₹0.');
  }

  if (mode === 'local-sqlite') {
    const res = await apiJson<{ snapshot: BusinessSnapshot }>('/api/transactions', {
      method: 'POST',
      body: JSON.stringify(input),
    });
    return res.snapshot;
  }

  const nowIso = new Date().toISOString();
  const businessId = snapshot.business.id;

  if (mode === 'demo' || !supabase) {
    const next: BusinessSnapshot = structuredClone(snapshot);
    let customer = findMatchingCustomer(next.customers, input.customerName, input.customerId);

    if (!customer && input.customerName && input.customerName.trim()) {
      customer = {
        id: uid('cust'),
        business_id: businessId,
        name: input.customerName.trim(),
        phone: 'Not added',
        email: null,
        notes: 'Created automatically from transaction',
        outstanding_balance: 0,
        next_due_date: input.dueDate || null,
        is_demo: false,
        created_at: nowIso,
      };
      next.customers.unshift(customer);
    }

    const product = findMatchingProduct(next.products, input.productName, input.productId);
    if (product) {
      const qty = Math.max(1, Number(input.quantity || 1));
      if (input.type === 'sale' || input.type === 'credit_sale') {
        product.stock_quantity = Math.max(0, Number(product.stock_quantity) - qty);
      } else if (input.type === 'purchase') {
        product.stock_quantity = Number(product.stock_quantity) + qty;
      }
    }

    const txnId = uid('txn');
    const newTxn: Transaction = {
      id: txnId,
      business_id: businessId,
      customer_id: customer?.id || null,
      customer_name: customer?.name || input.customerName || null,
      product_id: product?.id || null,
      product_name: product?.name || input.productName || null,
      type: input.type,
      amount: Number(input.amount),
      quantity: Math.max(1, Number(input.quantity || 1)),
      category: input.category || 'General',
      description: input.description || 'Business transaction',
      payment_status: input.type === 'credit_sale' ? 'pending' : input.paymentStatus,
      due_date: input.dueDate || null,
      voice_transcript: input.voiceTranscript || null,
      voice_language: input.voiceLanguage || null,
      is_demo: false,
      transaction_date: nowIso,
      created_at: nowIso,
    };
    next.transactions.unshift(newTxn);

    if (input.type === 'credit_sale' && customer) {
      customer.outstanding_balance = Number(customer.outstanding_balance || 0) + Number(input.amount);
      if (input.dueDate) customer.next_due_date = input.dueDate;

      next.payments.unshift({
        id: uid('pay'),
        business_id: businessId,
        customer_id: customer.id,
        transaction_id: txnId,
        invoice_id: null,
        customer_name: customer.name,
        amount: Number(input.amount),
        status: 'pending',
        payment_method: input.paymentMethod || 'upi',
        due_date: input.dueDate || null,
        paid_at: null,
        notes: input.description,
        is_demo: false,
        created_at: nowIso,
      });
    } else if (input.type === 'payment_received' && customer) {
      let remaining = Number(input.amount);
      customer.outstanding_balance = Math.max(0, Number(customer.outstanding_balance || 0) - remaining);
      for (const pay of next.payments) {
        if (pay.customer_id === customer.id && pay.status !== 'received' && remaining > 0) {
          if (pay.amount <= remaining) {
            pay.status = 'received';
            pay.paid_at = nowIso;
            remaining -= pay.amount;
          }
        }
      }
      if (customer.outstanding_balance === 0) {
        customer.next_due_date = null;
      }
      next.payments.unshift({
        id: uid('pay'),
        business_id: businessId,
        customer_id: customer.id,
        transaction_id: txnId,
        invoice_id: null,
        customer_name: customer.name,
        amount: Number(input.amount),
        status: 'received',
        payment_method: input.paymentMethod || 'upi',
        due_date: null,
        paid_at: nowIso,
        notes: input.description || 'Payment received',
        is_demo: false,
        created_at: nowIso,
      });
    }

    writeDemoStorage(next);
    return next;
  }

  // Supabase PostgreSQL persistence path
  let customer = findMatchingCustomer(snapshot.customers, input.customerName, input.customerId);
  if (!customer && input.customerName && input.customerName.trim()) {
    const { data: createdCust, error: custErr } = await supabase
      .from('customers')
      .insert({
        business_id: businessId,
        name: input.customerName.trim(),
        phone: '',
        outstanding_balance: 0,
        next_due_date: input.dueDate || null,
        is_demo: false,
      })
      .select()
      .single();
    if (custErr || !createdCust) throw new Error(custErr?.message || 'Failed to create customer');
    customer = createdCust as Customer;
  }

  const product = findMatchingProduct(snapshot.products, input.productName, input.productId);
  if (product) {
    const qty = Math.max(1, Number(input.quantity || 1));
    const nextQty =
      input.type === 'sale' || input.type === 'credit_sale'
        ? Math.max(0, Number(product.stock_quantity) - qty)
        : input.type === 'purchase'
          ? Number(product.stock_quantity) + qty
          : Number(product.stock_quantity);

    if (nextQty !== Number(product.stock_quantity)) {
      const { error: prodErr } = await supabase
        .from('products')
        .update({ stock_quantity: nextQty })
        .eq('id', product.id);
      if (prodErr) throw new Error(prodErr.message);
    }
  }

  const { data: insertedTxn, error: txnErr } = await supabase
    .from('transactions')
    .insert({
      business_id: businessId,
      customer_id: customer?.id || null,
      product_id: product?.id || null,
      type: input.type,
      amount: Number(input.amount),
      quantity: Math.max(1, Number(input.quantity || 1)),
      category: input.category || 'General',
      description: input.description || 'Business transaction',
      payment_status: input.type === 'credit_sale' ? 'pending' : input.paymentStatus,
      due_date: input.dueDate || null,
      voice_transcript: input.voiceTranscript || null,
      voice_language: input.voiceLanguage || null,
      is_demo: false,
      transaction_date: nowIso,
    })
    .select()
    .single();

  if (txnErr || !insertedTxn) throw new Error(txnErr?.message || 'Failed to save transaction');

  if (input.type === 'credit_sale' && customer) {
    const newBal = Number(customer.outstanding_balance || 0) + Number(input.amount);
    const { error: balErr } = await supabase
      .from('customers')
      .update({
        outstanding_balance: newBal,
        next_due_date: input.dueDate || customer.next_due_date || null,
      })
      .eq('id', customer.id);
    if (balErr) throw new Error(balErr.message);

    const { error: payErr } = await supabase.from('payment_records').insert({
      business_id: businessId,
      customer_id: customer.id,
      transaction_id: insertedTxn.id,
      customer_name: customer.name,
      amount: Number(input.amount),
      status: 'pending',
      payment_method: input.paymentMethod || 'upi',
      due_date: input.dueDate || null,
      notes: input.description,
      is_demo: false,
    });
    if (payErr) throw new Error(payErr.message);
  } else if (input.type === 'payment_received' && customer) {
    const newBal = Math.max(0, Number(customer.outstanding_balance || 0) - Number(input.amount));
    const { error: balErr } = await supabase
      .from('customers')
      .update({
        outstanding_balance: newBal,
        next_due_date: newBal === 0 ? null : customer.next_due_date,
      })
      .eq('id', customer.id);
    if (balErr) throw new Error(balErr.message);

    const { error: payErr } = await supabase.from('payment_records').insert({
      business_id: businessId,
      customer_id: customer.id,
      transaction_id: insertedTxn.id,
      customer_name: customer.name,
      amount: Number(input.amount),
      status: 'received',
      payment_method: input.paymentMethod || 'upi',
      paid_at: nowIso,
      notes: input.description || 'Payment received',
      is_demo: false,
    });
    if (payErr) throw new Error(payErr.message);
  }

  return loadSnapshot('supabase', snapshot.business.owner_id);
}

export async function saveCustomer(
  mode: StorageMode,
  snapshot: BusinessSnapshot,
  payload: Partial<Customer> & { name: string; phone: string }
): Promise<BusinessSnapshot> {
  if (mode === 'local-sqlite') {
    const res = await apiJson<{ snapshot: BusinessSnapshot }>('/api/customers', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    return res.snapshot;
  }
  if (mode === 'demo' || !supabase) {
    const next = structuredClone(snapshot);
    if (payload.id) {
      const idx = next.customers.findIndex((c) => c.id === payload.id);
      if (idx >= 0) {
        next.customers[idx] = { ...next.customers[idx], ...payload };
      }
    } else {
      next.customers.unshift({
        id: uid('cust'),
        business_id: next.business.id,
        name: payload.name.trim(),
        phone: payload.phone.trim(),
        email: payload.email || null,
        notes: payload.notes || null,
        outstanding_balance: Number(payload.outstanding_balance || 0),
        next_due_date: payload.next_due_date || null,
        is_demo: false,
        created_at: new Date().toISOString(),
      });
    }
    writeDemoStorage(next);
    return next;
  }

  if (payload.id) {
    const { error } = await supabase
      .from('customers')
      .update({
        name: payload.name.trim(),
        phone: payload.phone.trim(),
        email: payload.email || null,
        notes: payload.notes || null,
        next_due_date: payload.next_due_date || null,
      })
      .eq('id', payload.id);
    if (error) throw new Error(error.message);
  } else {
    const { error } = await supabase.from('customers').insert({
      business_id: snapshot.business.id,
      name: payload.name.trim(),
      phone: payload.phone.trim(),
      email: payload.email || null,
      notes: payload.notes || null,
      outstanding_balance: Number(payload.outstanding_balance || 0),
      next_due_date: payload.next_due_date || null,
      is_demo: false,
    });
    if (error) throw new Error(error.message);
  }
  return loadSnapshot('supabase', snapshot.business.owner_id);
}

export async function saveProduct(
  mode: StorageMode,
  snapshot: BusinessSnapshot,
  payload: Partial<Product> & {
    name: string;
    category: string;
    unit: string;
    stock_quantity: number;
    low_stock_threshold: number;
    purchase_price: number;
    selling_price: number;
  }
): Promise<BusinessSnapshot> {
  if (mode === 'local-sqlite') {
    const res = await apiJson<{ snapshot: BusinessSnapshot }>('/api/products', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    return res.snapshot;
  }
  if (mode === 'demo' || !supabase) {
    const next = structuredClone(snapshot);
    if (payload.id) {
      const idx = next.products.findIndex((p) => p.id === payload.id);
      if (idx >= 0) {
        next.products[idx] = { ...next.products[idx], ...payload };
      }
    } else {
      next.products.unshift({
        id: uid('prod'),
        business_id: next.business.id,
        name: payload.name.trim(),
        sku: payload.sku || `SKU-${Math.floor(100 + Math.random() * 900)}`,
        category: payload.category,
        unit: payload.unit,
        stock_quantity: Number(payload.stock_quantity),
        low_stock_threshold: Number(payload.low_stock_threshold),
        purchase_price: Number(payload.purchase_price),
        selling_price: Number(payload.selling_price),
        is_demo: false,
        created_at: new Date().toISOString(),
      });
    }
    writeDemoStorage(next);
    return next;
  }

  if (payload.id) {
    const { error } = await supabase
      .from('products')
      .update({
        name: payload.name.trim(),
        sku: payload.sku || null,
        category: payload.category,
        unit: payload.unit,
        stock_quantity: Number(payload.stock_quantity),
        low_stock_threshold: Number(payload.low_stock_threshold),
        purchase_price: Number(payload.purchase_price),
        selling_price: Number(payload.selling_price),
      })
      .eq('id', payload.id);
    if (error) throw new Error(error.message);
  } else {
    const { error } = await supabase.from('products').insert({
      business_id: snapshot.business.id,
      name: payload.name.trim(),
      sku: payload.sku || null,
      category: payload.category,
      unit: payload.unit,
      stock_quantity: Number(payload.stock_quantity),
      low_stock_threshold: Number(payload.low_stock_threshold),
      purchase_price: Number(payload.purchase_price),
      selling_price: Number(payload.selling_price),
      is_demo: false,
    });
    if (error) throw new Error(error.message);
  }
  return loadSnapshot('supabase', snapshot.business.owner_id);
}

export async function deleteProduct(
  mode: StorageMode,
  snapshot: BusinessSnapshot,
  productId: string
): Promise<BusinessSnapshot> {
  if (mode === 'local-sqlite') {
    const res = await apiJson<{ snapshot: BusinessSnapshot }>(
      `/api/products/${encodeURIComponent(productId)}`,
      { method: 'DELETE' }
    );
    return res.snapshot;
  }
  if (mode === 'demo' || !supabase) {
    const next = structuredClone(snapshot);
    next.products = next.products.filter((p) => p.id !== productId);
    writeDemoStorage(next);
    return next;
  }
  const { error } = await supabase.from('products').delete().eq('id', productId);
  if (error) throw new Error(error.message);
  return loadSnapshot('supabase', snapshot.business.owner_id);
}

export async function createInvoice(
  mode: StorageMode,
  snapshot: BusinessSnapshot,
  input: CreateInvoiceInput
): Promise<BusinessSnapshot> {
  if (mode === 'local-sqlite') {
    const res = await apiJson<{ snapshot: BusinessSnapshot }>('/api/invoices', {
      method: 'POST',
      body: JSON.stringify(input),
    });
    return res.snapshot;
  }
  const subtotal = input.items.reduce((s, it) => s + Number(it.quantity) * Number(it.unitPrice), 0);
  const taxAmount = Number(((subtotal * Number(input.taxPercent || 0)) / 100).toFixed(2));
  const totalAmount = Number((subtotal + taxAmount).toFixed(2));
  const invoiceNumber = `SD-${new Date().getFullYear()}-${String(snapshot.invoices.length + 1001)}`;
  const nowIso = new Date().toISOString();

  if (mode === 'demo' || !supabase) {
    const next = structuredClone(snapshot);
    const invId = uid('inv');
    const invItems: InvoiceItem[] = input.items.map((it) => ({
      id: uid('item'),
      invoice_id: invId,
      product_id: it.productId || null,
      description: it.description,
      quantity: Number(it.quantity),
      unit_price: Number(it.unitPrice),
      line_total: Number((Number(it.quantity) * Number(it.unitPrice)).toFixed(2)),
    }));

    next.invoices.unshift({
      id: invId,
      business_id: next.business.id,
      customer_id: input.customerId || null,
      invoice_number: invoiceNumber,
      customer_name: input.customerName.trim(),
      customer_phone: input.customerPhone || null,
      issue_date: todayYmd(),
      due_date: input.dueDate || null,
      subtotal,
      tax_amount: taxAmount,
      total_amount: totalAmount,
      status: input.status,
      notes: input.notes || null,
      items: invItems,
      is_demo: false,
      created_at: nowIso,
    });

    // Deduct stock for linked products and record transaction
    for (const it of input.items) {
      if (it.productId) {
        const prod = next.products.find((p) => p.id === it.productId);
        if (prod) {
          prod.stock_quantity = Math.max(0, Number(prod.stock_quantity) - Number(it.quantity));
        }
      }
    }

    if (input.status !== 'draft') {
      const txnId = uid('txn');
      next.transactions.unshift({
        id: txnId,
        business_id: next.business.id,
        customer_id: input.customerId || null,
        customer_name: input.customerName.trim(),
        product_id: null,
        product_name: null,
        type: input.status === 'paid' ? 'sale' : 'credit_sale',
        amount: totalAmount,
        quantity: input.items.reduce((s, it) => s + Number(it.quantity), 0),
        category: input.status === 'paid' ? 'Invoice Sale' : 'Credit Invoice',
        description: `Invoice ${invoiceNumber} — ${input.customerName.trim()}`,
        payment_status: input.status === 'paid' ? 'paid' : input.status,
        due_date: input.dueDate || null,
        voice_transcript: null,
        voice_language: null,
        is_demo: false,
        transaction_date: nowIso,
        created_at: nowIso,
      });

      if (input.status !== 'paid') {
        const cust = findMatchingCustomer(next.customers, input.customerName, input.customerId);
        if (cust) {
          cust.outstanding_balance = Number(cust.outstanding_balance || 0) + totalAmount;
          if (input.dueDate) cust.next_due_date = input.dueDate;
        }
        next.payments.unshift({
          id: uid('pay'),
          business_id: next.business.id,
          customer_id: cust?.id || input.customerId || null,
          transaction_id: txnId,
          invoice_id: invId,
          customer_name: input.customerName.trim(),
          amount: totalAmount,
          status: input.status === 'overdue' ? 'overdue' : 'pending',
          payment_method: 'upi',
          due_date: input.dueDate || null,
          paid_at: null,
          notes: `Against ${invoiceNumber}`,
          is_demo: false,
          created_at: nowIso,
        });
      }
    }

    writeDemoStorage(next);
    return next;
  }

  const { data: inv, error: invErr } = await supabase
    .from('invoices')
    .insert({
      business_id: snapshot.business.id,
      customer_id: input.customerId || null,
      invoice_number: invoiceNumber,
      customer_name: input.customerName.trim(),
      customer_phone: input.customerPhone || null,
      issue_date: todayYmd(),
      due_date: input.dueDate || null,
      subtotal,
      tax_amount: taxAmount,
      total_amount: totalAmount,
      status: input.status,
      notes: input.notes || null,
      is_demo: false,
    })
    .select()
    .single();
  if (invErr || !inv) throw new Error(invErr?.message || 'Failed to create invoice');

  const { error: itemsErr } = await supabase.from('invoice_items').insert(
    input.items.map((it) => ({
      invoice_id: inv.id,
      product_id: it.productId || null,
      description: it.description,
      quantity: Number(it.quantity),
      unit_price: Number(it.unitPrice),
      line_total: Number((Number(it.quantity) * Number(it.unitPrice)).toFixed(2)),
    }))
  );
  if (itemsErr) throw new Error(itemsErr.message);

  if (input.status !== 'draft') {
    await recordTransaction(mode, snapshot, {
      type: input.status === 'paid' ? 'sale' : 'credit_sale',
      amount: totalAmount,
      customerId: input.customerId,
      customerName: input.customerName.trim(),
      quantity: input.items.reduce((s, it) => s + Number(it.quantity), 0),
      category: input.status === 'paid' ? 'Invoice Sale' : 'Credit Invoice',
      description: `Invoice ${invoiceNumber} — ${input.customerName.trim()}`,
      paymentStatus: input.status === 'paid' ? 'paid' : input.status === 'overdue' ? 'overdue' : 'pending',
      dueDate: input.dueDate || null,
    });
  }

  return loadSnapshot('supabase', snapshot.business.owner_id);
}

export async function markPaymentReceived(
  mode: StorageMode,
  snapshot: BusinessSnapshot,
  paymentId: string,
  method: PaymentMethod = 'upi'
): Promise<BusinessSnapshot> {
  if (mode === 'local-sqlite') {
    const res = await apiJson<{ snapshot: BusinessSnapshot }>(
      `/api/payments/${encodeURIComponent(paymentId)}/settle`,
      {
        method: 'POST',
        body: JSON.stringify({ method }),
      }
    );
    return res.snapshot;
  }
  const nowIso = new Date().toISOString();

  if (mode === 'demo' || !supabase) {
    const next = structuredClone(snapshot);
    const pay = next.payments.find((p) => p.id === paymentId);
    if (!pay) throw new Error('Payment record not found');
    if (pay.status === 'received') return next;

    pay.status = 'received';
    pay.payment_method = method;
    pay.paid_at = nowIso;

    if (pay.customer_id) {
      const cust = next.customers.find((c) => c.id === pay.customer_id);
      if (cust) {
        cust.outstanding_balance = Math.max(0, Number(cust.outstanding_balance) - Number(pay.amount));
        if (cust.outstanding_balance === 0) cust.next_due_date = null;
      }
    }
    if (pay.transaction_id) {
      const txn = next.transactions.find((t) => t.id === pay.transaction_id);
      if (txn) txn.payment_status = 'paid';
    }
    if (pay.invoice_id) {
      const inv = next.invoices.find((i) => i.id === pay.invoice_id);
      if (inv) inv.status = 'paid';
    }

    next.transactions.unshift({
      id: uid('txn'),
      business_id: next.business.id,
      customer_id: pay.customer_id || null,
      customer_name: pay.customer_name,
      product_id: null,
      product_name: null,
      type: 'payment_received',
      amount: Number(pay.amount),
      quantity: 1,
      category: 'Payment Settlement',
      description: `Payment received from ${pay.customer_name} (${method.toUpperCase()})`,
      payment_status: 'paid',
      due_date: null,
      voice_transcript: null,
      voice_language: null,
      is_demo: false,
      transaction_date: nowIso,
      created_at: nowIso,
    });

    writeDemoStorage(next);
    return next;
  }

  const pay = snapshot.payments.find((p) => p.id === paymentId);
  if (!pay) throw new Error('Payment record not found');

  const { error: payErr } = await supabase
    .from('payment_records')
    .update({ status: 'received', payment_method: method, paid_at: nowIso })
    .eq('id', paymentId);
  if (payErr) throw new Error(payErr.message);

  if (pay.customer_id) {
    const cust = snapshot.customers.find((c) => c.id === pay.customer_id);
    if (cust) {
      const nextBal = Math.max(0, Number(cust.outstanding_balance) - Number(pay.amount));
      const { error } = await supabase
        .from('customers')
        .update({
          outstanding_balance: nextBal,
          next_due_date: nextBal === 0 ? null : cust.next_due_date,
        })
        .eq('id', cust.id);
      if (error) throw new Error(error.message);
    }
  }
  if (pay.transaction_id) {
    await supabase.from('transactions').update({ payment_status: 'paid' }).eq('id', pay.transaction_id);
  }
  if (pay.invoice_id) {
    await supabase.from('invoices').update({ status: 'paid' }).eq('id', pay.invoice_id);
  }

  await supabase.from('transactions').insert({
    business_id: snapshot.business.id,
    customer_id: pay.customer_id || null,
    type: 'payment_received',
    amount: Number(pay.amount),
    quantity: 1,
    category: 'Payment Settlement',
    description: `Payment received from ${pay.customer_name} (${method.toUpperCase()})`,
    payment_status: 'paid',
    is_demo: false,
    transaction_date: nowIso,
  });

  return loadSnapshot('supabase', snapshot.business.owner_id);
}

export async function updateBusinessProfile(
  mode: StorageMode,
  snapshot: BusinessSnapshot,
  updates: Partial<Business>
): Promise<BusinessSnapshot> {
  if (mode === 'local-sqlite') {
    const res = await apiJson<{ snapshot: BusinessSnapshot }>('/api/business', {
      method: 'PATCH',
      body: JSON.stringify(updates),
    });
    return res.snapshot;
  }
  if (mode === 'demo' || !supabase) {
    const next = structuredClone(snapshot);
    next.business = { ...next.business, ...updates };
    writeDemoStorage(next);
    return next;
  }
  const { error } = await supabase
    .from('businesses')
    .update({
      name: updates.name,
      category: updates.category,
      phone: updates.phone,
      address: updates.address,
      gstin: updates.gstin,
    })
    .eq('id', snapshot.business.id);
  if (error) throw new Error(error.message);
  return loadSnapshot('supabase', snapshot.business.owner_id);
}
