import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  fetchExpenses,
  fetchSummary,
  getStoredToken,
  setUnauthorizedHandler,
} from "./api/client";
import { BudgetPlanner } from "./components/BudgetPlanner";
import { ExpenseLedger } from "./components/ExpenseLedger";
import {
  LedgerIcon,
  MoonIcon,
  PieChartIcon,
  SmartphoneIcon,
  SunIcon,
  WalletLogoIcon,
} from "./components/Icons";
import { QuickEntryForm } from "./components/QuickEntryForm";
import { ShortcutsGuide } from "./components/ShortcutsGuide";
import { SummaryStrip } from "./components/SummaryStrip";
import { TokenGate } from "./components/TokenGate";
import type {
  Expense,
  ExpenseSource,
  ExpenseSummaryResponse,
} from "./types/expense";

type ActiveTab = "ledger" | "planner" | "shortcuts";
type ColorTheme = "light" | "dark";

const THEME_STORAGE_KEY = "bm_color_theme";

function getInitialTheme(): ColorTheme {
  try {
    const saved = localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === "light" || saved === "dark") {
      return saved;
    }
  } catch {
    // Ignore storage read restrictions
  }
  return "light";
}

function getCurrentYearMonth(): string {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  return `${year}-${month}`;
}

export function App() {
  const [theme, setTheme] = useState<ColorTheme>(getInitialTheme);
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

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Ignore storage write restrictions
    }
  }, [theme]);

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

  useEffect(() => {
    if (!isAuthenticated) return;

    const controller = new AbortController();
    setIsSummaryLoading(true);

    void fetchSummary(month, controller.signal)
      .then((summaryRes) => {
        if (!controller.signal.aborted) {
          setSummary(summaryRes);
        }
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (err instanceof ApiError && err.status === 401) return;
        setLedgerError(
          err instanceof ApiError ? err.message : "Failed to load summary."
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsSummaryLoading(false);
        }
      });

    return () => controller.abort();
  }, [isAuthenticated, month, refreshTick]);

  useEffect(() => {
    if (!isAuthenticated) return;

    const controller = new AbortController();
    setIsLedgerLoading(true);
    setLedgerError(null);

    void fetchExpenses(
      {
        month,
        q: searchQuery.trim() || undefined,
        source: sourceFilter || undefined,
        category: categoryFilter.trim().toLowerCase() || undefined,
        parse_status: needsReviewOnly ? "needs_review" : undefined,
        limit: 100,
        offset: 0,
      },
      controller.signal
    )
      .then((expensesRes) => {
        if (!controller.signal.aborted) {
          setExpenses(expensesRes.items);
          setTotalExpenses(expensesRes.total);
        }
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (err instanceof ApiError && err.status === 401) return;
        setLedgerError(
          err instanceof ApiError ? err.message : "Failed to load expenses."
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLedgerLoading(false);
        }
      });

    return () => controller.abort();
  }, [
    isAuthenticated,
    month,
    searchQuery,
    sourceFilter,
    categoryFilter,
    needsReviewOnly,
    refreshTick,
  ]);

  function triggerRefresh() {
    setRefreshTick((t) => t + 1);
  }

  return (
    <>
      <a href="#main-workspace" className="skip-link">
        Skip to main content
      </a>

      <div className="topbar-wrap">
        <header className="app-header">
          <div className="brand-row">
            <div className="brand-identity">
              <span className="brand-emblem" aria-hidden="true">
                <WalletLogoIcon size={20} />
              </span>
              <div className="brand-block">
                <h1>
                  Budget Manager
                  <span className="brand-tag">Personal</span>
                </h1>
                <p className="brand-subtitle">
                  iPhone Shortcuts capture &amp; verified expense ledger
                </p>
              </div>
            </div>
          </div>

          <div className="header-controls">
            <nav className="tab-nav" aria-label="Primary views">
              <button
                type="button"
                className={`tab-btn ${activeTab === "ledger" ? "active" : ""}`}
                onClick={() => setActiveTab("ledger")}
              >
                <LedgerIcon size={16} />
                <span>Ledger</span>
              </button>
              <button
                type="button"
                className={`tab-btn ${activeTab === "planner" ? "active" : ""}`}
                onClick={() => setActiveTab("planner")}
              >
                <PieChartIcon size={16} />
                <span>Budget Planner</span>
              </button>
              <button
                type="button"
                className={`tab-btn ${activeTab === "shortcuts" ? "active" : ""}`}
                onClick={() => setActiveTab("shortcuts")}
              >
                <SmartphoneIcon size={16} />
                <span>iPhone Shortcuts Setup</span>
              </button>
            </nav>

            <button
              type="button"
              className="icon-toggle-btn"
              aria-label={
                theme === "dark"
                  ? "Switch to light theme"
                  : "Switch to dark theme"
              }
              title={
                theme === "dark"
                  ? "Switch to light theme"
                  : "Switch to dark theme"
              }
              onClick={() =>
                setTheme((prev) => (prev === "dark" ? "light" : "dark"))
              }
            >
              {theme === "dark" ? <SunIcon size={17} /> : <MoonIcon size={17} />}
            </button>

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
      </div>

      <div className="app-shell">
        <main id="main-workspace">
          {activeTab === "shortcuts" ? (
            <ShortcutsGuide />
          ) : !isAuthenticated ? (
            <div className="auth-stage">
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
            </div>
          ) : activeTab === "planner" ? (
            <BudgetPlanner
              month={month}
              onMonthChange={setMonth}
              refreshTick={refreshTick}
              onPlanMutated={triggerRefresh}
              onInspectCategory={(category) => {
                setCategoryFilter(category);
                setActiveTab("ledger");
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
                  onToggleNeedsReview={() =>
                    setNeedsReviewOnly((prev) => !prev)
                  }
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
    </>
  );
}

export default App;
