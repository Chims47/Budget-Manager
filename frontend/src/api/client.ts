import type {
  ApiErrorEnvelope,
  BudgetPlanResponse,
  CaptureExpensePayload,
  CaptureExpenseResponse,
  CategoryBudgetResponse,
  Expense,
  ExpenseListResponse,
  ExpenseSource,
  ExpenseSummaryResponse,
  MonthlyBudgetResponse,
  ParseStatus,
  UpdateExpensePayload,
  UpsertBudgetPlanPayload,
} from "../types/expense";

export const TOKEN_STORAGE_KEY = "bm_api_token";
export const DEFAULT_CURRENCY = "MYR";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export function getStoredToken(): string {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY)?.trim() ?? "";
  } catch {
    return "";
  }
}

export function saveStoredToken(token: string): void {
  localStorage.setItem(TOKEN_STORAGE_KEY, token.trim());
}

export function clearStoredToken(): void {
  try {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage errors in restricted contexts
  }
}

export function getLocalTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export function normalizeCurrencyInput(raw: string): string {
  const cleaned = (raw || DEFAULT_CURRENCY).trim().toUpperCase();
  return cleaned === "RM" ? "MYR" : cleaned;
}

export function formatMinorUnits(cents: number, currency: string): string {
  const code = normalizeCurrencyInput(currency);
  const isNegative = cents < 0;
  const absValue = Math.abs(cents) / 100;

  if (code === "MYR") {
    const formattedNum = new Intl.NumberFormat("en-MY", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(absValue);
    return isNegative ? `-RM ${formattedNum}` : `RM ${formattedNum}`;
  }

  const value = cents / 100;
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency: code,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value);
  } catch {
    return `${code} ${value.toFixed(2)}`;
  }
}

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

async function request<T>(
  path: string,
  options: RequestInit & { tokenOverride?: string } = {}
): Promise<T> {
  const { tokenOverride, headers, ...init } = options;
  const token = (tokenOverride ?? getStoredToken()).trim();

  const mergedHeaders = new Headers(headers);
  if (token) {
    mergedHeaders.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !mergedHeaders.has("Content-Type")) {
    mergedHeaders.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: mergedHeaders,
  });

  if (!response.ok) {
    let code = "HTTP_ERROR";
    let message = `Request failed (${response.status})`;
    try {
      const payload = (await response.json()) as Partial<ApiErrorEnvelope>;
      if (payload.error) {
        code = payload.error.code || code;
        message = payload.error.message || message;
      }
    } catch {
      // Non-JSON error body
    }

    if (response.status === 401 && !tokenOverride) {
      clearStoredToken();
      unauthorizedHandler?.();
    }

    throw new ApiError(response.status, code, message);
  }

  return (await response.json()) as T;
}

export interface ListExpensesParams {
  month?: string;
  source?: ExpenseSource | "";
  category?: string;
  currency?: string;
  parse_status?: ParseStatus | "";
  q?: string;
  limit?: number;
  offset?: number;
}

export async function verifyAndFetchSummary(
  token: string,
  month?: string
): Promise<ExpenseSummaryResponse> {
  const params = new URLSearchParams();
  params.set("tz", getLocalTimeZone());
  if (month) {
    params.set("month", month);
  }
  return request<ExpenseSummaryResponse>(
    `/api/v1/expenses/summary?${params.toString()}`,
    { tokenOverride: token.trim() }
  );
}

export async function fetchSummary(
  month?: string,
  signal?: AbortSignal
): Promise<ExpenseSummaryResponse> {
  const params = new URLSearchParams();
  params.set("tz", getLocalTimeZone());
  if (month) {
    params.set("month", month);
  }
  return request<ExpenseSummaryResponse>(
    `/api/v1/expenses/summary?${params.toString()}`,
    { signal }
  );
}

export async function fetchExpenses(
  filters: ListExpensesParams = {},
  signal?: AbortSignal
): Promise<ExpenseListResponse> {
  const params = new URLSearchParams();
  params.set("tz", getLocalTimeZone());
  if (filters.month) params.set("month", filters.month);
  if (filters.source) params.set("source", filters.source);
  if (filters.category) params.set("category", filters.category);
  if (filters.currency) params.set("currency", filters.currency);
  if (filters.parse_status) params.set("parse_status", filters.parse_status);
  if (filters.q) params.set("q", filters.q);
  if (filters.limit !== undefined) params.set("limit", String(filters.limit));
  if (filters.offset !== undefined) params.set("offset", String(filters.offset));

  return request<ExpenseListResponse>(`/api/v1/expenses?${params.toString()}`, {
    signal,
  });
}

export async function captureExpense(
  payload: CaptureExpensePayload
): Promise<CaptureExpenseResponse> {
  return request<CaptureExpenseResponse>("/api/v1/expenses/capture", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateExpense(
  id: string,
  payload: UpdateExpensePayload
): Promise<{ expense: Expense }> {
  return request<{ expense: Expense }>(
    `/api/v1/expenses/${encodeURIComponent(id)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    }
  );
}

export async function deleteExpense(
  id: string
): Promise<{ deleted: boolean; id: string }> {
  return request<{ deleted: boolean; id: string }>(
    `/api/v1/expenses/${encodeURIComponent(id)}`,
    {
      method: "DELETE",
    }
  );
}

export async function upsertMonthlyBudget(
  month: string,
  currency: string,
  limitAmount: string
): Promise<MonthlyBudgetResponse> {
  return request<MonthlyBudgetResponse>(
    `/api/v1/budgets/${encodeURIComponent(month)}`,
    {
      method: "PUT",
      body: JSON.stringify({
        currency: normalizeCurrencyInput(currency),
        limit_amount: limitAmount.trim(),
      }),
    }
  );
}

export async function fetchBudgetPlan(
  month: string,
  currency: string = DEFAULT_CURRENCY,
  signal?: AbortSignal
): Promise<BudgetPlanResponse> {
  const params = new URLSearchParams();
  params.set("currency", normalizeCurrencyInput(currency));
  params.set("tz", getLocalTimeZone());
  return request<BudgetPlanResponse>(
    `/api/v1/budgets/${encodeURIComponent(month)}/plan?${params.toString()}`,
    { signal }
  );
}

export async function upsertBudgetPlan(
  month: string,
  payload: UpsertBudgetPlanPayload
): Promise<BudgetPlanResponse> {
  const params = new URLSearchParams();
  params.set("tz", getLocalTimeZone());
  return request<BudgetPlanResponse>(
    `/api/v1/budgets/${encodeURIComponent(month)}/plan?${params.toString()}`,
    {
      method: "PUT",
      body: JSON.stringify({
        ...payload,
        currency: normalizeCurrencyInput(payload.currency),
      }),
    }
  );
}

export async function upsertCategoryBudget(
  month: string,
  category: string,
  currency: string,
  limitAmount: string
): Promise<CategoryBudgetResponse> {
  return request<CategoryBudgetResponse>(
    `/api/v1/budgets/${encodeURIComponent(month)}/categories/${encodeURIComponent(category.trim().toLowerCase())}`,
    {
      method: "PUT",
      body: JSON.stringify({
        currency: normalizeCurrencyInput(currency),
        limit_amount: limitAmount.trim(),
      }),
    }
  );
}

export async function deleteCategoryBudget(
  month: string,
  category: string,
  currency: string = DEFAULT_CURRENCY
): Promise<{ deleted: boolean; month: string; currency: string; category: string }> {
  const params = new URLSearchParams();
  params.set("currency", normalizeCurrencyInput(currency));
  return request(
    `/api/v1/budgets/${encodeURIComponent(month)}/categories/${encodeURIComponent(category.trim().toLowerCase())}?${params.toString()}`,
    { method: "DELETE" }
  );
}

export async function copyBudgetPlan(
  month: string,
  sourceMonth: string,
  currency: string = DEFAULT_CURRENCY
): Promise<BudgetPlanResponse> {
  const params = new URLSearchParams();
  params.set("tz", getLocalTimeZone());
  return request<BudgetPlanResponse>(
    `/api/v1/budgets/${encodeURIComponent(month)}/copy-from/${encodeURIComponent(sourceMonth)}?${params.toString()}`,
    {
      method: "POST",
      body: JSON.stringify({ currency: normalizeCurrencyInput(currency) }),
    }
  );
}
