export interface ActionTrace {
  id: string;
  tx_id: string;
  step_order: number;
  tool_name: string;
  status: string;
  latency_ms: number;
  summary: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface OrderItem {
  sku: string;
  name: string;
  unit: string;
  qty: number;
  unit_price: number;
  gst_rate: number;
  line_subtotal: number;
  line_gst: number;
  line_total: number;
}

export interface Transaction {
  tx_id: string;
  session_id: string;
  customer_id: string;
  customer_name: string;
  customer_balance?: number;
  customer_credit_limit?: number;
  spoken_input: string;
  corrected_input?: string | null;
  language: string;
  noise_db: number;
  acoustic_confidence: number;
  items?: OrderItem[];
  order_subtotal?: number;
  gst_amount?: number;
  order_total?: number;
  upi_received?: number;
  projected_balance?: number;
  status: string;
  policy_reason?: string | null;
  readback_script?: string;
  whatsapp_message?: string | null;
  clarification_question?: string;
  ttfa_ms: number;
  total_latency_ms: number;
  undo_expires_at?: string | null;
  created_at: string;
  traces: ActionTrace[];
}

export interface Customer {
  id: string;
  name: string;
  aliases: string[];
  phone: string;
  preferred_language: string;
  credit_limit: number;
  current_balance: number;
  city: string;
}

export interface InventoryItem {
  sku: string;
  name: string;
  unit: string;
  aliases: string[];
  unit_price: number;
  gst_rate: number;
  stock_qty: number;
  reserved_qty: number;
  available_qty: number;
  alternate_sku?: string | null;
}

export interface HitlItem {
  id: string;
  tx_id: string;
  customer_name: string;
  reason: string;
  over_limit_amount: number;
  requested_total: number;
  status: string;
  approver_name?: string | null;
  approver_note?: string | null;
  created_at: string;
  resolved_at?: string | null;
}

export interface LedgerEntry {
  id: string;
  customer_id: string;
  tx_id?: string | null;
  entry_type: string;
  amount: number;
  balance_after: number;
  description: string;
  created_at: string;
}

export interface EodDigest {
  committed_count: number;
  total_tx: number;
  total_gmv: number;
  total_upi: number;
  pending_hitl: number;
  languages: string[];
  english_digest: string;
  hindi_digest: string;
}

export interface DashboardSnapshot {
  mode: "gemini_live" | "simulator_ready";
  model: string;
  kpis: {
    total_transactions: number;
    committed_transactions: number;
    pending_hitl: number;
    automation_rate_pct: number;
    avg_ttfa_ms: number;
    time_saved_minutes: number;
    estimated_ai_cost_inr: number;
    manual_baseline_cost_inr: number;
  };
  customers: Customer[];
  inventory: InventoryItem[];
  transactions: Transaction[];
  hitl_queue: HitlItem[];
  ledger_entries: LedgerEntry[];
  recent_traces: ActionTrace[];
  eod_digest: EodDigest;
}

export interface ChatTurn {
  id: string;
  role: "user" | "agent" | "system";
  text: string;
  correctedFrom?: string | null;
  ttfaMs?: number;
  tx?: Transaction;
  timestamp: string;
}
