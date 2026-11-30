export type VoiceLanguage = 'en' | 'hi' | 'auto' | 'hi-IN' | 'en-IN' | 'hinglish';

export type TransactionType =
  | 'sale'
  | 'credit_sale'
  | 'purchase'
  | 'expense'
  | 'payment_received';

export type PaymentStatus = 'paid' | 'pending' | 'overdue';

export type PaymentMethod = 'cash' | 'upi' | 'bank_transfer' | 'card' | 'credit';

export type NavSection =
  | 'dashboard'
  | 'voice'
  | 'sales'
  | 'expenses'
  | 'customers'
  | 'inventory'
  | 'procurement'
  | 'invoices'
  | 'analytics'
  | 'agents'
  | 'knowledge'
  | 'settings';

export interface Profile {
  id: string;
  full_name: string;
  phone?: string | null;
  preferred_language: VoiceLanguage;
}

export interface Business {
  id: string;
  owner_id: string;
  name: string;
  category: string;
  phone?: string | null;
  address?: string | null;
  gstin?: string | null;
  currency: string;
  is_demo: boolean;
  created_at: string;
}

export interface Customer {
  id: string;
  business_id: string;
  name: string;
  phone: string;
  email?: string | null;
  notes?: string | null;
  credit_limit?: number;
  outstanding_balance: number;
  next_due_date?: string | null;
  is_demo: boolean;
  created_at: string;
}

export interface Product {
  id: string;
  business_id: string;
  name: string;
  aliases?: string | null;
  sku?: string | null;
  category: string;
  unit: string;
  stock_quantity: number;
  low_stock_threshold: number;
  purchase_price: number;
  selling_price: number;
  is_demo: boolean;
  created_at: string;
}

export interface Supplier {
  id: string;
  business_id: string;
  name: string;
  phone: string;
  category: string;
  address?: string | null;
  outstanding_balance: number;
  notes?: string | null;
  created_at: string;
}

export interface PurchaseItem {
  id: string;
  purchase_id: string;
  product_id?: string | null;
  product_name: string;
  quantity: number;
  unit_cost: number;
  line_total: number;
}

export interface Purchase {
  id: string;
  business_id: string;
  supplier_id?: string | null;
  supplier_name: string;
  total_amount: number;
  payment_status: 'paid' | 'pending';
  notes?: string | null;
  items: PurchaseItem[];
  created_at: string;
}

export interface Reminder {
  id: string;
  business_id: string;
  customer_id?: string | null;
  title: string;
  amount: number;
  due_date: string;
  status: 'scheduled' | 'sent' | 'completed';
  channel: string;
}

export interface Transaction {
  id: string;
  business_id: string;
  customer_id?: string | null;
  customer_name?: string | null;
  product_id?: string | null;
  product_name?: string | null;
  type: TransactionType;
  amount: number;
  quantity: number;
  category: string;
  description: string;
  payment_status: PaymentStatus;
  due_date?: string | null;
  voice_transcript?: string | null;
  voice_language?: VoiceLanguage | null;
  is_demo: boolean;
  transaction_date: string;
  created_at: string;
}

export interface InvoiceItem {
  id: string;
  invoice_id?: string;
  product_id?: string | null;
  description: string;
  quantity: number;
  unit_price: number;
  line_total: number;
}

export interface Invoice {
  id: string;
  business_id: string;
  customer_id?: string | null;
  invoice_number: string;
  customer_name: string;
  customer_phone?: string | null;
  issue_date: string;
  due_date?: string | null;
  subtotal: number;
  tax_amount: number;
  total_amount: number;
  status: 'paid' | 'pending' | 'overdue' | 'draft';
  notes?: string | null;
  items: InvoiceItem[];
  is_demo: boolean;
  created_at: string;
}

export interface PaymentRecord {
  id: string;
  business_id: string;
  customer_id?: string | null;
  transaction_id?: string | null;
  invoice_id?: string | null;
  customer_name: string;
  amount: number;
  status: 'pending' | 'received' | 'overdue';
  payment_method: PaymentMethod;
  due_date?: string | null;
  paid_at?: string | null;
  notes?: string | null;
  is_demo: boolean;
  created_at: string;
}

export interface ParsedVoiceOperation {
  intent: 'record_transaction' | 'analytics_query' | 'clarification_needed';
  transactionType: TransactionType;
  amount: number | null;
  customerName: string | null;
  productName: string | null;
  quantity: number;
  category: string;
  description: string;
  paymentStatus: PaymentStatus;
  dueDate: string | null;
  dueDateLabel: string | null;
  missingFields: string[];
  clarificationQuestion: string | null;
  confidence: number;
  engine: 'llm' | 'deterministic';
  summaryHindi: string;
  summaryEnglish: string;
}

export interface RagSource {
  chunk_id: string;
  source_type: string;
  title: string;
  snippet: string;
  score: number;
}

export interface AgentExecutionLog {
  id?: string;
  workflow_id?: string;
  agent_name: string;
  step_name: string;
  status: string;
  input_summary: string;
  output_summary: string;
  duration_ms: number;
  created_at?: string;
}

export interface ProposedLineItem {
  productId?: string | null;
  productName: string;
  quantity: number;
  unitPrice?: number;
  unitCost?: number;
  currentStock?: number;
  threshold?: number;
  unit?: string;
  lineTotal?: number;
}

export interface ProposedAction {
  workflowType: string;
  type: TransactionType;
  amount: number;
  customerId?: string | null;
  customerName?: string | null;
  supplierId?: string | null;
  supplierName?: string | null;
  items?: ProposedLineItem[];
  quantity?: number;
  paymentMethod?: PaymentMethod;
  paymentStatus?: PaymentStatus;
  dueDate?: string | null;
  dueDateLabel?: string | null;
  category?: string;
  description: string;
  voiceTranscript?: string;
  voiceLanguage?: string;
  responseLanguage?: 'en' | 'hi';
  productId?: string | null;
  productName?: string;
  unit?: string;
  currentStock?: number;
  deltaQuantity?: number | null;
  stockQuantity?: number | null;
  status?: PaymentStatus | 'draft';
  skipTransaction?: boolean;
  generateInvoice?: boolean;
  notes?: string;
  warnings?: string[];
}

export interface OrchestrationResult {
  workflow_id: string;
  thread_id: string;
  intent: string;
  status: 'awaiting_confirmation' | 'clarification_needed' | 'answered' | 'failed';
  detected_language?: 'en' | 'hi';
  response_language?: 'en' | 'hi';
  final_response: string;
  proposed_action: ProposedAction | null;
  clarification_question: string | null;
  disambiguation_options: Array<{
    id: string;
    name: string;
    phone: string;
    outstanding_balance: number;
  }>;
  metrics_used: Array<{ label: string; value: string }>;
  rag_sources: RagSource[];
  active_agents: string[];
  agent_logs: AgentExecutionLog[];
}

export interface WorkflowHistoryItem {
  id: string;
  thread_id: string;
  workflow_type: string;
  user_instruction: string;
  status: string;
  final_response: string;
  active_agents: string[];
  created_at: string;
}

export interface AuditRecord {
  id: string;
  workflow_id?: string | null;
  actor_agent: string;
  action: string;
  entity_type: string;
  entity_id: string;
  before_json?: string | null;
  after_json?: string | null;
  created_at: string;
}

export interface RagDocument {
  id: string;
  title: string;
  source_type: string;
  chunk_count: number;
  content_preview: string;
  created_at: string;
}

export interface WorkflowOverview {
  workflows: WorkflowHistoryItem[];
  agentLogs: AgentExecutionLog[];
  auditRecords: AuditRecord[];
  ragDocuments: RagDocument[];
  syncStats: {
    pending: number;
    failed: number;
    synced: number;
  };
}

export interface SystemHealth {
  ok: boolean;
  service: string;
  sqlite: { db_path: string; ready: boolean };
  ollama: {
    available: boolean;
    base_url: string;
    active_model: string | null;
    installed_models: string[];
    active_embed_model: string | null;
    error?: string;
  };
  rag: {
    vector_db: string;
    indexed_chunks: number;
    embedding_engine: string;
  };
  whisper: {
    available: boolean;
    engine: string;
    model: string;
    multilingual?: boolean;
    local_files_only: boolean;
    ffmpeg_available: boolean;
    error?: string | null;
  };
  tts?: {
    engine: string;
    available: boolean;
    voices: Record<
      string,
      { id: string; label: string; installed: boolean; size_mb: number; error?: string | null }
    >;
  };
  sync: {
    online: boolean;
    supabase_configured: boolean;
    mode: string;
    queue: { pending: number; failed: number; synced: number };
  };
}

export interface AssistantMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  timestamp: string;
  metricsUsed?: Array<{ label: string; value: string }>;
  sources?: RagSource[];
  agents?: string[];
}

export interface BusinessSnapshot {
  business: Business;
  customers: Customer[];
  products: Product[];
  transactions: Transaction[];
  invoices: Invoice[];
  payments: PaymentRecord[];
  suppliers?: Supplier[];
  purchases?: Purchase[];
  reminders?: Reminder[];
}
