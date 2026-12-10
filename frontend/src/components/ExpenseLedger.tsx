import { FormEvent, useState } from "react";
import {
  ApiError,
  DEFAULT_CURRENCY,
  deleteExpense,
  formatMinorUnits,
  normalizeCurrencyInput,
  updateExpense,
} from "../api/client";
import type {
  Expense,
  ExpenseSource,
  ParseStatus,
  UpdateExpensePayload,
} from "../types/expense";
import {
  AlertTriangleIcon,
  BoltShortcutIcon,
  CreditCardIcon,
  EditIcon,
  GlobeWebIcon,
  LedgerIcon,
  MessageSmsIcon,
  QrCodeIcon,
  ReceiptProofIcon,
  SearchIcon,
  TrashIcon,
} from "./Icons";

interface ExpenseLedgerProps {
  expenses: Expense[];
  total: number;
  isLoading: boolean;
  error: string | null;
  searchQuery: string;
  onSearchQueryChange: (value: string) => void;
  sourceFilter: ExpenseSource | "";
  onSourceFilterChange: (value: ExpenseSource | "") => void;
  categoryFilter: string;
  onCategoryFilterChange: (value: string) => void;
  needsReviewOnly: boolean;
  onNeedsReviewOnlyChange: (value: boolean) => void;
  onMutated: () => void;
}

const SOURCE_LABELS: Record<ExpenseSource, string> = {
  apple_pay: "Apple Pay",
  sms: "SMS",
  shortcut_manual: "Shortcut",
  web_manual: "Web",
  tng_ewallet: "Touch 'n Go",
};

function SourceAvatarIcon({ source }: { source: ExpenseSource }) {
  switch (source) {
    case "apple_pay":
      return <CreditCardIcon size={18} />;
    case "sms":
      return <MessageSmsIcon size={18} />;
    case "shortcut_manual":
      return <BoltShortcutIcon size={18} />;
    case "web_manual":
      return <GlobeWebIcon size={18} />;
    case "tng_ewallet":
      return <QrCodeIcon size={18} />;
  }
}

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export function ExpenseLedger({
  expenses,
  total,
  isLoading,
  error,
  searchQuery,
  onSearchQueryChange,
  sourceFilter,
  onSourceFilterChange,
  categoryFilter,
  onCategoryFilterChange,
  needsReviewOnly,
  onNeedsReviewOnlyChange,
  onMutated,
}: ExpenseLedgerProps) {
  const [expandedProofIds, setExpandedProofIds] = useState<
    Record<string, boolean>
  >({});
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editMerchant, setEditMerchant] = useState("");
  const [editAmount, setEditAmount] = useState("");
  const [editCurrency, setEditCurrency] = useState(DEFAULT_CURRENCY);
  const [editCategory, setEditCategory] = useState("");
  const [editCardName, setEditCardName] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [editParseStatus, setEditParseStatus] =
    useState<ParseStatus>("structured");
  const [isSavingEdit, setIsSavingEdit] = useState(false);

  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const hasActiveFilters = Boolean(
    searchQuery.trim() ||
      sourceFilter ||
      categoryFilter.trim() ||
      needsReviewOnly
  );

  function clearAllFilters() {
    onSearchQueryChange("");
    onSourceFilterChange("");
    onCategoryFilterChange("");
    onNeedsReviewOnlyChange(false);
  }

  function toggleProof(id: string) {
    setExpandedProofIds((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  function startEdit(expense: Expense) {
    setEditingId(expense.id);
    setConfirmDeleteId(null);
    setActionError(null);
    setEditMerchant(expense.merchant);
    setEditAmount((expense.amount_cents / 100).toFixed(2));
    setEditCurrency(expense.currency);
    setEditCategory(expense.category);
    setEditCardName(expense.card_name ?? "");
    setEditNotes(expense.notes ?? "");
    setEditParseStatus(expense.parse_status);
  }

  async function handleSaveEdit(event: FormEvent, expense: Expense) {
    event.preventDefault();
    setActionError(null);

    const trimmedMerchant = editMerchant.trim();
    if (!trimmedMerchant) {
      setActionError("Merchant cannot be blank.");
      return;
    }

    const trimmedAmount = editAmount.trim();
    const numAmount = Number(trimmedAmount);
    if (!trimmedAmount || Number.isNaN(numAmount) || numAmount <= 0) {
      setActionError("Amount must be positive.");
      return;
    }

    const payload: UpdateExpensePayload = {
      merchant: trimmedMerchant,
      amount: trimmedAmount,
      currency: normalizeCurrencyInput(editCurrency),
      category: editCategory.trim().toLowerCase() || "uncategorized",
      card_name: editCardName.trim() || null,
      notes: editNotes.trim() || null,
    };

    if (editParseStatus !== expense.parse_status) {
      payload.parse_status = editParseStatus;
    }

    setIsSavingEdit(true);
    try {
      await updateExpense(expense.id, payload);
      setEditingId(null);
      onMutated();
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Failed to update expense."
      );
    } finally {
      setIsSavingEdit(false);
    }
  }

  async function handleConfirmDelete(id: string) {
    setActionError(null);
    setDeletingId(id);
    try {
      await deleteExpense(id);
      setConfirmDeleteId(null);
      onMutated();
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Failed to delete expense."
      );
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <section className="panel" aria-labelledby="ledger-heading">
      <div className="panel-header">
        <h2 id="ledger-heading" className="panel-title">
          <span className="panel-title-icon" aria-hidden="true">
            <LedgerIcon size={15} />
          </span>
          <span>Transaction Feed</span>
        </h2>

        <div className="ledger-header-meta">
          {hasActiveFilters && (
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              onClick={clearAllFilters}
            >
              Reset Filters
            </button>
          )}
          <span
            className="record-count-pill tabular-nums"
            role="status"
            aria-atomic="true"
          >
            {total} {total === 1 ? "record" : "records"}
          </span>
        </div>
      </div>

      <div className="filter-bar">
        <div className="search-field-wrap">
          <span className="search-field-icon" aria-hidden="true">
            <SearchIcon size={15} />
          </span>
          <input
            type="search"
            aria-label="Search expenses"
            maxLength={100}
            className="input"
            placeholder="Search merchant or SMS proof..."
            value={searchQuery}
            onChange={(e) => onSearchQueryChange(e.target.value)}
          />
        </div>

        <select
          aria-label="Filter by source"
          className="select"
          value={sourceFilter}
          onChange={(e) =>
            onSourceFilterChange(e.target.value as ExpenseSource | "")
          }
        >
          <option value="">All channels</option>
          <option value="tng_ewallet">Touch &apos;n Go eWallet</option>
          <option value="apple_pay">Apple Pay</option>
          <option value="sms">SMS</option>
          <option value="shortcut_manual">Shortcut</option>
          <option value="web_manual">Web</option>
        </select>

        <input
          type="text"
          aria-label="Filter by category"
          maxLength={64}
          className="input"
          placeholder="Filter category..."
          value={categoryFilter}
          onChange={(e) => onCategoryFilterChange(e.target.value)}
        />

        <label
          className={`review-filter-toggle ${needsReviewOnly ? "active" : ""}`}
        >
          <input
            type="checkbox"
            checked={needsReviewOnly}
            onChange={(e) => onNeedsReviewOnlyChange(e.target.checked)}
          />
          <span>Needs Review</span>
        </label>
      </div>

      {error && (
        <div
          className="alert alert-error"
          role="alert"
          style={{ marginBottom: 12 }}
        >
          {error}
        </div>
      )}

      {actionError && (
        <div
          className="alert alert-error"
          role="alert"
          style={{ marginBottom: 12 }}
        >
          {actionError}
        </div>
      )}

      {isLoading && expenses.length === 0 ? (
        <div className="empty-state">
          <span className="empty-state-icon" aria-hidden="true">
            <LedgerIcon size={20} />
          </span>
          <p className="empty-state-title">Loading transactions...</p>
        </div>
      ) : expenses.length === 0 ? (
        <div className="empty-state">
          <span className="empty-state-icon" aria-hidden="true">
            <ReceiptProofIcon size={20} />
          </span>
          <p className="empty-state-title">
            {hasActiveFilters
              ? "No transactions match your filters"
              : "Your ledger is ready"}
          </p>
          <p className="empty-state-desc">
            {hasActiveFilters
              ? "Try clearing one or more filters to view all captured transactions for this month."
              : "Add an expense from Quick Entry or trigger an iPhone Apple Pay / SMS Shortcut to see transactions appear here instantly."}
          </p>
          {hasActiveFilters && (
            <button
              type="button"
              className="btn btn-sm"
              onClick={clearAllFilters}
            >
              Clear Active Filters
            </button>
          )}
        </div>
      ) : (
        <div className="ledger-list">
          {expenses.map((expense) => {
            const isProofOpen = Boolean(expandedProofIds[expense.id]);
            const isEditing = editingId === expense.id;
            const isConfirmingDelete = confirmDeleteId === expense.id;
            const needsReview = expense.parse_status === "needs_review";

            return (
              <article
                key={expense.id}
                className={`ledger-row ${
                  needsReview ? "needs-review-row" : ""
                }`}
              >
                <div className="ledger-row-main">
                  <div className="ledger-row-left">
                    <span
                      className={`source-avatar ${expense.source}`}
                      aria-hidden="true"
                    >
                      <SourceAvatarIcon source={expense.source} />
                    </span>

                    <div className="ledger-merchant-col">
                      <div className="ledger-merchant-line">
                        <span className="ledger-merchant">
                          {expense.merchant}
                        </span>
                        {needsReview && (
                          <span className="badge badge-warning">
                            <AlertTriangleIcon size={12} />
                            <span>Needs Review</span>
                          </span>
                        )}
                      </div>

                      <div className="ledger-meta">
                        <span className="badge badge-source">
                          {SOURCE_LABELS[expense.source] ?? expense.source}
                        </span>
                        <span className="badge">{expense.category}</span>
                        {expense.card_name && (
                          <>
                            <span className="meta-dot" aria-hidden="true">
                              &bull;
                            </span>
                            <span>{expense.card_name}</span>
                          </>
                        )}
                        <span className="meta-dot" aria-hidden="true">
                          &bull;
                        </span>
                        <span className="tabular-nums">
                          {formatTimestamp(expense.occurred_at)}
                        </span>
                      </div>

                      {expense.notes && (
                        <div className="ledger-note">{expense.notes}</div>
                      )}
                    </div>
                  </div>

                  <div className="ledger-amount-col">
                    <div className="ledger-amount tabular-nums">
                      {formatMinorUnits(expense.amount_cents, expense.currency)}
                    </div>
                    <div className="ledger-currency-sub">
                      {expense.currency}
                    </div>
                  </div>
                </div>

                <div className="ledger-row-footer">
                  <div className="ledger-actions">
                    {expense.raw_text && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        aria-expanded={isProofOpen}
                        onClick={() => toggleProof(expense.id)}
                      >
                        <ReceiptProofIcon size={13} />
                        <span>{isProofOpen ? "Hide Proof" : "View Proof"}</span>
                      </button>
                    )}

                    {!isEditing && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => startEdit(expense)}
                      >
                        <EditIcon size={13} />
                        <span>Edit</span>
                      </button>
                    )}
                  </div>

                  <div className="ledger-actions">
                    {!isConfirmingDelete ? (
                      <button
                        type="button"
                        className="btn btn-sm btn-danger-outline"
                        onClick={() => {
                          setConfirmDeleteId(expense.id);
                          setEditingId(null);
                          setActionError(null);
                        }}
                      >
                        <TrashIcon size={13} />
                        <span>Delete</span>
                      </button>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="btn btn-sm btn-danger"
                          disabled={deletingId === expense.id}
                          onClick={() => handleConfirmDelete(expense.id)}
                        >
                          {deletingId === expense.id
                            ? "Deleting..."
                            : "Confirm Delete"}
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          disabled={deletingId === expense.id}
                          onClick={() => setConfirmDeleteId(null)}
                        >
                          Cancel
                        </button>
                      </>
                    )}
                  </div>
                </div>

                {isProofOpen && expense.raw_text && (
                  <div className="proof-drawer">
                    <div className="proof-drawer-header">
                      <ReceiptProofIcon size={12} />
                      <span>Immutable Raw SMS / Capture Proof</span>
                    </div>
                    <div className="proof-box" aria-label="Transaction proof">
                      {expense.raw_text}
                    </div>
                  </div>
                )}

                {isEditing && (
                  <form
                    className="inline-edit-form"
                    onSubmit={(e) => handleSaveEdit(e, expense)}
                  >
                    <div className="field">
                      <label htmlFor={`edit-merchant-${expense.id}`}>
                        Merchant
                      </label>
                      <input
                        id={`edit-merchant-${expense.id}`}
                        className="input"
                        value={editMerchant}
                        onChange={(e) => setEditMerchant(e.target.value)}
                        disabled={isSavingEdit}
                      />
                    </div>

                    <div className="field">
                      <label htmlFor={`edit-amount-${expense.id}`}>
                        Amount
                      </label>
                      <input
                        id={`edit-amount-${expense.id}`}
                        type="number"
                        step="0.01"
                        min="0.01"
                        className="input tabular-nums"
                        value={editAmount}
                        onChange={(e) => setEditAmount(e.target.value)}
                        disabled={isSavingEdit}
                      />
                    </div>

                    <div className="field">
                      <label htmlFor={`edit-category-${expense.id}`}>
                        Category
                      </label>
                      <input
                        id={`edit-category-${expense.id}`}
                        className="input"
                        value={editCategory}
                        onChange={(e) => setEditCategory(e.target.value)}
                        disabled={isSavingEdit}
                      />
                    </div>

                    <div className="field">
                      <label htmlFor={`edit-currency-${expense.id}`}>
                        Currency
                      </label>
                      <input
                        id={`edit-currency-${expense.id}`}
                        maxLength={3}
                        className="input"
                        value={editCurrency}
                        onChange={(e) =>
                          setEditCurrency(e.target.value.toUpperCase())
                        }
                        disabled={isSavingEdit}
                      />
                    </div>

                    <div className="field">
                      <label htmlFor={`edit-card-${expense.id}`}>
                        Card Name
                      </label>
                      <input
                        id={`edit-card-${expense.id}`}
                        className="input"
                        value={editCardName}
                        onChange={(e) => setEditCardName(e.target.value)}
                        disabled={isSavingEdit}
                      />
                    </div>

                    <div className="field">
                      <label htmlFor={`edit-status-${expense.id}`}>
                        Status
                      </label>
                      <select
                        id={`edit-status-${expense.id}`}
                        className="select"
                        value={editParseStatus}
                        onChange={(e) =>
                          setEditParseStatus(e.target.value as ParseStatus)
                        }
                        disabled={isSavingEdit}
                      >
                        <option value="structured">Structured</option>
                        <option value="parsed">Parsed</option>
                        <option value="needs_review">Needs Review</option>
                      </select>
                    </div>

                    <div className="field" style={{ gridColumn: "1 / -1" }}>
                      <label htmlFor={`edit-notes-${expense.id}`}>Notes</label>
                      <input
                        id={`edit-notes-${expense.id}`}
                        className="input"
                        value={editNotes}
                        onChange={(e) => setEditNotes(e.target.value)}
                        disabled={isSavingEdit}
                      />
                    </div>

                    <div className="inline-edit-actions">
                      <button
                        type="submit"
                        className="btn btn-primary btn-sm"
                        disabled={isSavingEdit}
                      >
                        {isSavingEdit ? "Saving..." : "Save Changes"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={isSavingEdit}
                        onClick={() => setEditingId(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
