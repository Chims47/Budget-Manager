import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  fetchExpenses,
  fetchSummary,
  getStoredToken,
  setUnauthorizedHandler,
} from "./api/client";
import { ExpenseLedger } from "./components/ExpenseLedger";
import { QuickEntryForm } from "./components/QuickEntryForm";
import { ShortcutsGuide } from "./components/ShortcutsGuide";
import { SummaryStrip } from "./components/SummaryStrip";
import { TokenGate } from "./components/TokenGate";
import type {
  Expense,
  ExpenseSource,
  ExpenseSummaryResponse,
} from "./types/expense";

type ActiveTab = "ledger" | "shortcuts";

function getCurrentYearMonth(): string {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  return `${year}-${month}`;
}

export function App() {
  const [isAuthenticated, setIsAuthenticated] = useState<boolean>(() =>
    Boolean(getStoredToken())
  );
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>("ledger");

  const [month, setMonth] = useState<string>(getCurrentYearMonth);
  const [searchQuery, setSearchQuery] = useState("");
  const [sourceFilter, setSourceFilter] = useState<ExpenseSource | "">("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [needsReviewOnly, setNeedsReviewOnly] = useState(false);

  const [summary, setSummary] = useState<ExpenseSummaryResponse | null>(null);
  const [isSummaryLoading, setIsSummaryLoading] = useState(false);
  const [expenses, setExpenses] = useState<Expense[]>([]);
  const [totalExpenses, setTotalExpenses] = useState(0);
  const [isLedgerLoading, setIsLedgerLoading] = useState(false);
  const [ledgerError, setLedgerError] = useState<string | null>(null);

  const [refreshTick, setRefreshTick] = useState(0);

  const handleUnauthorized = useCallback(() => {
    setIsAuthenticated(false);
    setSummary(null);
    setExpenses([]);
    setTotalExpenses(0);
    setSessionNotice("Session expired or token rejected. Please reconnect.");
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(handleUnauthorized);
    return () => setUnauthorizedHandler(null);
  }, [handleUnauthorized]);

  const loadData = useCallback(async () => {
    if (!isAuthenticated) return;

    setIsSummaryLoading(true);
    setIsLedgerLoading(true);
    setLedgerError(null);

    try {
      const [summaryRes, expensesRes] = await Promise.all([
        fetchSummary(month),
        fetchExpenses({
          month,
          q: searchQuery.trim() || undefined,
          source: sourceFilter || undefined,
          category: categoryFilter.trim().toLowerCase() || undefined,
          parse_status: needsReviewOnly ? "needs_review" : undefined,
          limit: 100,
          offset: 0,
        }),
      ]);
      setSummary(summaryRes);
      setExpenses(expensesRes.items);
      setTotalExpenses(expensesRes.total);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        return;
      }
      setLedgerError(
        err instanceof ApiError ? err.message : "Failed to load expenses."
      );
    } finally {
      setIsSummaryLoading(false);
      setIsLedgerLoading(false);
    }
  }, [
    isAuthenticated,
    month,
    searchQuery,
    sourceFilter,
    categoryFilter,
    needsReviewOnly,
  ]);

  useEffect(() => {
    void loadData();
  }, [loadData, refreshTick]);

  function triggerRefresh() {
    setRefreshTick((t) => t + 1);
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand-block">
          <h1>Budget Manager</h1>
          <p className="brand-subtitle">
            Personal expense capture &amp; editorial ledger
          </p>
        </div>

        <div className="header-controls">
          <nav className="tab-nav" aria-label="Primary views">
            <button
              type="button"
              className={`tab-btn ${activeTab === "ledger" ? "active" : ""}`}
              onClick={() => setActiveTab("ledger")}
            >
              Ledger
            </button>
            <button
              type="button"
              className={`tab-btn ${activeTab === "shortcuts" ? "active" : ""}`}
              onClick={() => setActiveTab("shortcuts")}
            >
              iPhone Shortcuts Setup
            </button>
          </nav>

          {isAuthenticated && (
            <TokenGate
              isAuthenticated={true}
              month={month}
              onAuthenticated={(initialSummary) => {
                setSummary(initialSummary);
                setIsAuthenticated(true);
              }}
              onDisconnected={() => {
                setIsAuthenticated(false);
                setSummary(null);
                setExpenses([]);
                setTotalExpenses(0);
                setSessionNotice(null);
              }}
            />
          )}
        </div>
      </header>

      <main>
        {activeTab === "shortcuts" ? (
          <ShortcutsGuide />
        ) : !isAuthenticated ? (
          <TokenGate
            isAuthenticated={false}
            month={month}
            sessionNotice={sessionNotice}
            onAuthenticated={(initialSummary) => {
              setSessionNotice(null);
              setSummary(initialSummary);
              setIsAuthenticated(true);
            }}
            onDisconnected={() => {
              setIsAuthenticated(false);
            }}
          />
        ) : (
          <div className="workspace-grid">
            <div className="sidebar-stack">
              <SummaryStrip
                month={month}
                onMonthChange={setMonth}
                summary={summary}
                isLoading={isSummaryLoading}
                activeCategory={categoryFilter}
                onSelectCategory={setCategoryFilter}
                needsReviewOnly={needsReviewOnly}
                onToggleNeedsReview={() => setNeedsReviewOnly((prev) => !prev)}
                onBudgetUpdated={triggerRefresh}
              />
              <QuickEntryForm onExpenseCaptured={triggerRefresh} />
            </div>

            <ExpenseLedger
              expenses={expenses}
              total={totalExpenses}
              isLoading={isLedgerLoading}
              error={ledgerError}
              searchQuery={searchQuery}
              onSearchQueryChange={setSearchQuery}
              sourceFilter={sourceFilter}
              onSourceFilterChange={setSourceFilter}
              categoryFilter={categoryFilter}
              onCategoryFilterChange={setCategoryFilter}
              needsReviewOnly={needsReviewOnly}
              onNeedsReviewOnlyChange={setNeedsReviewOnly}
              onMutated={triggerRefresh}
            />
          </div>
        )}
      </main>
    </div>
  );
}

export default App;
