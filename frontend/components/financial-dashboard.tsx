
"use client";
import { formatBillions } from "../lib/financial-display";

import DuomindRatiosPanel from "./duomind-ratios-panel";

import { useEffect, useState, useSyncExternalStore } from "react";
import dynamic from "next/dynamic";

import DataQualityReconciliation from "./data-quality-reconciliation";
import AIResearchPanel from "./ai-research-panel";
import AIFinancialInsights from "./ai-financial-insights";
import AnalystPanel from "./analyst-panel";
import { CompanyExplorer, EvaluationLab, AgentSystem } from "./workspace-modules";
import DuoMindAssistant from "./duomind-assistant";
import OverviewHome from "./overview-home";
import WorkspaceIcon from "./workspace-icon";
import RiskExplorer from "./risk-explorer";
import MultiBankComparison from "./multi-bank-comparison";
import QuarterlyHistory from "./quarterly-history";
import QuarterlyAvailability from "./quarterly-availability";
import QuarterlyPublishedRatios from "./quarterly-published-ratios";
import { secFilingUrl } from "../lib/sec-links";
import { comparisonStatus, financialReason, methodDetail, statusLabel, valueStatus } from "../lib/data-integrity";
import { DataStatus } from "./data-integrity";




const ComparisonChart = dynamic(
  () => import("./comparison-chart"),
  { ssr: false }
);

const HistoricalTrends = dynamic(
  () => import("./historical-trends"),
  { ssr: false }
);

const AdvancedBankingAnalytics = dynamic(
  () => import("./advanced-banking-analytics"),
  { ssr: false }
);


function comparisonLabel(label: string, english: boolean) {
  const names: Record<string, string> = {"Total Assets":"Total des actifs","Total Liabilities":"Total des passifs","Net Income":"Résultat net",
    "Net Loans":"Prêts nets", "Interest Income":"Produits d’intérêts","Interest Expense":"Charges d’intérêts","Net Interest Income":"Revenu net d’intérêts"};
  return english ? label : names[label] ?? label;
}

const API_URL =
  process.env.NEXT_PUBLIC_API_URL ??
  "http://127.0.0.1:8000";

// ==============================
// TYPES
// ==============================

type PeriodType = "annual" | "quarterly";

type SourceEntry = {
  form: string;
  accession_number: string;
  filed?: string;
  period_start?: string | null;
  period_end?: string;
  concept?: string;
  context_id?: string;
  fact_id?: string;
};

type FinancialValue = {
  ticker: string;
  value: number;
  billions: number;
  source?: string;
  method?: string;
  concept?: string;
  quality_status?: string;
  warning?: string | null;
  sources?: SourceEntry[];
};

type AvailableMetric = {
  metric: string;
  label: string;
  status: "available";
  unit: string;
  period_start: string | null;
  period_end: string;
  bank_a: FinancialValue;
  bank_b: FinancialValue;
  difference_billions: number;
  difference_pct: number | null;
  comparison_quality?: string;
};

type UnavailableMetric = {
  metric: string;
  label: string;
  status: "unavailable";
  reason: string;
};

type PartialMetric = {
  metric: string; label: string; status: "partial"; reason: string;
  unit: string; period_start: string | null; period_end: string;
  bank_a: FinancialValue | null; bank_b: FinancialValue | null;
  difference_billions: null; difference_pct: null;
};
type Metric = AvailableMetric | PartialMetric | UnavailableMetric;
type SelectedMetric = Omit<PartialMetric, "status" | "difference_billions" | "difference_pct"> & { status: Metric["status"]; difference_billions: number | null; difference_pct: number | null; comparison_quality?: string };

type ComparisonResponse = {
  project: string;
  year: number;
  quarter?: number;
  period_type?: PeriodType;
  bank_a: {
    ticker: string;
    name: string;
  };
  bank_b: {
    ticker: string;
    name: string;
  };
  comparison: Metric[];
  status: "success" | "partial";
  note?: string;
};

// ==============================
// CONFIGURATION
// ==============================

const BANKS = [
  { ticker: "JPM", name: "JPMorgan Chase" },
  { ticker: "BAC", name: "Bank of America" },
  { ticker: "WFC", name: "Wells Fargo" },
  { ticker: "C", name: "Citigroup" },
  { ticker: "GS", name: "Goldman Sachs" },
  { ticker: "MS", name: "Morgan Stanley" },
];

const NAVIGATION = [
  ["overview", "Overview"],
  ["company-explorer", "Company Explorer"],
  ["financial-comparison", "Financial Comparison"],
  ["duomind-assistant", "DuoMind Assistant"],
  ["risk-intelligence", "Risk Intelligence"],
  ["ai-research", "AI Research"],
  ["evaluation-lab", "Evaluation Lab"],
  ["ai-agent-system", "AI Agent System"],
  ["guide", "User Guide"],
  ["glossary", "Glossary"],
  ["settings", "Settings"],
] as const;
const NAV_FR: Record<string, string> = {
  overview: "Accueil", "company-explorer": "Explorer les banques", "financial-comparison": "Comparaison financière",
  "duomind-assistant": "DuoMind Assistant", "risk-intelligence": "Analyse des risques", "ai-research": "Recherche SEC",
  "evaluation-lab": "Qualité et évaluation", "ai-agent-system": "Architecture agentique",
  guide: "Guide utilisateur", glossary: "Glossaire", settings: "Paramètres",
};

function subscribeNavigation(callback: () => void) {
  window.addEventListener("hashchange", callback);
  return () => window.removeEventListener("hashchange", callback);
}
function navigationSnapshot() {
  const id = window.location.hash.slice(1);
  return NAVIGATION.some(([key]) => key === id) ? id : "overview";
}
function subscribeLanguage(callback: () => void) {
  window.addEventListener("storage", callback);
  window.addEventListener("duomind-language", callback);
  return () => { window.removeEventListener("storage", callback); window.removeEventListener("duomind-language", callback); };
}
function languageSnapshot() {
  try { return localStorage.getItem("duomind-language") === "en" ? "en" : "fr"; }
  catch { return "fr"; }
}
function modeSnapshot() {
  try { return localStorage.getItem("duomind-mode") === "expert" ? "expert" : "standard"; }
  catch { return "standard"; }
}

const YEARS = [2025, 2024, 2023, 2022, 2021, 2020];
const METRIC_HELP: Record<string, [string, string]> = {
  total_assets: ["Valeur des actifs à la date indiquée.", "Assets measured at the stated date."],
  total_liabilities: ["Valeur des engagements à la date indiquée.", "Liabilities measured at the stated date."],
  shareholders_equity: ["Part résiduelle des actifs après les passifs, à la date indiquée.", "Assets less liabilities at the stated date."],
  deposits: ["Dépôts comptabilisés à la date indiquée.", "Deposits reported at the stated date."],
  net_loans: ["Prêts et créances nets selon le concept XBRL indiqué.", "Net loans and leases under the stated XBRL concept."],
  net_income: ["Résultat net sur la période ; un résultat négatif est une perte.", "Net income for the period; a negative result is a loss."],
  net_interest_income: ["Revenu d’intérêts net des charges d’intérêts ; ce montant n’est pas le NIM.", "Interest income net of interest expense; this amount is not NIM."],
  interest_income: ["Produits d’intérêts comptabilisés, pas nécessairement encaissés.", "Interest income recognized, not necessarily cash received."],
  interest_expense: ["Charges d’intérêts comptabilisées, pas nécessairement payées.", "Interest expenses recognized, not necessarily cash paid."],
  revenue_net_of_interest: ["Revenus nets des charges d’intérêts selon le concept XBRL indiqué.", "Revenue net of interest expense under the stated XBRL concept."],
  noninterest_income: ["Revenus autres que les intérêts pour la période.", "Noninterest income for the period."],
  noninterest_expense: ["Charges autres que les intérêts pour la période.", "Noninterest expenses for the period."],
  pretax_income: ["Résultat avant impôt pour la période.", "Income before tax for the period."],
  provision: ["Charge ou reprise pour pertes de crédit ; une valeur négative peut être une reprise.", "Provision or release for credit losses; a negative value may be a release."],
};

function getBankName(ticker: string): string {
  return (
    BANKS.find((bank) => bank.ticker === ticker)?.name ??
    ticker
  );
}

function sourcesFor(
  value: FinancialValue | undefined,
  period: PeriodType
): SourceEntry[] {
  if (value?.sources?.length) {
    return value.sources;
  }

  if (value?.source) {
    return [
      {
        form: period === "annual" ? "10-K" : "SEC",
        accession_number: value.source,
      },
    ];
  }

  return [];
}

// ==============================
// DUOMIND LOGO
// ==============================

function DuoMindLogo() {
  return (
    <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-cyan-400 via-sky-500 to-blue-600 shadow-lg shadow-cyan-500/20">
      <svg
        viewBox="0 0 48 48"
        className="h-8 w-8"
        fill="none"
        role="img"
        aria-label="DuoMind logo"
      >
        <path
          d="M8 11H17C24 11 30 17 30 24S24 37 17 37H8V11Z"
          stroke="white"
          strokeWidth="3"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M19 33V15L27 25L35 15V33"
          stroke="white"
          strokeWidth="3"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle
          cx="35"
          cy="10"
          r="2.5"
          fill="white"
        />
      </svg>
    </div>
  );
}

// ==============================
// MAIN DASHBOARD
// ==============================

export default function FinancialDashboard() {
  const activeModule = useSyncExternalStore(subscribeNavigation, navigationSnapshot, () => "overview");
  // Direct links to the recorded lab must work even when no API is deployed.
  // Once another module is opened, keep its existing state across navigation.
  const [servicesReady, setServicesReady] = useState(false);
  useEffect(() => {
    const activate = () => {
      if (navigationSnapshot() !== "evaluation-lab") setServicesReady(true);
    };
    activate();
    return subscribeNavigation(activate);
  }, []);
  const language = useSyncExternalStore(subscribeLanguage, languageSnapshot, () => "fr");
  const viewMode = useSyncExternalStore(subscribeLanguage, modeSnapshot, () => "standard");
  const [collapsed, setCollapsed] = useState(false);
  const [bankA, setBankA] = useState("JPM");
  const [bankB, setBankB] = useState("BAC");

  const [year, setYear] = useState(2025);

  const [period, setPeriod] =
    useState<PeriodType>("annual");

  const [quarter, setQuarter] = useState(1);

  const [metric, setMetric] =
    useState("total_assets");

  const [applied, setApplied] = useState({
    bankA: "JPM",
    bankB: "BAC",
    year: 2025,
    period: "annual" as PeriodType,
    quarter: 1,
    version: 0,
  });

  const [data, setData] =
    useState<ComparisonResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const sameBank = bankA === bankB;

  const pendingChanges =
    bankA !== applied.bankA ||
    bankB !== applied.bankB ||
    year !== applied.year ||
    period !== applied.period ||
    (period === "quarterly" &&
      quarter !== applied.quarter);

  function compareBanks() {
    if (sameBank || loading) return;

    setApplied((previous) => ({
      bankA,
      bankB,
      year,
      period,
      quarter,
      version: previous.version + 1,
    }));
  }

  function refreshData() {
    setApplied((previous) => ({
      ...previous,
      version: previous.version + 1,
    }));
  }

  // ==============================
  // FETCH FINANCIAL DATA
  // ==============================

  useEffect(() => {
    if (!servicesReady) return;
    const controller = new AbortController();

    async function loadData() {
      setLoading(true);
      setError("");
      setData(null);

      const params = new URLSearchParams({
        bank_a: applied.bankA,
        bank_b: applied.bankB,
        year: String(applied.year),
      });

      const path =
        applied.period === "quarterly"
          ? "/api/finance/quarterly"
          : "/api/finance/compare-banks";

      if (applied.period === "quarterly") {
        params.set(
          "quarter",
          String(applied.quarter)
        );
      }

      try {
        const response = await fetch(
          `${API_URL}${path}?${params.toString()}`,
          {
            signal: controller.signal,
            cache: "no-store",
          }
        );

        if (!response.ok) {
          let message =
            `Erreur de l'API financière (${response.status})`;

          try {
            const details: { detail?: string } =
              await response.json();

            if (typeof details.detail === "string") {
              message = details.detail;
            }
          } catch {
            // Keep the original HTTP error.
          }

          throw new Error(message);
        }

        const result: ComparisonResponse =
          await response.json();

        if (
          !["success", "partial"].includes(
            result.status
          ) ||
          !Array.isArray(result.comparison) ||
          result.bank_a?.ticker !== applied.bankA ||
          result.bank_b?.ticker !== applied.bankB
        ) {
          throw new Error(
            "Réponse financière inattendue ou invalide."
          );
        }

        setData(result);

        setMetric((current) =>
          result.comparison.some(
            (row) => row.metric === current
          )
            ? current
            : result.comparison[0]?.metric ?? ""
        );
      } catch (err) {
        if (controller.signal.aborted) return;

        setError(
          err instanceof Error
            ? err.message
            : "Échec du chargement des données."
        );
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    void loadData();

    return () => controller.abort();
  }, [applied, servicesReady]);

  // ==============================
  // FINANCIAL METRICS
  // ==============================

  const rows = data?.comparison ?? [];

  const selectedRow = rows.find((row) => row.metric === metric) ?? rows[0];
  const selected: SelectedMetric | undefined = selectedRow && (selectedRow.status === "unavailable"
    ? { ...selectedRow, unit: "USD", period_start: null, period_end: "", bank_a: null, bank_b: null, difference_billions: null, difference_pct: null }
    : { ...selectedRow, reason: selectedRow.status === "partial" ? selectedRow.reason : "" });
  const english = language === "en";
  const comparisonReason = financialReason(selected?.reason, english);
  const differenceStatus = comparisonStatus(selected?.reason);
  const hasIndividualValues = !!(selected?.bank_a || selected?.bank_b);
  const blockChart = selected?.status === "partial" && !!selected.bank_a && !!selected.bank_b;

  const periodDescription =
    applied.period === "annual"
      ? `FY ${data?.year ?? applied.year} · 10-K`
      : `Q${data?.quarter ?? applied.quarter} ${
          data?.year ?? applied.year
        } · 10-Q / 10-K pour Q4`;

  // ==============================
  // USER INTERFACE
  // ==============================

  return (
    <div className="min-h-screen bg-[#080d19] text-slate-100 lg:flex">

      {/* SIDEBAR */}

      <aside className={`border-b border-white/10 bg-[#0d1424] p-5 lg:sticky lg:top-0 lg:h-screen lg:shrink-0 lg:overflow-y-auto lg:border-b-0 lg:border-r ${collapsed ? "lg:w-24" : "lg:w-72"}`}>

        <div className="mb-6 flex items-center gap-3 lg:mb-14">
          <DuoMindLogo />

          <div className={collapsed ? "lg:hidden" : ""}>
            <h1 className="text-xl font-bold">
              DuoMind
            </h1>

            <p className="text-xs font-semibold tracking-[0.2em] text-cyan-400">
              FINANCE AI
            </p>
          </div>
        </div>

        <button type="button" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? "Développer la navigation" : "Réduire la navigation"} aria-expanded={!collapsed} className="mb-4 hidden rounded-lg border border-white/20 px-3 py-2 text-sm text-slate-200 hover:bg-white/10 lg:block">{collapsed ? "→" : english ? "← Collapse" : "← Réduire"}</button>

        <p className={`mb-5 text-xs font-semibold uppercase tracking-widest text-slate-500 ${collapsed ? "lg:hidden" : ""}`}>
          {english ? "Workspace" : "Espace de travail"}
        </p>

        <nav
          className="flex gap-2 overflow-x-auto pb-2 lg:block lg:space-y-2 lg:overflow-visible"
          aria-label="Modules de la plateforme"
        >
          {NAVIGATION.map(([id, label], index) => {
            const display = language === "fr" ? NAV_FR[id] : label;
            return <div key={id} className="shrink-0">{(index === 5 || index === 8) && <p className={`hidden px-4 pt-4 text-xs uppercase tracking-wider text-slate-500 lg:block ${collapsed ? "lg:hidden" : ""}`}>{index === 5 ? (language === "fr" ? "Espace expert" : "Expert workspace") : (language === "fr" ? "Aide" : "Help")}</p>}
              <a href={`#${id}`} aria-label={display} aria-current={activeModule === id ? "page" : undefined} title={display}
                className={`flex items-center gap-3 rounded-xl border px-4 py-3 text-sm transition focus-visible:outline-2 focus-visible:outline-cyan-300 ${activeModule === id ? "border-cyan-400/30 bg-cyan-400/10 font-semibold text-cyan-200" : "border-transparent text-slate-300 hover:border-cyan-400/20 hover:bg-cyan-400/10 hover:text-cyan-300"}`}>
                <WorkspaceIcon name={id} /><span className={collapsed ? "lg:hidden" : ""}>{display}</span>
              </a></div>;
          })}
        </nav>
      </aside>

      {/* MAIN CONTENT */}

      <main className="min-w-0 flex-1 p-6 md:p-10 xl:p-12">
        <label className="mb-4 flex flex-wrap items-center justify-end gap-2 text-xs text-slate-300">{language === "en" ? "Interface language (partial)" : "Langue de l’interface (partielle)"}
          <select value={language} onChange={e => { try { localStorage.setItem("duomind-language", e.target.value); window.dispatchEvent(new Event("duomind-language")); } catch { /* Storage may be unavailable in private browsing. */ } }} className="rounded border border-white/20 bg-[#101a2c] px-2 py-1 text-slate-100"><option value="fr">Français</option><option value="en">English</option></select>
        </label>

        {/* HEADER */}

        <header id="overview" className="scroll-mt-6 flex flex-wrap items-center justify-between gap-4 border-b border-white/10 pb-6">

          <div>
            <p className="text-xs uppercase tracking-[0.2em] text-cyan-400">
              Financial Intelligence
            </p>

            <h2 className="mt-2 text-2xl font-bold">{language === "fr" ? NAV_FR[activeModule] : (NAVIGATION.find(([id]) => id === activeModule)?.[1] ?? "Overview")}</h2>
          </div>

          {activeModule === "evaluation-lab" ? <span className="inline-flex items-center gap-2 rounded-full border border-cyan-400/20 bg-cyan-400/5 px-3 py-1 text-xs text-cyan-200">
            <span className="size-1.5 rounded-full bg-cyan-300" />{english ? "Local results" : "Résultats locaux"}
          </span> : <button
            type="button"
            onClick={refreshData}
            disabled={loading}
            className="rounded-xl border border-cyan-400/30 bg-cyan-400/10 px-5 py-3 text-sm text-cyan-300 transition hover:bg-cyan-400/20 disabled:opacity-50"
          >
            {language === "en" ? "Reload selection" : "Recharger la sélection"}
          </button>}
        </header>

        {/* INTRODUCTION */}

        <section hidden={activeModule !== "overview"} className="mt-10">

          <div className="mb-5 inline-flex rounded-full border border-cyan-400/20 bg-cyan-400/10 px-4 py-2 text-xs text-cyan-300">
            {english ? "US BANKING INTELLIGENCE" : "BANQUES AMÉRICAINES"}
          </div>

          <h2 className="text-3xl font-bold tracking-tight md:text-5xl">
            {english ? "Financial Performance" : "Performance financière"}

            <span className="block bg-gradient-to-r from-cyan-300 to-blue-500 bg-clip-text text-transparent">
              {english ? "Comparison Dashboard" : "Comparaison bancaire"}
            </span>
          </h2>

          <p className="mt-5 max-w-2xl leading-7 text-slate-400">
            {language === "en" ? "Explore annual and quarterly US banking data using official SEC filings." : "Explorez les données bancaires américaines annuelles et trimestrielles à partir des publications SEC."}
          </p>
        </section>
        <div hidden={!["overview", "guide", "glossary"].includes(activeModule)}>{servicesReady && <OverviewHome apiBaseUrl={API_URL} english={language === "en"} focus={activeModule} />}</div>

        {/* CONFIGURE COMPARISON */}

        <div hidden={activeModule !== "company-explorer"}>
          <CompanyExplorer apiBaseUrl={API_URL} english={english} onCompare={(bank, selectedYear) => { setBankA(bank); setYear(selectedYear); }} />
          <details className="mt-5"><summary className="cursor-pointer text-sm text-slate-300">{english ? "Advanced Analyst" : "Outil Analyst avancé"}</summary>
            {servicesReady && <AnalystPanel key={`analyst-${applied.bankA}-${applied.year}`} defaultBank={applied.bankA} defaultYear={applied.year} apiBaseUrl={API_URL} />}
          </details>
        </div>

        <div hidden={activeModule !== "financial-comparison"}>
        <MultiBankComparison apiBaseUrl={API_URL} english={english} />

        <section id="financial-comparison" className="scroll-mt-6 mt-10 rounded-2xl border border-white/10 bg-[#101a2c] p-6 md:p-8">

          <div className="flex flex-wrap items-center justify-between gap-3">

            <div>
              <h3 className="text-xl font-semibold">
                {english ? "Configure comparison" : "Configurer la comparaison"}
              </h3>

              <p className="mt-2 text-sm text-slate-400">
                {english ? "Choose two banks, a reporting period and a fiscal year." : "Choisissez deux banques, une période et un exercice."}
              </p>
            </div>

            <span className="rounded-full bg-cyan-400/10 px-3 py-2 text-xs text-cyan-300">
              {period === "annual"
                ? (english ? "Annual · 10-K" : "Annuel · 10-K")
                : (english ? "Quarterly · 10-Q / 10-K" : "Trimestriel · 10-Q / 10-K")}
            </span>
          </div>

          {/* ANNUAL / QUARTERLY */}

          <fieldset className="mt-7">

            <legend className="mb-3 text-xs font-medium text-slate-400">
              {english ? "Reporting Period" : "Période de publication"}
            </legend>

            <div className="inline-flex rounded-xl border border-white/10 bg-[#0b1423] p-1">

              {(
                ["annual", "quarterly"] as const
              ).map((value) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={period === value}
                  data-period={value} onClick={() => setPeriod(value)}
                  className={`rounded-lg px-5 py-2.5 text-sm transition ${
                    period === value
                      ? "bg-cyan-400 font-semibold text-[#080d19]"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  {value === "annual"
                    ? (english ? "Annual · 10-K" : "Annuel · 10-K")
                    : (english ? "Quarterly · 10-Q" : "Trimestriel · 10-Q")}
                </button>
              ))}
            </div>
          </fieldset>

          {/* SELECTORS */}

          <div
            className={`mt-7 grid gap-4 ${
              period === "quarterly"
                ? "lg:grid-cols-4"
                : "lg:grid-cols-3"
            }`}
          >

            {/* BANK A */}

            <div>
              <label
                htmlFor="bank-a"
                className="mb-2 block text-xs font-medium text-slate-400"
              >
                {english ? "Bank A" : "Première banque"}
              </label>

              <select
                id="bank-a"
                value={bankA}
                onChange={(e) =>
                  setBankA(e.target.value)
                }
                className="w-full rounded-xl border border-white/10 bg-[#0b1423] px-4 py-3 text-sm text-white outline-none focus:border-cyan-400"
              >
                {BANKS.map((bank) => (
                  <option
                    key={bank.ticker}
                    value={bank.ticker}
                  >
                    {bank.name} ({bank.ticker})
                  </option>
                ))}
              </select>
            </div>

            {/* BANK B */}

            <div>
              <label
                htmlFor="bank-b"
                className="mb-2 block text-xs font-medium text-slate-400"
              >
                {english ? "Bank B" : "Deuxième banque"}
              </label>

              <select
                id="bank-b"
                value={bankB}
                onChange={(e) =>
                  setBankB(e.target.value)
                }
                className="w-full rounded-xl border border-white/10 bg-[#0b1423] px-4 py-3 text-sm text-white outline-none focus:border-cyan-400"
              >
                {BANKS.map((bank) => (
                  <option
                    key={bank.ticker}
                    value={bank.ticker}
                  >
                    {bank.name} ({bank.ticker})
                  </option>
                ))}
              </select>
            </div>

            {/* YEAR */}

            <div>
              <label
                htmlFor="fiscal-year"
                className="mb-2 block text-xs font-medium text-slate-400"
              >
                {english ? "Fiscal Year" : "Exercice"}
              </label>

              <select
                id="fiscal-year"
                value={year}
                onChange={(e) =>
                  setYear(Number(e.target.value))
                }
                className="w-full rounded-xl border border-white/10 bg-[#0b1423] px-4 py-3 text-sm text-white outline-none focus:border-cyan-400"
              >
                {YEARS.map((value) => (
                  <option
                    key={value}
                    value={value}
                  >
                    FY {value}
                  </option>
                ))}
              </select>
            </div>

            {/* QUARTER */}

            {period === "quarterly" && (
              <div>
                <label
                  htmlFor="quarter"
                  className="mb-2 block text-xs font-medium text-slate-400"
                >
                  {english ? "Quarter" : "Trimestre"}
                </label>

                <select
                  id="quarter"
                  value={quarter}
                  onChange={(e) =>
                    setQuarter(Number(e.target.value))
                  }
                  className="w-full rounded-xl border border-white/10 bg-[#0b1423] px-4 py-3 text-sm text-white outline-none focus:border-cyan-400"
                >
                  {[1, 2, 3, 4].map((value) => (
                    <option key={value} value={value}>
                      Q{value}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {sameBank && (
            <p
              role="alert"
              className="mt-4 text-sm text-amber-300"
            >
              {english ? "Please select two different banks." : "Sélectionnez deux banques distinctes."}
            </p>
          )}

          <div className="mt-6 flex flex-wrap items-center gap-4">

            <button
              type="button"
              data-testid="apply-comparison" onClick={compareBanks}
              disabled={sameBank || loading}
              className="rounded-xl bg-cyan-400 px-6 py-3 text-sm font-bold text-[#080d19] transition hover:bg-cyan-300 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {english ? "Compare Banks" : "Comparer les banques"}
            </button>

            <p className="text-xs text-slate-500">
              Source: SEC EDGAR · US GAAP · USD
            </p>

            {pendingChanges && !loading && (
              <p className="text-xs text-amber-300">
                {english ? "Click Compare Banks to apply your selections." : "Cliquez sur Comparer les banques pour appliquer votre sélection."}
              </p>
            )}
          </div>
        </section>

        {/* LOADING */}

        {loading && (
          <div
            role="status"
            className="mt-8 animate-pulse rounded-2xl border border-white/10 bg-[#101a2c] p-8 text-cyan-300"
          >
            Loading official SEC financial data...
          </div>
        )}

        {/* ERROR */}

        {error && (
          <div
            role="alert"
            className="mt-8 rounded-2xl border border-red-500/30 bg-red-500/10 p-6 text-red-300"
          >
            <p className="font-semibold">
              Unable to load comparison
            </p>

            <p className="mt-2 text-sm">
              {error}
            </p>
          </div>
        )}

        {/* FINANCIAL RESULTS */}

        {data && (
          <>

            {/* DATA STATUS */}

            <div className="mt-10 flex flex-wrap items-center gap-3">

              <span
                className={`inline-flex items-center gap-2 rounded-full border px-4 py-2 text-xs ${
                  data.status === "success"
                    ? "border-slate-400/20 bg-slate-400/10 text-slate-200"
                    : "border-amber-400/20 bg-amber-400/10 text-amber-300"
                }`}
              >
                <span
                  className={`h-2 w-2 rounded-full ${
                    data.status === "success"
                      ? "bg-slate-300"
                      : "bg-amber-400"
                  }`}
                />

                {data.status === "success"
                  ? (language === "en" ? "All metrics in this selection have values" : "Valeurs disponibles pour les indicateurs de cette sélection")
                  : (language === "en" ? "Configured SEC concepts: partial coverage" : "Concepts SEC configurés : couverture partielle")}
              </span>
              {selected && <span className="text-xs text-slate-300">{language === "en" ? "Selected metric" : "Indicateur sélectionné"} : {differenceStatus === "notComparable" ? statusLabel("notComparable", english) : selected.status === "available" ? (english ? "both banks available" : "deux banques disponibles") : selected.status === "partial" ? (english ? "partial" : "partiel") : statusLabel("unidentified", english)}</span>}

              <span className="text-xs text-slate-400">
                {data.bank_a.ticker} vs{" "}
                {data.bank_b.ticker} ·{" "}
                {periodDescription}
              </span>
            </div>

            {/* KPI CARDS */}

            <section data-testid="financial-kpis" className="mt-6 grid gap-5 xl:grid-cols-3">
              {(["bank_a", "bank_b"] as const).map(side => {
                const { ticker } = data[side];
                const fact = selected?.[side];
                const hasSecSource = sourcesFor(fact ?? undefined, applied.period).some(source => secFilingUrl(ticker, source.accession_number));
                const method = fact?.method ?? (fact && applied.period === "annual" ? "reported_companyfacts" : undefined);
                const statuses = !fact && differenceStatus === "notComparable" ? ["review"] as const :
                  valueStatus({ hasValue: !!fact, hasSecSource, method, quality: fact?.quality_status });
                return <div key={ticker} className="min-w-0 rounded-2xl border border-white/10 bg-[#101a2c] p-6">
                  <p className="text-sm text-slate-400">{getBankName(ticker)}{selected && ` — ${comparisonLabel(selected.label, english)}`}</p>
                  {fact && <p className="mt-4 text-3xl font-bold tabular-nums text-white">{formatBillions(fact.billions, english)}</p>}
                  <div className="mt-3"><DataStatus statuses={[...statuses]} english={english} detail={fact ? methodDetail(method, english) : comparisonReason} compact={!!fact} /></div>
                  <p className="mt-4 text-xs text-slate-300">{ticker} · {selected?.period_start ? `${selected.period_start} → ${selected.period_end}` : selected?.period_end || periodDescription}</p>
                  {fact?.concept && <p className="mt-2 break-all text-xs text-slate-400">{fact.concept}</p>}
                </div>;
              })}

              <div className="min-w-0 rounded-2xl border border-white/10 bg-[#111c2d] p-6">

                <p className="text-sm text-slate-400">
                  {selected?.label} · {english ? "Difference" : "Écart"}
                </p>

                {selected?.difference_billions != null && <p data-testid="financial-difference" className="mt-4 text-3xl font-bold tabular-nums text-slate-100">
                  {formatBillions(selected.difference_billions, english)}
                </p>}
                {selected && <div className="mt-3"><DataStatus english={english}
                  statuses={selected.difference_billions == null ? [differenceStatus] : selected.comparison_quality === "review_required" ? ["calculated", "review"] : ["calculated"]}
                  detail={selected.difference_billions == null ? comparisonReason : undefined} /></div>}

                <p className="mt-4 text-xs text-slate-400">
                  {data.bank_a.ticker} −{" "}
                  {data.bank_b.ticker} ·{" "}
                  {selected?.period_start ? `${selected.period_start} → ${selected.period_end}` : selected?.period_end || periodDescription}
                </p>
              </div>
            </section>

            {/* FINANCIAL COMPARISON */}

            <section className="mt-8 grid grid-cols-[minmax(0,1fr)] gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">

              {/* COMPARISON CHART */}

              <div className="min-w-0 rounded-2xl border border-white/10 bg-[#101a2c] p-6 md:p-8">

                <h3 className="text-xl font-semibold">
                  {english ? "Financial comparison" : "Comparaison financière"}
                </h3>

                <p className="mt-2 text-sm text-slate-400">
                  {english ? "Choose a metric" : "Choisir un indicateur"} ·{" "}
                  {periodDescription}
                </p>

                <div className="mt-7 flex flex-wrap gap-2">

                  {rows.map((row) => (
                    <button
                      key={row.metric}
                      type="button"
                      onClick={() =>
                        setMetric(row.metric)
                      }
                      title={
                        row.status !== "available"
                          ? financialReason(row.reason, english)
                          : row.label
                      }
                      className={`rounded-lg px-3 py-2 text-xs transition ${
                        selected?.metric === row.metric
                          ? "bg-cyan-400 font-semibold text-[#080d19]"
                          : "bg-white/5 text-slate-400 hover:bg-white/10"
                      }`}
                    >
                      {comparisonLabel(row.label, english)}
                    </button>
                  ))}
                </div>

                {selected ? (
                  <div className="mt-8">

                    {!hasIndividualValues || blockChart ? <DataStatus statuses={[blockChart || differenceStatus === "notComparable" ? differenceStatus : "unidentified"]} english={english} detail={comparisonReason} /> : <ComparisonChart
                      label={comparisonLabel(selected.label, english)}
                      bankA={data.bank_a.ticker}
                      bankB={data.bank_b.ticker}
                      valueA={
                        selected.bank_a?.billions ?? null
                      }
                      valueB={
                        selected.bank_b?.billions ?? null
                      }
                      english={english}
                    />}

                    {hasIndividualValues && !blockChart && <p className="mt-2 text-xs text-slate-400">
                      {english ? "Hover over a bar to see its value or export the chart as PNG." : "Survolez une barre pour afficher sa valeur ou exportez le graphique en PNG."}
                    </p>}
                    <AIFinancialInsights apiBaseUrl={API_URL} english={english} executive chartMetric={selected.metric} scope={{
                      view: "snapshot", banks: [data.bank_a.ticker, data.bank_b.ticker],
                      metrics: [selected.metric], year: data.year,
                      quarter: applied.period === "quarterly" ? data.quarter ?? applied.quarter : undefined,
                    }} />
                  </div>
                ) : (
                  <p className="mt-8 text-sm text-amber-300">
                    {english ? "No comparable metrics available for this selection." : "Aucun indicateur comparable pour cette sélection."}
                  </p>
                )}
              </div>

              {/* COMPARATIVE INSIGHTS */}

              <div className="min-w-0 rounded-2xl border border-white/10 bg-[#101a2c] p-6 md:p-8">

                <p className="text-xs font-semibold uppercase tracking-widest text-cyan-400">
                  {english ? "Comparison details" : "Détails de la comparaison"}
                </p>

                <h3 className="mt-5 text-xl font-semibold">
                  {selected?.label ??
                    "Financial Analysis"}
                </h3>

                {selected && (
                  <>

                    <div className="mt-8 border-b border-white/10 pb-6">

                      <p className="text-sm text-slate-400">
                        {english ? "Absolute difference" : "Écart absolu"} ·{" "}
                        {data.bank_a.ticker} −{" "}
                        {data.bank_b.ticker}
                      </p>

                      <div className="mt-2">{selected.difference_billions == null ? <DataStatus statuses={[differenceStatus]} english={english} detail={comparisonReason} compact /> : <p className="text-3xl font-bold text-slate-100">{formatBillions(selected.difference_billions, english)}</p>}</div>
                    </div>

                    <div className="mt-6">

                      <p className="text-sm text-slate-400">
                        {english ? "Relative difference vs" : "Écart relatif par rapport à"}{" "}
                        {data.bank_b.ticker}
                      </p>

                      <div className="mt-2">{selected.difference_pct == null ? <DataStatus statuses={[differenceStatus]} english={english} detail={comparisonReason} compact /> : <p className="text-3xl font-bold text-slate-100">{selected.difference_pct.toLocaleString(english ? "en-US" : "fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} %</p>}</div>
                    </div>

                    <div className="mt-8 rounded-xl border border-white/10 bg-white/5 p-4">

                      <p className="text-xs font-semibold">
                        {english ? "Interpretation" : "Interprétation"}
                      </p>

                      {hasIndividualValues && <p className="mt-2 text-xs leading-6 text-slate-400">{english ? "This difference describes the selected figures. Use the reporting periods and definitions to interpret it." : "L’écart décrit les chiffres sélectionnés. Consultez les périodes et les définitions pour l’interpréter."}</p>}
                      {METRIC_HELP[selected.metric] && <p className="mt-2 text-xs leading-6 text-slate-300">{METRIC_HELP[selected.metric][language === "en" ? 1 : 0]}</p>}
                    </div>

                    {/* QUARTERLY METHOD */}

                    {applied.period === "quarterly" && (
                      <div className="mt-4 rounded-xl border border-cyan-400/20 bg-cyan-400/5 p-4">

                        <p className="text-xs font-semibold text-cyan-300">
                          {english ? "Sources and methods" : "Sources et méthodes"}
                        </p>

                        <p className="mt-2 text-xs leading-6 text-slate-300">
                          {data.bank_a.ticker}:{" "}
                          {methodDetail(selected.bank_a?.method, english) ?? (selected.bank_a ? undefined : comparisonReason)}
                        </p>

                        <p className="mt-1 text-xs leading-6 text-slate-300">
                          {data.bank_b.ticker}:{" "}
                          {methodDetail(selected.bank_b?.method, english) ?? (selected.bank_b ? undefined : comparisonReason)}
                        </p>
                        {[selected.bank_a, selected.bank_b].filter((f): f is FinancialValue => !!f?.warning).map(f => <p key={f.ticker} className="mt-2 text-xs text-amber-200">{f.ticker} · {financialReason(f.warning, english)}</p>)}
                      </div>
                    )}
                  </>
                )}
              </div>
            </section>


            {/* ADVANCED BANKING ANALYTICS + HISTORY */}

            {applied.period === "annual" && (
            <>
                <AdvancedBankingAnalytics
                bankA={data.bank_a.ticker}
                bankB={data.bank_b.ticker}
                year={data.year}
                english={english}
                />

                <DuomindRatiosPanel
                  bankA={data.bank_a.ticker}
                  bankB={data.bank_b.ticker}
                  year={data.year}
                  english={english}
                />


                <DataQualityReconciliation
                  bankA={data.bank_a.ticker}
                  bankB={data.bank_b.ticker}
                  year={data.year}
                  english={english}
                />

                <HistoricalTrends
                bankA={data.bank_a.ticker}
                bankB={data.bank_b.ticker}
                metric={["net_income", "total_assets", "total_liabilities"].includes(metric) ? metric : "total_assets"}
                onMetricChange={setMetric}
                english={english}
                />
            </>
            )}
            {applied.period === "quarterly" && selected && <QuarterlyHistory apiBaseUrl={API_URL} bankA={data.bank_a.ticker} bankB={data.bank_b.ticker} metric={selected.metric} english={english} />}
            {applied.period === "quarterly" && <QuarterlyPublishedRatios apiBaseUrl={API_URL} banks={[data.bank_a.ticker, data.bank_b.ticker]} year={data.year} quarter={data.quarter ?? applied.quarter} english={language === "en"} />}
            {applied.period === "quarterly" && <><QuarterlyAvailability apiBaseUrl={API_URL} bank={data.bank_a.ticker} year={data.year} english={language === "en"} /><QuarterlyAvailability apiBaseUrl={API_URL} bank={data.bank_b.ticker} year={data.year} english={language === "en"} /></>}

            {/* DATA PROVENANCE */}

            {selected && (
              <section className="mt-8 rounded-2xl border border-white/10 bg-[#101a2c] p-6 md:p-8">

                <h3 className="text-lg font-semibold">
                  {english ? "Evidence and data provenance" : "Preuves et provenance des données"}
                </h3>

                <p className="mt-2 text-sm text-slate-400">
                  {english ? "Original SEC accession numbers and quarterly calculation methods." : "Références des dépôts SEC et méthodes de calcul des valeurs trimestrielles."}
                </p>

                <div className="mt-6 grid gap-4 md:grid-cols-2">

                  {[
                    {
                      ticker: data.bank_a.ticker,
                      fact: selected.bank_a,
                    },
                    {
                      ticker: data.bank_b.ticker,
                      fact: selected.bank_b,
                    },
                  ].map((item) => (

                    <div
                      key={item.ticker}
                      className="rounded-xl border border-white/10 bg-[#0b1423] p-5"
                    >

                      <p className="font-semibold">
                        {item.ticker}
                      </p>

                      <p className="mt-2 text-xs text-slate-400">
                        {item.fact ? methodDetail(item.fact.method ?? "reported_companyfacts", english) : comparisonReason}
                      </p>

                      {sourcesFor(
                        item.fact ?? undefined,
                        applied.period
                      ).map((src, index) => (

                        <div
                          key={`${src.accession_number}-${index}`}
                          className="mt-4 border-t border-white/10 pt-3"
                        >

                          <p className="text-xs font-semibold text-slate-300">
                            {src.form} · Source{" "}
                            {index + 1}
                          </p>

                          <p className="mt-1 break-all font-mono text-xs text-cyan-300">
                            {secFilingUrl(item.ticker, src.accession_number) ? <a className="underline" href={secFilingUrl(item.ticker, src.accession_number)!} target="_blank" rel="noreferrer">{src.accession_number} · SEC filing index</a> : src.accession_number}
                          </p>

                          {src.filed && (
                            <p className="mt-1 text-xs text-slate-500">
                              Filed: {src.filed}
                            </p>
                          )}

                          {src.period_end && (
                            <p className="mt-1 text-xs text-slate-500">
                              Period end:{" "}
                              {src.period_end}
                            </p>
                          )}
                          {src.concept && <p className="mt-1 break-all text-xs text-slate-400">{src.concept} · {src.context_id} · {src.fact_id}</p>}
                        </div>
                      ))}
                    </div>
                  ))}
                </div>

                <p className="mt-5 text-xs text-slate-500">
                  Selected reporting period:{" "}
                  {selected.period_start ?? "Instant"}
                  {" → "}
                  {selected.period_end}
                </p>
              </section>
            )}

            {/* MISSING DATA */}

            {rows.some(
              (row) => row.status === "unavailable"
            ) && (
              <section className="mt-6 rounded-2xl border border-amber-400/20 bg-amber-400/5 p-6">

                <p className="text-sm font-semibold text-amber-300">
                  {english ? "Coverage notes" : "Notes de couverture"}
                </p>

                {rows
                  .filter(
                    (row): row is UnavailableMetric =>
                      row.status === "unavailable"
                  )
                  .map((row) => (
                    <p
                      key={row.metric}
                      className="mt-2 text-sm text-slate-400"
                    >
                      {row.label} · {financialReason(row.reason, english)}
                    </p>
                  ))}
              </section>
            )}
          </>
        )}

        </div>
        <div hidden={activeModule !== "duomind-assistant"}><DuoMindAssistant apiBaseUrl={API_URL} expert={viewMode === "expert"} /></div>
        <div hidden={activeModule !== "ai-research"} id="ai-research" className="scroll-mt-6 mt-8 space-y-6">
          {servicesReady && <AIResearchPanel apiBaseUrl={API_URL} english={english} />}
        </div>

        <div hidden={activeModule !== "risk-intelligence"}><RiskExplorer apiBaseUrl={API_URL} english={english} /></div>
        <div id="evaluation-lab" className="scroll-mt-6" hidden={activeModule !== "evaluation-lab"}>
          {activeModule === "evaluation-lab" && <EvaluationLab apiBaseUrl={API_URL} english={english} />}
        </div>
        <div hidden={activeModule !== "ai-agent-system"}><AgentSystem english={english} /></div>
        <section hidden={activeModule !== "settings"} id="settings" className="mt-8 rounded-2xl border border-white/10 bg-[#101a2c] p-6">
          <h2 className="text-xl font-semibold">{language === "en" ? "Display settings" : "Paramètres d’affichage"}</h2>
          <p className="mt-2 text-sm text-slate-300">{language === "en" ? "Assistant technical details are expanded in expert mode. Warnings and sources remain available in both modes." : "Les détails techniques de l’assistant sont ouverts en mode expert. Les avertissements et les sources restent accessibles dans les deux modes."}</p>
          <label className="mt-4 block text-sm">{language === "en" ? "Assistant display" : "Présentation de l’assistant"} <select value={viewMode} onChange={e => { try { localStorage.setItem("duomind-mode", e.target.value); window.dispatchEvent(new Event("duomind-language")); } catch { /* Storage may be disabled. */ } }} className="ml-2 rounded border border-white/20 bg-[#0d1424] p-2"><option value="standard">Standard</option><option value="expert">Expert</option></select></label>
        </section>

        {/* FOOTER */}

        <footer className="mt-12 border-t border-white/10 pt-6 text-xs text-slate-500">
          DuoMind Finance Intelligence · US Banking
          Research Platform · Development Preview
        </footer>

      </main>
    </div>
  );
}
