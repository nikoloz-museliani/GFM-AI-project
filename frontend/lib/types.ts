export type Bootstrap = {
  app: { name: string; tagline_ka: string; demo: boolean; currency: string; environment: string; server_time: string };
  family: { id: string; name: string; city: string; members_count: number };
  identity: { user_id: string; name: string; role: string; can_approve: boolean; is_owner: boolean };
  budget: BudgetState;
  policy_bundle: PolicyBundle;
  merchants: Merchant[];
  demo_flags: DemoFlag[];
  llm: { configured: boolean; model: string | null; planner_fallback: string; note_ka: string };
  payment_providers: {
    id: string;
    name: string;
    configured: boolean;
    real_money: boolean;
    description_ka?: string;
    docs?: string[];
  }[];
  mcp_transport: string;
  unread_notifications: number;
};

export type BudgetState = {
  monthly_budget: number;
  weekly_budget: number;
  autonomous_limit: number;
  currency: string;
  month_spent: number;
  month_committed: number;
  month_reserved_unknown: number;
  week_spent: number;
  month_remaining: number;
  week_remaining: number;
  week_used_pct: number;
  savings_month: number;
  pending_approvals: number;
};

export type PolicyBundle = {
  policy: {
    monthly_budget: number;
    weekly_budget: number;
    autonomous_limit: number;
    currency: string;
    allowed_categories: string[];
    approval_categories: string[];
    pharmacy_always_approval: boolean;
    mandate_expiry_days: number;
    updated_at?: string;
  };
  preferences: {
    preferred_brands: Record<string, string>;
    exclusions: string[];
    sizes: Record<string, string>;
    notes_ka?: string;
  };
};

export type Merchant = {
  id: string;
  name: string;
  category: string;
  verified: boolean;
  available: boolean;
  trust_score: number;
  delivery_fee: number;
  free_delivery_threshold: number;
  eta_minutes: number;
  tbc_partner: boolean;
  price_note_ka?: string;
};

export type DemoFlag = {
  key: string;
  enabled: boolean;
  label_ka: string;
  description_ka: string;
  target: string;
};

export type Dashboard = {
  family: { id: string; name: string; city: string; members_count: number; currency: string };
  budget: BudgetState;
  category_spend: Record<string, number>;
  monthly_history: { month: string; spent: number }[];
  spend_by_merchant: { merchant: string; spent: number }[];
  pending_orders: OrderBrief[];
  recent_orders: (OrderBrief & { items_count: number })[];
  agent_runs: { id: string; status: string; planner: string; request_text: string; created_at: string; order_id: string | null }[];
  security_alerts: { id: string; seq: number; action: string; rule: string; result: string; message_ka: string; created_at: string }[];
  issues: { id: string; order_id: string; kind: string; status: string; confidence: string; description_ka: string; detected_at: string }[];
  recurring_due: RecurringItem[];
  recommendations: { kind: string; title_ka: string; body_ka: string; action: string }[];
  generated_at: string;
  data_note_ka: string;
};

export type OrderBrief = {
  id: string;
  status: string;
  approval_status: string;
  total: number;
  created_at: string;
  merchant_ids: string[];
  approval_reasons?: string[];
};

export type RecurringItem = {
  product_id: string;
  name_ka: string;
  category: string;
  quantity?: number;
  avg_interval_days: number;
  last_purchased_at: string | null;
  next_expected_at: string | null;
  due_in_days: number | null;
  confidence: number;
  is_estimate: boolean;
};

export type RunStep = {
  key: string;
  title_ka: string;
  status: string;
  detail_ka: string;
  data: Record<string, unknown>;
  at: string;
};

export type AgentRun = {
  id: string;
  status: string;
  planner: string;
  llm_model: string | null;
  request_text: string;
  steps: RunStep[];
  result: Record<string, any>;
  basket_id: string | null;
  order_id: string | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  basket?: Basket;
  order?: {
    id: string;
    basket_id: string | null;
    status: string;
    approval_status: string;
    approval_reasons: string[];
    total: number;
    recovery_count: number;
  };
};

export type BasketItem = {
  product_id: string;
  merchant_id: string;
  merchant_name?: string;
  name_ka: string;
  category: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  is_essential: boolean;
  reason_ka?: string;
  alternatives?: BasketAlternative[];
};

export type BasketAlternative = {
  merchant: { id: string; name: string; verification_status: string; available: boolean; delivery_fee: number; delivery_eta_minutes: number };
  price: number;
  stock: number;
  sku: string;
  price_source: string;
  price_date: string;
};

export type Basket = {
  id: string;
  run_id?: string | null;
  status: string;
  mode: string;
  item_count?: number;
  items: BasketItem[];
  merchant_ids: string[];
  merchant_names?: string[];
  items_total: number;
  delivery_total: number;
  total: number;
  baseline_total?: number;
  savings: number;
  currency: string;
  explanation_ka?: string;
  notes_ka?: string;
  deliveries?: { merchant_id: string; merchant_name: string; subtotal: number; delivery_fee: number; free_threshold: number; eta_minutes: number }[];
  options?: { label_ka: string; one_merchant: boolean; total: number; savings: number }[];
  created_at: string;
  price_note_ka?: string;
};

export type Order = {
  id: string;
  run_id: string | null;
  basket_id: string | null;
  status: string;
  approval_status: string;
  approval_reasons: string[];
  approved_by: string | null;
  approved_at: string | null;
  approval_note: string | null;
  merchant_ids: string[];
  merchant_names?: string[];
  items: BasketItem[];
  items_total: number;
  delivery_total: number;
  total: number;
  currency: string;
  explanation_ka: string;
  failure_reason: string;
  recovery_count: number;
  recovery_notes: { at: string | null; changes: string[]; note_ka: string; new_total: number }[];
  firewall_summary: Record<string, unknown>;
  transactions: Transaction[];
  tracking: { code: string; description_ka: string; verified: boolean; occurred_at: string }[];
  issues: { id: string; kind: string; source: string; status: string; confidence: string; description_ka: string; evidence: Record<string, unknown>; detected_at: string }[];
  refunds: Refund[];
  sandbox: boolean;
  created_at: string;
  completed_at: string | null;
};

export type Transaction = {
  id: string;
  order_id: string;
  provider: string;
  provider_ref: string;
  status: string;
  provider_status: string;
  result_code: string;
  amount: number;
  currency: string;
  is_sandbox: boolean;
  redirect_url: string | null;
  created_at: string;
};

export type Refund = {
  id: string;
  amount: number;
  currency: string;
  status: string;
  reason: string;
  is_sandbox: boolean;
  evidence: Record<string, unknown>;
  dispute_package: Record<string, unknown>;
  provider_ref: string | null;
  created_at: string;
  confirmed_at: string | null;
};

export type AuditEntry = {
  id: string;
  seq: number;
  family_id: string | null;
  actor: string;
  actor_type: string;
  action: string;
  rule: string;
  result: string;
  detail: Record<string, any>;
  hash: string;
  prev_hash: string;
  created_at: string;
  message_ka?: string;
};

export type SecuritySummary = {
  audit_entries: number;
  blocked: number;
  flagged: number;
  approvals: number;
  allowed: number;
  chain: { entries: number; valid: boolean; first_broken_seq: number | null; broken_sequences: number[]; checked_at: string };
  rules: { rule: string; description_ka: string }[];
  providers: {
    id: string;
    name: string;
    configured: boolean;
    real_money: boolean;
    description_ka?: string;
    docs?: string[];
  }[];
  recent_blocks: AuditEntry[];
};

export type FamilyMemory = PolicyBundle & {
  members: { id: string; user_id: string; name: string; email: string; role: string; can_approve: boolean }[];
  recurring: {
    product_id: string;
    name_ka: string;
    name_en: string;
    category: string;
    brand: string;
    size_label: string;
    interval_days: number;
    avg_quantity: number;
    last_purchased_at: string | null;
    next_expected_at: string | null;
    due_in_days: number | null;
    confidence: number;
    is_estimate: boolean;
    estimate_note_ka: string;
  }[];
  category_frequency: { category: string; purchases: number; total: number; last: string | null }[];
  recent_history: {
    product_id: string;
    name_ka: string;
    category: string;
    quantity: number;
    unit_price: number;
    purchased_at: string;
    merchant_id: string;
    source: string;
    is_demo: boolean;
  }[];
  privacy_note_ka: string;
  estimate_note_ka: string;
};

export type ProductOffer = {
  product_id: string;
  product_name_ka: string;
  brand: string;
  category: string;
  size_label: string;
  merchant_id: string;
  merchant_name: string;
  merchant_verified: boolean;
  merchant_available: boolean;
  price: number;
  stock: number;
  unit_price: number;
  is_cheapest: boolean;
  price_note_ka?: string;
};
