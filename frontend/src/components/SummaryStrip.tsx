import { FormEvent, useState } from "react";
import { ApiError, formatMinorUnits, upsertMonthlyBudget } from "../api/client";
import type { CurrencyTotal, ExpenseSummaryResponse } from "../types/expense";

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
  const [newBudgetCurrency, setNewBudgetCurrency] = useState("USD");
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
  const needsReviewCount = summary?.needs_review_count ?? 0;

  return (
    <section className="panel" aria-labelledby="summary-heading">
      <div className="month-header">
        <h2 id="summary-heading" className="panel-title" style={{ margin: 0 }}>
          Monthly Summary
        </h2>
        <div className="field" style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
          <label htmlFor="summary-month-input">Month</label>
          <input
            id="summary-month-input"
            type="month"
            className="input tabular-nums"
            style={{ width: "auto", padding: "4px 8px" }}
            value={month}
            onChange={(e) => {
              if (e.target.value) {
                onMonthChange(e.target.value);
              }
            }}
          />
        </div>
      </div>

      {needsReviewCount > 0 && (
        <div className="alert alert-warning" role="status" style={{ marginBottom: 12 }}>
          <span>
            <strong className="tabular-nums">{needsReviewCount}</strong>{" "}
            {needsReviewCount === 1 ? "expense needs" : "expenses need"} review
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
          <p className="muted" style={{ margin: "0 0 8px" }}>
            No expenses or budgets recorded for {month}.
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
                  onChange={(e) => setNewBudgetCurrency(e.target.value.toUpperCase())}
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

            return (
              <div key={item.currency} className="currency-card">
                <div className="currency-card-top">
                  <span className="currency-code">{item.currency}</span>
                  <span className="muted tabular-nums">
                    {item.count} {item.count === 1 ? "entry" : "entries"}
                  </span>
                </div>

                <div className="spent-amount tabular-nums">
                  {formatMinorUnits(item.total_cents, item.currency)}
                </div>

                <div className="budget-meta">
                  {item.budget_cents !== null && item.remaining_cents !== null ? (
                    <>
                      <span className="tabular-nums">
                        Budget: {formatMinorUnits(item.budget_cents, item.currency)}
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
                    <span>No monthly budget cap</span>
                  )}

                  {!isEditing && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => startEditBudget(item)}
                    >
                      {item.budget_cents !== null ? "Edit Budget" : "Set Budget"}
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
        <div className="alert alert-error" role="alert">
          {budgetError}
        </div>
      )}

      {categories.length > 0 && (
        <div>
          <div
            className="muted"
            style={{ marginTop: 14, fontSize: "0.78rem", fontWeight: 600 }}
          >
            BY CATEGORY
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
                  <span className="tabular-nums">
                    {formatMinorUnits(cat.total_cents, cat.currency)}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </section>
  );
}
