"use client";

import { useEffect, useState } from "react";

const API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

// Etape 46.9 : panneau de consultation (staging SEC, pas de certification).
// Le perimetre de la nouvelle API est volontairement limite a WFC et C.
type PilotBank = "WFC" | "C";
type IndicatorName = "NIM" | "CET1";

type IndicatorRow = {
  bank: PilotBank;
  year: number;
  metric: IndicatorName;
  value_pct: number;
  quality_class: string;
  review_required: boolean;
  integrity_snapshot_ok: boolean;
  source: {
    filing_year: number;
    document: string | null;
    table_index: string | null;
    row_index: string | null;
    sha256: string | null;
  };
  comparison: {
    filing_year: number | null;
    value_pct: number | null;
    document: string | null;
    table_index: string | null;
    sha256: string | null;
    difference_pp: number | null;
  };
  selection_reason: string;
  notes: string;
};

type ApiResponse = {
  publication_state: string;
  warning: string;
  count: number;
  items: IndicatorRow[];
};

type Props = {
  bankA: string;
  bankB: string;
  year: number;
};

const BANK_NAMES: Record<PilotBank, string> = {
  WFC: "Wells Fargo",
  C: "Citigroup",
};

function isPilotBank(value: string): value is PilotBank {
  return value === "WFC" || value === "C";
}

function formatPercent(value: number): string {
  return `${new Intl.NumberFormat("fr-FR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value)} %`;
}

function statusInfo(quality: string): { text: string; css: string } {
  if (quality === "CROSS_CHECKED_TWO_FILINGS") {
    return {
      text: "Concordance entre deux rapports",
      css: "border-cyan-400/30 bg-cyan-400/10 text-cyan-300",
    };
  }
  if (quality === "PROVISIONAL_ONE_FILING") {
    return {
      text: "Provisoire · un seul rapport",
      css: "border-amber-400/30 bg-amber-400/10 text-amber-300",
    };
  }
  if (quality === "REVIEW_APPROACH_NOT_PROVEN") {
    return {
      text: "Approche CET1 à confirmer",
      css: "border-orange-400/30 bg-orange-400/10 text-orange-300",
    };
  }
  if (quality === "BLOCKED_SOURCE_INTEGRITY") {
    return {
      text: "Intégrité source à vérifier",
      css: "border-red-400/30 bg-red-400/10 text-red-300",
    };
  }
  return {
    text: "Vérification manuelle nécessaire",
    css: "border-rose-400/30 bg-rose-400/10 text-rose-300",
  };
}

function IndicatorCard({ item }: { item: IndicatorRow }) {
  const status = statusInfo(item.quality_class);
  return (
    <article className="rounded-xl border border-white/10 bg-[#0b1423] p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h5 className="text-sm font-semibold text-white">
          {item.metric === "NIM" ? "Net Interest Margin (NIM)" : "CET1 · Standardized Approach"}
        </h5>
        <span className={`rounded-full border px-2.5 py-1 text-[11px] ${status.css}`}>
          {status.text}
        </span>
      </div>

      <p className="mt-4 text-3xl font-bold tracking-tight text-white">
        {formatPercent(item.value_pct)}
      </p>
      <p className="mt-2 text-xs text-slate-400">
        FY {item.year} · {item.metric === "CET1" ? "consolidé / Standardized" : "marge nette d'intérêt"}
      </p>

      {item.review_required && (
        <p className="mt-3 text-xs font-medium text-amber-300">
          Valeur sous réserve : ne pas interpréter comme validée.
        </p>
      )}

      <details className="mt-4 rounded-lg border border-white/10 bg-white/[0.03] px-3 py-3">
        <summary className="cursor-pointer text-xs font-semibold text-cyan-300">
          Voir les preuves et les réserves SEC
        </summary>
        <div className="mt-3 space-y-2 break-words text-xs leading-5 text-slate-400">
          <p>
            <span className="font-medium text-slate-300">Source primaire :</span>{" "}
            {item.source.document ?? "Non renseignée"}, rapport {item.source.filing_year},
            tableau {item.source.table_index ?? "?"}, ligne {item.source.row_index ?? "?"}.
          </p>
          {item.comparison.document && (
            <p>
              <span className="font-medium text-slate-300">Comparatif :</span>{" "}
              {item.comparison.document}
              {item.comparison.value_pct !== null
                ? ` · ${formatPercent(item.comparison.value_pct)}`
                : ""}
              {item.comparison.difference_pp !== null
                ? ` · écart ${new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 }).format(item.comparison.difference_pp)} point(s)`
                : ""}
              .
            </p>
          )}
          <p>Écart entre publications bloqué tant que leur comparabilité méthodologique n’est pas démontrée.</p>
          <p>
            <span className="font-medium text-slate-300">Empreintes du dernier audit :</span>{" "}
            {item.integrity_snapshot_ok ? "cohérentes" : "non confirmées"}.
            Ce contrôle n&apos;est pas une vérification en temps réel.
          </p>
          {item.notes && <p><span className="font-medium text-slate-300">Note :</span> {item.notes}</p>}
          {item.selection_reason && (
            <p><span className="font-medium text-slate-300">Méthode :</span> {item.selection_reason}</p>
          )}
        </div>
      </details>
    </article>
  );
}

export default function NimCet1Panel({ bankA, bankB, year }: Props) {
  const selectedBanks = [bankA, bankB].filter(isPilotBank);
  const [result, setResult] = useState<ApiResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    if (!isPilotBank(bankA) && !isPilotBank(bankB)) {
      return () => controller.abort();
    }

    async function load() {
      setLoading(true);
      setError("");
      setResult(null);
      try {
        const response = await fetch(
          `${API_URL}/api/indicators/nim-cet1?year=${encodeURIComponent(String(year))}`,
          { signal: controller.signal, cache: "no-store" }
        );
        if (!response.ok) {
          throw new Error(`API NIM/CET1 indisponible (HTTP ${response.status}).`);
        }
        const body: ApiResponse = await response.json();
        if (body.publication_state !== "STAGING_READ_ONLY" || !Array.isArray(body.items)) {
          throw new Error("Réponse inattendue de l'API NIM/CET1.");
        }
        if (!controller.signal.aborted) setResult(body);
      } catch (cause) {
        if (!controller.signal.aborted) {
          setError(cause instanceof Error ? cause.message : "Erreur de chargement des indicateurs.");
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void load();
    return () => controller.abort();
  }, [bankA, bankB, year]);

  return (
    <section className="mt-8 rounded-2xl border border-white/10 bg-[#101a2c] p-6 md:p-8" aria-label="NIM et CET1 — audit SEC">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-cyan-400">Audit SEC · étude pilote</p>
          <h3 className="mt-2 text-xl font-semibold text-white">NIM &amp; CET1 · FY {year}</h3>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">
            Indicateurs extraits des rapports annuels SEC. Périmètre : Wells Fargo et Citigroup, 2020–2025.
          </p>
        </div>
        <span className="rounded-full border border-amber-400/30 bg-amber-400/10 px-3 py-2 text-xs font-medium text-amber-300">
          Données de préparation · non certifiées
        </span>
      </div>

      {!selectedBanks.length ? (
        <p className="mt-5 rounded-xl border border-white/10 bg-[#0b1423] p-4 text-sm text-slate-300">
          Choisis Wells Fargo (WFC) ou Citigroup (C) dans la comparaison, puis clique sur « Compare Banks » pour consulter ce module pilote.
        </p>
      ) : loading ? (
        <p className="mt-5 text-sm text-cyan-300" role="status">Chargement des preuves NIM/CET1…</p>
      ) : error ? (
        <p className="mt-5 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-300" role="alert">{error}</p>
      ) : result ? (
        <>
                    
          <div
            className={`mt-6 grid gap-5 ${
              selectedBanks.length === 2 ? "xl:grid-cols-2" : ""
            }`}
          >

            {selectedBanks.map((bank) => {
              const rows = result.items.filter((item) => item.bank === bank && item.year === year);
              return (
                <div key={bank} className="min-w-0">
                  <h4 className="mb-3 text-base font-semibold text-slate-100">{BANK_NAMES[bank]} ({bank})</h4>
                  <div
                    className={`grid gap-3 ${
                      selectedBanks.length === 1 ? "md:grid-cols-2" : ""
                    }`}
                  >

                    {(["NIM", "CET1"] as const).map((metric) => {
                      const item = rows.find((row) => row.metric === metric);
                      return item ? (
                        <IndicatorCard key={`${bank}-${metric}`} item={item} />
                      ) : (
                        <p key={`${bank}-${metric}`} className="rounded-xl border border-white/10 p-5 text-sm text-amber-300">
                          {metric} : valeur absente de l&apos;audit SEC local.
                        </p>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
          <p className="mt-5 text-xs leading-5 text-slate-400">
            {result.warning || "Les chiffres ne constituent pas une certification indépendante."}
            {selectedBanks.length === 1 && " Seule la banque prise en charge est affichée dans ce module."}
          </p>
        </>
      ) : null}
    </section>
  );
}
