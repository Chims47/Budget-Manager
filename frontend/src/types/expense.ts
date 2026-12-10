export type ExpenseSource =
  | "apple_pay"
  | "sms"
  | "shortcut_manual"
  | "web_manual"
  | "tng_ewallet";

export type ParseStatus = "structured" | "parsed" | "needs_review";

export type CategoryBudgetState = "ok" | "warning" | "over" | "unbudgeted";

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

export interface CategoryBudgetStatus {
  category: string;
  currency: string;
  limit_cents: number | null;
  limit_amount: string | null;
  spent_cents: number;
  spent_amount: string;
  remaining_cents: number | null;
  remaining_amount: string | null;
  utilization_pct: number | null;
  expense_count: number;
  status: CategoryBudgetState;
}

export interface BudgetPlanResponse {
  month: string;
  currency: string;
  monthly_income_cents: number | null;
  monthly_income_amount: string | null;
  savings_target_cents: number | null;
  savings_target_amount: string | null;
  overall_limit_cents: number | null;
  overall_limit_amount: string | null;
  allocated_total_cents: number;
  allocated_total_amount: string;
  unallocated_cents: number | null;
  unallocated_amount: string | null;
  total_spent_cents: number;
  total_spent_amount: string;
  remaining_cents: number | null;
  remaining_amount: string | null;
  categories: CategoryBudgetStatus[];
}

export interface UpsertBudgetPlanPayload {
  currency: string;
  overall_limit_amount?: string;
  monthly_income_amount?: string | null;
  savings_target_amount?: string | null;
}

export interface CategoryBudgetResponse {
  month: string;
  currency: string;
  category: string;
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
