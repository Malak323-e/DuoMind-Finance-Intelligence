"use client";

import { useEffect, useMemo, useState } from "react";
import { DataStatus } from "./data-integrity";
import AIFinancialInsights from "./ai-financial-insights";
import { financialReason, valueStatus } from "../lib/data-integrity";

type Metric = "NIM" | "CET1";
type Source = {
  document: string | null;
  accession_number: string | null;
  filing_year: number | null;
  table: string | null;
  row: string | null;
  url: string | null;
  sha256: string | null;
};
type Comparison = {
  document: string | null;
  value_pct: number | null;
  filing_year: number | null;
  table: string | null;
} | null;
type Ratio = {
  bank: string;
  year: number;
  metric: Metric;
  value_pct: number | null;
  status: string;
  quality_note: string;
  review_required: boolean;
  integrity_snapshot_ok: boolean | null;
  methodology: string | null;
  source: Source;
  comparison: Comparison;
};
type Coverage = {
  status: string;
  count: number;
  total_perimeter: number;
  counts: Record<string, number>;
  warning: string;
  items: Ratio[];
};

type Props = { bankA: string; bankB: string; year: number; english?: boolean };

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const YEARS = [2020, 2021, 2022, 2023, 2024, 2025];
const BANK_NAMES: Record<string, string> = {
  JPM: "JPMorgan Chase",
  BAC: "Bank of America",
  WFC: "Wells Fargo",
  C: "Citigroup",
  GS: "Goldman Sachs",
  MS: "Morgan Stanley",
};
function percent(v: number, english: boolean) {
  return new Intl.NumberFormat(english ? "en-US" : "fr-FR", {
    minimumFractionDigits: 2, maximumFractionDigits: 2,
  }).format(v) + " %";
}
function ratioStatuses(row?: Ratio) {
  return valueStatus({ hasValue: row?.value_pct != null, method: "reported_table", hasSecSource: !!(row?.source.url || row?.source.sha256),
    reviewRequired: row?.review_required || row?.integrity_snapshot_ok === false, quality: row?.status, code: row?.status });
}

function MetricRow({ value, metric, english }: { value: Ratio; metric: Metric; english: boolean }) {
  const available = value.value_pct !== null;
  return (
    <article className="rounded-xl border border-white/10 bg-[#0b1423] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h5 className="text-sm font-semibold text-slate-100">
          {metric === "NIM" ? (english ? "Net interest margin / yield" : "Marge nette d’intérêt / rendement net") : "CET1"}
        </h5>
      </div>
      {available && <p className="mt-3 text-2xl font-bold tracking-tight tabular-nums text-white">{percent(value.value_pct as number, english)}</p>}
      <div className="mt-2"><DataStatus statuses={ratioStatuses(value)} english={english} detail={financialReason(value.quality_note, english)} compact={available} /></div>
      {available && value.review_required && (
        <p className="mt-2 text-xs text-amber-300">{english ? "This value is provisional and requires review." : "Cette valeur est sous réserve et demande une vérification."}</p>
      )}
      <details className="mt-3 rounded-lg border border-white/10 bg-white/[0.02] px-3 py-2.5">
        <summary className="cursor-pointer text-xs font-medium text-cyan-300">{english ? "Definition, source and quality" : "Définition, source et qualité"}</summary>
        <div className="mt-3 space-y-2 text-xs leading-5 text-slate-400">
          {available && <p>{financialReason(value.quality_note, english)}</p>}
          {value.methodology && <p>Définition / sélection : {value.methodology}</p>}
          {value.source.document && <p>Document SEC : {value.source.document}</p>}
          {value.source.accession_number && <p>Accession : {value.source.accession_number}</p>}
          {value.source.table && <p>Tableau : {value.source.table}{value.source.row && ` · ligne ${value.source.row}`}</p>}
          {value.comparison?.document && <p>{english ? "Comparative filing" : "Comparatif"} · {value.comparison.document}{value.comparison.value_pct !== null ? ` · ${percent(value.comparison.value_pct, english)}` : ""}</p>}
          {value.integrity_snapshot_ok !== null && <p>Intégrité dernier audit : {value.integrity_snapshot_ok ? "cohérente" : "non confirmée"}. Pas un contrôle en temps réel.</p>}
          {value.source.url?.startsWith("https://") && (
            <a href={value.source.url} target="_blank" rel="noopener noreferrer"
              className="inline-block text-cyan-300 underline underline-offset-2">Voir le dépôt officiel</a>
          )}
        </div>
      </details>
    </article>
  );
}

export default function DuomindRatiosPanel({ bankA, bankB, year, english = false }: Props) {
  const [data, setData] = useState<Coverage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API}/api/finance/ratio-coverage`, { signal: controller.signal, cache: "no-store" })
      .then(async res => {
        if (!res.ok) throw new Error(`API des ratios indisponible (${res.status})`);
        const result = (await res.json()) as Coverage;
        if (result.status !== "STAGING_WITH_DOCUMENTED_LIMITS" || result.total_perimeter !== 72 || !Array.isArray(result.items))
          throw new Error("Réponse de couverture inattendue");
        return result;
      })
      .then(result => { if (!controller.signal.aborted) setData(result); })
      .catch(err => { if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Erreur"); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, []);

  const selectedBanks = useMemo(() => [...new Set([bankA, bankB])], [bankA, bankB]);
  const lookup = useMemo(() => {
    const index = new Map<string, Ratio>();
    for (const r of data?.items ?? []) index.set(`${r.bank}/${r.year}/${r.metric}`, r);
    return index;
  }, [data]);
  const current = selectedBanks.flatMap(bank => (["NIM", "CET1"] as Metric[]).map(metric =>
    lookup.get(`${bank}/${year}/${metric}`))).filter((r): r is Ratio => !!r);
  const present = current.filter(r => r.value_pct !== null).length;

  return (
    <section className="mt-8 rounded-2xl border border-white/10 bg-[#101a2c] p-6 md:p-8" aria-label="Comparaison des ratios NIM et CET1">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.19em] text-cyan-400">Banking ratios · couverture SEC</p>
          <h3 className="mt-2 text-xl font-semibold text-white">{english ? "Interest margin and capital ratios" : "Marge d’intérêt et ratios de capital"} · FY {year}</h3>
          <p className="mt-2 text-sm text-slate-400">{english ? "Coverage takes in six banks, 2020–2025." : "Le périmètre couvre six banques de 2020 à 2025."}</p>
        </div>
        {data && <span className="rounded-full border border-white/10 bg-white/5 px-3 py-2 text-xs text-slate-300">
          {present}/{current.length} {english ? "values available for this selection" : "valeurs disponibles pour cette sélection"}
        </span>}
      </header>

      {loading ? <p role="status" className="mt-5 text-sm text-cyan-300">Chargement des ratios…</p>
      : error ? <p role="alert" className="mt-5 rounded-xl border border-amber-400/20 bg-amber-400/10 p-3 text-sm text-amber-300">{error}. Les anciens calculs financiers restent disponibles.</p>
      : data && <>
        <div className={`mt-6 grid gap-4 ${selectedBanks.length === 2 ? "xl:grid-cols-2" : ""}`}>
          {selectedBanks.map(bank => (
            <div key={bank} className="min-w-0">
              <h4 className="mb-3 text-base font-semibold text-slate-100">{BANK_NAMES[bank] ?? bank} ({bank})</h4>
              <div className={`grid gap-3 ${selectedBanks.length === 1 ? "md:grid-cols-2" : ""}`}>
                {(["NIM", "CET1"] as Metric[]).map(metric => {
                  const value = lookup.get(`${bank}/${year}/${metric}`);
                  return value ? <MetricRow key={metric} value={value} metric={metric} english={english} /> : null;
                })}
              </div>
            </div>
          ))}
        </div>

        {current.every(r => r.value_pct !== null) && selectedBanks.length === 2 && (
          <p className="mt-4 text-xs leading-5 text-amber-300">
            {english ? "Capital ratios and interest margins can use different definitions or adjustments. These individual values require evidence of compatible methods before comparison." : "Les ratios de capital et les marges peuvent avoir des définitions ou des ajustements différents. Toute comparaison demande une preuve de compatibilité méthodologique."}
          </p>
        )}
        <AIFinancialInsights apiBaseUrl={API} english={english} scope={{ view: "coverage", banks: selectedBanks, year }} />
        <details className="mt-5 rounded-xl border border-white/10 bg-[#0b1423] p-4">
          <summary className="cursor-pointer text-sm font-medium text-cyan-300">{english ? "Historical coverage" : "Couverture historique"} · 2020–2025</summary>
          <div className="mt-4 overflow-x-auto rounded-lg border border-white/10">
            <table className="w-full min-w-[780px] table-fixed text-left text-xs">
              <thead><tr className="border-b border-white/10 bg-white/5 text-slate-200"><th scope="col" className="w-24 px-3 py-2">{english ? "Bank / ratio" : "Banque / ratio"}</th>{YEARS.map(y => <th scope="col" key={y} className="px-3 py-2">{y}</th>)}</tr></thead>
              <tbody>{selectedBanks.flatMap(bank => (["NIM", "CET1"] as Metric[]).map(metric => (
                <tr key={`${bank}-${metric}`} className="border-b border-white/5 align-top even:bg-white/[0.025]">
                  <th scope="row" className="px-3 py-2 font-medium text-slate-200">{bank} · {metric}</th>
                  {YEARS.map(y => {
                    const row = lookup.get(`${bank}/${y}/${metric}`);
                    return <td key={y} className="space-y-1 px-3 py-2 text-slate-200">
                      {row?.value_pct != null && <p className="whitespace-nowrap font-medium tabular-nums">{percent(row.value_pct, english)}</p>}
                      <DataStatus statuses={ratioStatuses(row)} english={english} compact detail={financialReason(row?.quality_note, english)} />
                    </td>;
                  })}
                </tr>
              )))}</tbody>
            </table>
          </div>
        </details>
        <p className="mt-4 text-xs leading-5 text-slate-500">{data.warning}</p>
      </>}
    </section>
  );
}
