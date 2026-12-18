
"use client";
import { formatBillions } from "../lib/financial-display";

import { useEffect, useState } from "react";
import ReactECharts from "./responsive-chart";
import type { EChartsOption } from "echarts";
import { DataStatus } from "./data-integrity";
import AIFinancialInsights from "./ai-financial-insights";
import { statusLabel, valueStatus } from "../lib/data-integrity";
import { secFilingUrl } from "../lib/sec-links";

type MetricKey = "roa" | "roe" | "nii";

type SourceFact = {
  concept: string;
  accession_number: string;
  form: string;
  filed?: string;
  period_end: string;
};

type Ratio = {
  value_pct: number;
  method_note: string;
  numerator: SourceFact;
  opening_balance: SourceFact;
  closing_balance: SourceFact;
} | null;

type Nii = {
  billions_usd: number;
  source: SourceFact;
} | null;

type BankAnalytics = {
  ticker: string;
  name: string;
  metrics: {
    roa: Ratio;
    roe: Ratio;
    nii: Nii;
  };
};

type ApiResponse = {
  year: number;
  status: "success" | "partial";
  bank_a: BankAnalytics;
  bank_b: BankAnalytics;
};

type Props = {
  bankA: string;
  bankB: string;
  year: number;
  english?: boolean;
};

const API_URL =
  process.env.NEXT_PUBLIC_API_URL ??
  "http://127.0.0.1:8000";

const METRICS: {
  key: MetricKey;
  label: string;
  unit: string;
}[] = [
  { key: "roa", label: "Return on Assets", unit: "%" },
  { key: "roe", label: "Return on Equity", unit: "%" },
  { key: "nii", label: "Net Interest Income", unit: "Md$" },
];

function valueFor(
  bank: BankAnalytics,
  key: MetricKey
): number | null {
  if (key === "nii") {
    return bank.metrics.nii?.billions_usd ?? null;
  }

  return bank.metrics[key]?.value_pct ?? null;
}

function sourcesFor(
  bank: BankAnalytics,
  key: MetricKey
): SourceFact[] {
  if (key === "nii") {
    return bank.metrics.nii
      ? [bank.metrics.nii.source]
      : [];
  }

  const ratio = bank.metrics[key];

  return ratio
    ? [
        ratio.numerator,
        ratio.opening_balance,
        ratio.closing_balance,
      ]
    : [];
}

function analyticsStatuses(bank: BankAnalytics, key: MetricKey) {
  return valueStatus({ hasValue: valueFor(bank, key) != null, hasSecSource: !!sourcesFor(bank, key).length,
    method: key === "nii" ? "reported_companyfacts" : "derived" });
}

function formatValue(
  value: number | null,
  unit: string,
  english = false,
): string {
  if (value === null) return statusLabel("unidentified", english);

  if (unit === "Md$") return formatBillions(value, english);
  const decimals = 2;

  return (
    value.toLocaleString(english ? "en-US" : "fr-FR", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    }) +
    " " +
    unit
  );
}

export default function AdvancedBankingAnalytics({
  bankA,
  bankB,
  year,
  english = false,
}: Props) {
  const [metric, setMetric] =
    useState<MetricKey>("roa");

  const [data, setData] =
    useState<ApiResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // ==============================
  // DATA FETCHING
  // ==============================

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      setLoading(true);
      setError("");
      setData(null);

      try {
        const params = new URLSearchParams({
          bank_a: bankA,
          bank_b: bankB,
          year: String(year),
        });

        const response = await fetch(
          `${API_URL}/api/finance/advanced?${params}`,
          {
            signal: controller.signal,
            cache: "no-store",
          }
        );

        if (!response.ok) {
          throw new Error(
            `Advanced Analytics API: HTTP ${response.status}`
          );
        }

        const result =
          (await response.json()) as ApiResponse;

        if (
          !["success", "partial"].includes(result.status) ||
          result.bank_a?.ticker !== bankA ||
          result.bank_b?.ticker !== bankB ||
          !result.bank_a?.metrics ||
          !result.bank_b?.metrics
        ) {
          throw new Error(
            "Réponse inattendue du serveur financier."
          );
        }

        setData(result);
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            err instanceof Error
              ? err.message
              : "Erreur de connexion."
          );
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    void load();

    return () => controller.abort();
  }, [bankA, bankB, year]);

  // ==============================
  // CHART DATA
  // ==============================

  const current = METRICS.find(
    (item) => item.key === metric
  )!;

  const first = data
    ? valueFor(data.bank_a, metric)
    : null;

  const second = data
    ? valueFor(data.bank_b, metric)
    : null;

  const chartOption: EChartsOption = {
    backgroundColor: "transparent",
    animationDuration: 700,

    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      backgroundColor: "#111c30",
      borderColor: "#334155",
      textStyle: { color: "#f1f5f9" },
      valueFormatter: (value) =>
        value == null || value === "-"
          ? statusLabel("unidentified", english)
          : formatValue(
              Number(value),
              current.unit,
              english,
            ),
    },

    grid: {
      left: 42,
      right: 20,
      top: 48,
      bottom: 36,
      containLabel: true,
    },

    xAxis: {
      type: "category",
      data: [bankA, bankB],
      axisLabel: { color: "#cbd5e1" },
      axisLine: {
        lineStyle: { color: "#334155" },
      },
      axisTick: { show: false },
    },

    yAxis: {
      type: "value",
      name: current.unit,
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
        name: current.label,
        type: "bar",
        barMaxWidth: 92,
        data: [
          {
            value: first,
            itemStyle: {
              color: "#22d3ee",
              borderRadius: [7, 7, 0, 0],
            },
          },
          {
            value: second,
            itemStyle: {
              color: "#8b5cf6",
              borderRadius: [7, 7, 0, 0],
            },
          },
        ],
      },
    ],
  };

  // ==============================
  // RENDER
  // ==============================

  return (
    <section className="mt-8 rounded-2xl border border-white/10 bg-[#101a2c] p-6 md:p-8">

      {/* HEADER */}

      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-cyan-400">
            Advanced Banking Analytics
          </p>

          <h3 className="mt-3 text-2xl font-semibold">
            Profitability & Interest Income
          </h3>

          <p className="mt-2 text-sm text-slate-400">
            Ratios calculés et revenus d&apos;intérêts nets,
            à partir de SEC XBRL.
          </p>
        </div>

        <span className="rounded-full border border-cyan-400/20 bg-cyan-400/10 px-4 py-2 text-xs text-cyan-300">
          FY {year} · Annual 10-K
        </span>
      </div>

      {/* LOADING */}

      {loading && (
        <p
          role="status"
          className="mt-8 animate-pulse text-cyan-300"
        >
          Chargement des indicateurs bancaires...
        </p>
      )}

      {/* ERROR */}

      {error && (
        <p
          role="alert"
          className="mt-8 rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-300"
        >
          {error}
        </p>
      )}

      {data && (
        <>
          {data.status === "partial" && (
            <p className="mt-6 text-sm text-amber-300">
              {english ? "Some metrics have no value in this selection. See the evidence below." : "Certaines valeurs manquent pour cette sélection. Consultez les preuves ci-dessous."}
            </p>
          )}

          {/* FINANCIAL KPI CARDS */}

          <div className="mt-7 grid gap-4 lg:grid-cols-3">
            {METRICS.map((item) => (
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
                <p className="text-sm font-semibold text-slate-200">
                  {item.label}
                </p>

                <p className="mt-1 text-xs text-slate-500">
                  {item.key.toUpperCase()}
                </p>

                <div className="mt-5 space-y-2 text-sm">
                  {[data.bank_a, data.bank_b].map(bank => {
                    const value = valueFor(bank, item.key);
                    return <div key={bank.ticker} className="space-y-1">
                      <div className="flex flex-wrap justify-between gap-x-2"><span className="text-slate-300">{bank.ticker}</span>
                        {value != null && <span className="font-semibold tabular-nums">{formatValue(value, item.unit, english)}</span>}
                      </div>
                      <DataStatus statuses={analyticsStatuses(bank, item.key)} english={english} />
                    </div>;
                  })}
                </div>
              </button>
            ))}
          </div>

          {/* INTERACTIVE CHART */}

          <div className="mt-6 rounded-xl border border-white/10 bg-[#0b1423] p-5">
            <h4 className="font-semibold">
              {current.label} — {bankA} vs {bankB}
            </h4>

            {first !== null || second !== null ? (
              <ReactECharts
                option={chartOption}
                notMerge={true}
                style={{
                  width: "100%",
                  height: 330,
                }}
              />
            ) : (
              <p className="mt-6 text-sm text-amber-300">
                {statusLabel("unidentified", english)}
              </p>
            )}
          </div>

          <AIFinancialInsights apiBaseUrl={API_URL} english={english} scope={{
            view: "advanced", banks: [bankA, bankB], metrics: [metric === "nii" ? "net_interest_income" : metric], year,
          }} />

          {/* METHODOLOGY */}

          <div className="mt-6 rounded-xl border border-white/10 bg-white/5 p-4 text-xs leading-6 text-slate-300">
            {metric === "nii" ? (
              <p>{english ? "Reported NII uses the US-GAAP concept" : "Le revenu net d’intérêts publié repose sur le concept US-GAAP"} <code>InterestIncomeExpenseNet</code>.</p>
            ) : (
              <p>{english ? "The ratio divides annual net income by the mean of opening and closing balances. This method can yield a different value from the bank’s reported ratio." : "Le ratio divise le résultat net annuel par la moyenne des soldes d’ouverture et de clôture. Cette méthode peut donner une valeur différente du ratio publié par la banque."}</p>
            )}
          </div>

          {/* EVIDENCE SOURCES */}

          <h4 className="mt-8 text-base font-semibold">
            Evidence & Calculation Sources
          </h4>

          <div className="mt-4 grid gap-4 md:grid-cols-2">
            {[data.bank_a, data.bank_b].map(
              (bank) => (
                <div
                  key={bank.ticker}
                  className="rounded-xl border border-white/10 bg-[#0b1423] p-5"
                >
                  <p className="font-semibold">
                    {bank.name} ({bank.ticker})
                  </p>

                  {valueFor(bank, metric) != null && <p className="mt-2 text-sm tabular-nums text-slate-100">{formatValue(valueFor(bank, metric), current.unit, english)}</p>}
                  <div className="mt-2"><DataStatus statuses={analyticsStatuses(bank, metric)} english={english} /></div>

                  {sourcesFor(bank, metric).map(
                    (source, index) => (
                      <div
                        key={`${source.accession_number}-${index}`}
                        className="mt-4 border-t border-white/10 pt-3 text-xs"
                      >
                        <p className="text-slate-400">
                          {source.form} ·{" "}
                          {source.concept}
                        </p>

                        <p className="mt-1 break-all font-mono text-cyan-300">
                          {secFilingUrl(bank.ticker, source.accession_number) ? <a href={secFilingUrl(bank.ticker, source.accession_number)!} target="_blank" rel="noreferrer" className="underline">{source.accession_number}</a> : source.accession_number}
                        </p>

                        <p className="mt-1 text-slate-500">
                          Period end:{" "}
                          {source.period_end}
                        </p>
                      </div>
                    )
                  )}
                </div>
              )
            )}
          </div>

          <p className="mt-5 text-xs text-slate-500">
            Source: SEC EDGAR Company Facts.
            Les observations peuvent inclure des
            retraitements comptables ultérieurs.
          </p>
        </>
      )}
    </section>
  );
}
