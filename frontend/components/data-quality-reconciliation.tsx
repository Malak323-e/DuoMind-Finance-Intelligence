
"use client";

import { useEffect, useState } from "react";
import { secFilingUrl } from "../lib/sec-links";
import { DataStatus } from "./data-integrity";
import { financialReason, statusLabel } from "../lib/data-integrity";

const API_URL =
  process.env.NEXT_PUBLIC_API_URL ??
  "http://127.0.0.1:8000";

type Source = {
  accession_number?: string | null;
  filed?: string | null;
};

type Quality = {
  status: string;
  review_required: boolean;
  gap_quarters_vs_latest_fy_usd: number | null;
  gap_q1_q3_vs_9m_usd: number | null;
  gap_fy_for_q4_vs_latest_usd: number | null;
  explanation: string;
  sources: {
    fy_for_q4: Source | null;
    fy_latest: Source | null;
    q3_nine_month: Source | null;
  };
};

type QualityResponse = {
  bank: string;
  company_name: string;
  quality: Quality;
};

type Props = {
  bankA: string;
  bankB: string;
  year: number;
  english?: boolean;
};

const SOURCE_LABELS = {
  fy_for_q4: ["Exercice utilisé pour Q4", "Full year used for Q4"],
  fy_latest: ["Exercice comparatif", "Comparative full year"],
  q3_nine_month: ["Cumul neuf mois", "Nine-month amount"],
} as const;

function formatMillions(value: number | null, english: boolean) {
  if (value === null) return statusLabel("review", english);

  const amount = value / 1_000_000;

  return (
    new Intl.NumberFormat(english ? "en-US" : "fr-FR", {
      signDisplay: "always",
      maximumFractionDigits: 2,
    }).format(amount) + (english ? " m USD" : " M$")
  );
}

export default function DataQualityReconciliation({
  bankA,
  bankB,
  year,
  english = false,
}: Props) {
  const [results, setResults] = useState<
    QualityResponse[]
  >([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();

    async function loadQuality() {
      setLoading(true);
      setError("");
      setResults([]);

      const checks = await Promise.allSettled(
          [bankA, bankB].map(async (bank) => {
            const params = new URLSearchParams({
              bank,
              year: String(year),
            });

            const response = await fetch(
              `${API_URL}/api/finance/quality/reconciliation?${params}`,
              {
                signal: controller.signal,
                cache: "no-store",
              }
            );

            if (!response.ok) {
              throw new Error(
                `HTTP ${response.status}`
              );
            }

            return (await response.json()) as
              QualityResponse;
          })
        );

      if (!controller.signal.aborted) {
        setResults(checks.flatMap(check => check.status === "fulfilled" ? [check.value] : []));
        const unavailable = [bankA, bankB].filter((_, index) => checks[index].status === "rejected");
        setError(unavailable.join(" / "));
        setLoading(false);
      }
    }

    void loadQuality();

    return () => controller.abort();
  }, [bankA, bankB, year]);
  const errorMessage = error ? (english ? `Reconciliation unavailable for ${error}.` : `Contrôle de cohérence indisponible pour ${error}.`) : "";

  if (loading) {
    return (
      <section className="mt-8 rounded-2xl border border-white/10 bg-[#101a2c] px-5 py-4">
        <p className="text-xs font-semibold uppercase tracking-widest text-cyan-300">Data Quality Intelligence</p>
        <p className="mt-2 text-sm text-slate-400">{english ? "Checking SEC filing reconciliation…" : "Contrôle de cohérence SEC en cours…"}</p>
      </section>
    );
  }

  if (error && results.length === 0) {
    return (
      <section className="mt-8 rounded-2xl border border-amber-400/20 bg-[#101a2c] px-5 py-4" role="status">
        <p className="text-xs font-semibold uppercase tracking-widest text-amber-300">Data Quality Intelligence</p>
        <p className="mt-2 text-sm text-amber-200">{errorMessage}</p>
      </section>
    );
  }

  const alerts = results.filter(
    (item) => item.quality.review_required
  );

  if (results.length !== 2 && alerts.length === 0) {
    return (
      <section className="mt-8 rounded-2xl border border-amber-400/20 bg-[#101a2c] px-5 py-4" role="status">
        <p className="text-xs font-semibold uppercase tracking-widest text-amber-300">Data Quality Intelligence</p>
        <p className="mt-2 text-sm text-slate-300">{errorMessage || (english ? "Reconciliation data is incomplete." : "Données de contrôle incomplètes.")}</p>
      </section>
    );
  }

  const allCoherent = results.every(
    (item) => item.quality.status === "COHERENT_SOURCES_INTERNES" && item.quality.review_required === false
  );
  if (alerts.length === 0 && !allCoherent) {
    return (
      <section className="mt-8 rounded-2xl border border-amber-400/20 bg-[#101a2c] px-5 py-4" role="status">
        <p className="text-xs font-semibold uppercase tracking-widest text-amber-300">Data Quality Intelligence</p>
        <p className="mt-2 text-sm text-slate-300">{english ? "The reconciliation outcome is undetermined." : "Le résultat du contrôle de cohérence est indéterminé."}</p>
      </section>
    );
  }
  if (alerts.length === 0) {
    return (
      <section className="mt-8 rounded-2xl border border-slate-400/20 bg-[#101a2c] px-5 py-4" role="status">
        <p className="text-xs font-semibold uppercase tracking-widest text-slate-200">Data Quality Intelligence</p>
        <p className="mt-2 text-sm text-slate-300">
          {english ? "The internal check found no arithmetic discrepancy" : "Le contrôle interne ne détecte aucun écart arithmétique"} · {bankA} / {bankB} · FY {year}.
        </p>
      </section>
    );
  }

  return (
    <section className="mt-8 rounded-2xl border border-amber-400/20 bg-[#101a2c] p-6 md:p-8">
      <p className="text-xs font-semibold uppercase tracking-widest text-amber-300">
        Data Quality Intelligence
      </p>

      <h3 className="mt-3 text-xl font-semibold">
        {english ? "Financial reconciliation" : "Contrôle de cohérence des résultats"}
      </h3>

      <p className="mt-2 text-sm text-slate-400">
        FY {year} · {english ? "Reconciliation of figures across SEC filings and quarterly results." : "Rapprochement des chiffres entre publications SEC et résultats trimestriels."}
      </p>
      {errorMessage && <p className="mt-2 text-sm text-amber-200" role="status">{errorMessage}</p>}

      <div className="mt-6 grid gap-4 md:grid-cols-2">
        {alerts.map(({ bank, quality }) => (
          <article
            key={bank}
            className="rounded-xl border border-amber-400/20 bg-[#0b1423] p-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="font-semibold">
                {bank}
              </h4>

              <DataStatus statuses={quality.gap_quarters_vs_latest_fy_usd == null ? ["review"] : ["calculated", "review"]} english={english} detail={financialReason(quality.explanation, english)} compact />
            </div>

            <p className="mt-5 text-xs text-slate-400">
              {english ? "Difference between the sum of quarters and the selected full year" : "Écart entre la somme des trimestres et le résultat annuel retenu"}
            </p>

            <p className="mt-2 text-2xl font-bold tabular-nums text-slate-100">
              {formatMillions(
                quality.gap_quarters_vs_latest_fy_usd, english
              )}
            </p>

            <div className="mt-5 space-y-2 text-xs text-slate-300">
              <p>
                {english ? "Q1–Q3 / 9M difference" : "Écart Q1–Q3 / 9M"} ·{" "}
                {formatMillions(
                  quality.gap_q1_q3_vs_9m_usd, english
                )}
              </p>

              <p>
                {english ? "Difference between full-year versions" : "Écart entre versions annuelles"} ·{" "}
                {formatMillions(
                  quality.gap_fy_for_q4_vs_latest_usd, english
                )}
              </p>
            </div>

            <details className="mt-5 rounded-lg border border-white/10 p-3">
              <summary className="cursor-pointer text-xs font-medium text-cyan-300">
                {english ? "View details and SEC sources" : "Voir les détails et sources SEC"}
              </summary>

              <p className="mt-4 text-xs leading-6 text-slate-300">
                {financialReason(quality.explanation, english)}
              </p>

              <dl className="mt-3 space-y-2 text-xs text-slate-400">
                {(Object.keys(SOURCE_LABELS) as (keyof typeof SOURCE_LABELS)[]).map(key => {
                  const source = quality.sources[key];
                  const accession = source?.accession_number;
                  const url = accession && secFilingUrl(bank, accession);
                  return <div key={key}>
                    <dt>{SOURCE_LABELS[key][english ? 1 : 0]}</dt>
                    <dd className="break-words">{url ? <a href={url} className="text-cyan-200 underline" target="_blank" rel="noreferrer">{accession}</a> : accession ?? (english ? "No accession provided" : "Accession non renseignée")}{source?.filed && ` · ${english ? "filed" : "dépôt du"} ${source.filed}`}</dd>
                  </div>;
                })}
              </dl>
            </details>
          </article>
        ))}
      </div>
    </section>
  );
}
