
"use client";
import { formatBillions } from "../lib/financial-display";

import { useEffect, useState } from "react";
import ReactECharts from "./responsive-chart";
import { bankColor } from "../lib/bank-color";
import type { EChartsOption } from "echarts";
import { DataStatus } from "./data-integrity";
import AIFinancialInsights from "./ai-financial-insights";
import { statusLabel } from "../lib/data-integrity";
import { secFilingUrl } from "../lib/sec-links";

type FinancialFact = {
  value: number;
  billions: number;
  period_start: string | null;
  period_end: string;
  filed: string;
  accession_number: string;
  concept: string;
  unit: string;
};

type HistoricalPoint = {
  year: number;
  bank_a: FinancialFact | null;
  bank_b: FinancialFact | null;
  same_period_end: boolean;
};

type HistoryResponse = {
  metric: string;
  label: string;
  unit: string;
  start_year: number;
  end_year: number;
  bank_a: { ticker: string; name: string };
  bank_b: { ticker: string; name: string };
  points: HistoricalPoint[];
  status: "success" | "partial";
};

type Props = {
  bankA: string;
  bankB: string;
  metric: string;
  onMetricChange: (metric: string) => void;
  english?: boolean;
};

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

const METRICS = [
  { value: "net_income", label: "Net Income" },
  { value: "total_assets", label: "Total Assets" },
  { value: "total_liabilities", label: "Total Liabilities" },
];

function formatValue(value: number | null | undefined, english: boolean) {
  if (value === null || value === undefined) {
    return statusLabel("unidentified", english);
  }

  return formatBillions(value, english);
}

export default function HistoricalTrends({
  bankA,
  bankB,
  metric,
  onMetricChange,
  english = false,
}: Props) {
  const [data, setData] = useState<HistoryResponse | null>(
    null
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();

    async function loadHistory() {
      setLoading(true);
      setError("");
      setData(null);

      const params = new URLSearchParams({
        bank_a: bankA,
        bank_b: bankB,
        metric,
        start_year: "2020",
        end_year: "2025",
      });

      try {
        const response = await fetch(
          `${API_URL}/api/finance/history?${params}`,
          {
            signal: controller.signal,
            cache: "no-store",
          }
        );

        if (!response.ok) {
          throw new Error(
            `Historical API error: ${response.status}`
          );
        }

        const result: HistoryResponse =
          await response.json();

        if (
          !["success", "partial"].includes(result.status) ||
          !Array.isArray(result.points)
        ) {
          throw new Error("Invalid historical data response.");
        }

        setData(result);
      } catch (err) {
        if (controller.signal.aborted) return;

        setError(
          err instanceof Error
            ? err.message
            : "Unable to load historical data."
        );
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    loadHistory();

    return () => controller.abort();
  }, [bankA, bankB, metric]);

  const points = data?.points ?? [];

  const hasValues = points.some(
    (point) => point.bank_a !== null ||
      point.bank_b !== null
  );

  const hasMissing = points.some(
    (point) => !point.bank_a || !point.bank_b
  );

  const hasPeriodMismatch = points.some(
    (point) =>
      point.bank_a !== null &&
      point.bank_b !== null &&
      !point.same_period_end
  );

  const option: EChartsOption = {
    backgroundColor: "transparent",
    animation: true,
    animationDuration: 900,

    color: [bankColor(bankA), bankColor(bankB)],

    tooltip: {
      trigger: "axis",
      backgroundColor: "#101a2c",
      borderColor: "#334155",
      textStyle: {
        color: "#e2e8f0",
      },
      valueFormatter: (value) => {
        if (
          value === null ||
          value === undefined ||
          value === "-"
        ) {
          return statusLabel("unidentified", english);
        }

        return formatValue(Number(value), english);
      },
    },

    legend: {
      top: 8,
      textStyle: {
        color: "#cbd5e1",
      },
    },

    toolbox: {
      right: 15,
      top: 5,
      feature: {
        saveAsImage: {
          type: "png",
          name: "DuoMind-Historical-Trends",
          backgroundColor: "#101a2c",
        },
      },
      iconStyle: {
        borderColor: "#94a3b8",
      },
    },

    grid: {
      top: 80,
      bottom: 45,
      left: 30,
      right: 30,
      containLabel: true,
    },

    xAxis: {
      type: "category",
      boundaryGap: false,
      data: points.map((point) => String(point.year)),
      axisLine: {
        lineStyle: { color: "#334155" },
      },
      axisLabel: {
        color: "#94a3b8",
      },
    },

    yAxis: {
      type: "value",
      name: english ? "USD billions" : "Md USD",
      nameTextStyle: {
        color: "#94a3b8",
      },
      axisLabel: {
        color: "#94a3b8",
      },
      splitLine: {
        lineStyle: {
          color: "#243047",
          type: "dashed",
        },
      },
      scale: false,
    },

    series: [
      {
        name: bankA,
        type: "line",
        smooth: false,
        connectNulls: false,
        symbol: "circle",
        symbolSize: 9,
        lineStyle: {
          width: 3,
        },
        data: points.map(
          (point) => point.bank_a?.billions ?? "-"
        ),
      },
      {
        name: bankB,
        type: "line",
        smooth: false,
        connectNulls: false,
        symbol: "circle",
        symbolSize: 9,
        lineStyle: {
          width: 3,
        },
        data: points.map(
          (point) => point.bank_b?.billions ?? "-"
        ),
      },
    ],
  };

  return (
    <section className="mt-8 rounded-2xl border border-white/10 bg-[#101a2c] p-6 md:p-8">

      {/* HEADER */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-cyan-400">
            {english ? "Historical analytics" : "Analyse historique"}
          </p>

          <h3 className="mt-3 text-2xl font-semibold">
            {english ? "Financial trends" : "Tendances financières"}
          </h3>

          <p className="mt-2 text-sm text-slate-400">
            {english ? "Follow the annual figures in the SEC filings." : "Suivez les chiffres annuels documentés dans les dépôts SEC."}
          </p>
        </div>

        <span className="rounded-full border border-cyan-400/20 bg-cyan-400/10 px-4 py-2 text-xs text-cyan-300">
          2020–2025 · {english ? "Annual 10-K" : "Dépôts annuels 10-K"}
        </span>
      </div>

      {/* METRIC SELECTION */}
      <div className="mt-8 flex flex-wrap gap-2">
        {METRICS.map((item) => (
          <button
            key={item.value}
            type="button"
            onClick={() => onMetricChange(item.value)}
            disabled={loading}
            className={`rounded-xl px-4 py-3 text-sm transition ${
              metric === item.value
                ? "bg-cyan-400 font-semibold text-[#080d19]"
                : "bg-white/5 text-slate-400 hover:bg-white/10"
            } disabled:opacity-50`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {loading && (
        <div
          role="status"
          className="mt-8 animate-pulse rounded-xl border border-white/10 bg-[#0b1423] p-8 text-sm text-cyan-300"
        >
          {english ? "Loading historical figures…" : "Chargement des données historiques…"}
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="mt-8 rounded-xl border border-red-500/30 bg-red-500/10 p-6 text-sm text-red-300"
        >
          {error}
        </div>
      )}

      {data && (
        <>
          <div className="mt-8 flex flex-wrap items-center gap-3 text-xs">
            <span className="rounded-full bg-slate-400/10 px-3 py-2 text-slate-200">
              {english ? "SEC history loaded" : "Historique SEC chargé"}
            </span>
            <span className="text-slate-400">
              {bankA} vs {bankB} · {data.label}
            </span>
          </div>

          {hasValues ? (
            <div className="mt-5">
              <ReactECharts
                option={option}
                notMerge={true}
                style={{
                  height: 420,
                  width: "100%",
                }}
              />
            </div>
          ) : (
            <p className="mt-8 text-sm text-amber-300">
              {statusLabel("unidentified", english)}
            </p>
          )}
          <AIFinancialInsights apiBaseUrl={API_URL} english={english} executive chartMetric={metric} scope={{
            view: "annual_history", banks: [bankA, bankB], metrics: [metric], start_year: 2020, end_year: 2025,
          }} />

          {hasMissing && (
            <p className="mt-3 text-sm text-amber-300">
              {english ? "Coverage varies by year. See the status beside each value." : "La couverture varie selon les exercices. Consultez le statut de chaque valeur."}
            </p>
          )}

          {hasPeriodMismatch && (
            <p className="mt-3 text-sm text-amber-300">
              {english ? "Some reporting dates differ between banks. Check the source periods before comparing." : "Certaines dates de clôture diffèrent entre les banques. Vérifiez les périodes dans les sources avant de comparer."}
            </p>
          )}

          {/* SOURCE TABLE */}
          <div className="mt-8 border-t border-white/10 pt-6">
            <h4 className="text-sm font-semibold">
              {english ? "Historical data and sources" : "Données historiques et sources"}
            </h4>

            <p className="mt-2 text-xs text-slate-400">
              All values are in billions of USD.
              SEC accession numbers identify the
              corresponding financial filings.
            </p>

            <div className="mt-5 overflow-x-auto">
              <table className="w-full min-w-[650px] text-left text-sm">
                <thead>
                  <tr className="border-b border-white/10 text-xs text-slate-400">
                    <th className="px-3 py-4">Year</th>
                    <th className="px-3 py-4">{bankA}</th>
                    <th className="px-3 py-4">{bankB}</th>
                  </tr>
                </thead>

                <tbody>
                  {points.map((point) => (
                    <tr
                      key={point.year}
                      className="border-b border-white/5"
                    >
                      <td className="px-3 py-4 font-medium">
                        {point.year}
                      </td>

                      <td className="px-3 py-4">
                        <p className="text-cyan-300">
                          {point.bank_a && formatValue(point.bank_a.billions, english)}
                        </p>

                        <DataStatus statuses={[point.bank_a ? (point.bank_a.accession_number ? "published" : "review") : "unidentified"]} english={english} />
                        {point.bank_a && (
                          <p className="mt-1 break-all font-mono text-[10px] text-slate-500">
                            SEC · {secFilingUrl(bankA, point.bank_a.accession_number) ? <a className="underline text-cyan-200" href={secFilingUrl(bankA, point.bank_a.accession_number)!} target="_blank" rel="noreferrer">{point.bank_a.accession_number}</a> : point.bank_a.accession_number}
                          </p>
                        )}
                      </td>

                      <td className="px-3 py-4">
                        <p className="text-violet-300">
                          {point.bank_b && formatValue(point.bank_b.billions, english)}
                        </p>

                        <DataStatus statuses={[point.bank_b ? (point.bank_b.accession_number ? "published" : "review") : "unidentified"]} english={english} />
                        {point.bank_b && (
                          <p className="mt-1 break-all font-mono text-[10px] text-slate-500">
                            SEC · {secFilingUrl(bankB, point.bank_b.accession_number) ? <a className="underline text-cyan-200" href={secFilingUrl(bankB, point.bank_b.accession_number)!} target="_blank" rel="noreferrer">{point.bank_b.accession_number}</a> : point.bank_b.accession_number}
                          </p>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <p className="mt-5 text-xs leading-5 text-slate-500">
            Source: SEC EDGAR XBRL Company Facts.
            Historical figures use the latest available
            qualifying 10-K observations and may include
            subsequent revisions or restatements.
          </p>
        </>
      )}
    </section>
  );
}
