"use client";

import { useEffect, useRef, useState } from "react";
import { financialReason } from "../lib/data-integrity";
import FinancialDownloads from "./financial-downloads";
import AIExecutiveSummary, { SummaryText, type SummaryParagraph } from "./ai-executive-summary";

type Scope = {
  view: "snapshot" | "annual_history" | "quarterly_history" | "advanced" | "coverage" | "regulatory" | "published" | "analyst" | "executive";
  banks: string[];
  metrics?: string[];
  year?: number;
  quarter?: number;
  start_year?: number;
  end_year?: number;
  periods?: string[];
  quarterly?: boolean;
};
type Status = "validated" | "not_validated" | "unavailable" | "insufficient_data";
type Observation = { fact_id: string; text: string; metric: string; sources: { bank: string; accession: string | null; url: string | null }[] };
type Origin = {label: Record<"fr" | "en", string>; authorship: Record<"fr" | "en", string>; refresh_reason?: string};
type Result = {
  status: Status;
  provenance: Origin;
  chart_provenance: Record<string, Origin>;
  peer_context: {text:string}[];
  series_context: Record<string, {text:string}[]>;
  origin: "groq" | "ollama" | "deterministic" | "none";
  model: string;
  reason: string | null;
  insights: Observation[];
  narrative: SummaryParagraph[];
  chart_narratives: Record<string, SummaryParagraph[]>;
  chart_defaults: Record<string, Observation[]>;
  limits: string[];
  quality: { available?: number; missing?: number; comparisons_restricted?: boolean };
  hypotheses: string[];
  validation: { corrected?: boolean };
};

const STATUS: Record<Status, [string, string]> = {
  validated: ["IA validée", "Validated AI"],
  not_validated: ["IA non validée", "AI validation failed"],
  unavailable: ["IA indisponible", "AI unavailable"],
  insufficient_data: ["Données insuffisantes", "Insufficient data"],
};
const REASONS: Record<string, [string, string]> = {
  validation_failed: ["Le contrôle automatique a rejeté la réponse après correction.", "The automatic check rejected the response after repair."],
  groq_not_configured: ["Groq n’est pas configuré sur le serveur.", "Groq is not configured on the server."],
  groq_rate_limit: ["Le quota Groq est temporairement atteint.", "The Groq quota has been reached."],
  groq_timeout: ["Groq a dépassé le délai de réponse.", "Groq did not respond in time."],
  groq_network: ["La connexion à Groq a échoué.", "The connection to Groq failed."],
  groq_authentication: ["Groq a refusé l’accès.", "Groq denied access."],
  groq_request_invalid: ["Groq a refusé le format de la requête.", "Groq rejected the request format."],
  groq_request_size: ["La requête dépasse la capacité acceptée par Groq.", "The request exceeds Groq’s accepted size."],
  groq_model_unavailable: ["Le modèle Groq configuré est indisponible.", "The configured Groq model is unavailable."],
  groq_unavailable: ["Le service Groq est temporairement indisponible.", "The Groq service is temporarily unavailable."],
  data_unavailable: ["La collecte des données financières a échoué.", "The financial data could not be loaded."],
  insufficient_data: ["Aucune valeur exploitable pour ces filtres.", "No usable values for these filters."],
  no_verified_sources: ["Les valeurs disponibles ne sont pas liées à une source officielle.", "The available values have no official source link."],
};

function Evidence({ items, english }: { items: Observation[]; english: boolean }) {
  if (!items.length) return null;
  const sources = [...new Map(items.flatMap(item => item.sources).filter(source => source.url)
    .map(source => [source.url, source])).values()].filter(source => !source.url?.endsWith("/") ||
      !items.some(item => item.sources.some(other => other.bank === source.bank && other.accession === source.accession &&
        other.url !== source.url && other.url?.startsWith(source.url ?? ""))));
  return <details className="mt-3 border-t border-white/10 pt-3 text-xs">
    <summary className="cursor-pointer font-medium text-cyan-200">{english ? "Figures and sources" : "Observations chiffrées et sources"}</summary>
    <ul className="mt-3 list-disc space-y-2 pl-4">
      {items.map(item => <li key={item.fact_id}>{item.text}
        {item.sources.length > 0 && <span className="ml-1 text-slate-400">({[...new Set(item.sources.map(source => source.accession ?? source.bank))].join(" · ")})</span>}
      </li>)}
    </ul>
    {sources.length > 0 && <div className="mt-3 flex flex-wrap gap-x-3 gap-y-1 text-cyan-200">
      {sources.map(source => <a key={source.url} href={source.url ?? undefined} target="_blank" rel="noreferrer" className="underline">
        {source.bank} · {source.accession ?? (source.url?.startsWith("https://investor.bankofamerica.com/")
          ? (english ? "Bank publication" : "Publication de la banque") : "SEC")}
      </a>)}
    </div>}
  </details>;
}

function InsightsPanel({ apiBaseUrl, body, dataBody, english, executive, chartMetric, manual }: {
  apiBaseUrl: string; body: string; dataBody: string; english: boolean; executive: boolean; chartMetric?: string; manual: boolean;
}) {
  const section = useRef<HTMLElement>(null);
  const [visible, setVisible] = useState(false);
  const [generation, setGeneration] = useState(0);
  const [finished, setFinished] = useState<{ generation: number; result: Result | null; previous?: Result } | null>(null);
  const completed = finished?.generation === generation ? finished : null;
  const result = completed?.result;
  const displayed = completed?.previous ?? result;
  const lang = english ? 1 : 0;

  useEffect(() => {
    if (manual) return;
    const target = section.current;
    if (!target) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        setVisible(true);
        observer.disconnect();
      }
    }, { rootMargin: "160px 0px" });
    observer.observe(target);
    return () => observer.disconnect();
  }, [manual]);

  useEffect(() => {
    if (!visible) return;
    const controller = new AbortController();
    let deadline: number | undefined;
    async function analyze() {
      deadline = window.setTimeout(() => {
        setFinished({ generation, result: null });
        controller.abort();
      }, 100000);
      try {
        const response = await fetch(apiBaseUrl.replace(/\/$/, "") + "/api/insights/financial", {
          method: "POST", headers: { "Content-Type": "application/json" }, signal: controller.signal,
          body: JSON.stringify({ ...JSON.parse(dataBody), regenerate: generation > 0 }),
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json() as Result;
        if (!controller.signal.aborted) setFinished(last => ({
          generation, result: data,
          previous: data.status === "validated" ? undefined :
            last?.result?.status === "validated" ? last.result : last?.previous,
        }));
      } catch {
        if (!controller.signal.aborted) setFinished({ generation, result: null });
      } finally {
        window.clearTimeout(deadline);
      }
    }
    const debounce = window.setTimeout(() => void analyze(), generation ? 0 : 350);
    return () => {
      window.clearTimeout(debounce);
      window.clearTimeout(deadline);
      controller.abort();
    };
  }, [apiBaseUrl, dataBody, generation, visible]);

  const actions = <div className="flex flex-wrap items-start gap-2">
        <button type="button" disabled={visible && !completed}
          onClick={() => { if (visible) setGeneration(value => value + 1); else setVisible(true); }}
          className="rounded-lg border border-cyan-400/30 px-3 py-1.5 text-xs text-cyan-100 hover:bg-cyan-400/10 disabled:opacity-50">
          {visible ? (english ? "Regenerate" : "Régénérer") : (english ? "Analyze" : "Analyser")}
        </button>
        <FinancialDownloads key={body} apiBaseUrl={apiBaseUrl} body={body} summaryBody={executive ? dataBody : undefined} english={english} />
      </div>;
  const chartItems = chartMetric && displayed ? displayed.chart_defaults?.[chartMetric] ?? [] : [];
  const chart = chartMetric && displayed ? displayed.chart_narratives?.[chartMetric] ?? [] : [];
  const locale = english ? "en" : "fr";
  const chartOrigin = chartMetric && displayed?.chart_provenance[chartMetric];
  const summary = <>
    <div role="status" className="mt-2 text-xs">
      {visible && !completed && <p className="flex items-center gap-2 text-slate-300"><span aria-hidden="true" className="size-2 animate-pulse rounded-full bg-cyan-300" />{english ? "Analyzing the selected data…" : "Analyse des données sélectionnées…"}</p>}
      {completed && !result && <p className="text-amber-200">{english ? "AI unavailable. The insights service could not be reached." : "IA indisponible. Impossible de joindre le service d’analyse."}</p>}
      {result && <p className={result.status === "validated" ? "text-emerald-300" : "text-amber-200"}>
        {result.status === "validated" ? result.provenance.label[english ? "en" : "fr"] : STATUS[result.status][lang]}
        {result.origin === "groq" && ` · ${english ? "Groq selection model" : "Modèle de sélection Groq"} (${result.model})`}
        {result.origin === "ollama" && ` · ${result.model}`}
        {result.validation.corrected && (english ? " · Automatically corrected" : " · Corrigée automatiquement")}
        {result.provenance.refresh_reason && REASONS[result.provenance.refresh_reason]?.[lang]}
        {result.reason && REASONS[result.reason] && ` · ${REASONS[result.reason][lang]}`}
      </p>}
    </div>
    {completed?.previous && <p className="text-xs text-emerald-200">{completed.previous.provenance.authorship[locale]} · {english ? "Previously validated result retained in this page." : "Résultat validé précédemment et conservé dans cette page."}</p>}
    {displayed?.origin === "deterministic" && <p className="mt-3 text-xs text-slate-300">{displayed.provenance.label[english ? "en" : "fr"]}</p>}
    {!!displayed?.narrative?.length && <div className="mt-3" data-testid="financial-narrative">
      <SummaryText paragraphs={displayed.narrative} english={english} />
    </div>}
    {displayed?.peer_context.map(row => <p key={row.text} className="text-sm text-slate-300">{row.text}</p>)}
    {executive && displayed?.origin === "groq" && Object.keys(displayed.chart_defaults ?? {}).length > 0 && <p className="text-xs text-slate-400">{english ? "Charts with validated Groq fact selection" : "Graphiques avec sélection de faits validée"} · {Object.keys(displayed.chart_narratives ?? {}).length}/{Object.keys(displayed.chart_defaults).length}</p>}
    {displayed && <Evidence items={displayed.insights} english={english} />}
    {!!displayed?.hypotheses.length && <div className="mt-3 text-xs text-slate-300">
      <p className="font-semibold">{english ? "Hypotheses to verify" : "Hypothèses à vérifier"}</p>
      {displayed.hypotheses.map(item => <p key={item}>{item}</p>)}
    </div>}
    {result && (Boolean(result.quality.missing) || result.quality.comparisons_restricted || result.limits.length > 0) &&
      <details className="mt-3 text-xs text-amber-100">
        <summary className="cursor-pointer">{english ? "Data quality and limitations" : "Qualité et limites des données"}</summary>
        {Boolean(result.quality.missing) && <p className="mt-2">{result.quality.missing} {english ? "unavailable value(s)" : "valeur(s) indisponible(s)"}</p>}
        {result.quality.comparisons_restricted && <p className="mt-2">{english ? "Some comparisons are restricted by the available evidence." : "Les preuves disponibles limitent certaines comparaisons."}</p>}
        {!!result.limits.length && <ul className="mt-2 list-disc space-y-1 pl-4">
          {[...new Set(result.limits.map(limit => financialReason(limit, english) || limit))].map(limit => <li key={limit}>{limit}</li>)}
        </ul>}
      </details>}
  </>;
  return <section ref={section} aria-label="AI Financial Insights" aria-busy={visible && !completed}
    className={executive ? "mt-4 space-y-3 text-sm text-slate-200" : "mt-4 rounded-xl border border-cyan-400/20 bg-cyan-400/[0.04] p-4 text-sm text-slate-200"}>
    {executive ? <>
      {(chart.length > 0 || chartItems.length > 0) && <div className="space-y-2 rounded-xl border border-cyan-400/20 bg-cyan-400/[0.04] p-4">
        <h4 className="font-semibold text-cyan-100">{english ? "Chart interpretation" : "Interprétation du graphique"}</h4>
        {chart.length > 0 ? <SummaryText paragraphs={chart} english={english} /> : <p className="leading-relaxed">{chartItems.map(item => item.text).join(" ")}</p>}
        <p className="text-xs text-slate-400">{chartOrigin && (completed?.previous ? chartOrigin.authorship[locale] : chartOrigin.label[locale])}</p>
        {chartMetric && displayed?.series_context[chartMetric]?.map(row => <p key={row.text} className="text-xs leading-relaxed text-slate-300">{row.text}</p>)}
        <Evidence items={chart.length ? displayed?.insights.filter(item => chart.some(p => p.fact_ids.includes(item.fact_id))) ?? [] : chartItems} english={english} />
      </div>}
      {chartMetric && displayed && !chartItems.length && !chart.length && <p className="text-sm text-amber-200">{english ? "No sourced interpretation is available for this chart." : "Aucune interprétation étayée n’est disponible pour ce graphique."}</p>}
      {chartMetric ? <details className="rounded-xl border border-violet-400/25 p-3">
        <summary className="cursor-pointer font-semibold text-violet-200">{english ? "Executive summary across indicators" : "Synthèse exécutive de l’ensemble des indicateurs"}</summary>
        <AIExecutiveSummary english={english} actions={actions}>{summary}</AIExecutiveSummary>
      </details> : <AIExecutiveSummary english={english} actions={actions}>{summary}</AIExecutiveSummary>}
    </> : <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="font-semibold text-cyan-100"><span aria-hidden="true">✦ </span>{english ? "AI Financial Insights" : "Analyse financière assistée"}</h4>{actions}
      </div>
      {summary}
    </>}
  </section>;
}

export default function AIFinancialInsights({ apiBaseUrl, scope, english = false, executive = false, chartMetric, manual = false }: {
  apiBaseUrl: string; scope: Scope; english?: boolean; executive?: boolean; chartMetric?: string; manual?: boolean;
}) {
  const body = JSON.stringify({ ...scope, language: english ? "en" : "fr" });
  const dataBody = executive ? JSON.stringify({ ...scope, view: "executive", metrics: scope.view === "analyst" && !chartMetric ? scope.metrics : undefined,
    quarterly: scope.quarterly || scope.view === "quarterly_history" || !!scope.quarter || scope.periods?.some(period => period.startsWith("Q")) || false,
    language: english ? "en" : "fr" }) : body;
  return <InsightsPanel key={apiBaseUrl + dataBody} apiBaseUrl={apiBaseUrl} body={body} dataBody={dataBody}
    english={english} executive={executive} chartMetric={chartMetric} manual={manual} />;
}
