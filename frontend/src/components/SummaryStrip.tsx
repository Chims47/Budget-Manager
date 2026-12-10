import { FormEvent, useState } from "react";
import {
  ApiError,
  DEFAULT_CURRENCY,
  formatMinorUnits,
  upsertMonthlyBudget,
} from "../api/client";
import type {
  CurrencyTotal,
  ExpenseSource,
  ExpenseSummaryResponse,
} from "../types/expense";
import {
  AlertTriangleIcon,
  BoltShortcutIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  CreditCardIcon,
  GlobeWebIcon,
  LedgerIcon,
  MessageSmsIcon,
  QrCodeIcon,
} from "./Icons";

interface SummaryStripProps {
  month: string;
  onMonthChange: (nextMonth: string) => void;
  summary: ExpenseSummaryResponse | null;
  isLoading: boolean;
  activeCategory: string;
  onSelectCategory: (category: string) => void;
  needsReviewOnly: boolean;
  onToggleNeedsReview: () => void;
  onBudgetUpdated: () => void;
}

const SOURCE_LABELS: Record<ExpenseSource, string> = {
  apple_pay: "Apple Pay",
  sms: "SMS",
  shortcut_manual: "Shortcut",
  web_manual: "Web",
  tng_ewallet: "Touch 'n Go",
};

function shiftYearMonth(ym: string, deltaMonths: number): string {
  const [yStr, mStr] = ym.split("-");
  const year = Number(yStr);
  const monthIdx = Number(mStr) - 1;
  if (Number.isNaN(year) || Number.isNaN(monthIdx)) {
    return ym;
  }
  const d = new Date(year, monthIdx + deltaMonths, 1);
  const nextY = d.getFullYear();
  const nextM = String(d.getMonth() + 1).padStart(2, "0");
  return `${nextY}-${nextM}`;
}

function SourceMiniIcon({ source }: { source: ExpenseSource }) {
  switch (source) {
    case "apple_pay":
      return <CreditCardIcon size={13} />;
    case "sms":
      return <MessageSmsIcon size={13} />;
    case "shortcut_manual":
      return <BoltShortcutIcon size={13} />;
    case "web_manual":
      return <GlobeWebIcon size={13} />;
    case "tng_ewallet":
      return <QrCodeIcon size={13} />;
  }
}

export function SummaryStrip({
  month,
  onMonthChange,
  summary,
  isLoading,
  activeCategory,
  onSelectCategory,
  needsReviewOnly,
  onToggleNeedsReview,
  onBudgetUpdated,
}: SummaryStripProps) {
  const [editingCurrency, setEditingCurrency] = useState<string | null>(null);
  const [budgetInput, setBudgetInput] = useState("");
  const [newBudgetCurrency, setNewBudgetCurrency] = useState(DEFAULT_CURRENCY);
  const [showNewBudgetForm, setShowNewBudgetForm] = useState(false);
  const [savingBudget, setSavingBudget] = useState(false);
  const [budgetError, setBudgetError] = useState<string | null>(null);

  function startEditBudget(item: CurrencyTotal) {
    setEditingCurrency(item.currency);
    setBudgetInput(
      item.budget_cents !== null ? (item.budget_cents / 100).toFixed(2) : ""
    );
    setBudgetError(null);
    setShowNewBudgetForm(false);
  }

  async function handleSaveBudget(event: FormEvent, currency: string) {
    event.preventDefault();
    const trimmed = budgetInput.trim();
    const parsed = Number(trimmed);
    if (!trimmed || Number.isNaN(parsed) || parsed < 0) {
      setBudgetError("Enter a valid non-negative budget amount.");
      return;
    }

    setSavingBudget(true);
    setBudgetError(null);
    try {
      await upsertMonthlyBudget(month, currency, trimmed);
      setEditingCurrency(null);
      setShowNewBudgetForm(false);
      setBudgetInput("");
      onBudgetUpdated();
    } catch (err) {
      setBudgetError(
        err instanceof ApiError ? err.message : "Failed to save monthly budget."
      );
    } finally {
      setSavingBudget(false);
    }
  }

  const totals = summary?.totals_by_currency ?? [];
  const categories = summary?.by_category ?? [];
  const sources = summary?.by_source ?? [];
  const needsReviewCount = summary?.needs_review_count ?? 0;

  return (
    <section className="panel" aria-labelledby="summary-heading">
      <div className="month-header">
        <h2 id="summary-heading" className="panel-title">
          <span className="panel-title-icon" aria-hidden="true">
            <LedgerIcon size={15} />
          </span>
          <span>Monthly Overview</span>
        </h2>

        <div className="month-stepper">
          <button
            type="button"
            className="month-step-btn"
            aria-label="Previous month"
            title="Previous month"
            onClick={() => onMonthChange(shiftYearMonth(month, -1))}
          >
            <ChevronLeftIcon size={15} />
          </button>
          <label htmlFor="summary-month-input" className="sr-only">
            Month
          </label>
          <input
            id="summary-month-input"
            type="month"
            className="month-input-clean tabular-nums"
            value={month}
            onChange={(e) => {
              if (e.target.value) {
                onMonthChange(e.target.value);
              }
            }}
          />
          <button
            type="button"
            className="month-step-btn"
            aria-label="Next month"
            title="Next month"
            onClick={() => onMonthChange(shiftYearMonth(month, 1))}
          >
            <ChevronRightIcon size={15} />
          </button>
        </div>
      </div>

      {needsReviewCount > 0 && (
        <div
          className="alert alert-warning"
          role="status"
          style={{ marginBottom: 14 }}
        >
          <span className="alert-warning-content">
            <AlertTriangleIcon size={16} />
            <span>
              <strong className="tabular-nums">{needsReviewCount}</strong>{" "}
              {needsReviewCount === 1 ? "expense needs" : "expenses need"}{" "}
              review
            </span>
          </span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={onToggleNeedsReview}
          >
            {needsReviewOnly ? "Show All" : "Review Now"}
          </button>
        </div>
      )}

      {isLoading && !summary ? (
        <p className="muted">Loading monthly summary...</p>
      ) : totals.length === 0 ? (
        <div className="currency-card">
          <div className="spent-label">Total spent in {month}</div>
          <div className="spent-amount tabular-nums">
            {formatMinorUnits(0, DEFAULT_CURRENCY)}
          </div>
          <p className="muted" style={{ margin: "0 0 12px" }}>
            No expenses or monthly budget recorded yet for {month}.
          </p>
          {!showNewBudgetForm ? (
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setShowNewBudgetForm(true);
                setEditingCurrency(null);
                setBudgetInput("");
                setBudgetError(null);
              }}
            >
              Set Monthly Budget
            </button>
          ) : (
            <form
              onSubmit={(e) => handleSaveBudget(e, newBudgetCurrency)}
              className="field-grid"
            >
              <div className="field-row-2">
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  aria-label="Budget amount"
                  className="input tabular-nums"
                  placeholder="1500.00"
                  value={budgetInput}
                  onChange={(e) => setBudgetInput(e.target.value)}
                />
                <input
                  type="text"
                  maxLength={3}
                  aria-label="Budget currency"
                  className="input"
                  value={newBudgetCurrency}
                  onChange={(e) =>
                    setNewBudgetCurrency(e.target.value.toUpperCase())
                  }
                />
              </div>
              <div className="ledger-actions">
                <button
                  type="submit"
                  className="btn btn-primary btn-sm"
                  disabled={savingBudget}
                >
                  {savingBudget ? "Saving..." : "Save Budget"}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setShowNewBudgetForm(false)}
                >
                  Cancel
                </button>
              </div>
            </form>
          )}
        </div>
      ) : (
        <div className="currency-cards">
          {totals.map((item) => {
            const isOver =
              item.remaining_cents !== null && item.remaining_cents < 0;
            const isEditing = editingCurrency === item.currency;
            const hasBudget =
              item.budget_cents !== null && item.budget_cents > 0;
            const rawPct = hasBudget
              ? (item.total_cents / (item.budget_cents ?? 1)) * 100
              : 0;
            const clampedPct = Math.min(100, Math.max(0, rawPct));
            const meterState = isOver
              ? "over"
              : rawPct >= 75
                ? "warn"
                : "ok";

            return (
              <div key={item.currency} className="currency-card">
                <div className="currency-card-top">
                  <span className="currency-badge">{item.currency}</span>
                  <span className="muted tabular-nums" style={{ fontSize: "0.77rem" }}>
                    {item.count} {item.count === 1 ? "transaction" : "transactions"}
                  </span>
                </div>

                <div className="spent-amount tabular-nums">
                  {formatMinorUnits(item.total_cents, item.currency)}
                </div>

                {hasBudget && (
                  <div className="budget-meter-wrap">
                    <div
                      className="budget-meter-track"
                      role="progressbar"
                      aria-label={`${item.currency} budget usage`}
                      aria-valuenow={Math.round(rawPct)}
                      aria-valuemin={0}
                      aria-valuemax={100}
                    >
                      <div
                        className={`budget-meter-fill ${meterState}`}
                        style={{ width: `${clampedPct}%` }}
                      />
                    </div>
                  </div>
                )}

                <div className="budget-meta">
                  <div className="budget-stats">
                    {item.budget_cents !== null &&
                    item.remaining_cents !== null ? (
                      <>
                        <span className="tabular-nums">
                          Cap:{" "}
                          <strong>
                            {formatMinorUnits(item.budget_cents, item.currency)}
                          </strong>
                          {hasBudget ? ` (${rawPct.toFixed(0)}%)` : ""}
                        </span>
                        <span
                          className={`tabular-nums ${
                            isOver ? "remaining-over" : "remaining-ok"
                          }`}
                        >
                          {isOver ? "Over by " : "Remaining: "}
                          {formatMinorUnits(
                            Math.abs(item.remaining_cents),
                            item.currency
                          )}
                        </span>
                      </>
                    ) : (
                      <span>No monthly budget cap set</span>
                    )}
                  </div>

                  {!isEditing && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => startEditBudget(item)}
                    >
                      {item.budget_cents !== null
                        ? "Edit Budget"
                        : "Set Budget"}
                    </button>
                  )}
                </div>

                {isEditing && (
                  <form
                    className="budget-editor-row"
                    onSubmit={(e) => handleSaveBudget(e, item.currency)}
                  >
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      aria-label={`Budget limit for ${item.currency}`}
                      className="input tabular-nums"
                      placeholder="1500.00"
                      value={budgetInput}
                      onChange={(e) => setBudgetInput(e.target.value)}
                      disabled={savingBudget}
                    />
                    <button
                      type="submit"
                      className="btn btn-primary btn-sm"
                      disabled={savingBudget}
                    >
                      {savingBudget ? "Saving..." : "Save"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => {
                        setEditingCurrency(null);
                        setBudgetError(null);
                      }}
                    >
                      Cancel
                    </button>
                  </form>
                )}
              </div>
            );
          })}
        </div>
      )}

      {budgetError && (
        <div
          className="alert alert-error"
          role="alert"
          style={{ marginTop: 10 }}
        >
          {budgetError}
        </div>
      )}

      {categories.length > 0 && (
        <div>
          <div className="section-micro-heading">
            <span>By Category</span>
            {activeCategory && (
              <span style={{ textTransform: "none", fontWeight: 500 }}>
                Filtered
              </span>
            )}
          </div>
          <div className="category-pills">
            {categories.map((cat) => {
              const key = `${cat.category}-${cat.currency}`;
              const isActive =
                activeCategory.toLowerCase() === cat.category.toLowerCase();
              return (
                <button
                  key={key}
                  type="button"
                  className={`category-pill ${isActive ? "active" : ""}`}
                  onClick={() =>
                    onSelectCategory(isActive ? "" : cat.category)
                  }
                >
                  <span>{cat.category}</span>
                  <span className="category-pill-amount tabular-nums">
                    {formatMinorUnits(cat.total_cents, cat.currency)}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {sources.length > 0 && (
        <div>
          <div className="section-micro-heading">
            <span>Capture Channels</span>
          </div>
          <div className="source-split-list">
            {sources.map((src) => (
              <span
                key={`${src.source}-${src.currency}`}
                className="source-mini-stat"
              >
                <SourceMiniIcon source={src.source} />
                <span>{SOURCE_LABELS[src.source] ?? src.source}</span>
                <strong className="tabular-nums" style={{ color: "var(--text-primary)" }}>
                  {src.count}
                </strong>
              </span>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
