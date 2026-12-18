"use client";

import ReactECharts from "./responsive-chart";
import { useEffect, useState, type FormEvent } from "react";
import AnalystNarrative from "./analyst-narrative";
import AIFinancialInsights from "./ai-financial-insights";
import type { EChartsOption } from "echarts";
import { bankColor, isEnglish, metricLabel } from "../lib/answer-language";
import { AnalystValue, DataStatus, type AnalystCell } from "./data-integrity";
import { comparisonStatus, financialReason, financialText, methodDetail } from "../lib/data-integrity";


type Cell = AnalystCell & {
  metric: string;
  ticker: string;
  period: string;
  status: "ok" | "missing";
  display_exact?: string | null;
};
type ResultBlock = { metric: string; label: string; unit: string; note: string | null; cells: Cell[] };
type Evidence = {
  id: string;
  ticker: string;
  metric_label: string;
  period: string;
  display: string;
  display_exact: string;
  method: string;
  confidence: string;
  concept?: string;
  document?: string;
  doc_type?: string;
  accession_number?: string;
  official_url?: string;
  sha256?: string;
  fact_id?: string;
  excerpt?: string;
  quality_status?: string;
};
type Chart = {
  id: string;
  type: "bar" | "line";
  title: string;
  unit: string;
  categories: string[];
  series: { name: string; data: (number | null)[] }[];
};
type Check = { name: string; passed: boolean | null; detail: string };
type Qualitative = { status: string | null; answer: string | null; sources: { source_id: string; bank: string; year: number; document: string; excerpt: string; official_url?: string | null }[]; warning: string | null } | null;
type AnalystAnswer = {
  status: "ok" | "partial" | "no_data" | "clarification_needed";
  narrative: string;
  plan: { assumptions: string[]; tickers: string[]; metrics: string[]; years: number[]; quarters: [number, number][]; periodicity: string };
  agent_trace: { agent: string; status: string; detail: string }[];
  results: ResultBlock[];
  charts: Chart[];
  evidence: Evidence[];
  issues: string[];
  verification: { passed: boolean | null; checks: Check[] };
  comparability?: { metric: string; kind: string; target: string; allowed: boolean; reason: string; evidence: { ticker: string; period: string; source_document: string; source_sha256: string; source_location: string; evidence_excerpt: string; basis: Record<string, string> }[] }[];
  qualitative: Qualitative;
  disclaimer: string;
};

type Props = { defaultBank: string; defaultYear: number; apiBaseUrl: string };

const EXAMPLES = [
  "Compare JPM et BAC : revenus, résultat net et ROE en 2025",
  "Évolution du coefficient d'exploitation de Goldman Sachs et Morgan Stanley de 2022 à 2025",
  "Quelle banque est la plus rentable en 2025 ?",
  "Compare le CET1 de toutes les banques en 2024",
];
const COLORS = ["#38bdf8", "#f59e0b", "#34d399", "#f472b6", "#a78bfa", "#fb7185"];
const STATUS_LABEL: Record<AnalystAnswer["status"], string> = {
  ok: "Contrôles automatiques réussis",
  partial: "Analyse partielle",
  no_data: "Données indisponibles",
  clarification_needed: "Précision nécessaire",
};

function chartOption(chart: Chart): EChartsOption {
  const axisStyle = { color: "#cbd5e1" };
  return {
    color: COLORS,
    backgroundColor: "transparent",
    title: { text: chart.title, left: 0, textStyle: { color: "#e2e8f0", fontSize: 13 } },
    tooltip: { trigger: "axis", valueFormatter: (v) => `${v ?? "n/d"} ${chart.unit}` },
    legend: chart.series.length > 1 ? { top: 24, textStyle: axisStyle } : undefined,
    grid: { left: 52, right: 16, top: chart.series.length > 1 ? 60 : 44, bottom: 28 },
    xAxis: { type: "category", data: chart.categories, axisLabel: axisStyle },
    yAxis: { type: "value", name: chart.unit, nameTextStyle: axisStyle, axisLabel: axisStyle, splitLine: { lineStyle: { color: "#334155" } } },
    series: chart.series.map((s) => ({
      name: s.name,
      type: chart.type,
      itemStyle: bankColor(s.name) ? { color: bankColor(s.name) } : undefined,
      data: chart.type === "bar" ? s.data.map((value, i) => bankColor(chart.categories[i]) ? { value, itemStyle: { color: bankColor(chart.categories[i]) } } : value) : s.data,
      smooth: false,
      connectNulls: false,
      barMaxWidth: 46,
      label: chart.type === "bar" ? { show: true, position: "top", color: "#e2e8f0", fontSize: 11 } : undefined,
    })),
  };
}

export default function AnalystPanel({ defaultBank, defaultYear, apiBaseUrl }: Props) {
  const base = apiBaseUrl.replace(/\/$/, "");
  const [question, setQuestion] = useState(EXAMPLES[0]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answer, setAnswer] = useState<AnalystAnswer | null>(null);
  const [sources, setSources] = useState("Vérification des sources…");
  const english = isEnglish(question);

  useEffect(() => {
    let canceled = false;
    fetch(`${base}/api/analyst/status`)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((x: { filings: { state: string }[]; quarterly_source: boolean }) => {
        if (canceled) return;
        const ok = x.filings.filter((f) => f.state === "ixbrl").length;
        setSources(`${ok}/${x.filings.length} rapports 10-K reconnus comme iXBRL · 10-Q ${x.quarterly_source ? "source configurée ou cache présent (accès non vérifié)" : "non configurés (SEC_USER_AGENT)"}`);
      })
      .catch(() => !canceled && setSources("Service analyste indisponible (backend arrêté ?)"));
    return () => {
      canceled = true;
    };
  }, [base]);

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if (question.trim().length < 5) return;
    setBusy(true);
    setError(null);
    try {
      const response = await fetch(`${base}/api/analyst/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, bank: defaultBank, year: defaultYear }),
      });
      if (!response.ok) {
        const detail = await response.json().catch(() => null);
        throw new Error(typeof detail?.detail === "string" ? detail.detail : `HTTP ${response.status}`);
      }
      setAnswer((await response.json()) as AnalystAnswer);
    } catch (e) {
      setAnswer(null);
      setError(e instanceof Error ? e.message : "Erreur inconnue");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="DuoMind Analyst" className="space-y-4 rounded-2xl border border-violet-400/20 bg-[#101a2c] p-5 md:p-7">
      <header className="space-y-1">
        <h2 className="text-lg font-semibold">DuoMind Analyst · {english ? "financial analysis and XBRL" : "analyse financière et XBRL"}</h2>
        <p className="text-sm opacity-80">
          {english ? "Ask about one or more banks. Figures come from SEC filings and are calculated in Python; no financial value is generated by a language model." : "Posez une question sur une ou plusieurs banques. Les chiffres viennent des rapports SEC et sont calculés en Python ; aucune valeur n'est produite par un modèle de langage."} {english ? "" : sources}
        </p>
      </header>

      <form onSubmit={submit} className="space-y-3">
        <textarea
          className="w-full border rounded p-2 bg-transparent min-h-20"
          value={question}
          maxLength={1200}
          onChange={(e) => setQuestion(e.target.value)}
          aria-label="Question financière"
        />
        <div className="flex flex-wrap gap-2">
          {EXAMPLES.map((example) => (
            <button
              key={example}
              type="button"
              className="rounded-full border px-3 py-1 text-xs opacity-80 hover:opacity-100"
              onClick={() => setQuestion(example)}
            >
              {example}
            </button>
          ))}
        </div>
        <button
          type="submit"
          disabled={busy || question.trim().length < 5}
          className="rounded-lg px-4 py-2 bg-slate-800 text-white disabled:opacity-50"
        >
          {busy ? (english ? "Analyzing…" : "Analyse en cours…") : (english ? "Analyze" : "Analyser")}
        </button>
      </form>

      {error && <p role="alert" className="text-sm text-red-400">Erreur : {error}</p>}

      {answer && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className={`rounded-full px-3 py-1 border ${answer.status === "ok" ? "border-emerald-400 text-emerald-300" : "border-amber-400 text-amber-300"}`}>
              {english ? ({ ok: "Automated checks passed", partial: "Partial analysis", no_data: "Data unavailable", clarification_needed: "Clarification needed" }[answer.status]) : STATUS_LABEL[answer.status]}
            </span>
            {answer.verification.checks.length > 0 && (
              <span className="opacity-80">
                Audit : {answer.verification.checks.filter((c) => c.passed === true).length}/{answer.verification.checks.filter((c) => c.passed !== null).length} {english ? "checks passed" : "contrôles effectués et réussis"}
              </span>
            )}
          </div>

          {english ? <details><summary className="cursor-pointer">Methodology and notes (French)</summary><AnalystNarrative text={answer.narrative} /></details> : <AnalystNarrative text={answer.narrative} />}

          {!!answer.comparability?.length && (
            <details className="border-t pt-2" open>
              <summary className="cursor-pointer font-medium">{english ? "NIM / CET1 comparability" : "Contrôle de comparabilité NIM / CET1"}</summary>
              {answer.comparability.map((d, i) => (
                <div key={i} className={`mt-2 text-sm ${d.allowed ? "text-slate-200" : "text-amber-300"}`}>
                  <p>{d.metric.toUpperCase()} · {d.target} · {d.allowed ? (english ? "Internal checks allow comparison" : "Comparaison autorisée par contrôle interne") : (english ? "Comparison blocked" : "Comparaison bloquée")}</p>
                  {!d.allowed && <DataStatus statuses={[comparisonStatus(d.reason)]} english={english} detail={financialReason(d.reason, english)} />}
                  {d.allowed && d.evidence.map((e, j) => <p key={j} className="mt-1 text-xs break-words">{e.ticker} · {e.period} · {e.source_document} · {e.source_location} · SHA-256 {e.source_sha256} · {Object.entries(e.basis).map(([k, v]) => `${k}: ${v}`).join("; ")} · {e.evidence_excerpt}</p>)}
                </div>
              ))}
            </details>
          )}

          {!english && answer.status === "no_data" && answer.issues.length > 0 && (
            <ul className="list-disc pl-5 text-sm text-amber-300" aria-label="Raisons des données indisponibles">
              {answer.issues.map((issue, i) => <li key={i}>{financialText(issue)}</li>)}
            </ul>
          )}

          {answer.charts.length > 0 && (
            <div className="grid gap-4 md:grid-cols-2">
              {answer.charts.map((chart) => (
                <div key={chart.id} className="rounded-lg border p-2">
                  <ReactECharts option={chartOption(chart)} style={{ height: 280 }} notMerge />
                  <AIFinancialInsights apiBaseUrl={apiBaseUrl} english={english} scope={{
                    view: "analyst", banks: answer.plan.tickers, metrics: [chart.id.replace(/^(bar|line)_/, "")],
                    periods: answer.plan.periodicity === "quarterly" ? answer.plan.quarters.map(([year, quarter]) => `Q${quarter} ${year}`)
                      : answer.plan.years.map(year => `FY${year}`),
                  }} />
                </div>
              ))}
            </div>
          )}

          {answer.results.length > 0 && (
            <details className="border-t pt-2" open>
              <summary className="cursor-pointer font-medium">{english ? "Values" : "Tableau des valeurs"}</summary>
              <div className="overflow-x-auto mt-2">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left opacity-80">
                      <th className="py-1 pr-3">{english ? "Metric" : "Métrique"}</th><th className="pr-3">{english ? "Bank" : "Banque"}</th><th className="pr-3">{english ? "Period" : "Période"}</th>
                      <th className="pr-3">{english ? "Value" : "Valeur"}</th><th>{english ? "Evidence" : "Preuves"}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {answer.results.flatMap((block) =>
                      block.cells.map((c) => (
                        <tr key={`${c.metric}-${c.ticker}-${c.period}`} className="border-t border-slate-600/40">
                          <td className="py-1 pr-3">{metricLabel(block.label, english)}</td>
                          <td className="pr-3">{c.ticker}</td>
                          <td className="pr-3">{c.period}</td>
                          <td className="py-2 pr-3"><AnalystValue cell={c} english={english} /></td>
                          <td>{(c.evidence ?? []).map((e) => `[${e}]`).join("")}</td>
                        </tr>
                      )),
                    )}
                  </tbody>
                </table>
              </div>
            </details>
          )}

          {answer.evidence.length > 0 && (
            <details className="border-t pt-2">
              <summary className="cursor-pointer font-medium">{english ? "Verifiable sources" : "Sources vérifiables"} ({answer.evidence.length})</summary>
              <div className="mt-2 space-y-2">
                {answer.evidence.map((e) => (
                  <article key={e.id} className="rounded-lg border p-3 text-sm space-y-1">
                    <p><strong>[{e.id}]</strong> {e.ticker} · {e.metric_label} · {e.period} : <strong>{e.display}</strong> ({e.display_exact})</p>
                    <p className="opacity-80">
                      {e.concept ?? "—"} · {e.doc_type ?? "—"} · {e.document ?? "—"}
                      {e.accession_number ? ` · accession ${e.accession_number}` : ""}
                      {e.sha256 ? ` · SHA-256 ${e.sha256.slice(0, 12)}…` : ""}
                      {e.fact_id ? ` · fait ${e.fact_id}` : ""}
                    </p>
                    {methodDetail(e.method, english) && <p>{methodDetail(e.method, english)}</p>}
                    {e.excerpt && <p>{english ? "Methodology" : "Méthodologie"} · {e.excerpt}</p>}
                    {e.official_url && (
                      <a className="underline" href={e.official_url} target="_blank" rel="noreferrer">{english ? "Official SEC filing" : "Document officiel SEC"}</a>
                    )}
                  </article>
                ))}
              </div>
            </details>
          )}

          <details className="border-t pt-2">
            <summary className="cursor-pointer font-medium">{english ? "Audit and agents" : "Audit et agents"}</summary>
            <ul className="mt-2 space-y-1 text-sm">
              {answer.verification.checks.map((c) => (
                <li key={c.name}>{c.passed === null ? "—" : c.passed ? "✅" : "❌"} <strong>{c.name}</strong> — {c.detail}</li>
              ))}
            </ul>
            <ul className="mt-2 space-y-1 text-sm opacity-80">
              {answer.agent_trace.map((a, i) => (
                <li key={`${a.agent}-${i}`}>{a.agent} : {a.status} — {a.detail}</li>
              ))}
            </ul>
          </details>

          {answer.qualitative?.answer && (
            <details className="border-t pt-2">
              <summary className="cursor-pointer font-medium">Contexte documentaire Research · {answer.qualitative.status}</summary>
              <p className="mt-2 text-sm whitespace-pre-wrap">{answer.qualitative.answer}</p>
              {answer.qualitative.warning && <p className="text-xs opacity-70 mt-1">{answer.qualitative.warning}</p>}
              {answer.qualitative.sources.map((source) => (
                <article key={source.source_id} className="mt-2 rounded-lg border p-3 text-xs space-y-1">
                  <p>[SEC:{source.source_id}] {source.bank} FY{source.year} · {source.document}</p>
                  <p className="whitespace-pre-wrap">{source.excerpt}</p>
                  {source.official_url && <a className="underline" href={source.official_url} target="_blank" rel="noreferrer">Document officiel SEC</a>}
                </article>
              ))}
            </details>
          )}

          <p className="text-xs opacity-70">{answer.disclaimer}</p>
        </div>
      )}
    </section>
  );
}
