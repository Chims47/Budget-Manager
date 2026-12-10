import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { TOKEN_STORAGE_KEY, formatMinorUnits } from "../api/client";
import type {
  BudgetPlanResponse,
  Expense,
  ExpenseListResponse,
  ExpenseSummaryResponse,
} from "../types/expense";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const SAMPLE_EXPENSES: Expense[] = [
  {
    id: "11111111-1111-4111-8111-111111111111",
    amount_cents: 1850,
    amount: "18.50",
    currency: "USD",
    merchant: "Blue Bottle Coffee",
    category: "food",
    source: "apple_pay",
    card_name: "Sapphire",
    raw_text: null,
    notes: "Iced latte",
    parse_status: "structured",
    idempotency_key: "ap-1",
    occurred_at: "2026-12-10T14:30:00Z",
    created_at: "2026-12-10T14:30:01Z",
    updated_at: "2026-12-10T14:30:01Z",
  },
  {
    id: "22222222-2222-4222-8222-222222222222",
    amount_cents: 4200,
    amount: "42.00",
    currency: "USD",
    merchant: "Unknown Merchant",
    category: "uncategorized",
    source: "sms",
    card_name: null,
    raw_text: "Alert: <script>alert(1)</script> spent $42.00 card *1234",
    notes: null,
    parse_status: "needs_review",
    idempotency_key: "sms-2",
    occurred_at: "2026-12-09T18:00:00Z",
    created_at: "2026-12-09T18:00:01Z",
    updated_at: "2026-12-09T18:00:01Z",
  },
];

const SAMPLE_SUMMARY: ExpenseSummaryResponse = {
  month: "2026-12",
  totals_by_currency: [
    {
      currency: "USD",
      total_cents: 6050,
      total_amount: "60.50",
      count: 2,
      budget_cents: 150000,
      budget_amount: "1500.00",
      remaining_cents: 143950,
      remaining_amount: "1439.50",
    },
  ],
  by_category: [
    {
      category: "food",
      currency: "USD",
      total_cents: 1850,
      total_amount: "18.50",
      count: 1,
    },
    {
      category: "uncategorized",
      currency: "USD",
      total_cents: 4200,
      total_amount: "42.00",
      count: 1,
    },
  ],
  by_source: [
    {
      source: "apple_pay",
      currency: "USD",
      total_cents: 1850,
      total_amount: "18.50",
      count: 1,
    },
    {
      source: "sms",
      currency: "USD",
      total_cents: 4200,
      total_amount: "42.00",
      count: 1,
    },
  ],
  needs_review_count: 1,
};

function setupMockFetch(validToken = "secret-owner-token-12345") {
  let currentExpenses = [...SAMPLE_EXPENSES];
  let currentSummary: ExpenseSummaryResponse = structuredClone(SAMPLE_SUMMARY);
  let currentPlan: BudgetPlanResponse = {
    month: "2026-12",
    currency: "MYR",
    monthly_income_cents: 500000,
    monthly_income_amount: "5000.00",
    savings_target_cents: 100000,
    savings_target_amount: "1000.00",
    overall_limit_cents: 350000,
    overall_limit_amount: "3500.00",
    allocated_total_cents: 60000,
    allocated_total_amount: "600.00",
    unallocated_cents: 290000,
    unallocated_amount: "2900.00",
    total_spent_cents: 15000,
    total_spent_amount: "150.00",
    remaining_cents: 335000,
    remaining_amount: "3350.00",
    categories: [
      {
        category: "food",
        currency: "MYR",
        limit_cents: 60000,
        limit_amount: "600.00",
        spent_cents: 15000,
        spent_amount: "150.00",
        remaining_cents: 45000,
        remaining_amount: "450.00",
        utilization_pct: 25,
        expense_count: 2,
        status: "ok",
      },
    ],
  };

  const fetchMock = vi.fn(
    async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      const url = new URL(
        typeof input === "string" ? input : input.toString(),
        "http://localhost"
      );
      const method = (init?.method ?? "GET").toUpperCase();
      const headers = new Headers(init?.headers);
      const auth = headers.get("Authorization");

      if (auth !== `Bearer ${validToken}`) {
        return jsonResponse(
          {
            error: {
              code: "UNAUTHORIZED",
              message: "Missing or invalid bearer token.",
              details: [],
            },
          },
          401
        );
      }

      if (url.pathname === "/api/v1/expenses/summary" && method === "GET") {
        return jsonResponse(currentSummary, 200);
      }

      if (url.pathname === "/api/v1/expenses" && method === "GET") {
        const q = (url.searchParams.get("q") ?? "").toLowerCase();
        const source = url.searchParams.get("source") ?? "";
        const category = (url.searchParams.get("category") ?? "").toLowerCase();
        const parseStatus = url.searchParams.get("parse_status") ?? "";

        const filtered = currentExpenses.filter((item) => {
          if (source && item.source !== source) return false;
          if (category && item.category.toLowerCase() !== category) return false;
          if (parseStatus && item.parse_status !== parseStatus) return false;
          if (q) {
            const hay = `${item.merchant} ${item.raw_text ?? ""}`.toLowerCase();
            if (!hay.includes(q)) return false;
          }
          return true;
        });

        const payload: ExpenseListResponse = {
          items: filtered,
          total: filtered.length,
          limit: 100,
          offset: 0,
        };
        return jsonResponse(payload, 200);
      }

      if (url.pathname === "/api/v1/expenses/capture" && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as Record<
          string,
          unknown
        >;
        const amountNum = Number(body.amount ?? 0);
        const amountCents = Math.round(amountNum * 100);
        const created: Expense = {
          id: "33333333-3333-4333-8333-333333333333",
          amount_cents: amountCents,
          amount: (amountCents / 100).toFixed(2),
          currency: String(body.currency ?? "USD"),
          merchant: String(body.merchant ?? "Unknown"),
          category: String(body.category ?? "uncategorized"),
          source: "web_manual",
          card_name: body.card_name ? String(body.card_name) : null,
          raw_text: null,
          notes: body.notes ? String(body.notes) : null,
          parse_status: "structured",
          idempotency_key: body.idempotency_key
            ? String(body.idempotency_key)
            : null,
          occurred_at: "2026-12-10T15:00:00Z",
          created_at: "2026-12-10T15:00:00Z",
          updated_at: "2026-12-10T15:00:00Z",
        };
        currentExpenses = [created, ...currentExpenses];
        return jsonResponse({ expense: created, deduplicated: false }, 201);
      }

      if (url.pathname.startsWith("/api/v1/expenses/") && method === "PATCH") {
        const id = url.pathname.split("/").pop() ?? "";
        const body = JSON.parse(String(init?.body ?? "{}")) as Record<
          string,
          unknown
        >;
        currentExpenses = currentExpenses.map((item) => {
          if (item.id !== id) return item;
          const nextAmountCents =
            body.amount !== undefined
              ? Math.round(Number(body.amount) * 100)
              : item.amount_cents;
          const nextMerchant = body.merchant
            ? String(body.merchant)
            : item.merchant;
          const nextParseStatus: Expense["parse_status"] =
            body.parse_status !== undefined
              ? (body.parse_status as Expense["parse_status"])
              : item.parse_status === "needs_review" &&
                  nextMerchant !== "Unknown Merchant"
                ? "structured"
                : item.parse_status;
          return {
            ...item,
            merchant: nextMerchant,
            category: body.category ? String(body.category) : item.category,
            amount_cents: nextAmountCents,
            amount: (nextAmountCents / 100).toFixed(2),
            parse_status: nextParseStatus,
          };
        });
        const updated = currentExpenses.find((e) => e.id === id);
        return jsonResponse({ expense: updated }, 200);
      }

      if (url.pathname.startsWith("/api/v1/expenses/") && method === "DELETE") {
        const id = url.pathname.split("/").pop() ?? "";
        currentExpenses = currentExpenses.filter((e) => e.id !== id);
        return jsonResponse({ deleted: true, id }, 200);
      }

      if (url.pathname.match(/^\/api\/v1\/budgets\/[^/]+\/plan$/) && method === "GET") {
        const curr = url.searchParams.get("currency") ?? "MYR";
        return jsonResponse({ ...currentPlan, currency: curr }, 200);
      }

      if (url.pathname.match(/^\/api\/v1\/budgets\/[^/]+\/plan$/) && method === "PUT") {
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          currency?: string;
          monthly_income_amount?: string | null;
          savings_target_amount?: string | null;
          overall_limit_amount?: string;
        };
        if (body.monthly_income_amount !== undefined) {
          currentPlan = {
            ...currentPlan,
            monthly_income_cents: body.monthly_income_amount
              ? Math.round(Number(body.monthly_income_amount) * 100)
              : null,
            monthly_income_amount: body.monthly_income_amount ?? null,
          };
        }
        if (body.savings_target_amount !== undefined) {
          currentPlan = {
            ...currentPlan,
            savings_target_cents: body.savings_target_amount
              ? Math.round(Number(body.savings_target_amount) * 100)
              : null,
            savings_target_amount: body.savings_target_amount ?? null,
          };
        }
        if (body.overall_limit_amount) {
          const cap = Math.round(Number(body.overall_limit_amount) * 100);
          currentPlan = {
            ...currentPlan,
            overall_limit_cents: cap,
            overall_limit_amount: (cap / 100).toFixed(2),
          };
        }
        return jsonResponse(currentPlan, 200);
      }

      if (url.pathname.match(/^\/api\/v1\/budgets\/[^/]+\/categories\/[^/]+$/) && method === "PUT") {
        const cat = decodeURIComponent(url.pathname.split("/").pop() ?? "").toLowerCase();
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          currency: string;
          limit_amount: string;
        };
        const limitCents = Math.round(Number(body.limit_amount) * 100);
        const existing = currentPlan.categories.find((c) => c.category === cat);
        const spent = existing?.spent_cents ?? 0;
        const nextRow = {
          category: cat,
          currency: body.currency,
          limit_cents: limitCents,
          limit_amount: (limitCents / 100).toFixed(2),
          spent_cents: spent,
          spent_amount: (spent / 100).toFixed(2),
          remaining_cents: limitCents - spent,
          remaining_amount: ((limitCents - spent) / 100).toFixed(2),
          utilization_pct: limitCents > 0 ? Math.round((spent / limitCents) * 1000) / 10 : 0,
          expense_count: existing?.expense_count ?? 0,
          status: "ok" as const,
        };
        currentPlan = {
          ...currentPlan,
          categories: existing
            ? currentPlan.categories.map((c) => (c.category === cat ? nextRow : c))
            : [...currentPlan.categories, nextRow],
        };
        return jsonResponse(
          {
            month: currentPlan.month,
            currency: body.currency,
            category: cat,
            limit_cents: limitCents,
            limit_amount: (limitCents / 100).toFixed(2),
          },
          200
        );
      }

      if (url.pathname.match(/^\/api\/v1\/budgets\/[^/]+\/copy-from\/[^/]+$/) && method === "POST") {
        return jsonResponse(currentPlan, 200);
      }

      if (url.pathname.startsWith("/api/v1/budgets/") && method === "PUT") {
        const month = url.pathname.split("/").pop() ?? "2026-12";
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          currency: string;
          limit_amount: string;
        };
        const limitCents = Math.round(Number(body.limit_amount) * 100);
        currentSummary = {
          ...currentSummary,
          totals_by_currency: currentSummary.totals_by_currency.map((t) =>
            t.currency === body.currency
              ? {
                  ...t,
                  budget_cents: limitCents,
                  budget_amount: (limitCents / 100).toFixed(2),
                  remaining_cents: limitCents - t.total_cents,
                  remaining_amount: ((limitCents - t.total_cents) / 100).toFixed(
                    2
                  ),
                }
              : t
          ),
        };
        return jsonResponse(
          {
            month,
            currency: body.currency,
            limit_cents: limitCents,
            limit_amount: (limitCents / 100).toFixed(2),
          },
          200
        );
      }

      return jsonResponse(
        { error: { code: "NOT_FOUND", message: "Not found", details: [] } },
        404
      );
    }
  );

  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("Budget Manager Frontend", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("rejects invalid bearer token without saving to localStorage, then verifies & saves valid trimmed token", async () => {
    const fetchMock = setupMockFetch("valid-token-abc");
    const user = userEvent.setup();
    render(<App />);

    const input = screen.getByLabelText(/capture bearer token/i);
    await user.type(input, "wrong-token");
    await user.click(screen.getByRole("button", { name: /verify & connect/i }));

    expect(
      await screen.findByText(/invalid bearer token/i)
    ).toBeInTheDocument();
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();

    await user.clear(input);
    await user.type(input, "  valid-token-abc  ");
    await user.click(screen.getByRole("button", { name: /verify & connect/i }));

    expect(await screen.findByText("Blue Bottle Coffee")).toBeInTheDocument();
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBe("valid-token-abc");

    const summaryCalls = fetchMock.mock.calls.filter(([u]) =>
      String(u).includes("/api/v1/expenses/summary")
    );
    expect(summaryCalls.length).toBeGreaterThanOrEqual(2);
    expect(String(summaryCalls[0][0])).toContain("tz=");

    const expensesCalls = fetchMock.mock.calls.filter(([u]) =>
      String(u).includes("/api/v1/expenses?")
    );
    expect(expensesCalls.length).toBeGreaterThanOrEqual(1);
    expect(String(expensesCalls[0][0])).toContain("tz=");

    await user.click(
      screen.getByRole("button", { name: /disconnect \/ clear token/i })
    );
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();
    expect(
      screen.getByRole("heading", { name: /connect personal ledger/i })
    ).toBeInTheDocument();
  });

  it("supports SummaryStrip budget update, QuickEntryForm submission, and tz query param", async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, "valid-token-abc");
    const fetchMock = setupMockFetch("valid-token-abc");
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText("Blue Bottle Coffee")).toBeInTheDocument();

    // Inline monthly budget edit
    await user.click(screen.getByRole("button", { name: /edit budget/i }));
    const budgetInput = screen.getByLabelText(/budget limit for usd/i);
    await user.clear(budgetInput);
    await user.type(budgetInput, "2000.00");
    await user.click(screen.getByRole("button", { name: /^save$/i }));

    await waitFor(() => {
      const putCalls = fetchMock.mock.calls.filter(
        ([u, init]) =>
          String(u).includes("/api/v1/budgets/") && init?.method === "PUT"
      );
      expect(putCalls).toHaveLength(1);
    });
    expect(await screen.findByText(/2,000\.00/)).toBeInTheDocument();

    // QuickEntryForm submission
    await user.type(screen.getByLabelText(/^amount$/i), "12.75");
    await user.type(screen.getByLabelText(/^merchant$/i), "Trader Joe's");
    await user.click(screen.getByRole("button", { name: /add expense/i }));

    expect(await screen.findByText("Trader Joe's")).toBeInTheDocument();
    const captureCall = fetchMock.mock.calls.find(([u]) =>
      String(u).includes("/api/v1/expenses/capture")
    );
    expect(captureCall).toBeDefined();
    const captureBody = JSON.parse(String(captureCall?.[1]?.body ?? "{}"));
    expect(captureBody.source).toBe("web_manual");
    expect(captureBody.merchant).toBe("Trader Joe's");
    expect(captureBody.amount).toBe("12.75");
  });

  it("supports ExpenseLedger filters, raw_text proof expansion without XSS, inline edit, and delete confirmation", async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, "valid-token-abc");
    const fetchMock = setupMockFetch("valid-token-abc");
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText("Blue Bottle Coffee")).toBeInTheDocument();
    expect(screen.getByText("Unknown Merchant")).toBeInTheDocument();

    // Expand raw_text proof on SMS item
    await user.click(screen.getByRole("button", { name: /view proof/i }));
    const proof = screen.getByLabelText(/transaction proof/i);
    expect(proof).toHaveTextContent(
      "Alert: <script>alert(1)</script> spent $42.00 card *1234"
    );
    expect(proof.querySelector("script")).toBeNull();

    // Filter via source select (should not redundantly re-fetch summary)
    const summaryCountBeforeFilter = fetchMock.mock.calls.filter(([u]) =>
      String(u).includes("/api/v1/expenses/summary")
    ).length;
    await user.selectOptions(
      screen.getByLabelText(/filter by source/i),
      "sms"
    );
    await waitFor(() => {
      expect(screen.queryByText("Blue Bottle Coffee")).not.toBeInTheDocument();
    });
    expect(screen.getByText("Unknown Merchant")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.filter(([u]) =>
        String(u).includes("/api/v1/expenses/summary")
      ).length
    ).toBe(summaryCountBeforeFilter);

    // Inline edit SMS item without changing Status dropdown -> omits parse_status so backend auto-promotes
    const row = screen.getByText("Unknown Merchant").closest("article")!;
    expect(within(row).getByText("Needs Review")).toBeInTheDocument();
    await user.click(within(row).getByRole("button", { name: /^edit$/i }));
    const merchantEditInput = within(row).getByLabelText(/^merchant$/i);
    await user.clear(merchantEditInput);
    await user.type(merchantEditInput, "Whole Foods");
    await user.click(within(row).getByRole("button", { name: /save changes/i }));

    expect(await screen.findByText("Whole Foods")).toBeInTheDocument();
    const patchCall = fetchMock.mock.calls.find(
      ([, init]) => init?.method === "PATCH"
    );
    expect(patchCall).toBeDefined();
    const patchBody = JSON.parse(String(patchCall?.[1]?.body ?? "{}")) as Record<
      string,
      unknown
    >;
    expect(patchBody).not.toHaveProperty("parse_status");
    const updatedRow = screen.getByText("Whole Foods").closest("article")!;
    expect(within(updatedRow).queryByText("Needs Review")).not.toBeInTheDocument();

    // Clear source filter and test delete confirmation flow
    await user.selectOptions(screen.getByLabelText(/filter by source/i), "");
    expect(await screen.findByText("Blue Bottle Coffee")).toBeInTheDocument();

    const coffeeRow = screen.getByText("Blue Bottle Coffee").closest("article")!;
    await user.click(within(coffeeRow).getByRole("button", { name: /^delete$/i }));

    // Delete must NOT fire before confirmation
    expect(
      fetchMock.mock.calls.filter(([, init]) => init?.method === "DELETE")
    ).toHaveLength(0);

    await user.click(
      within(coffeeRow).getByRole("button", { name: /confirm delete/i })
    );

    await waitFor(() => {
      expect(screen.queryByText("Blue Bottle Coffee")).not.toBeInTheDocument();
    });
    expect(
      fetchMock.mock.calls.filter(([, init]) => init?.method === "DELETE")
    ).toHaveLength(1);
  });

  it("supports SummaryStrip needs_review trigger, category pills, search q filter, and delete cancel", async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, "valid-token-abc");
    const fetchMock = setupMockFetch("valid-token-abc");
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText("Blue Bottle Coffee")).toBeInTheDocument();

    // Trigger needs_review filter from SummaryStrip alert
    await user.click(screen.getByRole("button", { name: /review now/i }));
    await waitFor(() => {
      expect(screen.queryByText("Blue Bottle Coffee")).not.toBeInTheDocument();
    });
    expect(screen.getByText("Unknown Merchant")).toBeInTheDocument();

    // Reset via Show All
    await user.click(screen.getByRole("button", { name: /show all/i }));
    expect(await screen.findByText("Blue Bottle Coffee")).toBeInTheDocument();

    // Category pill filter
    const foodPill = screen.getByRole("button", { name: /food/i });
    await user.click(foodPill);
    await waitFor(() => {
      expect(screen.queryByText("Unknown Merchant")).not.toBeInTheDocument();
    });
    await user.click(foodPill);
    expect(await screen.findByText("Unknown Merchant")).toBeInTheDocument();

    // Search q filter across raw_text
    const searchInput = screen.getByLabelText(/search expenses/i);
    await user.type(searchInput, "card *1234");
    await waitFor(() => {
      expect(screen.queryByText("Blue Bottle Coffee")).not.toBeInTheDocument();
    });
    expect(screen.getByText("Unknown Merchant")).toBeInTheDocument();

    // Cancel delete does not call DELETE
    const smsRow = screen.getByText("Unknown Merchant").closest("article")!;
    await user.click(within(smsRow).getByRole("button", { name: /^delete$/i }));
    await user.click(within(smsRow).getByRole("button", { name: /^cancel$/i }));
    expect(
      fetchMock.mock.calls.filter(([, init]) => init?.method === "DELETE")
    ).toHaveLength(0);
  });

  it("renders ShortcutsGuide templates for all 3 workflows without leaking stored bearer token", async () => {
    const secretToken = "super-secret-live-token-xyz";
    localStorage.setItem(TOKEN_STORAGE_KEY, secretToken);
    setupMockFetch(secretToken);

    const user = userEvent.setup();
    const writeTextMock = vi
      .spyOn(navigator.clipboard, "writeText")
      .mockResolvedValue(undefined);
    render(<App />);

    await user.click(
      screen.getByRole("button", { name: /iphone shortcuts setup/i })
    );

    expect(
      screen.getByRole("heading", { name: /workflow a/i })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: /workflow b/i })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: /workflow c/i })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: /workflow d/i })
    ).toBeInTheDocument();

    expect(document.body.textContent).toContain("<YOUR_CAPTURE_TOKEN>");
    expect(document.body.textContent).not.toContain(secretToken);

    await user.click(screen.getByRole("button", { name: /copy headers/i }));
    expect(writeTextMock).toHaveBeenCalledWith(
      expect.stringContaining("<YOUR_CAPTURE_TOKEN>")
    );
    expect(writeTextMock.mock.calls[0][0]).not.toContain(secretToken);

    await user.click(
      screen.getByRole("button", { name: /copy workflow b json/i })
    );
    expect(writeTextMock).toHaveBeenLastCalledWith(
      expect.stringContaining('"source": "sms"')
    );

    await user.click(
      screen.getByRole("button", { name: /copy workflow d json/i })
    );
    expect(writeTextMock).toHaveBeenLastCalledWith(
      expect.stringContaining('"source": "tng_ewallet"')
    );
  });

  it("supports light/dark theme toggle, budget progressbar meter, and month stepper navigation", async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, "valid-token-abc");
    const fetchMock = setupMockFetch("valid-token-abc");
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText("Blue Bottle Coffee")).toBeInTheDocument();

    // Budget progressbar meter renders with ARIA progressbar role
    const meter = screen.getByRole("progressbar", {
      name: /usd budget usage/i,
    });
    expect(meter).toHaveAttribute("aria-valuenow", "4");

    // Theme toggle switches data-theme attribute between light and dark
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    await user.click(
      screen.getByRole("button", { name: /switch to dark theme/i })
    );
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    await user.click(
      screen.getByRole("button", { name: /switch to light theme/i })
    );
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");

    // Month stepper advances month and triggers summary re-fetch
    const callsBefore = fetchMock.mock.calls.length;
    await user.click(screen.getByRole("button", { name: /previous month/i }));
    await waitFor(() => {
      expect(fetchMock.mock.calls.length).toBeGreaterThan(callsBefore);
    });
  });

  it("formats MYR as RM by default and supports Budget Planner targets, category caps, and copy", async () => {
    expect(formatMinorUnits(1850, "MYR")).toBe("RM 18.50");
    expect(formatMinorUnits(-2500, "RM")).toBe("-RM 25.00");

    localStorage.setItem(TOKEN_STORAGE_KEY, "valid-token-abc");
    const fetchMock = setupMockFetch("valid-token-abc");
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText("Blue Bottle Coffee")).toBeInTheDocument();
    // QuickEntryForm defaults to MYR
    expect(screen.getByLabelText(/^currency$/i)).toHaveValue("MYR");

    // Open Budget Planner tab
    await user.click(screen.getByRole("button", { name: /budget planner/i }));
    expect(
      await screen.findByRole("heading", { name: /monthly budget planner/i })
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/planner currency/i)).toHaveValue("MYR");
    expect(screen.getByText("RM 5,000.00")).toBeInTheDocument();
    expect(screen.getByText("RM 1,000.00")).toBeInTheDocument();

    // Add a new category cap (transport = RM 300)
    const catInput = screen.getByLabelText(/^category$/i);
    await user.clear(catInput);
    await user.type(catInput, "transport");
    await user.type(screen.getByLabelText(/monthly limit/i), "300.00");
    await user.click(screen.getByRole("button", { name: /set category cap/i }));

    await waitFor(() => {
      const catPut = fetchMock.mock.calls.find(
        ([u, init]) =>
          String(u).includes("/api/v1/budgets/") &&
          String(u).includes("/categories/transport") &&
          init?.method === "PUT"
      );
      expect(catPut).toBeDefined();
    });
    expect(await screen.findByText(/of RM 300\.00/)).toBeInTheDocument();

    // Copy Last Month invokes POST /copy-from/
    await user.click(screen.getByRole("button", { name: /copy last month/i }));
    await waitFor(() => {
      const copyCall = fetchMock.mock.calls.find(
        ([u, init]) =>
          String(u).includes("/copy-from/") && init?.method === "POST"
      );
      expect(copyCall).toBeDefined();
    });
  });
});
