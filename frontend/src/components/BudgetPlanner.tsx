import { FormEvent, useEffect, useState } from "react";
import {
  ApiError,
  copyBudgetPlan,
  DEFAULT_CURRENCY,
  deleteCategoryBudget,
  fetchBudgetPlan,
  formatMinorUnits,
  upsertBudgetPlan,
  upsertCategoryBudget,
} from "../api/client";
import type {
  BudgetPlanResponse,
  CategoryBudgetStatus,
} from "../types/expense";
import {
  ArrowUpRightIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  EditIcon,
  PieChartIcon,
  PlusIcon,
  RepeatCopyIcon,
  TrashIcon,
} from "./Icons";

interface BudgetPlannerProps {
  month: string;
  onMonthChange: (nextMonth: string) => void;
  refreshTick: number;
  onPlanMutated: () => void;
  onInspectCategory: (category: string) => void;
}

const CURRENCY_OPTIONS = [
  { code: "MYR", label: "MYR (RM)" },
  { code: "USD", label: "USD ($)" },
  { code: "SGD", label: "SGD (S$)" },
  { code: "EUR", label: "EUR (€)" },
  { code: "GBP", label: "GBP (£)" },
  { code: "AUD", label: "AUD (A$)" },
  { code: "CAD", label: "CAD (C$)" },
];

const PLANNER_CATEGORY_SUGGESTIONS = [
  "food",
  "groceries",
  "transport",
  "utilities",
  "bills",
  "rent",
  "shopping",
  "health",
  "entertainment",
  "subscriptions",
];

function shiftYearMonth(ym: string, deltaMonths: number): string {
  const [yStr, mStr] = ym.split("-");
  const year = Number(yStr);
  const monthIdx = Number(mStr) - 1;
  if (Number.isNaN(year) || Number.isNaN(monthIdx)) {
    return ym;
  }
  const d = new Date(year, monthIdx + deltaMonths, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function statusBadgeLabel(status: CategoryBudgetStatus["status"]): string {
  switch (status) {
    case "ok":
      return "On Track";
    case "warning":
      return "Near Limit";
    case "over":
      return "Over Budget";
    case "unbudgeted":
      return "Unbudgeted";
  }
}

export function BudgetPlanner({
  month,
  onMonthChange,
  refreshTick,
  onPlanMutated,
  onInspectCategory,
}: BudgetPlannerProps) {
  const [currency, setCurrency] = useState<string>(DEFAULT_CURRENCY);
  const [plan, setPlan] = useState<BudgetPlanResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);

  // Monthly targets editor
  const [isEditingTargets, setIsEditingTargets] = useState(false);
  const [incomeInput, setIncomeInput] = useState("");
  const [savingsInput, setSavingsInput] = useState("");
  const [overallCapInput, setOverallCapInput] = useState("");
  const [isSavingTargets, setIsSavingTargets] = useState(false);

  // Add category envelope form
  const [newCategory, setNewCategory] = useState("food");
  const [newCategoryLimit, setNewCategoryLimit] = useState("");
  const [isSavingCategory, setIsSavingCategory] = useState(false);

  // Inline category cap edit
  const [editingCategory, setEditingCategory] = useState<string | null>(null);
  const [editCategoryLimit, setEditCategoryLimit] = useState("");
  const [busyCategory, setBusyCategory] = useState<string | null>(null);

  // Copy previous month state
  const [isCopying, setIsCopying] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setIsLoading(true);
    setErrorMsg(null);

    void fetchBudgetPlan(month, currency, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setPlan(res);
        }
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (err instanceof ApiError && err.status === 401) return;
        setErrorMsg(
          err instanceof ApiError ? err.message : "Failed to load budget plan."
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      });

    return () => controller.abort();
  }, [month, currency, refreshTick]);

  function openTargetEditor() {
    setIncomeInput(
      plan?.monthly_income_cents != null
        ? (plan.monthly_income_cents / 100).toFixed(2)
        : ""
    );
    setSavingsInput(
      plan?.savings_target_cents != null
        ? (plan.savings_target_cents / 100).toFixed(2)
        : ""
    );
    setOverallCapInput(
      plan?.overall_limit_cents != null
        ? (plan.overall_limit_cents / 100).toFixed(2)
        : ""
    );
    setIsEditingTargets(true);
    setErrorMsg(null);
    setNoticeMsg(null);
  }

  async function handleSaveTargets(event: FormEvent) {
    event.preventDefault();
    setErrorMsg(null);
    setNoticeMsg(null);

    const trimIncome = incomeInput.trim();
    const trimSavings = savingsInput.trim();
    const trimCap = overallCapInput.trim();

    if (!trimIncome && !trimSavings && !trimCap) {
      setErrorMsg(
        "Enter at least one monthly target (income, savings, or spending cap)."
      );
      return;
    }

    for (const [label, raw] of [
      ["Monthly income", trimIncome],
      ["Savings goal", trimSavings],
      ["Monthly spending cap", trimCap],
    ]) {
      if (raw && (Number.isNaN(Number(raw)) || Number(raw) < 0)) {
        setErrorMsg(`${label} must be a valid non-negative number.`);
        return;
      }
    }

    setIsSavingTargets(true);
    try {
      const updated = await upsertBudgetPlan(month, {
        currency,
        ...(trimIncome
          ? { monthly_income_amount: trimIncome }
          : { monthly_income_amount: null }),
        ...(trimSavings
          ? { savings_target_amount: trimSavings }
          : { savings_target_amount: null }),
        ...(trimCap ? { overall_limit_amount: trimCap } : {}),
      });
      setPlan(updated);
      setIsEditingTargets(false);
      setNoticeMsg(`Updated monthly targets for ${month}.`);
      onPlanMutated();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Failed to save monthly targets."
      );
    } finally {
      setIsSavingTargets(false);
    }
  }

  async function handleAddCategoryBudget(event: FormEvent) {
    event.preventDefault();
    setErrorMsg(null);
    setNoticeMsg(null);

    const cat = newCategory.trim().toLowerCase();
    if (!cat) {
      setErrorMsg("Enter a category name.");
      return;
    }

    const amt = newCategoryLimit.trim();
    if (!amt || Number.isNaN(Number(amt)) || Number(amt) < 0) {
      setErrorMsg("Enter a valid non-negative category cap.");
      return;
    }

    setIsSavingCategory(true);
    try {
      await upsertCategoryBudget(month, cat, currency, amt);
      setNewCategoryLimit("");
      setNoticeMsg(
        `Saved ${cat} budget cap (${formatMinorUnits(Math.round(Number(amt) * 100), currency)}).`
      );
      onPlanMutated();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Failed to save category budget."
      );
    } finally {
      setIsSavingCategory(false);
    }
  }

  async function handleInlineCategorySave(event: FormEvent, category: string) {
    event.preventDefault();
    setErrorMsg(null);
    setNoticeMsg(null);

    const amt = editCategoryLimit.trim();
    if (!amt || Number.isNaN(Number(amt)) || Number(amt) < 0) {
      setErrorMsg("Enter a valid non-negative category cap.");
      return;
    }

    setBusyCategory(category);
    try {
      await upsertCategoryBudget(month, category, currency, amt);
      setEditingCategory(null);
      setEditCategoryLimit("");
      setNoticeMsg(`Updated ${category} cap.`);
      onPlanMutated();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Failed to update category cap."
      );
    } finally {
      setBusyCategory(null);
    }
  }

  async function handleRemoveCategoryCap(category: string) {
    setErrorMsg(null);
    setNoticeMsg(null);
    setBusyCategory(category);
    try {
      await deleteCategoryBudget(month, category, currency);
      if (editingCategory === category) {
        setEditingCategory(null);
      }
      setNoticeMsg(`Removed budget cap for ${category}.`);
      onPlanMutated();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Failed to remove category cap."
      );
    } finally {
      setBusyCategory(null);
    }
  }

  async function handleCopyLastMonth() {
    const prevMonth = shiftYearMonth(month, -1);
    setErrorMsg(null);
    setNoticeMsg(null);
    setIsCopying(true);
    try {
      const copied = await copyBudgetPlan(month, prevMonth, currency);
      setPlan(copied);
      setNoticeMsg(`Copied ${prevMonth} budget plan into ${month}.`);
      onPlanMutated();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : `Could not copy plan from ${prevMonth}.`
      );
    } finally {
      setIsCopying(false);
    }
  }

  const totalSpent = plan?.total_spent_cents ?? 0;
  const overallCap = plan?.overall_limit_cents ?? null;
  const allocatedTotal = plan?.allocated_total_cents ?? 0;
  const unallocated = plan?.unallocated_cents ?? null;
  const incomeCents = plan?.monthly_income_cents ?? null;
  const savingsCents = plan?.savings_target_cents ?? null;
  const remainingCents = plan?.remaining_cents ?? null;

  const spendBasis =
    overallCap !== null && overallCap > 0
      ? overallCap
      : allocatedTotal > 0
        ? allocatedTotal
        : null;
  const overallPct =
    spendBasis !== null ? (totalSpent / spendBasis) * 100 : null;
  const overallMeterState =
    remainingCents !== null && remainingCents < 0
      ? "over"
      : overallPct !== null && overallPct >= 75
        ? "warn"
        : "ok";

  const savingsRate =
    incomeCents && incomeCents > 0 && savingsCents != null
      ? Math.round((savingsCents / incomeCents) * 100)
      : null;

  const categories = plan?.categories ?? [];

  return (
    <div className="planner-layout">
      <section className="panel" aria-labelledby="planner-heading">
        <div className="planner-topbar">
          <div>
            <h2 id="planner-heading" className="panel-title">
              <span className="panel-title-icon" aria-hidden="true">
                <PieChartIcon size={15} />
              </span>
              <span>Monthly Budget Planner</span>
            </h2>
            <p className="muted" style={{ margin: "4px 0 0" }}>
              Plan your monthly income, savings goal, and per-category caps —
              tracked live against captured transactions.
            </p>
          </div>

          <div className="planner-controls">
            <div className="month-stepper">
              <button
                type="button"
                className="month-step-btn"
                aria-label="Planner previous month"
                onClick={() => onMonthChange(shiftYearMonth(month, -1))}
              >
                <ChevronLeftIcon size={15} />
              </button>
              <label htmlFor="planner-month-input" className="sr-only">
                Planner Month
              </label>
              <input
                id="planner-month-input"
                type="month"
                className="month-input-clean tabular-nums"
                value={month}
                onChange={(e) => {
                  if (e.target.value) onMonthChange(e.target.value);
                }}
              />
              <button
                type="button"
                className="month-step-btn"
                aria-label="Planner next month"
                onClick={() => onMonthChange(shiftYearMonth(month, 1))}
              >
                <ChevronRightIcon size={15} />
              </button>
            </div>

            <select
              aria-label="Planner currency"
              className="select planner-currency-select"
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
            >
              {CURRENCY_OPTIONS.map((opt) => (
                <option key={opt.code} value={opt.code}>
                  {opt.label}
                </option>
              ))}
            </select>

            <button
              type="button"
              className="btn btn-sm"
              disabled={isCopying}
              onClick={handleCopyLastMonth}
            >
              <RepeatCopyIcon size={14} />
              <span>
                {isCopying ? "Copying..." : "Copy Last Month"}
              </span>
            </button>

            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={openTargetEditor}
            >
              <EditIcon size={14} />
              <span>Edit Monthly Targets</span>
            </button>
          </div>
        </div>

        {errorMsg && (
          <div
            className="alert alert-error"
            role="alert"
            style={{ marginTop: 14 }}
          >
            {errorMsg}
          </div>
        )}

        {noticeMsg && (
          <div
            className="alert alert-success"
            role="status"
            style={{ marginTop: 14 }}
          >
            {noticeMsg}
          </div>
        )}

        {isEditingTargets && (
          <form
            className="planner-targets-form"
            onSubmit={handleSaveTargets}
            aria-label="Monthly targets form"
          >
            <div className="field">
              <label htmlFor="plan-income-input">
                Monthly Income ({currency === "MYR" ? "RM" : currency})
              </label>
              <input
                id="plan-income-input"
                type="number"
                step="0.01"
                min="0"
                className="input tabular-nums"
                placeholder="5000.00"
                value={incomeInput}
                onChange={(e) => setIncomeInput(e.target.value)}
                disabled={isSavingTargets}
              />
            </div>

            <div className="field">
              <label htmlFor="plan-savings-input">
                Savings Goal ({currency === "MYR" ? "RM" : currency})
              </label>
              <input
                id="plan-savings-input"
                type="number"
                step="0.01"
                min="0"
                className="input tabular-nums"
                placeholder="1000.00"
                value={savingsInput}
                onChange={(e) => setSavingsInput(e.target.value)}
                disabled={isSavingTargets}
              />
            </div>

            <div className="field">
              <label htmlFor="plan-cap-input">
                Monthly Spending Cap ({currency === "MYR" ? "RM" : currency})
              </label>
              <input
                id="plan-cap-input"
                type="number"
                step="0.01"
                min="0"
                className="input tabular-nums"
                placeholder="3500.00"
                value={overallCapInput}
                onChange={(e) => setOverallCapInput(e.target.value)}
                disabled={isSavingTargets}
              />
            </div>

            <div className="planner-targets-actions">
              <button
                type="submit"
                className="btn btn-primary btn-sm"
                disabled={isSavingTargets}
              >
                {isSavingTargets ? "Saving..." : "Save Plan"}
              </button>
              <button
                type="button"
                className="btn btn-sm"
                disabled={isSavingTargets}
                onClick={() => setIsEditingTargets(false)}
              >
                Cancel
              </button>
            </div>
          </form>
        )}

        <div className="planner-kpi-grid">
          <div className="kpi-card">
            <span className="kpi-label">Monthly Income</span>
            <strong className="kpi-value tabular-nums">
              {incomeCents !== null
                ? formatMinorUnits(incomeCents, currency)
                : "Not set"}
            </strong>
            <span className="kpi-sub">
              {incomeCents !== null
                ? "Target inflow for this month"
                : "Set your income to track savings rate"}
            </span>
          </div>

          <div className="kpi-card">
            <span className="kpi-label">Savings Goal</span>
            <strong className="kpi-value tabular-nums">
              {savingsCents !== null
                ? formatMinorUnits(savingsCents, currency)
                : "Not set"}
            </strong>
            <span className="kpi-sub tabular-nums">
              {savingsRate !== null
                ? `${savingsRate}% of monthly income`
                : "Optional monthly reserve"}
            </span>
          </div>

          <div className="kpi-card">
            <span className="kpi-label">Planned Budget &amp; Allocation</span>
            <strong className="kpi-value tabular-nums">
              {overallCap !== null
                ? formatMinorUnits(overallCap, currency)
                : formatMinorUnits(allocatedTotal, currency)}
            </strong>
            <span className="kpi-sub tabular-nums">
              Allocated: {formatMinorUnits(allocatedTotal, currency)}
              {unallocated !== null
                ? unallocated >= 0
                  ? ` · Unallocated: ${formatMinorUnits(unallocated, currency)}`
                  : ` · Over-allocated by ${formatMinorUnits(Math.abs(unallocated), currency)}`
                : ""}
            </span>
          </div>

          <div className="kpi-card">
            <span className="kpi-label">Actual Spent</span>
            <strong className="kpi-value tabular-nums">
              {formatMinorUnits(totalSpent, currency)}
            </strong>
            {overallPct !== null && (
              <div
                className="budget-meter-track"
                role="progressbar"
                aria-label="Overall monthly plan progress"
                aria-valuenow={Math.round(overallPct)}
                aria-valuemin={0}
                aria-valuemax={100}
                style={{ margin: "6px 0 4px" }}
              >
                <div
                  className={`budget-meter-fill ${overallMeterState}`}
                  style={{ width: `${Math.min(100, Math.max(0, overallPct))}%` }}
                />
              </div>
            )}
            <span
              className={`kpi-sub tabular-nums ${
                remainingCents !== null
                  ? remainingCents < 0
                    ? "remaining-over"
                    : "remaining-ok"
                  : ""
              }`}
            >
              {remainingCents !== null
                ? remainingCents < 0
                  ? `Over plan by ${formatMinorUnits(Math.abs(remainingCents), currency)}`
                  : `${formatMinorUnits(remainingCents, currency)} remaining`
                : "Set a cap or category budgets to track balance"}
            </span>
          </div>
        </div>
      </section>

      <section className="panel" aria-labelledby="category-envelopes-heading">
        <div className="panel-header">
          <h3 id="category-envelopes-heading" className="panel-title">
            <span>Category Allocations</span>
          </h3>
          <span className="record-count-pill tabular-nums">
            {categories.length}{" "}
            {categories.length === 1 ? "category" : "categories"}
          </span>
        </div>

        <form
          className="add-envelope-form"
          onSubmit={handleAddCategoryBudget}
          aria-label="Add category budget"
        >
          <div className="field">
            <label htmlFor="planner-new-category">Category</label>
            <input
              id="planner-new-category"
              type="text"
              list="planner-category-suggestions"
              maxLength={64}
              className="input"
              placeholder="food, groceries, transport..."
              value={newCategory}
              onChange={(e) => setNewCategory(e.target.value)}
              disabled={isSavingCategory}
            />
            <datalist id="planner-category-suggestions">
              {PLANNER_CATEGORY_SUGGESTIONS.map((cat) => (
                <option key={cat} value={cat} />
              ))}
            </datalist>
          </div>

          <div className="field">
            <label htmlFor="planner-new-limit">
              Monthly Limit ({currency === "MYR" ? "RM" : currency})
            </label>
            <input
              id="planner-new-limit"
              type="number"
              step="0.01"
              min="0"
              className="input tabular-nums"
              placeholder="600.00"
              value={newCategoryLimit}
              onChange={(e) => setNewCategoryLimit(e.target.value)}
              disabled={isSavingCategory}
            />
          </div>

          <div className="add-envelope-submit">
            <button
              type="submit"
              className="btn btn-primary"
              disabled={isSavingCategory}
            >
              <PlusIcon size={15} />
              <span>{isSavingCategory ? "Saving..." : "Set Category Cap"}</span>
            </button>
          </div>
        </form>

        {isLoading && !plan ? (
          <div className="empty-state">
            <p className="empty-state-title">Loading budget plan...</p>
          </div>
        ) : categories.length === 0 ? (
          <div className="empty-state">
            <span className="empty-state-icon" aria-hidden="true">
              <PieChartIcon size={20} />
            </span>
            <p className="empty-state-title">No category caps yet for {month}</p>
            <p className="empty-state-desc">
              Add your first category cap above (like Food, Groceries, or
              Transport in RM) or click <strong>Copy Last Month</strong> to
              reuse a previous plan.
            </p>
          </div>
        ) : (
          <div className="envelope-grid">
            {categories.map((row) => {
              const isEditing = editingCategory === row.category;
              const isBusy = busyCategory === row.category;
              const meterWidth =
                row.utilization_pct !== null
                  ? Math.min(100, Math.max(0, row.utilization_pct))
                  : 0;
              const meterClass =
                row.status === "over"
                  ? "over"
                  : row.status === "warning"
                    ? "warn"
                    : "ok";

              return (
                <article
                  key={row.category}
                  className={`envelope-card status-${row.status}`}
                >
                  <div className="envelope-card-top">
                    <div className="envelope-title-row">
                      <span className="envelope-name">{row.category}</span>
                      <span className={`badge badge-status-${row.status}`}>
                        {statusBadgeLabel(row.status)}
                      </span>
                    </div>
                    <span className="muted tabular-nums" style={{ fontSize: "0.76rem" }}>
                      {row.expense_count}{" "}
                      {row.expense_count === 1 ? "tx" : "txs"}
                    </span>
                  </div>

                  <div className="envelope-figures tabular-nums">
                    <strong className="envelope-spent">
                      {formatMinorUnits(row.spent_cents, row.currency)}
                    </strong>
                    <span className="muted">
                      {row.limit_cents !== null
                        ? `of ${formatMinorUnits(row.limit_cents, row.currency)}`
                        : "no cap set"}
                    </span>
                  </div>

                  {row.limit_cents !== null && (
                    <div
                      className="budget-meter-track"
                      role="progressbar"
                      aria-label={`${row.category} budget usage`}
                      aria-valuenow={Math.round(row.utilization_pct ?? 0)}
                      aria-valuemin={0}
                      aria-valuemax={100}
                    >
                      <div
                        className={`budget-meter-fill ${meterClass}`}
                        style={{ width: `${meterWidth}%` }}
                      />
                    </div>
                  )}

                  <div className="envelope-footer">
                    <span
                      className={`tabular-nums ${
                        row.remaining_cents !== null
                          ? row.remaining_cents < 0
                            ? "remaining-over"
                            : "remaining-ok"
                          : "muted"
                      }`}
                      style={{ fontSize: "0.79rem" }}
                    >
                      {row.remaining_cents !== null
                        ? row.remaining_cents < 0
                          ? `Over by ${formatMinorUnits(Math.abs(row.remaining_cents), row.currency)}`
                          : `${formatMinorUnits(row.remaining_cents, row.currency)} left (${Math.round(row.utilization_pct ?? 0)}%)`
                        : "Unplanned spend"}
                    </span>

                    <div className="ledger-actions">
                      <button
                        type="button"
                        className="btn btn-sm btn-ghost"
                        onClick={() => onInspectCategory(row.category)}
                      >
                        <ArrowUpRightIcon size={13} />
                        <span>View Ledger</span>
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={isBusy}
                        onClick={() => {
                          setEditingCategory(row.category);
                          setEditCategoryLimit(
                            row.limit_cents !== null
                              ? (row.limit_cents / 100).toFixed(2)
                              : ""
                          );
                        }}
                      >
                        <EditIcon size={13} />
                        <span>{row.limit_cents !== null ? "Edit" : "Set Cap"}</span>
                      </button>
                      {row.limit_cents !== null && (
                        <button
                          type="button"
                          className="btn btn-sm btn-danger-outline"
                          aria-label={`Remove ${row.category} cap`}
                          disabled={isBusy}
                          onClick={() => handleRemoveCategoryCap(row.category)}
                        >
                          <TrashIcon size={13} />
                        </button>
                      )}
                    </div>
                  </div>

                  {isEditing && (
                    <form
                      className="budget-editor-row"
                      onSubmit={(e) => handleInlineCategorySave(e, row.category)}
                    >
                      <input
                        type="number"
                        step="0.01"
                        min="0"
                        aria-label={`Cap for ${row.category}`}
                        className="input tabular-nums"
                        placeholder="500.00"
                        value={editCategoryLimit}
                        onChange={(e) => setEditCategoryLimit(e.target.value)}
                        disabled={isBusy}
                      />
                      <button
                        type="submit"
                        className="btn btn-primary btn-sm"
                        disabled={isBusy}
                      >
                        {isBusy ? "Saving..." : "Save"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => setEditingCategory(null)}
                      >
                        Cancel
                      </button>
                    </form>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
