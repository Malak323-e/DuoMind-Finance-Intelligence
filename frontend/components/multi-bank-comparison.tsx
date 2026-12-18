"use client";
import { useState, type FormEvent } from "react";
import type { EChartsOption } from "echarts";
import { bankColor, metricLabel, metricNote } from "../lib/answer-language";
import ResponsiveChart from "./responsive-chart";
import AIFinancialInsights from "./ai-financial-insights";
import { AnalystValue, DataStatus, type AnalystCell } from "./data-integrity";
import { comparisonStatus, financialReason, financialText } from "../lib/data-integrity";

type Cell = AnalystCell & { ticker: string; period: string };
type Comparison = {
  status: string; narrative: string; issues: string[];
  results: { label: string; note?: string; cells: Cell[] }[];
  comparability: { metric: string; allowed: boolean; reason: string; target: string }[];
  charts: { id: string; title: string; unit: string; type: "bar" | "line"; categories: string[]; series: { name: string; data: (number | null)[] }[] }[];
  evidence: { id: string; ticker: string; period: string; metric_label: string; official_url?: string; quality_status?: string }[];
};
const METRICS = [["net income", "Résultat net", "Net income"], ["total assets", "Total des actifs", "Total assets"],
  ["total revenue", "Revenus", "Revenue"], ["ROE", "ROE", "ROE"], ["ROA", "ROA", "ROA"],
  ["NIM", "NIM", "NIM"], ["CET1", "CET1", "CET1"]] as const;
const METRIC_IDS: Record<string, string> = { "net income": "net_income", "total assets": "total_assets", "total revenue": "total_revenue", ROE: "roe", ROA: "roa", NIM: "nim", CET1: "cet1" };

export default function MultiBankComparison({ apiBaseUrl, english = false }: { apiBaseUrl: string; english?: boolean }) {
  const [banks, setBanks] = useState(["JPM", "BAC"]);
  const [metric, setMetric] = useState("net income");
  const [year, setYear] = useState("2025");
  const [data, setData] = useState<Comparison | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault(); if (banks.length < 2 || banks.length > 6) return;
    setBusy(true); setError(""); setData(null);
    try {
      const response = await fetch(apiBaseUrl.replace(/\/$/, "") + "/api/analyst/ask", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: `Compare ${metric} de ${banks.join(" et ")} en ${year}`, include_research: false }),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      setData(await response.json() as Comparison);
    } catch (e) { setError(e instanceof Error ? e.message : "Comparaison indisponible"); }
    finally { setBusy(false); }
  }
  return <details className="mt-8 rounded-2xl border border-cyan-400/20 bg-[#101a2c] p-5">
    <summary className="cursor-pointer text-lg font-semibold">{english ? "Compare two to six banks" : "Comparer deux à six banques"}</summary>
    <p className="mt-2 text-sm text-slate-300">{english
      ? "Select an annual metric. NIM and CET1 comparisons require evidence of compatible methods."
      : "Sélectionnez un indicateur annuel. Les comparaisons NIM et CET1 restent soumises aux preuves méthodologiques."}</p>
    <form onSubmit={submit} className="mt-4 space-y-3">
      <fieldset disabled={busy}><legend className="text-sm">{english ? "Banks (2 to 6)" : "Banques (2 à 6)"}</legend><div className="mt-2 flex flex-wrap gap-3">{["JPM", "BAC", "WFC", "C", "GS", "MS"].map(bank => <label key={bank} className="text-sm"><input type="checkbox" checked={banks.includes(bank)} onChange={e => { setBanks(current => e.target.checked ? [...current, bank] : current.filter(x => x !== bank)); setData(null); }} /> {bank}</label>)}</div></fieldset>
      <div className="flex flex-wrap gap-3 text-sm"><label>{english ? "Metric" : "Indicateur"} <select disabled={busy} className="rounded border border-slate-600 bg-[#0d1424] p-2" value={metric} onChange={e => { setMetric(e.target.value); setData(null); }}>{METRICS.map(([value, fr, en]) => <option key={value} value={value}>{english ? en : fr}</option>)}</select></label><label>{english ? "Year" : "Année"} <select disabled={busy} className="rounded border border-slate-600 bg-[#0d1424] p-2" value={year} onChange={e => { setYear(e.target.value); setData(null); }}>{[2025, 2024, 2023, 2022, 2021, 2020].map(y => <option key={y}>{y}</option>)}</select></label></div>
      {banks.length < 2 && <p className="text-sm text-amber-200">{english ? "Select at least two banks." : "Sélectionnez au moins deux banques."}</p>}
      <button disabled={busy || banks.length < 2} className="rounded-lg border border-cyan-400/30 bg-cyan-400/10 px-4 py-2 text-cyan-200 disabled:opacity-50">
        {busy ? (english ? "Comparing…" : "Comparaison…") : (english ? "Compare selection" : "Comparer la sélection")}
      </button>
    </form>
    {error && <p role="alert" className="mt-3 text-rose-300">{error}</p>}
    {data && <div className="mt-4 space-y-3 text-sm">
      {!english && <p className="whitespace-pre-wrap">{financialText(data.narrative).replaceAll("**", "")}</p>}
      {data.comparability.filter(d => !d.allowed).map((d, i) => <div key={i}><p>{d.metric.toUpperCase()} · {d.target} · {english ? "Comparison blocked" : "Comparaison bloquée"}</p><DataStatus statuses={[comparisonStatus(d.reason)]} english={english} detail={financialReason(d.reason, english)} /></div>)}
      <div className="overflow-x-auto"><table className="w-full text-left"><thead><tr>{(english ? ["Metric", "Bank", "Period", "Value and status", "Evidence"] : ["Indicateur", "Banque", "Période", "Valeur et statut", "Preuve"]).map(label => <th key={label} scope="col" className="py-2 pr-3">{label}</th>)}</tr></thead><tbody>{data.results.flatMap(block => block.cells.map((c, i) => <tr key={block.label+c.ticker+c.period+i} className="border-t border-white/10 align-top"><td className="py-3 pr-3">{metricLabel(block.label, english)}</td><td className="py-3 pr-2">{c.ticker}</td><td className="py-3 pr-2">{c.period}</td><td className="py-3 pr-2"><AnalystValue cell={c} english={english} /></td><td className="py-3">{c.evidence?.map(id => `[${id}]`).join(" ")}</td></tr>))}</tbody></table></div>
      {data.results.filter(r => r.note).map((r, i) => <p key={i} className="text-amber-200">{metricNote(r.note!, english)}</p>)}
      {data.charts.map(chart => {
        const option: EChartsOption = { tooltip: { trigger: "axis" }, xAxis: { type: "category", data: chart.categories, axisLabel: { color: "#cbd5e1" } }, yAxis: { type: "value", name: chart.unit, axisLabel: { color: "#cbd5e1" } }, series: chart.series.map(s => ({ name: s.name, type: chart.type, data: s.data.map((value, i) => ({ value, itemStyle: { color: bankColor(chart.categories[i]) ?? bankColor(s.name) ?? "#22d3ee" } })) })) };
        return <div key={chart.id}><p>{chart.title}</p><ResponsiveChart option={option} style={{ height: 280 }} /></div>;
      })}
      <AIFinancialInsights apiBaseUrl={apiBaseUrl} english={english} executive chartMetric={METRIC_IDS[metric]} scope={{
        view: "analyst", banks, metrics: [METRIC_IDS[metric]], year: Number(year),
      }} />
      {!english && data.issues.map((issue, i) => <p key={i} className="text-amber-200">{financialText(issue)}</p>)}
      <details><summary className="cursor-pointer text-cyan-200">Sources SEC ({data.evidence.length})</summary>{data.evidence.map(e => <p key={e.id} className="mt-2">[{e.id}] {e.ticker} · {e.period} · {e.metric_label} · {e.quality_status ?? "voir méthode"} {e.official_url && <a href={e.official_url} target="_blank" rel="noreferrer" className="underline">Rapport SEC</a>}</p>)}</details>
      <p className="text-xs text-slate-400">Contrôles automatiques, sans certification financière indépendante.</p>
    </div>}
  </details>;
}
