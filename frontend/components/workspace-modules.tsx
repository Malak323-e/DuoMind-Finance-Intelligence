"use client";

import { useEffect, useState, type FormEvent } from "react";
import AnalystNarrative from "./analyst-narrative";
import EvaluationDashboard from "./evaluation-dashboard";
import AIFinancialInsights from "./ai-financial-insights";
import { AnalystValue, type AnalystCell } from "./data-integrity";
import { financialText, methodDetail } from "../lib/data-integrity";
import { metricLabel, metricNote } from "../lib/answer-language";

const BANKS = [
  ["JPM", "JPMorgan Chase"], ["BAC", "Bank of America"], ["WFC", "Wells Fargo"],
  ["C", "Citigroup"], ["GS", "Goldman Sachs"], ["MS", "Morgan Stanley"],
] as const;
const YEARS = [2025, 2024, 2023, 2022, 2021, 2020];
const COMPANY_INSIGHTS: Record<string, string[]> = {
  summary: ["total_assets", "total_liabilities", "total_revenue", "net_income", "eps_diluted", "roe", "efficiency_ratio"],
  profitability: ["total_revenue", "net_income", "roe", "roa"],
  ratios: ["nim", "cet1"],
  history: ["net_income"],
};
const panel = "scroll-mt-6 mt-10 rounded-2xl border border-white/10 bg-[#101a2c] p-5 md:p-8";
const button = "rounded-lg bg-cyan-400/15 border border-cyan-400/30 px-4 py-2 text-sm text-cyan-200 hover:bg-cyan-400/25 disabled:opacity-50";

type AnalystResult = {
  status: string;
  narrative: string;
  results: { label: string; note?: string | null; unit?: string; cells: (AnalystCell & { ticker: string; period: string })[] }[];
  evidence: { id: string; ticker: string; period: string; metric_label: string; display: string; display_exact?: string; official_url?: string; document?: string; quality_status?: string; method?: string }[];
  issues: string[];
  verification: { passed: boolean | null; checks: { name: string; passed: boolean | null; detail: string }[] };
  agent_trace: { agent: string; status: string; detail: string }[];
  disclaimer: string;
};

async function askAnalyst(base: string, question: string, bank: string, year: number): Promise<AnalystResult> {
  const response = await fetch(base.replace(/\/$/, "") + "/api/analyst/ask", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, bank, year, include_research: false }),
  });
  if (!response.ok) throw new Error(`Analyst : HTTP ${response.status}`);
  return response.json();
}

export function CompanyExplorer({ apiBaseUrl, onCompare, english = false }: { apiBaseUrl: string; onCompare?: (bank: string, year: number) => void; english?: boolean }) {
  const [bank, setBank] = useState("JPM");
  const [year, setYear] = useState("2025");
  const [view, setView] = useState("summary");
  const [result, setResult] = useState<AnalystResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setResult(null); setError("");
    try {
      const topics: Record<string, string> = {
        summary: `Total assets, total liabilities et net income de ${bank} en ${year}`,
        profitability: `Total revenue, net income, ROE et ROA de ${bank} en ${year}`,
        ratios: `NIM et CET1 de ${bank} en ${year}`,
        history: `Évolution du résultat net de ${bank} entre 2020 et ${year}`,
      };
      setResult(await askAnalyst(apiBaseUrl, topics[view], bank, Number(year)));
    } catch (e) { setError(e instanceof Error ? e.message : "Service indisponible"); }
    finally { setBusy(false); }
  }
  return <section id="company-explorer" className={panel}>

    <h2 className="mt-2 text-2xl font-semibold">{english ? "Explore a bank" : "Explorer une banque"}</h2>
    <p className="mt-2 text-sm text-slate-400">{english ? "Look up financial figures with their reporting periods and evidence." : "Consultez les indicateurs financiers, leurs périodes et leurs preuves."}</p>
    <form onSubmit={submit} className="mt-4 flex flex-wrap items-end gap-3">
      <label className="text-sm">{english ? "Bank" : "Banque"} <select disabled={busy} className="ml-2 rounded border border-slate-600 bg-[#101a2c] p-2" value={bank} onChange={e => { setBank(e.target.value); setResult(null); }}>{BANKS.map(([ticker, name]) => <option key={ticker} value={ticker}>{name} ({ticker})</option>)}</select></label>
      <label className="text-sm">{english ? "Year" : "Année"} <select disabled={busy} className="ml-2 rounded border border-slate-600 bg-[#101a2c] p-2" value={year} onChange={e => { setYear(e.target.value); setResult(null); }}>{YEARS.map(y => <option key={y}>{y}</option>)}</select></label>
      <label className="text-sm">{english ? "View" : "Vue"} <select disabled={busy} className="ml-2 rounded border border-slate-600 bg-[#101a2c] p-2" value={view} onChange={e => { setView(e.target.value); setResult(null); }}>
        <option value="summary">{english ? "Key figures" : "Chiffres clés"}</option>
        <option value="profitability">{english ? "Profitability" : "Rentabilité"}</option>
        <option value="ratios">{english ? "NIM and CET1 ratios" : "Ratios NIM et CET1"}</option>
        <option value="history">{english ? "Net income history" : "Historique du résultat net"}</option>
      </select></label>
      <button className={button} disabled={busy}>{busy ? (english ? "Loading…" : "Chargement…") : (english ? "Look up data" : "Consulter les données")}</button>
    </form>
    <div className="flex flex-wrap gap-2 text-sm">
      <a href="#financial-comparison" className={button} onClick={() => onCompare?.(bank, Number(year))}>{english ? "Compare this bank" : "Comparer cette banque"}</a>
      <a href="#risk-intelligence" className={button} onClick={() => window.dispatchEvent(new CustomEvent("duomind-prefill-risk", { detail: { bank, year: Number(year) } }))}>{english ? "Review its risks" : "Consulter ses risques"}</a>
      <a href="#duomind-assistant" className={button} onClick={() => window.dispatchEvent(new CustomEvent("duomind-prefill-assistant", { detail: { bank, year: Number(year) } }))}>{english ? "Ask the assistant" : "Interroger l’assistant"}</a>
    </div>
    {error && <p role="alert" className="mt-4 text-sm text-rose-300">{error}</p>}
    {result && <div className="mt-5 space-y-3 text-sm" role="region" aria-label="Résultats de Company Explorer">
      {result.status === "partial" && <p className="text-amber-200">{english ? "Partial result" : "Résultat partiel"}</p>}
      <h3 className="text-lg font-semibold">{bank} <span className="text-slate-400">· {year}</span></h3>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{result.results.map((block,i) => {
        const cell = block.cells.find(c => c.period === `FY${year}`) ?? block.cells.at(-1);
        if (!cell) return null;
        return <article key={i} className="min-w-0 space-y-2 rounded-xl border border-cyan-400/20 bg-linear-to-br from-[#14283b] to-[#101a2c] p-4">
          <h4 className="text-sm font-medium text-slate-300">{metricLabel(block.label, english)}</h4>
          <div className="text-xl font-semibold tabular-nums text-cyan-50"><AnalystValue cell={cell} english={english}/></div>
          <p className="text-xs text-slate-400">{cell.ticker} · {cell.period} {(cell.evidence ?? []).map(id => `[${id}]`).join(" ")}</p></article>;
      })}</div>
      <details><summary className="cursor-pointer text-cyan-200">{english ? "Detailed figures by period" : "Chiffres détaillés par période"}</summary>
      <div className="overflow-x-auto"><table className="w-full text-left"><thead><tr>{(english ? ["Metric", "Bank", "Period", "Value and status", "Evidence"] : ["Indicateur", "Banque", "Période", "Valeur et statut", "Preuve"]).map(label => <th key={label} scope="col" className="py-2 pr-3">{label}</th>)}</tr></thead>
        <tbody>{result.results.flatMap(block => block.cells.map((cell, i) => <tr className="border-t border-white/10 align-top" key={block.label + cell.ticker + cell.period + i}><td className="py-3 pr-3">{metricLabel(block.label, english)}</td><td className="py-3 pr-2">{cell.ticker}</td><td className="py-3 pr-2">{cell.period}</td><td className="py-3 pr-2"><AnalystValue cell={cell} english={english} /></td><td className="py-3">{(cell.evidence ?? []).map(id => `[${id}]`).join(" ")}</td></tr>))}</tbody></table></div></details>
      {result.results.filter(block => block.note).map((block, i) => <p key={i} className="text-xs text-amber-200">{metricNote(block.note!, english)}</p>)}
      {!english && result.issues.map((issue, i) => <p key={i} className="text-amber-300">{financialText(issue)}</p>)}
      <details><summary className="cursor-pointer text-cyan-200">{english ? "SEC sources" : "Sources SEC"} ({result.evidence.length})</summary>{result.evidence.map(e => <p key={e.id} className="mt-2 break-words">[{e.id}] {e.ticker} · {e.period} · {metricLabel(e.metric_label, english)} · {e.display}{methodDetail(e.method, english) && ` · ${methodDetail(e.method, english)}`}{e.document && ` · ${e.document}`} {e.official_url && <a className="underline" href={e.official_url} target="_blank" rel="noreferrer">{english ? "SEC filing" : "Publication SEC"}</a>}</p>)}</details>
      <p className="text-xs text-slate-400">{result.disclaimer}</p>
      <AIFinancialInsights apiBaseUrl={apiBaseUrl} english={english} executive scope={{
        view: "analyst", banks: [bank], metrics: COMPANY_INSIGHTS[view], year: Number(year),
        start_year: view === "history" ? 2020 : undefined,
      }} />
    </div>}
  </section>;
}

type BenchmarkRow = {
  case: number;
  question: string;
  group: string;
  strategy: string;
  status: string;
  ms: number;
  success?: boolean | null;
  fallback?: boolean;
  corrected?: boolean | null;
  tool_calls?: number;
  model_calls?: number;
  numeric_hits?: number;
  numeric_provenance_hits?: number;
  numeric_total?: number;
  error?: string;
  trace?: { agent?: string; tool?: string; status: string; reason?: string; feedback_source?: string; rejected_claims?: { reason: string }[] }[];
};

const STRATEGIES = ["rag", "llm_only", "tools_once", "tools_reflection"] as const;

type AssistantRun = {
  case: number; mode: string; question: string; status: string; ms: number;
  checks: Record<string, boolean>; model_calls: number; reflections: number; fallbacks: number;
  trace: NonNullable<BenchmarkRow["trace"]>;
};

const REGRESSION_CHECKS: Record<string, string> = {
  scope: "Périmètre demandé", topic: "Sujet documentaire", documentary_coverage: "Extraits par banque",
  verbatim_scoped_excerpts: "Citations exactes et rattachées au dépôt", financial_evidence_available: "Preuves financières",
  comparison: "Comparaison demandée", clarification_without_tools: "Clarification sans appel",
  wfc_complete_decimal_in_source: "Montant décimal dans le passage indexé",
  wfc_no_truncated_decimal_in_answer: "Montant non tronqué dans les citations affichées",
};
const RUN_STATUS: Record<string, string> = { completed: "Terminée", partial: "Partielle", clarification_needed: "Précision nécessaire" };

type DocumentaryScores = { status: string; ms: number; rejected: number; revisions: number; fallbacks: number;
  substantive: number; excerpts: number; rejection_reasons: string[];
  documentary: { bank: string; status: string; reason?: string; selected: number }[] };
type DocumentaryRun = { case: string; question: string; before: DocumentaryScores | null; after: DocumentaryScores };

function DocumentaryQualityResults({ english }: { english: boolean }) {
  const [rows, setRows] = useState<DocumentaryRun[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  async function load() {
    setLoading(true);
    setError(false);
    try {
      const response = await fetch("/evaluation-documentaire.json", { cache: "no-store" });
      if (!response.ok) throw new Error();
      const data: unknown = await response.json();
      if (!Array.isArray(data) || data.length === 0) throw new Error();
      setRows(data);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }
  const change = (row: DocumentaryRun, format: (result: DocumentaryScores) => string | number) =>
    `${row.before ? `${format(row.before)} → ` : ""}${format(row.after)}`;
  return <section className="mt-5 space-y-3 border-t border-white/10 pt-4" aria-label="Qualité documentaire avant et après">
    <div className="flex flex-wrap gap-3">
      <button type="button" className={button} disabled={loading} onClick={load}>{loading ? (english?"Loading…":"Chargement…") : (english ? "Compare documentary quality" : "Comparer la qualité documentaire")}</button>
      <a href="/evaluation-documentaire.json" download className="self-center text-sm text-cyan-200 underline">{english ? "Download comparison JSON" : "Export JSON de la comparaison"}</a>
    </div>
    {error && <p role="alert" className="text-rose-300">{english?"Document comparison unavailable.":"Comparaison documentaire indisponible."}</p>}
    {rows.length > 0 && <>
      <div className="grid gap-3 sm:grid-cols-3">{(["rejected","revisions","fallbacks"] as const).map((key,i) => {
        const paired = rows.filter(row => row.before);
        const a = paired.reduce((sum,row) => sum + row.before![key],0), b = paired.reduce((sum,row) => sum + row.after[key],0);
        const max = Math.max(a,b,1);
        return <figure key={key} className="rounded-xl border border-white/10 bg-[#0c1626] p-4">
          <figcaption className="text-sm font-semibold">{(english ? ["Rejected claims","Revisions","Fallbacks"] : ["Affirmations rejetées","Révisions","Replis"])[i]}</figcaption>
          {[a,b].map((n,j) => <div key={j} className="mt-2"><div className="flex justify-between text-xs text-slate-300"><span>{(english ? ["Before","After"] : ["Avant","Après"])[j]}</span><b>{n}</b></div><div className="mt-1 h-1.5 rounded-full bg-white/10"><div className={j ? "h-full rounded-full bg-cyan-400" : "h-full rounded-full bg-violet-400"} style={{width:`${n/max*100}%`}}/></div></div>)}
        </figure>;
      })}</div>
      <p className="text-xs text-slate-400">{english ? "Paired scenarios only" : "Scénarios appariés uniquement"} · n={rows.filter(row=>row.before).length}</p>
      <p className="text-sm text-slate-300">{english ? "Substantive excerpts meet a lexical topic and content criterion. Each bank retains its recorded verdict." : "Les passages substantifs satisfont un critère lexical de thème et de contenu. Le détail par banque conserve les motifs et les statuts mesurés."}</p>
      <details><summary className="cursor-pointer text-cyan-200">{english ? "Results by question" : "Résultats par question"}</summary><div className="overflow-x-auto"><table className="w-full text-left text-sm">
        <caption className="pb-2 text-left">{rows.filter(row => row.before).length} {english?"paired cases":"scénarios avant → après"} · {rows.filter(row => !row.before).length} {english?"new questions after optimisation":"formulations inédites après optimisation"}</caption>
        <thead><tr>{(english ? ["Question","Status","Substantive excerpts","Rejections","Revisions","Fallbacks","Latency (ms)"] : ["Question", "Statut", "Extraits substantifs", "Rejets", "Révisions", "Replis", "Latence (ms)"]).map(label => <th className="p-2" key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{rows.map(row => <tr key={row.case} className="border-t border-white/10 align-top">
          <td className="min-w-52 p-2">{row.case}. {row.question}
            <details><summary className="cursor-pointer text-cyan-200">{english?"Outcomes by bank":"Verdicts par banque"}</summary>
              {([row.before, row.after] as const).map((phase, i) => phase && <div className="mt-1 text-xs text-slate-300" key={i}>
                <p className="font-medium">{(english?["Before","After"]:["Avant","Après"])[i]}</p>
                {phase.documentary.map(doc => <p className="break-words" key={doc.bank}>{doc.bank} · {doc.selected} {english?"accepted excerpts":"extrait(s) accepté(s)"}{doc.reason && ` · ${doc.reason}`}</p>)}
                {phase.rejection_reasons.length > 0 && <p className="break-words">{english?"Rejections":"Rejets"} · {[...new Set(phase.rejection_reasons)].join(", ")}</p>}
              </div>)}
            </details>
          </td>
          <td className="p-2">{change(row, s => english ? s.status.replaceAll("_"," ") : RUN_STATUS[s.status] ?? s.status)}</td>
          <td className="p-2">{change(row, s => `${s.substantive}/${s.excerpts}`)}</td>
          <td className="p-2">{change(row, s => s.rejected)}</td><td className="p-2">{change(row, s => s.revisions)}</td>
          <td className="p-2">{change(row, s => s.fallbacks)}</td><td className="p-2">{change(row, s => s.ms)}</td>
        </tr>)}</tbody>
      </table></div></details>
    </>}
  </section>;
}

function AssistantRegressionResults({english}:{english:boolean}) {
  const [runs, setRuns] = useState<AssistantRun[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  async function load() {
    setLoading(true);
    setError(false);
    try {
      const response = await fetch("/evaluation-assistant-regressions.json", { cache: "no-store" });
      if (!response.ok) throw new Error();
      const rows: unknown = await response.json();
      if (!Array.isArray(rows) || rows.length === 0) throw new Error();
      setRuns(rows);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }
  return <section className="mt-5 space-y-3 border-t border-white/10 pt-4" aria-label="Régressions Assistant">
    <div className="flex flex-wrap gap-3">
      <button type="button" className={button} onClick={load} disabled={loading}>{loading ? (english?"Loading…":"Chargement…") : (english?"Show Assistant regression tests":"Afficher les régressions Assistant")}</button>
      <a href="/evaluation-assistant-regressions.json" download className="self-center text-sm text-cyan-200 underline">{english?"Download regression JSON":"Export JSON des régressions"}</a>
    </div>
    {error && <p role="alert" className="text-rose-300">{english?"Regression results unavailable.":"Résultats des régressions indisponibles."}</p>}
    {runs.length > 0 && <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <caption className="pb-2 text-left">{runs.length} {english?"local runs":"exécutions locales"} · {new Set(runs.map(r => r.case)).size} {english?"cases":"scénarios"}</caption>
        <thead><tr>{(english?["Case","Mode","Response status","Checks","Ollama calls","Revisions","Fallbacks"]:["Scénario", "Mode", "Statut de réponse", "Contrôles", "Appels Ollama", "Révisions", "Replis"]).map(label => <th key={label} scope="col" className="p-2">{label}</th>)}</tr></thead>
        <tbody>{runs.map(row => <tr key={`${row.mode}-${row.case}`} className="border-t border-white/10 align-top">
          <td className="min-w-48 break-words p-2">{row.case}. {row.question}</td>
          <td className="p-2">{english?row.mode:row.mode === "auto" ? "Automatique" : "Documentaire"}</td>
          <td className="p-2">{english?row.status.replaceAll("_"," "):RUN_STATUS[row.status] ?? row.status}<p>{row.ms} ms</p></td>
          <td className="p-2"><details><summary className="cursor-pointer text-cyan-200">{Object.values(row.checks).filter(Boolean).length}/{Object.keys(row.checks).length} {english?"passed":"réussis"}</summary>
            {Object.entries(row.checks).map(([check, passed]) => <p key={check}>{english?check.replaceAll("_"," "):REGRESSION_CHECKS[check] ?? check} · {passed ? (english?"Passed":"Réussi") : (english?"Failed":"Échoué")}</p>)}
            {row.trace.map((step, i) => <p key={i} className="break-all text-slate-300">{[step.agent ?? step.tool, step.status, step.reason, step.feedback_source, ...(step.rejected_claims ?? []).map(c => c.reason)].filter(Boolean).join(" · ")}</p>)}
          </details></td>
          <td className="p-2">{row.model_calls}</td><td className="p-2">{row.reflections}</td><td className="p-2">{row.fallbacks}</td>
        </tr>)}</tbody>
      </table>
    </div>}
  </section>;
}

export function EvaluationLab({ apiBaseUrl, english = false }: { apiBaseUrl: string; english?: boolean }) {
  return <EvaluationDashboard english={english}>
    <LegacyEvaluation apiBaseUrl={apiBaseUrl} english={english} />
  </EvaluationDashboard>;
}

function LegacyEvaluation({ apiBaseUrl, english }: { apiBaseUrl: string; english: boolean }) {
  const [benchmark, setBenchmark] = useState<BenchmarkRow[]>([]);
  const [benchmarkError, setBenchmarkError] = useState("");
  const [loadingBenchmark, setLoadingBenchmark] = useState(true);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    fetch("/evaluation-20.json", {cache: "no-store", signal: controller.signal})
      .then(async response => {
        if (!response.ok) throw new Error();
        const rows: unknown = await response.json();
        if (!Array.isArray(rows) || !rows.length) throw new Error();
        if (!controller.signal.aborted) {setBenchmark(rows); setBenchmarkError("");}
      })
      .catch(() => {
        if (!controller.signal.aborted) {setBenchmark([]); setBenchmarkError("benchmark_unavailable");}
      })
      .finally(() => {if (!controller.signal.aborted) setLoadingBenchmark(false);});
    return () => controller.abort();
  }, [refresh]);
  const [result, setResult] = useState<AnalystResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function run() {
    setBusy(true); setError(""); setResult(null);
    try { setResult(await askAnalyst(apiBaseUrl, "Total assets de JPM en 2025", "JPM", 2025)); }
    catch (e) { setError(e instanceof Error ? e.message : "Service indisponible"); }
    finally { setBusy(false); }
  }
  const documentary = benchmark.filter(row => row.group === "documentary");
  const numericTotal = benchmark.reduce((total, row) => total + (row.numeric_total ?? 0), 0);
  const numericHits = benchmark.reduce((total, row) => total + (row.numeric_hits ?? 0), 0);
  const provenanceHits = benchmark.reduce((total, row) => total + (row.numeric_provenance_hits ?? 0), 0);
  const revisions = documentary.filter(row => row.corrected === true || row.corrected === false);
  const maxDuration = Math.max(1, ...documentary.map(row => row.ms));
  const evaluated = benchmark.filter(row => typeof row.success === "boolean");
  const unknown = benchmark.length - evaluated.length;
  const strategyRows = STRATEGIES.map(strategy => ({
    strategy, rows: documentary.filter(row => row.strategy === strategy),
  })).filter(item => item.rows.length);
  const cards = [
    [english ? "Questions" : "Questions", new Set(benchmark.map(row => row.case)).size],
    [english ? "Recorded runs" : "Exécutions enregistrées", benchmark.length],
    [english ? "Scored runs" : "Exécutions évaluées", evaluated.length],
    [english ? "Unscored runs" : "Exécutions non évaluées", unknown],
    ...(numericTotal > 0 ? [
      [english ? "Exact figures" : "Valeurs exactes", `${numericHits}/${numericTotal}`],
      [english ? "Confirmed provenance" : "Provenance confirmée", `${provenanceHits}/${numericTotal}`],
    ] : []),
  ];
  return <section id="evaluation-legacy" className={panel}>
    <h2 className="mt-2 text-2xl font-semibold">{english ? "Earlier studies" : "Études antérieures"}</h2>
    <p className="mt-2 text-sm text-slate-300">{english ? "The optional live JPM check requires the financial API." : "Le contrôle JPM en direct est facultatif et nécessite l’API financière."}</p>
    <div className="mt-3 flex flex-wrap gap-3">
      <button type="button" className={button} onClick={() => { setLoadingBenchmark(true); setRefresh(n => n+1); }} disabled={loadingBenchmark}>{loadingBenchmark ? (english ? "Loading…" : "Chargement…") : (english ? "Show the 20-question benchmark" : "Afficher le benchmark de 20 questions")}</button>
      <button type="button" onClick={run} disabled={busy} className={button}>{busy ? (english ? "Running check…" : "Contrôle en cours…") : (english ? "Run the JPM 2025 check" : "Exécuter le contrôle JPM 2025")}</button>
    </div>
    <div className="mt-3 flex flex-wrap gap-4 text-sm text-cyan-200 underline"><a href="/evaluation-20.json" download>Benchmark JSON</a><a href="/evaluation-20.csv" download>Benchmark CSV</a><a href="/evaluation-pilot.json" download>{english ? "Initial pilot" : "Pilote initial"}</a></div>
    {benchmarkError && <p role="alert" className="mt-2 text-rose-300">{english ? "Benchmark results unavailable." : "Résultats du benchmark indisponibles."}</p>}
    {error && <p role="alert" className="mt-4 text-rose-300">{error}</p>}
    {result && <div className="mt-4 space-y-3 rounded-lg border border-white/10 p-4 text-sm" role="region" aria-label="Résultat du contrôle">
      <p>Statut : {result.status} · Vérification : {result.verification.passed === null ? "non déterminée" : result.verification.passed ? "réussie" : "échouée"}</p>
      <AnalystNarrative text={result.narrative} />
      <h3 className="font-semibold">Contrôles exécutés</h3>
      {result.verification.checks.length ? <ul className="space-y-1">{result.verification.checks.map((c, i) => <li key={i}>{c.passed === null ? "Non déterminé" : c.passed ? "Réussi" : "Échoué"} · {c.name} — {c.detail}</li>)}</ul> : <p>Aucun contrôle détaillé renvoyé.</p>}
      {result.evidence.length > 0 && <ul className="space-y-1" aria-label="Preuves du contrôle">{result.evidence.map(item => <li key={item.id}>
        {item.ticker} · {item.period} · {item.metric_label} · {item.display_exact ?? item.display}{" "}
        {item.official_url && <a href={item.official_url} className="text-cyan-200 underline" target="_blank" rel="noreferrer">Publication SEC</a>}
      </li>)}</ul>}
      <h3 className="font-semibold">Trace d’exécution</h3>
      <ul className="space-y-1">{result.agent_trace.map((s, i) => <li key={i}>{s.agent} · {s.status} — {s.detail}</li>)}</ul>
      {result.issues.map((issue, i) => <p key={i} className="text-amber-300">{issue}</p>)}
      <p className="text-xs text-slate-400">{result.disclaimer}</p>
    </div>}
    {benchmark.length > 0 && <div className="mt-4 space-y-2 text-sm" role="status">
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
        {cards.map(([label, value]) => <div key={label} className="rounded-lg border border-cyan-400/20 bg-cyan-400/5 p-3">
          <dt className="text-slate-300">{label}</dt><dd className="mt-1 text-xl font-semibold text-cyan-100">{value}</dd>
        </div>)}
      </dl>
      {revisions.length > 0 && <p>{english ? "Revisions followed by an accepted excerpt" : "Révisions suivies d’un extrait accepté"} {revisions.filter(row => row.corrected).length}/{revisions.length}</p>}
    </div>}
    {documentary.length > 0 && <figure className="mt-4 rounded-lg border border-white/10 p-4">
      <figcaption className="font-semibold">{english ? "Documentary benchmark by strategy" : "Comparaison des stratégies documentaires"}</figcaption>
      <p className="mt-1 text-xs text-slate-400">{english ? "Mean latency and recorded outcomes" : "Latence moyenne et résultats enregistrés"}</p>
      {strategyRows.map(({ strategy, rows }) => {
        const mean = Math.round(rows.reduce((total, row) => total + row.ms, 0) / rows.length);
        const passed = rows.filter(row => row.success === true).length;
        const failed = rows.filter(row => row.success === false).length;
        const unscored = rows.length - passed - failed;
        const fallbacks = rows.filter(row => row.fallback).length;
        return <div key={strategy} className="mt-4 grid gap-2 border-t border-white/10 pt-3 text-sm md:grid-cols-[9rem_1fr_1fr]">
          <span className="font-medium text-cyan-200">{({rag:"RAG",llm_only:"LLM Only",tools_once:"Tools Once",tools_reflection:"Tools + Reflection"})[strategy]}</span>
          <div>
            <div role="img" aria-label={`${english ? "Mean latency" : "Latence moyenne"} ${strategy}, ${mean} ms`} className="h-2 rounded-full bg-white/10">
              <div className="h-full rounded-full bg-cyan-400" style={{ width: `${mean / maxDuration * 100}%` }} />
            </div>
            <span className="text-xs">{mean} ms · n={rows.length}</span>
          </div>
          <div>
            <div className="flex h-2 overflow-hidden rounded-full" aria-hidden="true">
              {[[passed, "bg-emerald-400"], [failed, "bg-rose-400"], [unscored, "bg-slate-500"]].map(([count, color]) =>
                <span key={color} className={String(color)} style={{ width: `${Number(count) / rows.length * 100}%` }} />)}
            </div>
            <p className="text-xs">{english ? "Passed" : "Réussies"} {passed} · {english ? "Failed" : "Échouées"} {failed}
              {" · "}{english ? "Unscored answers" : "Réponses non évaluées"} {unscored} · {english ? "Fallbacks" : "Replis"} {fallbacks}</p>
          </div>
        </div>;
      })}</figure>}
    {documentary.length > 0 && <p className="mt-2 text-sm text-slate-400">{english ? "Checks cover the cited filing, quotations and lexical matches. Semantic relevance has not been independently evaluated." : "Le contrôle documentaire vérifie le dépôt cité, les citations et la présence des termes recherchés. La pertinence sémantique reste à mesurer."}</p>}
    {benchmark.length > 0 && <details className="mt-4 rounded-xl border border-white/10 p-3"><summary className="cursor-pointer text-cyan-200">{english ? "Runs and execution traces" : "Exécutions et traces détaillées"} ({benchmark.length})</summary><div className="mt-3 overflow-x-auto"><table className="w-full text-left text-sm">
      <caption className="mb-2 text-left">{english ? "Recorded runs" : "Exécutions enregistrées"}</caption>
      <thead><tr>{(english ? ["Question","Strategy","Status","Check","Tools","LLM calls","Time (ms)"] : ["Question", "Stratégie", "Statut", "Contrôle", "Outils", "Appels LLM", "Durée (ms)"]).map(label => <th key={label} scope="col" className="p-2">{label}</th>)}</tr></thead>
      <tbody>{benchmark.map(row => <tr key={`${row.case}-${row.strategy}`} className="border-t border-white/10 align-top">
        <td className="p-2">{row.case}. {row.question}</td>
        <td className="p-2">{row.strategy}</td>
        <td className="p-2">{row.status}{row.error && <p>{row.error}</p>}
          {row.trace?.length ? <details><summary className="cursor-pointer text-cyan-200">{english ? "Recorded trace" : "Trace enregistrée"}</summary>
            {row.trace.map((step, index) => <p className="break-words" key={index}>
              {[step.agent ?? step.tool, step.status, ...new Set([step.reason, step.feedback_source, ...(step.rejected_claims?.map(claim => claim.reason) ?? [])].filter(Boolean))].join(" · ")}
            </p>)}
          </details> : null}
        </td>
        <td className="p-2">{row.success == null ? (english ? "Unscored" : "Non évalué") : row.success ? (english ? "Passed" : "Réussi") : (english ? "Failed" : "Échoué")}</td>
        <td className="p-2">{row.tool_calls ?? "—"}</td><td className="p-2">{row.model_calls ?? "—"}</td><td className="p-2">{row.ms}</td>
      </tr>)}</tbody></table></div></details>}
    <AssistantRegressionResults english={english} />
    <DocumentaryQualityResults english={english} />
  </section>;
}

export { AgentSystem } from "./architecture-workflows";
