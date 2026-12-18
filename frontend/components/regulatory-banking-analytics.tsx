
"use client";

import { useEffect, useState } from "react";
import AIFinancialInsights from "./ai-financial-insights";
import ReactECharts from "./responsive-chart";
import type { EChartsOption } from "echarts";

type MetricKey = "nim" | "cet1";

type Source = {
  form: string;
  accession_number: string;
  filed: string;
  url: string;
  table: string;
};

type RegulatoryFact = {
  metric: MetricKey;
  label: string;
  value_pct: number;
  period_end: string;
  definition: string;
  method: string;
  source: Source;
};

type AvailableRow = {
  metric: MetricKey;
  label: string;
  status: "available";
  bank_a: RegulatoryFact;
  bank_b: RegulatoryFact;
  difference_pp: number | null;
  comparability?: { allowed: boolean; reason: string };
  metadata: {
    comparison_note?: string;
    regulatory_approach?: string;
  };
};

type UnavailableRow = {
  metric: MetricKey;
  label: string;
  status: "unavailable";
  reason: string;
  bank_a?: RegulatoryFact | null;
  bank_b?: RegulatoryFact | null;
};

type ResponseData = {
  year: number;
  bank_a: string;
  bank_b: string;
  status: "success" | "partial";
  comparison: (AvailableRow | UnavailableRow)[];
  coverage?: {
    verified_banks?: string[];
    verified_years?: number[];
    dataset_type?: string;
    pilot?: {
      banks?: string[];
      years?: number[];
      certified?: boolean;
    };
  };
  note?: string;
};

type Props = {
  bankA: string;
  bankB: string;
  year: number;
};

const API_URL =
  process.env.NEXT_PUBLIC_API_URL ??
  "http://127.0.0.1:8000";

const METRICS = [
  {
    key: "nim" as const,
    label: "Net Interest Yield",
    subtitle: "Interest profitability",
  },
  {
    key: "cet1" as const,
    label: "CET1 Capital Ratio",
    subtitle: "Capital adequacy",
  },
];

function formatPct(value: number) {
  return (
    value.toLocaleString("fr-FR", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }) + " %"
  );
}

export default function RegulatoryBankingAnalytics({
  bankA,
  bankB,
  year,
}: Props) {
  const [metric, setMetric] =
    useState<MetricKey>("nim");

  const [data, setData] =
    useState<ResponseData | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // ==================================
  // FETCH REGULATORY DATA
  // ==================================

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      setLoading(true);
      setError("");
      setData(null);

      const params = new URLSearchParams({
        bank_a: bankA,
        bank_b: bankB,
        year: String(year),
      });

      try {
        const response = await fetch(
          `${API_URL}/api/finance/regulatory?${params}`,
          {
            signal: controller.signal,
            cache: "no-store",
          }
        );

        if (!response.ok) {
          throw new Error(
            `Regulatory API error: ${response.status}`
          );
        }

        const result: ResponseData =
          await response.json();

        if (
          !["success", "partial"].includes(
            result.status
          ) ||
          !Array.isArray(result.comparison) ||
          result.bank_a !== bankA ||
          result.bank_b !== bankB
        ) {
          throw new Error(
            "Invalid regulatory API response."
          );
        }

        setData(result);
      } catch (err) {
        if (controller.signal.aborted) return;

        setError(
          err instanceof Error
            ? err.message
            : "Unable to load regulatory data."
        );
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    void load();

    return () => controller.abort();
  }, [bankA, bankB, year]);

  // ==================================
  // SELECTED METRIC
  // ==================================

  const rows = data?.comparison ?? [];
  const referenceBanks = data?.coverage?.verified_banks ?? ["JPM", "BAC"];
  const referenceYears = data?.coverage?.verified_years ?? [2024, 2025];
  const isOutsideReference =
    !referenceBanks.includes(bankA) ||
    !referenceBanks.includes(bankB) ||
    !referenceYears.includes(year);
  const hasUnavailability = rows.some((row) => row.status === "unavailable");

  const selected = rows.find(
    (row): row is AvailableRow =>
      row.metric === metric &&
      row.status === "available"
  );

  const unavailable = rows.find(
    (row): row is UnavailableRow =>
      row.metric === metric &&
      row.status === "unavailable"
  );

  const chartOption: EChartsOption = {
    backgroundColor: "transparent",
    animation: true,
    animationDuration: 800,

    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      backgroundColor: "#111c30",
      borderColor: "#334155",
      textStyle: { color: "#f1f5f9" },
      valueFormatter: (value) => value == null || value === "-" ? "Not identified in the sources reviewed" : formatPct(Number(value)),
    },

    grid: {
      left: 45,
      right: 30,
      top: 55,
      bottom: 40,
      containLabel: true,
    },

    xAxis: {
      type: "category",
      data: [bankA, bankB],
      axisTick: { show: false },
      axisLabel: { color: "#cbd5e1" },
      axisLine: {
        lineStyle: { color: "#334155" },
      },
    },

    yAxis: {
      type: "value",
      min: 0,
      name: "%",
      nameTextStyle: { color: "#94a3b8" },
      axisLabel: { color: "#94a3b8" },
      splitLine: {
        lineStyle: {
          color: "#263449",
          type: "dashed",
        },
      },
    },

    series: [
      {
        name: selected?.label ?? "",
        type: "bar",
        barMaxWidth: 100,
        data: [
          {
            value: selected?.bank_a.value_pct ?? null,
            itemStyle: {
              color: "#22d3ee",
              borderRadius: [7, 7, 0, 0],
            },
          },
          {
            value: selected?.bank_b.value_pct ?? null,
            itemStyle: {
              color: "#8b5cf6",
              borderRadius: [7, 7, 0, 0],
            },
          },
        ],
      },
    ],
  };

  // ==================================
  // USER INTERFACE
  // ==================================

  return (
    <section className="mt-8 rounded-2xl border border-white/10 bg-[#101a2c] p-6 md:p-8">

      {/* HEADER */}

      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-cyan-400">
            Regulatory Banking Intelligence
          </p>

          <h3 className="mt-3 text-2xl font-semibold">
            Interest Margin & Capital Strength
          </h3>

          <p className="mt-2 text-sm text-slate-400">
            Curated 10-K reference ratios for JPMorgan and Bank of America.
            The WFC/C SEC audit pilot appears in a separate panel below.
          </p>
        </div>

        <span className="rounded-full border border-cyan-400/20 bg-cyan-400/10 px-4 py-2 text-xs text-cyan-300">
          FY {year} · SEC 10-K
        </span>
      </div>

      {/* LOADING */}

      {loading && (
        <div
          role="status"
          className="mt-8 animate-pulse text-sm text-cyan-300"
        >
          Loading regulatory banking indicators...
        </div>
      )}

      {/* ERROR */}

      {error && (
        <div
          role="alert"
          className="mt-8 rounded-xl border border-red-500/30 bg-red-500/10 p-5 text-sm text-red-300"
        >
          {error}
        </div>
      )}

      {data && (
        <>
          {/* DATASET SCOPE: reference is not the provisional SEC pilot */}
          <div
            role={hasUnavailability ? "status" : undefined}
            className={`mt-6 rounded-xl border p-4 text-sm leading-6 ${
              isOutsideReference
                ? "border-amber-400/25 bg-amber-400/5 text-amber-100"
                : "border-white/10 bg-[#0b1423] text-slate-300"
            }`}
          >
            <p className="font-semibold">
              {isOutsideReference
                ? "Outside the curated reference dataset"
                : "Curated reference dataset · coverage"}
            </p>
            <p className="mt-1 text-xs leading-6">
              This panel covers JPM and BAC for FY2024–FY2025 only.
              WFC and C have a separate SEC audit pilot (FY2020–FY2025)
              further down the dashboard. Its values are provisional,
              carry review flags, and must not be interpreted as
              verified reference figures.
            </p>
          </div>

          {/* METRIC CARDS */}

          <div className="mt-8 grid gap-4 md:grid-cols-2">

            {METRICS.map((item) => {
              const row = rows.find(
                (r) => r.metric === item.key
              );

              return (
                <button
                  type="button"
                  key={item.key}
                  onClick={() => setMetric(item.key)}
                  aria-pressed={metric === item.key}
                  className={`rounded-xl border p-5 text-left transition ${
                    metric === item.key
                      ? "border-cyan-400/50 bg-cyan-400/10"
                      : "border-white/10 bg-[#0b1423] hover:border-white/30"
                  }`}
                >
                  <p className="font-semibold text-white">
                    {item.label}
                  </p>

                  <p className="mt-1 text-xs text-slate-500">
                    {item.subtitle}
                  </p>

                  {row?.status === "available" ? (
                    <div className="mt-5 space-y-3">
                      <div className="flex justify-between gap-3 text-sm">
                        <span className="text-cyan-300">
                          {bankA}
                        </span>
                        <strong>
                          {formatPct(
                            row.bank_a.value_pct
                          )}
                        </strong>
                      </div>

                      <div className="flex justify-between gap-3 text-sm">
                        <span className="text-violet-300">
                          {bankB}
                        </span>
                        <strong>
                          {formatPct(
                            row.bank_b.value_pct
                          )}
                        </strong>
                      </div>
                    </div>
                  ) : (
                    <div className="mt-5">
                      {row?.status === "unavailable" && ([{ bank: bankA, fact: row.bank_a }, { bank: bankB, fact: row.bank_b }].map(({ bank, fact }) => fact && (
                        <p key={bank} className="mb-2 text-sm text-slate-300">{bank} · {formatPct(fact.value_pct)} · {fact.period_end} · {fact.definition} · <a className="underline" href={fact.source.url} target="_blank" rel="noreferrer">source SEC</a></p>
                      )))}
                      <p className="text-sm font-semibold text-amber-300">
                        {isOutsideReference
                          ? "Outside reference coverage"
                          : "Not available in this reference set"}
                      </p>
                      <p className="mt-1 text-xs leading-5 text-slate-400">
                        JPM + BAC · FY2024–FY2025 only
                      </p>
                    </div>
                  )}
                </button>
              );
            })}
          </div>

          {/* CHART */}

          <div className="mt-6 rounded-xl border border-white/10 bg-[#0b1423] p-5">

            <h4 className="font-semibold">
              {selected?.label ??
                (metric === "nim"
                  ? "Net Interest Yield"
                  : "CET1 Capital Ratio")}
              {" — "}
              {bankA} vs {bankB}
            </h4>

            {selected?.comparability?.allowed ? (
              <ReactECharts
                option={chartOption}
                notMerge={true}
                style={{
                  height: 340,
                  width: "100%",
                }}
              />
            ) : (
              <p className="mt-8 text-sm text-amber-300">
                {selected?.comparability?.reason ?? unavailable?.reason ??
                  "Comparabilité non démontrée : graphique comparatif bloqué."}
              </p>
            )}
          </div>

          <AIFinancialInsights apiBaseUrl={API_URL} english scope={{
            view: "regulatory", banks: [bankA, bankB], metrics: [metric], year,
          }} />

          {/* COMPARATIVE INSIGHTS */}

          {selected && (
            <>
              {selected.comparability?.allowed && selected.difference_pp !== null && <div className="mt-6 grid gap-4 md:grid-cols-2">

                <div className="rounded-xl border border-white/10 bg-[#0b1423] p-5">
                  <p className="text-xs text-slate-400">
                    Difference · {bankA} − {bankB}
                  </p>

                  <p className="mt-3 text-3xl font-bold text-slate-100">
                    {selected.difference_pp.toFixed(2)} pp
                  </p>

                  <p className="mt-2 text-xs text-slate-500">
                    Percentage points
                  </p>
                </div>

                <div className="rounded-xl border border-white/10 bg-[#0b1423] p-5">
                  <p className="text-xs text-slate-400">
                    Regulatory Perspective
                  </p>

                  <p className="mt-3 text-sm leading-6 text-slate-300">
                    {metric === "cet1"
                      ? "Standardized CET1 capital ratio. A higher ratio indicates more capital relative to risk-weighted assets, but is not a complete measure of bank safety."
                      : "Net interest yields use institution-specific accounting adjustments. Comparison requires methodological caution."}
                  </p>
                </div>
              </div>}

              {/* SOURCES */}

              <h4 className="mt-8 text-lg font-semibold">
                Evidence & Regulatory Sources
              </h4>

              <div className="mt-5 grid gap-4 md:grid-cols-2">
                {[
                  {
                    ticker: bankA,
                    fact: selected.bank_a,
                  },
                  {
                    ticker: bankB,
                    fact: selected.bank_b,
                  },
                ].map(({ ticker, fact }) => (
                  <div
                    key={ticker}
                    className="rounded-xl border border-white/10 bg-[#0b1423] p-5"
                  >
                    <p className="font-semibold">
                      {ticker}
                    </p>

                    <p className="mt-3 text-2xl font-bold text-white">
                      {formatPct(fact.value_pct)}
                    </p>

                    <p className="mt-4 text-xs leading-5 text-slate-400">
                      {fact.definition}
                    </p>

                    <div className="mt-5 border-t border-white/10 pt-4 text-xs">

                      <p className="text-slate-400">
                        {fact.source.form} ·{" "}
                        {fact.source.table}
                      </p>

                      <p className="mt-2 break-all font-mono text-cyan-300">
                        {fact.source.accession_number}
                      </p>

                      <p className="mt-2 text-slate-500">
                        Period end: {fact.period_end}
                      </p>

                      <p className="mt-1 text-slate-500">
                        Filed: {fact.source.filed}
                      </p>

                      <a
                        href={fact.source.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-4 inline-flex text-sm font-medium text-cyan-300 underline underline-offset-4 hover:text-cyan-200"
                      >
                        View Official Filing
                      </a>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}

          {/* METHODOLOGY NOTE */}

          <div className="mt-6 rounded-xl border border-white/10 bg-white/5 p-4">
            <p className="text-xs font-semibold text-slate-300">
              Data Methodology
            </p>

            <p className="mt-2 text-xs leading-6 text-slate-400">
              This module uses a manually curated 10-K reference set
              for JPM and BAC in FY2024–FY2025; it does not perform
              automatic extraction. Interest-yield methodologies may
              differ. The separate SEC audit pilot for WFC/C covers
              FY2020–FY2025, retains source references and review flags,
              and is not certified. Do not combine the two datasets
              without methodological reconciliation.
            </p>
          </div>
        </>
      )}
    </section>
  );
}
