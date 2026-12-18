"use client";
import { bankColor } from "../lib/bank-color";
import { formatBillions } from "../lib/financial-display";
import { useState, type FormEvent } from "react";
import type { EChartsOption } from "echarts";
import ResponsiveChart from "./responsive-chart";
import AIFinancialInsights from "./ai-financial-insights";
import { secFilingUrl } from "../lib/sec-links";
import { DataStatus } from "./data-integrity";
import { financialReason, methodDetail, statusLabel, valueStatus } from "../lib/data-integrity";

type Fact = { billions: number; method: string; concept?: string; quality_status: string; period_start: string | null; period_end: string; warning?: string | null; sources: { form: string; accession_number: string; filed: string; period_start?: string | null; period_end: string }[] };
type Change = { status: string; difference_billions?: number; percent?: number | null; reason?: string };
type Point = { year: number; quarter: number; bank_a: Fact | null; bank_b: Fact | null; bank_a_qoq: Change; bank_a_yoy: Change; bank_b_qoq: Change; bank_b_yoy: Change };
type Result = { label: string; concept: string; warning: string; points: Point[] };

function ChangeCell({ change, english }: { change: Change; english: boolean }) {
  const available = change.status !== "unavailable" && change.difference_billions != null;
  return <td className="px-3 py-2">
    {available && <p className="tabular-nums text-slate-100">{formatBillions(change.difference_billions!, english)}{change.percent != null && ` · ${change.percent.toLocaleString(english ? "en-US" : "fr-FR", {maximumFractionDigits: 2})} %`}</p>}
    <DataStatus statuses={available ? ["calculated", "review"] : ["review"]} english={english} detail={financialReason(change.reason, english)} compact />
  </td>;
}
export default function QuarterlyHistory({ apiBaseUrl, bankA, bankB, metric, english = false }: { apiBaseUrl: string; bankA: string; bankB: string; metric: string; english?: boolean }) {
  const [start, setStart] = useState("2024"), [end, setEnd] = useState("2025");
  const [result, setResult] = useState<{ key: string; data: Result } | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const key = [bankA, bankB, metric, start, end].join("/");
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(""); setResult(null);
    try {
      const query = new URLSearchParams({ bank_a: bankA, bank_b: bankB, metric, start_year: start, end_year: end });
      const response = await fetch(apiBaseUrl.replace(/\/$/, "") + "/api/finance/quarterly/history?" + query);
      if (!response.ok) { const body = await response.json().catch(() => null); throw new Error(body?.detail ?? `HTTP ${response.status}`); }
      setResult({ key, data: await response.json() as Result });
    } catch (e) { setError(e instanceof Error ? e.message : english ? "History unavailable" : "Historique indisponible"); }
    finally { setBusy(false); }
  }
  const data = result?.key === key ? result.data : null;
  const incompatibleConcepts = data?.points.some(p => p.bank_a && p.bank_b && p.bank_a.concept !== p.bank_b.concept) ?? false;
  const option: EChartsOption = { tooltip: { trigger: "axis", valueFormatter: v => v == null || v === "-" ? statusLabel("unidentified", english) : formatBillions(Number(v), english) }, color: [bankColor(bankA), bankColor(bankB)],
    legend: { data: [bankA, bankB], textStyle: { color: "#cbd5e1" } },
    grid: { left: 55, right: 20, top: 45, bottom: 55 },
    xAxis: { type: "category", data: data?.points.map(p => `Q${p.quarter} ${p.year}`) ?? [], axisLabel: { color: "#cbd5e1", rotate: 35 } },
    yAxis: { type: "value", name: english ? "bn USD" : "Md$", axisLabel: { color: "#cbd5e1" } },
    series: [ { name: bankA, type: "line", data: data?.points.map(p => p.bank_a?.billions ?? null), connectNulls: false },
              { name: bankB, type: "line", data: data?.points.map(p => p.bank_b?.billions ?? null), connectNulls: false } ] };
  return <section className="mt-8 rounded-2xl border border-white/10 bg-[#101a2c] p-5 md:p-8">
    <h3 className="text-xl font-semibold">{english ? "Quarterly history" : "Historique trimestriel"} · {bankA} / {bankB}</h3>
    <p className="mt-2 text-sm text-slate-300">{english ? "Check the accounting versions before interpreting quarterly and year-over-year changes." : "Vérifiez les versions comptables avant d’interpréter les variations trimestrielles et annuelles."}</p>
    <form onSubmit={submit} className="mt-4 flex flex-wrap items-end gap-3">
      <label>{english ? "From" : "De"} <select disabled={busy} className="rounded border border-slate-600 bg-[#0d1424] p-2" value={start} onChange={e => setStart(e.target.value)}>{[2020,2021,2022,2023,2024,2025].map(y => <option key={y}>{y}</option>)}</select></label>
      <label>{english ? "To" : "À"} <select disabled={busy} className="rounded border border-slate-600 bg-[#0d1424] p-2" value={end} onChange={e => setEnd(e.target.value)}>{[2020,2021,2022,2023,2024,2025].map(y => <option key={y}>{y}</option>)}</select></label>
      <button disabled={busy || Number(start) > Number(end)} className="rounded-lg border border-cyan-400/30 px-4 py-2 text-cyan-200 disabled:opacity-50">{busy ? (english ? "Loading…" : "Chargement…") : (english ? "Load history" : "Charger l’historique")}</button>
    </form>
    {error && <p role="alert" className="mt-3 text-amber-200">{error}</p>}
    {data && <div className="mt-4 space-y-3"><p className="text-sm text-amber-200">{financialReason(data.warning, english)}</p><p className="text-xs text-slate-400">{data.label} · {english ? "Configured concept" : "Concept configuré"} · us-gaap:{data.concept}</p>
      {incompatibleConcepts ? <DataStatus statuses={["notComparable"]} english={english} detail={english ? "The banks use different concepts. See the individual values and sources." : "Les banques utilisent des concepts différents. Consultez les valeurs individuelles et leurs sources."} /> : <ResponsiveChart option={option} style={{ height: 320 }} />}
      <AIFinancialInsights apiBaseUrl={apiBaseUrl} english={english} executive chartMetric={metric} scope={{
        view: "quarterly_history", banks: [bankA, bankB], metrics: [metric], start_year: Number(start), end_year: Number(end),
      }} />
      <div className="overflow-x-auto rounded-lg border border-white/10"><table className="w-full min-w-[560px] text-left text-sm">
        <thead className="bg-white/5"><tr>{(english ? ["Period", "Bank", "Value and status", "QoQ", "YoY"] : ["Période", "Banque", "Valeur et statut", "QoQ", "YoY"]).map(label => <th scope="col" key={label} className="px-3 py-2">{label}</th>)}</tr></thead>
        <tbody>{data.points.flatMap(p => ([['a', bankA], ['b', bankB]] as const).map(([side, bank]) => {
          const fact = side === "a" ? p.bank_a : p.bank_b;
          const qoq = side === "a" ? p.bank_a_qoq : p.bank_b_qoq;
          const yoy = side === "a" ? p.bank_a_yoy : p.bank_b_yoy;
          const statuses = valueStatus({ hasValue: !!fact, hasSecSource: !!fact?.sources.length, method: fact?.method, quality: fact?.quality_status });
          return <tr key={`${bank}-${p.year}-${p.quarter}`} className="border-t border-white/10 align-top even:bg-white/[0.025]">
            <th scope="row" className="px-3 py-2 font-medium">Q{p.quarter} {p.year}</th><td className="px-3 py-2">{bank}</td>
            <td className="px-3 py-2 space-y-1">
              {fact && <details><summary className="cursor-pointer tabular-nums text-cyan-200">{formatBillions(fact.billions, english)}</summary>
                <p className="mt-1 text-xs text-slate-300">{methodDetail(fact.method, english)} {fact.concept}</p>
                {fact.sources.map((source, index) => {
                  const url = secFilingUrl(bank, source.accession_number);
                  return <p className="mt-1 text-xs" key={index}>{source.form} · {source.period_start ? `${source.period_start} – ` : ""}{source.period_end} · {url ? <a className="underline text-cyan-200" href={url} target="_blank" rel="noreferrer">{source.accession_number}</a> : source.accession_number}{source.filed && ` · ${english ? "filed" : "déposé le"} ${source.filed}`}</p>;
                })}
                {fact.warning && <p className="mt-1 text-xs text-slate-300">{financialReason(fact.warning, english)}</p>}
              </details>}
              <DataStatus statuses={statuses} english={english} />
            </td>
            <ChangeCell change={qoq} english={english} /><ChangeCell change={yoy} english={english} />
          </tr>;
        }))}</tbody>
      </table></div>
    </div>}
  </section>;
}
