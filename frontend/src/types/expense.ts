export type ExpenseSource =
  | "apple_pay"
  | "sms"
  | "shortcut_manual"
  | "web_manual";

export type ParseStatus = "structured" | "parsed" | "needs_review";

export interface Expense {
  id: string;
  amount_cents: number;
  amount: string;
  currency: string;
  merchant: string;
  category: string;
  source: ExpenseSource;
  card_name: string | null;
  raw_text: string | null;
  notes: string | null;
  parse_status: ParseStatus;
  idempotency_key: string | null;
  occurred_at: string;
  created_at: string;
  updated_at: string;
}

export interface ExpenseListResponse {
  items: Expense[];
  total: number;
  limit: number;
  offset: number;
}

export interface CaptureExpensePayload {
  source: ExpenseSource;
  amount?: string | number;
  amount_cents?: number;
  currency?: string;
  merchant?: string;
  category?: string;
  card_name?: string;
  raw_text?: string;
  notes?: string;
  occurred_at?: string;
  idempotency_key?: string;
}

export interface CaptureExpenseResponse {
  expense: Expense;
  deduplicated: boolean;
}

export interface UpdateExpensePayload {
  amount?: string | number;
  amount_cents?: number;
  currency?: string;
  merchant?: string;
  category?: string;
  card_name?: string | null;
  notes?: string | null;
  occurred_at?: string;
  parse_status?: ParseStatus;
}

export interface CurrencyTotal {
  currency: string;
  total_cents: number;
  total_amount: string;
  count: number;
  budget_cents: number | null;
  budget_amount: string | null;
  remaining_cents: number | null;
  remaining_amount: string | null;
}

export interface CategoryTotal {
  category: string;
  currency: string;
  total_cents: number;
  total_amount: string;
  count: number;
}

export interface SourceTotal {
  source: ExpenseSource;
  currency: string;
  total_cents: number;
  total_amount: string;
  count: number;
}

export interface ExpenseSummaryResponse {
  month: string;
  totals_by_currency: CurrencyTotal[];
  by_category: CategoryTotal[];
  by_source: SourceTotal[];
  needs_review_count: number;
}

export interface MonthlyBudgetResponse {
  month: string;
  currency: string;
  limit_cents: number;
  limit_amount: string;
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details?: unknown[];
  };
}
