"use client";
import { useState } from "react";
import AIFinancialInsights from "./ai-financial-insights";
import { DataStatus } from "./data-integrity";
import { valueStatus } from "../lib/data-integrity";

type Ratio = { metric: string; label: string; value: string; unit: string; period: string; method: string; quality_status: string; comparison_allowed: boolean; warning: string; definition: string; annualization: string; source: { official_url: string; accession_number: string } };
type Result = { bank: string; year: number; quarter: number; ratios: Ratio[] };

export default function QuarterlyPublishedRatios({ apiBaseUrl, banks, year, quarter, english }: { apiBaseUrl: string; banks: string[]; year: number; quarter: number; english: boolean }) {
  const [result, setResult] = useState<Result[] | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  async function load() {
    setBusy(true); setError(""); setResult(null);
    try {
      const values = await Promise.all(banks.map(async bank => {
        const query = new URLSearchParams({ bank, year: String(year), quarter: String(quarter) });
        const response = await fetch(apiBaseUrl.replace(/\/$/, "") + "/api/finance/quarterly/published-ratios?" + query);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return await response.json() as Result;
      }));
      setResult(values);
    } catch (e) { setError(e instanceof Error ? e.message : "Error"); }
    finally { setBusy(false); }
  }
  const current = result?.every((r, i) => r.bank === banks[i] && r.year === year && r.quarter === quarter) ? result : null;
  return <section className="mt-8 rounded-2xl border border-white/10 bg-[#101a2c] p-5 md:p-8">
    <h3 className="text-xl font-semibold">{english ? "Documented published ratios" : "Ratios publiés documentés"}</h3>
    <p className="mt-2 text-sm text-slate-300">{english ? "Individual values only. Missing entries have not been validated; comparison requires evidence of compatible methods." : "Valeurs individuelles uniquement. Les absences n’ont pas été validées ; la comparaison exige des méthodes compatibles démontrées."}</p>
    <button type="button" onClick={load} disabled={busy} className="mt-4 rounded-lg border border-cyan-400/30 px-4 py-2 text-cyan-200 disabled:opacity-50">{busy ? (english ? "Loading…" : "Chargement…") : (english ? "Check published ratios" : "Consulter les ratios publiés")}</button>
    {error && <p role="alert" className="mt-3 text-amber-200">{error}</p>}
    {current && <div className="mt-4 grid gap-3 md:grid-cols-2">{current.map(item => <div key={item.bank} className="rounded-xl border border-white/10 p-4">
      <h4 className="font-semibold">{item.bank} · Q{quarter} {year}</h4>
      {item.ratios.length ? item.ratios.map(r => <div key={r.metric} className="mt-2 space-y-2 text-sm">
        <p>{r.label} · <strong className="tabular-nums">{r.value} {r.unit}</strong></p>
        <DataStatus statuses={valueStatus({ hasValue: true, hasSecSource: !!r.source.accession_number, method: r.method === "published" ? "reported" : r.method, quality: r.quality_status })} english={english} />
        <p className="text-amber-200">{english ? "Based on annualized amounts. Review the precise denominator." : `${r.annualization} ${r.definition}`} {!r.comparison_allowed && (english ? "Comparison blocked." : "Comparaison bloquée.")}</p>
        <a href={r.source.official_url} target="_blank" rel="noreferrer" className="text-cyan-200 underline">SEC 10-Q · {r.source.accession_number}</a>
      </div>) : <div className="mt-2"><DataStatus statuses={["unidentified"]} english={english} detail={english ? "The reference set has no validated ratio for this period." : "Le référentiel ne contient pas de ratio validé pour cette période."} /></div>}
    </div>)}</div>}
    {current && <AIFinancialInsights apiBaseUrl={apiBaseUrl} english={english} scope={{ view: "published", banks, year, quarter }} />}
  </section>;
}
