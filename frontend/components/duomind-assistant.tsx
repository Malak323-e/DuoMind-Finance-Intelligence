"use client";

import Chart from "./responsive-chart";
import AnalystNarrative from "./analyst-narrative";
import { Synthesis, type AssistantSynthesis } from "./assistant-synthesis";
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { EChartsOption } from "echarts";
import { bankColor, isEnglish, metricLabel, metricNote } from "../lib/answer-language";
import { applyClarification } from "../lib/conversation";
import { AnalystValue, DataStatus, type AnalystCell } from "./data-integrity";
import { comparisonStatus, financialReason, financialText, methodDetail } from "../lib/data-integrity";
import { secFilingUrl } from "../lib/sec-links";


type Check = { name: string; passed: boolean | null; detail: string };
type Data = {
  status: string; narrative?: string; answer?: string; warning?: string; disclaimer?: string;
  results?: { label: string; note?: string | null; cells: (AnalystCell & { ticker: string; period: string })[] }[];
  charts?: { id: string; title: string; unit: string; type: "bar" | "line"; categories: string[]; series: { name: string; data: (number | null)[] }[] }[];
  evidence?: { id: string; ticker: string; period: string; metric_label: string; display: string; official_url?: string; accession_number?: string; method?: string; quality_status?: string }[];
  sources?: { source_id: string; bank: string; year: number; excerpt: string; official_url?: string; document: string }[];
  issues?: string[]; agent_trace?: { agent: string; status: string; reason?: string; detail?: string; attempt?: number; feedback_source?: string; action?: string; rejected_claims?: {reason: string}[] }[];
  verification?: { passed: boolean | null; partial?: boolean; checks?: Check[]; reason?: string; rejected_claims?: { reason: string }[] };
  execution_mode?: string;
  citation_method?: string;
  comparability?: { metric: string; allowed: boolean; target: string; reason: string }[];
  comparisons?: { label: string; period: string; direction: number | null; leader: string; ranking: { ticker: string; display: string; evidence: string[] }[]; gaps: { vs: string; delta_display: string }[] }[];
  trends?: { label: string; ticker: string; points: { period: string; display: string; evidence: string[] }[] }[];
};
type Response = {
  status: string; elapsed_ms: number; limitations: string[];
  conversation_context?: { question: string; banks: string[]; years: number[]; metrics: string[]; topics: string[] };
  plan: { clarification: string | null; method?: string; steps: { tool: string; selection_reason?: string; arguments: { bank?: string; year?: number; question: string } }[] };
  trace: { tool: string; status: string; elapsed_ms: number }[];
  results: { tool: string; arguments: { bank?: string; year?: number }; data: Data }[];
  synthesis?: AssistantSynthesis;
};
const SCENARIOS = [
  ["Quantitatif", "Compare les revenus, le résultat net et le ROE de JPM et BAC en 2025"],
  ["Qualitatif", "Que dit Citigroup sur le risque de crédit en 2025 ?"],
  ["Mixte", "Compare la rentabilité de JPM et BAC en 2025 et explique les risques"],
  ["Ambigu", "Que dit le rapport ?"],
  ["Hors périmètre", "Résultat net de JPM en 2027"],
  ["Données indisponibles", "Quel est le NIM de Morgan Stanley en 2020 ?"],
  ["Citations à examiner", "Que dit JPM sur le risque de crédit en 2025 ?"],
  ["Comparabilité CET1", "Compare le CET1 de JPM et BAC en 2024"],
] as const;
const EXAMPLES = [
  ["Quantitatif / Quantitative", "Compare la rentabilité de JPMorgan et Bank of America en 2025."],
  ["Quantitatif / Quantitative", "Montre l'évolution du résultat net de Wells Fargo entre 2020 et 2025."],
  ["Quantitatif / Quantitative", "Compare les revenus, le résultat net et le ROE de JPMorgan et Bank of America en 2025."],
  ["Qualitatif / Qualitative", "Quels sont les principaux risques de crédit mentionnés par Citigroup en 2025 ?"],
  ["Qualitatif / Qualitative", "Que dit Goldman Sachs sur le risque de marché en 2023 ?"],
  ["Mixte / Mixed", "Compare la rentabilité de JPMorgan et Bank of America en 2025 et explique les principaux risques mentionnés dans leurs rapports."],
  ["Mixte / Mixed", "Compare les résultats financiers de Citigroup et Wells Fargo en 2024 et explique leur exposition au risque de crédit."],
  ["English", "Compare JPMorgan and Bank of America's profitability in 2025."],
  ["English", "What does Citigroup report about credit risk in 2025?"],
  ["English", "Compare JPMorgan and Bank of America's financial performance in 2025 and explain their major reported risks."],
  ["Garde-fous / Safeguards", "Que dit le rapport ?"],
  ["Garde-fous / Safeguards", "Compare le CET1 de JPMorgan et Bank of America en 2024."],
] as const;
const LABELS: Record<string, string> = { analyst: "DuoMind Analyst", research_documentary: "RAG documentaire", research_agentic: "Research avec Ollama", research_quarterly: "Recherche SEC 10-Q" };
function toolLabel(tool: string, english: boolean): string {
  return english ? ({ analyst: "DuoMind Analyst", research_documentary: "Documentary RAG", research_agentic: "Research with Ollama", research_quarterly: "10-Q SEC research" }[tool] ?? tool) : (LABELS[tool] ?? tool);
}
function checkLabel(passed: boolean | null, english: boolean, detail?: string) {
  if (passed === true) return english ? "Passed" : "Réussi";
  if (passed === false) return english ? "Failed" : "Échoué";
  if (detail?.startsWith("Non applicable") || detail === "NO_CLAIMS_TO_VERIFY") return english ? "Not applicable" : "Non applicable";
  return english ? "Not verified" : "Non vérifié";
}

const button = "rounded-lg border border-cyan-400/30 bg-cyan-400/10 px-4 py-2 text-sm text-cyan-200 hover:bg-cyan-400/20 disabled:opacity-50";

function chartOption(c: NonNullable<Data["charts"]>[number]): EChartsOption {
  return { color: ["#22d3ee", "#a78bfa", "#f59e0b", "#34d399"], tooltip: { trigger: "axis" },
    legend: { textStyle: { color: "#cbd5e1" }, top: 0 }, grid: { left: 55, right: 15, top: 45, bottom: 35 },
    xAxis: { type: "category", data: c.categories, axisLabel: { color: "#cbd5e1" } },
    yAxis: { type: "value", name: c.unit, axisLabel: { color: "#cbd5e1" } },
    series: c.series.map(s => ({ name: s.name, type: c.type, itemStyle: bankColor(s.name) ? { color: bankColor(s.name) } : undefined,
      data: c.type === "bar" ? s.data.map((value, index) => bankColor(c.categories[index]) ? { value, itemStyle: { color: bankColor(c.categories[index]) } } : value) : s.data, connectNulls: false })) };
}

export default function DuoMindAssistant({ apiBaseUrl, evaluation = false, expert = false }: { apiBaseUrl: string; evaluation?: boolean; expert?: boolean }) {
  const [question, setQuestion] = useState("");
  const [mode, setMode] = useState("auto");
  const [result, setResult] = useState<Response | null>(null);
  const [history, setHistory] = useState<{ question: string; result: Response }[]>([]);
  const [copyStatus, setCopyStatus] = useState("");
  const [context, setContext] = useState<NonNullable<Response["conversation_context"]> | null>(null);
  const requestVersion = useRef(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (evaluation) return;
    function prefill(event: Event) {
      const { bank, year } = (event as CustomEvent<{ bank: string; year: number }>).detail;
      if (["JPM", "BAC", "WFC", "C", "GS", "MS"].includes(bank) && year >= 2020 && year <= 2025) {
        requestVersion.current++; setQuestion(`${bank} ${year} : `); setContext(null); setResult(null); setCopyStatus(""); setError(""); setBusy(false);
      }
    }
    window.addEventListener("duomind-prefill-assistant", prefill);
    return () => window.removeEventListener("duomind-prefill-assistant", prefill);
  }, [evaluation]);
  const [submittedQuestion, setSubmittedQuestion] = useState("");
  const english = isEnglish(result ? submittedQuestion : question);
  async function submit(e: FormEvent) {
    e.preventDefault(); const version = ++requestVersion.current; setBusy(true); setError(""); setResult(null); setCopyStatus("");
    try {
      const response = await fetch(apiBaseUrl.replace(/\/$/, "") + "/api/assistant/ask", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, research_mode: mode, context, language: isEnglish(question) ? "en" : "fr" }),
      });
      if (!response.ok) throw new Error(`Service assistant : HTTP ${response.status}`);
      const data = await response.json() as Response;
      if (requestVersion.current !== version) return;
      setSubmittedQuestion(question); setResult(data);
      if (data.conversation_context) setContext(data.conversation_context);
      if (!evaluation) setHistory(previous => [{ question, result: data }, ...previous]);
    } catch (e) { if (requestVersion.current === version) setError(e instanceof Error ? e.message : "Service assistant indisponible"); }
    finally { if (requestVersion.current === version) setBusy(false); }
  }
  const checks = result?.results.flatMap(r => r.data.verification?.checks ?? []) ?? [];
  const rejected = result?.results.flatMap(r => r.data.verification?.rejected_claims ?? []) ?? [];
  return <section id={evaluation ? undefined : "duomind-assistant"} aria-label={evaluation ? "Scénarios de l’assistant" : "DuoMind Assistant"} className="scroll-mt-6 mt-10 space-y-4 rounded-2xl border border-cyan-400/20 bg-[#101a2c] p-5 md:p-8">
    <p className="text-xs uppercase tracking-widest text-cyan-400">{evaluation ? (english ? "Interactive evaluation" : "Évaluation interactive") : (english ? "Financial assistant" : "Assistant financier")}</p>
    <h2 className="text-2xl font-semibold">{evaluation ? (english ? "Assistant scenarios" : "Scénarios de l’assistant") : "DuoMind Assistant"}</h2>
    <p className="text-sm text-slate-400">{english ? "Tools are selected by explicit rules. Analyst calculates in Python; Research may use Ollama and retains its own checks." : "Sélection des outils par règles explicites. Analyst calcule en Python ; Research peut utiliser Ollama et conserve ses propres contrôles."}</p>
    {evaluation && <div className="flex flex-wrap gap-2">{SCENARIOS.map(([name, value]) => <button type="button" className={button} key={name} onClick={() => setQuestion(value)}>{name}</button>)}</div>}
    {!evaluation && <div className="space-y-2"><button type="button" className={button} onClick={() => { requestVersion.current++; setBusy(false); setQuestion(""); setResult(null); setContext(null); setError(""); setCopyStatus(""); }}>{english ? "New conversation" : "Nouvelle conversation"}</button>
      {history.length > 0 && <details><summary className="cursor-pointer text-sm text-cyan-200">{english ? "Previous questions in this session" : "Questions précédentes de cette session"} ({history.length})</summary><ul className="mt-2 space-y-1">{history.map((item, i) => <li key={i}><button type="button" onClick={() => { requestVersion.current++; setBusy(false); setQuestion(item.question); setSubmittedQuestion(item.question); setResult(item.result); setContext(item.result.conversation_context ?? null); setCopyStatus(""); setError(""); }} className="text-left text-sm text-slate-300 underline hover:text-cyan-200">{item.question}</button></li>)}</ul><p className="mt-2 text-xs text-slate-400">{english ? "History is kept in this page only and is lost on reload." : "Historique conservé dans cette page uniquement et perdu au rechargement."}</p></details>}
    </div>}
    <form onSubmit={submit} className="space-y-3">
      <label className="block text-sm">{english ? "Financial question" : "Question financière"}
        <textarea disabled={busy} className="mt-2 min-h-24 w-full rounded-lg border border-slate-600 bg-[#0d1424] p-3" value={question} onChange={e => setQuestion(e.target.value)} maxLength={1200} placeholder="Compare la rentabilité de JPM et BAC en 2025 et explique les risques" />
      </label>
      {!evaluation && <div><p className="text-xs font-medium text-cyan-200">Essayez une question / Try an example</p><div className="mt-2 flex flex-wrap gap-2">{[0, 1, 3, 5, 7, 10].map(i => <button key={EXAMPLES[i][1]} disabled={busy} type="button" onClick={() => setQuestion(EXAMPLES[i][1])} className="rounded-full border border-white/15 px-3 py-2 text-left text-xs hover:border-cyan-400/50">{EXAMPLES[i][1]}</button>)}</div><details className="mt-3"><summary className="cursor-pointer text-xs text-cyan-200">Plus d’exemples / More examples</summary><div className="mt-2 flex flex-wrap gap-2">{EXAMPLES.filter((_, i) => ![0, 1, 3, 5, 7, 10].includes(i)).map(([, example]) => <button key={example} disabled={busy} type="button" onClick={() => setQuestion(example)} className="rounded-full border border-white/15 px-3 py-2 text-left text-xs hover:border-cyan-400/50">{example}</button>)}</div></details></div>}
      <label className="block text-sm">{english ? "Qualitative research" : "Recherche qualitative"} <select className="ml-2 rounded border border-slate-600 bg-[#0d1424] p-2" value={mode} onChange={e => setMode(e.target.value)}><option value="auto">{english ? "Automatic" : "Automatique selon la question"}</option><option value="documentary">{english ? "Passages without LLM" : "Passages sans LLM"}</option><option value="agentic">{english ? "Analysis with Ollama" : "Analyse avec Ollama"}</option></select></label>
      <button className={button} disabled={busy || question.trim().length < 5}>{busy ? (english ? "Analyzing…" : "Analyse en cours…") : (english ? "Ask question" : "Poser la question")}</button>
    </form>
    {busy && <p role="status" className="text-sm text-cyan-200">{english ? "Request sent; waiting for the services to finish. Actual steps will be shown with the result." : "Demande envoyée ; attente des services. Les étapes réellement exécutées seront affichées avec le résultat."}</p>}
    {error && <p role="alert" className="text-rose-300">{error}</p>}
    {result && <div role="region" aria-label="Réponse de l’assistant" className="space-y-5 border-t border-white/10 pt-5 text-sm">
      <div><h3 className="font-semibold text-cyan-200">{english ? "In brief" : "Réponse en bref"}</h3>
        {result.plan.clarification && <p className="mt-2">{english ? (result.plan.clarification.includes("deux") && result.plan.clarification.includes("banque") ? "Specify both banks, or specify two periods when comparing one bank." : result.plan.clarification.includes("banque") ? "Please specify the bank or banks to analyze." : result.plan.clarification.includes("exercice") || result.plan.clarification.includes("année") ? "Please specify an available reporting year (2020–2025)." : "Please clarify the financial metric, bank, or period requested.") : result.plan.clarification}</p>}
        {result.synthesis && <Synthesis value={result.synthesis} english={english} partial={result.status === "partial"} />}
        {result.plan.clarification && <div className="mt-3 flex flex-wrap gap-2" aria-label={english ? "Clarification choices" : "Choix de clarification"}>{(result.plan.clarification.toLowerCase().includes("banque") ? ["JPM", "BAC", "WFC", "C", "GS", "MS"] : result.plan.clarification.toLowerCase().includes("exercice") || result.plan.clarification.toLowerCase().includes("année") || result.plan.clarification.toLowerCase().includes("période") ? ["2020", "2021", "2022", "2023", "2024", "2025"] : result.plan.clarification.toLowerCase().includes("sujet") ? (english ? ["credit risk", "market risk", "net income"] : ["risque de crédit", "risque de marché", "résultat net"]) : []).map(choice => <button type="button" key={choice} className="rounded border border-cyan-400/30 px-3 py-1 hover:bg-cyan-400/10" onClick={() => setQuestion(q => applyClarification(q, choice, /deux.*banque/.test(result.plan.clarification ?? "")))}>{choice}</button>)}</div>}
      </div>
      <div className="flex flex-wrap gap-3 text-xs text-slate-300"><span>{result.trace.length} {english ? "tool calls" : "outil(s) sollicité(s)"}</span><span>{result.elapsed_ms} ms</span><span>{checks.filter(c => c.passed === true).length} {english ? "Analyst checks passed" : "contrôle(s) Analyst réussi(s)"}</span><span>{checks.filter(c => c.passed === false).length} {english ? "failed" : "échoué(s)"}</span><span>{rejected.length} {english ? "claims rejected in final verdict" : "affirmation(s) rejetée(s) dans le verdict final"}</span><span>{result.results.filter(r => r.data.status === "extractive_fallback").length} {english ? "extractive fallbacks" : "repli(s) extractif(s)"}</span></div>
      <details open={expert || undefined}><summary className="cursor-pointer font-semibold">{english ? "How the agents worked" : "Comment les agents ont travaillé"}</summary><p className="mt-2 text-slate-400">{english ? "Deterministic tool selection; Ollama is used only in agentic Research." : (result.plan.method ?? "Clarification demandée avant tout appel.")}</p><ol className="mt-2 list-inside list-decimal">{result.plan.steps.map((s, i) => <li key={i}>{toolLabel(s.tool, english)}{s.arguments.bank ? ` · ${s.arguments.bank}` : ""}{s.arguments.year ? ` · ${s.arguments.year}` : ""}{s.selection_reason && !english ? ` — ${s.selection_reason}` : ""}</li>)}</ol></details>
      {result.results.map((r, i) => <article key={i} className="space-y-3 rounded-xl border border-white/10 bg-[#0d1424] p-4">
        <h3 className="font-semibold text-violet-200">{toolLabel(r.tool, english)}{r.arguments.bank ? ` · ${r.arguments.bank}` : ""}</h3>
        {r.tool !== "analyst" && <p className="text-xs text-amber-200">{r.data.status === "extractive_fallback" ? (english ? "Extractive fallback: no verified Ollama synthesis." : "Repli extractif : aucune synthèse Ollama vérifiée.") : r.data.execution_mode === "documentary" ? (english ? "Documentary retrieval without an LLM." : "Recherche documentaire sans appel LLM.") : r.data.status === "generated_grounded_checks_passed" ? (english ? "Ollama-selected original quotes; textual checks only." : "Citations originales sélectionnées par Ollama ; contrôles textuels uniquement.") : r.data.status === "documentary_table_fact_checked" ? (english ? "Deterministic SEC table fact; see the trace for model execution." : "Fait déterministe issu d’un tableau SEC ; consulter la trace pour l’exécution du modèle.") : (english ? "No confirmed model synthesis; see the trace." : "Aucune synthèse du modèle confirmée ; consulter la trace.")}</p>}
        <details open={expert || undefined}>
          <summary className="cursor-pointer text-slate-300">{r.tool === "analyst" ? (english ? "Analyst report in French" : "Rapport Analyst") : (english ? "Original Research response" : "Réponse originale de Research")}</summary>
          <div className="mt-2 leading-relaxed">{r.tool === "analyst" ? <AnalystNarrative text={r.data.narrative ?? ""} /> : <p data-testid="backend-answer" className="whitespace-pre-wrap">{r.data.answer || (english ? "No answer returned by the service." : "Aucune réponse renvoyée par le service.")}</p>}</div>
        </details>
        {r.data.verification && <p className="text-xs text-cyan-200">{english ? "Verification · " : "Vérification · "}{r.data.verification.passed === true && r.data.verification.partial ? (english ? "Partial" : "Partielle") : checkLabel(r.data.verification.passed, english, r.data.verification.reason)}</p>}
        {r.data.comparability?.filter(d => !d.allowed).map((d, j) => <div key={j} className="text-sm"><p>{d.metric.toUpperCase()} · {d.target} · {english ? "Comparison blocked" : "Comparaison bloquée"}</p><DataStatus statuses={[comparisonStatus(d.reason)]} english={english} detail={financialReason(d.reason, english)} /></div>)}
        {r.data.results && <div className="overflow-x-auto"><table className="w-full text-left"><thead><tr><th>{english ? "Metric" : "Indicateur"}</th><th>{english ? "Bank" : "Banque"}</th><th>{english ? "Period" : "Période"}</th><th>{english ? "Value" : "Valeur"}</th><th>{english ? "Evidence" : "Preuves"}</th></tr></thead><tbody>{r.data.results.flatMap(b => b.cells.map((c, j) => <tr key={b.label+c.ticker+c.period+j} className="border-t border-white/10 align-top"><td className="py-3 pr-3">{metricLabel(b.label, english)}</td><td className="py-3 pr-2">{c.ticker}</td><td className="py-3 pr-2">{c.period}</td><td className="py-3 pr-2"><AnalystValue cell={c} english={english} /></td><td className="py-3">{c.evidence?.map(id => `[A${i + 1}-${id}]`).join(" ")}</td></tr>))}</tbody></table></div>}
        {r.data.results?.filter(b => b.note).map((b, j) => <p key={j} className="text-xs text-amber-200">{metricLabel(b.label, english)} : {metricNote(b.note!, english)}</p>)}
        {Array.from(new Set(r.data.results?.flatMap(b => b.cells.flatMap(c => c.warnings ?? [])) ?? [])).map((warning, j) => <p key={j} className="text-xs text-amber-200">{english ? (warning.includes("companyfacts") ? "The local filing could not be used; the value comes from SEC Company Facts. See the original details for the reason." : "A source or accounting qualification applies; review the original detailed analysis.") : financialText(warning)}</p>)}
        {r.data.charts?.length ? <div className="grid gap-3 xl:grid-cols-2">{r.data.charts.map(c => <div className="min-w-0" key={c.id}><p className="font-medium">{c.title}</p><Chart option={chartOption(c)} style={{ height: 260, width: "100%" }} /></div>)}</div> : null}
        <details><summary className="cursor-pointer text-cyan-200">{english ? "SEC sources" : "Sources SEC"} ({(r.data.evidence?.length ?? 0) + (r.data.sources?.length ?? 0)})</summary>
          {r.data.evidence?.map(e => {
            const indexUrl = e.accession_number ? secFilingUrl(e.ticker, e.accession_number) : null;
            const url = e.official_url ?? indexUrl;
            return <p key={e.id} className="mt-2 break-words">[A{i + 1}-{e.id}] {e.ticker} · {e.period} · {metricLabel(e.metric_label, english)} · {e.display}{methodDetail(e.method, english) && ` · ${methodDetail(e.method, english)}`} {url && <a href={url} target="_blank" rel="noreferrer" className="underline">{e.official_url ? (english ? "SEC filing" : "Publication SEC") : (english ? "SEC filing index" : "Index du dépôt SEC")}</a>}</p>;
          })}
          {r.data.sources?.map(s => <p key={s.source_id} className="mt-2 break-words">[R{i + 1}-{s.bank}-{s.source_id}] {s.bank} · {s.year} · {s.document} {s.official_url && <a href={s.official_url} target="_blank" rel="noreferrer" className="underline">{english ? "SEC filing" : "Publication SEC"}</a>}<span lang="en" className="block text-slate-400">{s.excerpt}</span></p>)}
        </details>
        <details open={expert || undefined}><summary className="cursor-pointer">{english ? "Checks and technical trace" : "Contrôles et trace technique"}</summary>
          {r.data.citation_method === "indexed_sentence_ids" && <p className="mt-1">{english ? "Indexed sentence identifiers. The server retrieves and checks the original passages for the IDs it receives." : "Identifiants de phrases indexées. Le serveur récupère et contrôle les passages d’origine pour les identifiants reçus."}</p>}
          {r.data.verification?.checks?.map((c, j) => <p key={j} className="mt-1">{checkLabel(c.passed, english, c.detail)} · {c.name} · {c.detail}</p>)}
          {r.data.agent_trace?.map((t, j) => <p key={j} className="mt-1">{t.agent} · {t.status} {t.attempt && ` · #${t.attempt}`} {t.reason ?? t.detail ?? ""} {[...new Set(t.rejected_claims?.map(c => c.reason))].join(", ")} {t.feedback_source} {t.action}</p>)}
          {Array.from(new Set(r.data.issues ?? [])).map(issue => <p key={issue} className="text-xs text-amber-300">{financialText(issue)}</p>)}
          {(r.data.warning || r.data.disclaimer) && <p className="mt-2 text-xs text-slate-400">{r.data.warning ?? r.data.disclaimer}</p>}
        </details>
      </article>)}
      <details><summary className="cursor-pointer">{english ? "Tool execution trace" : "Trace des outils"}</summary>{result.trace.map((t, i) => <p key={i} className="mt-1">{toolLabel(t.tool, english)} · {t.status} · {t.elapsed_ms} ms</p>)}</details>
      <div><h3 className="font-semibold">{english ? "Limitations" : "Limites"}</h3>{english ? <p className="mt-1 text-slate-400">Automated checks are not independent financial or semantic certification. Review the original sources and any incomplete or blocked results.</p> : result.limitations.map((l, i) => <p key={i} className="mt-1 text-slate-400">{l}</p>)}</div>
      {result.conversation_context && <div className="flex flex-wrap gap-2"><p className="w-full text-xs text-slate-400">{english ? "Suggested follow-ups — edit before sending" : "Suggestions de suivi — modifiables avant envoi"}</p>
        {result.conversation_context.years.length === 1 && <button type="button" className={button} onClick={() => setQuestion(`${english ? "And in" : "Et en"} ${result.conversation_context!.years[0] === 2025 ? 2024 : result.conversation_context!.years[0] + 1} ?`)}>{english ? "Other year" : "Autre année"}</button>}
        {result.conversation_context.banks.length === 1 && <button type="button" className={button} onClick={() => setQuestion(`${english ? "Compare with" : "Compare avec"} ${result.conversation_context!.banks[0] === "JPM" ? "BAC" : "JPM"}`)}>{english ? "Compare another bank" : "Comparer une autre banque"}</button>}
      </div>}
      <button type="button" className={button} onClick={async () => { try {
        const paragraphs = result.synthesis?.narrative?.[english ? "en" : "fr"] ?? [];
        const lines = [submittedQuestion, ...paragraphs.flatMap(p => [p.text, ...(p.quote ? [p.quote] : [])]),
          ...result.results.map(r => r.tool === "analyst" ? financialText(r.data.narrative ?? "") : r.data.answer ?? ""),
          ...result.results.flatMap(r => [...(r.data.evidence ?? []), ...(r.data.sources ?? [])].map(s => s.official_url).filter((url): url is string => Boolean(url))),
          ...result.limitations];
        await navigator.clipboard.writeText(lines.join("\n\n")); setCopyStatus(english ? "Copied with available source links." : "Copié avec les liens de sources disponibles.");
      } catch { setCopyStatus(english ? "Copy unavailable in this browser." : "Copie indisponible dans ce navigateur."); } }}>{english ? "Copy answer and sources" : "Copier la réponse et les sources"}</button>
      {copyStatus && <p role="status" className="text-sm text-slate-300">{copyStatus}</p>}
    </div>}
  </section>;
}
