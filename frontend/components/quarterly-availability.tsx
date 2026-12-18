"use client";
import { useState, type FormEvent } from "react";
import { secFilingUrl } from "../lib/sec-links";
import { DataStatus } from "./data-integrity";
import { methodDetail, valueStatus } from "../lib/data-integrity";

type Source = { form: string; accession_number: string; period_start: string | null; period_end: string };
type Entry = { quarter: number; status: string; fact: null | { billions: number; method: string; concept?: string; sources: Source[] } };
type Result = { bank: string; year: number; metrics: { metric: string; label: string; concept: string; kind: string; quarters: Entry[] }[] };

export default function QuarterlyAvailability({ apiBaseUrl, bank, year, english }: { apiBaseUrl: string; bank: string; year: number; english: boolean }) {
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  async function load(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError(""); setResult(null);
    try {
      const query = new URLSearchParams({ bank, year: String(year) });
      const response = await fetch(apiBaseUrl.replace(/\/$/, "") + "/api/finance/quarterly/availability?" + query);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      setResult(await response.json() as Result);
    } catch (e) { setError(e instanceof Error ? e.message : "Error"); }
    finally { setBusy(false); }
  }
  const data = result?.bank === bank && result.year === year ? result : null;
  return <section className="mt-8 rounded-2xl border border-white/10 bg-[#101a2c] p-5 md:p-8">
    <h3 className="text-xl font-semibold">{english ? "Quarterly coverage by bank" : "Couverture trimestrielle par banque"}</h3>
    <p className="mt-2 text-sm text-slate-300">{english ? "Coverage is shown separately for each bank and period. Open an amount to see its method and SEC filings." : "La couverture est indiquée par banque et par période. Ouvrez un montant pour consulter sa méthode et les dépôts SEC."}</p>
    <form onSubmit={load} className="mt-4"><button disabled={busy} className="rounded-lg border border-cyan-400/30 px-4 py-2 text-cyan-200 disabled:opacity-50">{busy ? (english ? "Loading…" : "Chargement…") : `${english ? "Show coverage" : "Afficher la couverture"} · ${bank} ${year}`}</button></form>
    {error && <p role="alert" className="mt-3 text-amber-200">{error}</p>}
    {data && <div className="mt-4 min-w-0 max-w-full overflow-x-auto rounded-lg border border-white/10"><table className="w-full min-w-[720px] table-fixed text-left text-sm">
      <caption className="border-b border-white/10 px-3 py-2 text-left text-xs text-slate-300">{english ? "Amounts in USD billions" : "Montants en milliards USD"}</caption>
      <thead className="bg-white/5 text-slate-200"><tr><th scope="col" className="w-[28%] px-3 py-2">{english ? "Metric / configured concept" : "Indicateur / concept configuré"}</th>{[1, 2, 3, 4].map(q => <th scope="col" className="w-[18%] px-3 py-2" key={q}>Q{q}</th>)}</tr></thead>
      <tbody>{data.metrics.map(row => <tr key={row.metric} className="border-t border-white/10 align-top even:bg-white/[0.025]">
        <th scope="row" className="px-3 py-3 font-medium">{row.label}<span className="block break-words text-xs font-normal text-slate-400">{row.concept} · {row.kind === "instant" ? (english ? "balance" : "solde") : (english ? "flow" : "flux")}</span></th>
        {row.quarters.map(entry => {
          const fact = entry.fact;
          const status = valueStatus({ hasValue: !!fact, hasSecSource: !!fact?.sources.length, method: fact?.method, quality: entry.status });
          return <td key={entry.quarter} className="px-3 py-3">{fact ? <>
            <details className="mb-1">
              <summary className="cursor-pointer font-medium tabular-nums text-cyan-200">{fact.billions.toLocaleString(english ? "en-US" : "fr-FR")}</summary>
              <p className="mt-1 text-xs text-slate-300">{methodDetail(fact.method, english)} {fact.concept}</p>
              {fact.sources.map((source, index) => {
                const url = secFilingUrl(bank, source.accession_number);
                return <p className="mt-1 break-words text-xs" key={index}>{source.form} {source.period_start ? `${source.period_start} – ` : ""}{source.period_end}{" "}{url ? <a href={url} target="_blank" rel="noreferrer" className="text-cyan-200 underline">{source.accession_number}</a> : source.accession_number}</p>;
              })}
            </details>
            <DataStatus statuses={status} english={english} />
          </> : <DataStatus statuses={status} english={english} compact detail={english ? `No usable fact for the configured concept ${row.concept} in ${bank} Q${entry.quarter} ${year}.` : `Aucun fait exploitable pour le concept configuré ${row.concept} chez ${bank}, Q${entry.quarter} ${year}.`} />}</td>;
        })}
      </tr>)}</tbody>
    </table></div>}
  </section>;
}
