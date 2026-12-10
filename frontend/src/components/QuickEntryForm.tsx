import { FormEvent, useState } from "react";
import {
  ApiError,
  captureExpense,
  DEFAULT_CURRENCY,
  normalizeCurrencyInput,
} from "../api/client";
import { PlusIcon } from "./Icons";

interface QuickEntryFormProps {
  onExpenseCaptured: () => void;
}

const COMMON_CATEGORIES = [
  "food",
  "groceries",
  "transport",
  "utilities",
  "shopping",
  "entertainment",
  "health",
  "uncategorized",
];

function createIdempotencyKey(): string {
  if (
    typeof crypto !== "undefined" &&
    typeof crypto.randomUUID === "function"
  ) {
    return `web-${crypto.randomUUID()}`;
  }
  return `web-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function QuickEntryForm({ onExpenseCaptured }: QuickEntryFormProps) {
  const [amount, setAmount] = useState("");
  const [currency, setCurrency] = useState(DEFAULT_CURRENCY);
  const [merchant, setMerchant] = useState("");
  const [category, setCategory] = useState("food");
  const [cardName, setCardName] = useState("");
  const [notes, setNotes] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMsg(null);
    setSuccessMsg(null);

    const trimmedAmount = amount.trim();
    const numericAmount = Number(trimmedAmount);
    if (!trimmedAmount || Number.isNaN(numericAmount) || numericAmount <= 0) {
      setErrorMsg("Enter a positive amount.");
      return;
    }

    const trimmedMerchant = merchant.trim();
    if (!trimmedMerchant) {
      setErrorMsg("Enter a merchant name.");
      return;
    }

    const normalizedCurrency = normalizeCurrencyInput(currency);
    if (!/^[A-Z]{3}$/.test(normalizedCurrency)) {
      setErrorMsg("Currency must be a 3-letter ISO code (e.g. MYR or RM).");
      return;
    }

    setIsSubmitting(true);
    try {
      const result = await captureExpense({
        source: "web_manual",
        amount: trimmedAmount,
        currency: normalizedCurrency,
        merchant: trimmedMerchant,
        category: category.trim().toLowerCase() || "uncategorized",
        card_name: cardName.trim() || undefined,
        notes: notes.trim() || undefined,
        idempotency_key: createIdempotencyKey(),
      });

      setAmount("");
      setMerchant("");
      setCardName("");
      setNotes("");
      setSuccessMsg(
        `Saved ${result.expense.merchant} (${result.expense.currency} ${result.expense.amount}).`
      );
      onExpenseCaptured();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : "Failed to save expense."
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="quick-entry-heading">
      <div className="panel-header">
        <h2 id="quick-entry-heading" className="panel-title">
          <span className="panel-title-icon" aria-hidden="true">
            <PlusIcon size={15} />
          </span>
          <span>Quick Entry</span>
        </h2>
        <span className="badge badge-source">Web Manual</span>
      </div>

      <form className="field-grid" onSubmit={handleSubmit}>
        <div className="field-row-2">
          <div className="field">
            <label htmlFor="qe-amount">Amount</label>
            <input
              id="qe-amount"
              type="number"
              step="0.01"
              min="0.01"
              inputMode="decimal"
              className="input amount-input-hero tabular-nums"
              placeholder="18.50"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              disabled={isSubmitting}
              required
            />
          </div>

          <div className="field">
            <label htmlFor="qe-currency">Currency</label>
            <input
              id="qe-currency"
              type="text"
              maxLength={3}
              className="input tabular-nums"
              style={{ fontWeight: 700, textAlign: "center" }}
              value={currency}
              onChange={(e) => setCurrency(e.target.value.toUpperCase())}
              disabled={isSubmitting}
              required
            />
          </div>
        </div>

        <div className="field">
          <label htmlFor="qe-merchant">Merchant</label>
          <input
            id="qe-merchant"
            type="text"
            maxLength={200}
            className="input"
            placeholder="Blue Bottle Coffee"
            value={merchant}
            onChange={(e) => setMerchant(e.target.value)}
            disabled={isSubmitting}
            required
          />
        </div>

        <div className="field-row-equal">
          <div className="field">
            <label htmlFor="qe-category">Category</label>
            <input
              id="qe-category"
              type="text"
              list="qe-category-options"
              maxLength={64}
              className="input"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              disabled={isSubmitting}
            />
            <datalist id="qe-category-options">
              {COMMON_CATEGORIES.map((cat) => (
                <option key={cat} value={cat} />
              ))}
            </datalist>
          </div>

          <div className="field">
            <label htmlFor="qe-card">Card (Optional)</label>
            <input
              id="qe-card"
              type="text"
              maxLength={100}
              className="input"
              placeholder="Sapphire"
              value={cardName}
              onChange={(e) => setCardName(e.target.value)}
              disabled={isSubmitting}
            />
          </div>
        </div>

        <div className="field">
          <label htmlFor="qe-notes">Notes (Optional)</label>
          <input
            id="qe-notes"
            type="text"
            maxLength={500}
            className="input"
            placeholder="Morning espresso"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            disabled={isSubmitting}
          />
        </div>

        <button
          type="submit"
          className="btn btn-primary btn-block"
          disabled={isSubmitting}
        >
          <PlusIcon size={16} />
          <span>{isSubmitting ? "Capturing..." : "Add Expense"}</span>
        </button>

        {errorMsg && (
          <div className="alert alert-error" role="alert">
            {errorMsg}
          </div>
        )}
        {successMsg && (
          <div className="alert alert-success" role="status">
            {successMsg}
          </div>
        )}
      </form>
    </section>
  );
}
