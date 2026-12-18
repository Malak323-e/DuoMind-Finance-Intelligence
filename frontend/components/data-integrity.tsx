import { financialReason, methodDetail, statusLabel, valueStatus, type IntegrityStatus } from "../lib/data-integrity";
import { displayValue } from "../lib/answer-language";

export function DataStatus({ statuses, english, detail, compact }: {
  statuses: IntegrityStatus[]; english: boolean; detail?: string | null; compact?: boolean;
}) {
  return <div className="space-y-1">
    <div className="flex flex-wrap items-center gap-1.5">
      {statuses.map(status => <span key={status} title={detail ?? undefined} data-data-status={status} className={`inline-flex max-w-full rounded-md border px-2 py-0.5 text-xs font-medium ${status === "published" || status === "calculated" ? "border-cyan-400/20 bg-cyan-400/5 text-cyan-100" : status === "review" ? "border-amber-400/25 bg-amber-400/5 text-amber-200" : "border-slate-400/25 bg-slate-400/5 text-slate-200"}`}>
        {statusLabel(status, english)}
      </span>)}
      {compact && detail && <details className="max-w-full text-xs text-slate-300 open:basis-full" title={detail}>
        <summary aria-label={english ? "Why this status?" : "Pourquoi ce statut ?"} className="w-fit cursor-pointer list-none rounded-full border border-slate-500 px-1.5 text-slate-200 focus-visible:outline-2 focus-visible:outline-cyan-300">?</summary>
        <p className="mt-1 max-w-64 [overflow-wrap:anywhere]">{detail}</p>
      </details>}
    </div>
    {detail && !compact && <p className="text-xs leading-relaxed text-slate-300" title={detail}>{detail}</p>}
  </div>;
}

export type AnalystCell = { status: string; display?: string; method?: string; confidence?: string; formula?: string; code?: string; reason?: string; evidence?: string[]; warnings?: string[] };

export function AnalystValue({ cell, english }: { cell: AnalystCell; english: boolean }) {
  const hasValue = cell.status === "ok" && cell.display != null;
  const detail = hasValue ? cell.formula ?? methodDetail(cell.method, english) : financialReason(cell.reason, english, cell.code);
  const statuses = valueStatus({ hasValue, method: cell.method, hasSecSource: !!cell.evidence?.length, quality: cell.confidence });
  return <div className="space-y-1">
    {hasValue && <div className="font-medium tabular-nums">{displayValue(cell.display, english)}</div>}
    <DataStatus statuses={statuses} english={english} detail={detail} compact={hasValue} />
  </div>;
}

const COMMITMENTS = [
  ["Sources officielles SEC EDGAR", "Official SEC EDGAR sources"],
  ["Traçabilité jusqu’au dépôt et à la période", "Traceability to the filing and period"],
  ["Aucune valeur financière inventée", "No fabricated financial figures"],
  ["Calculs déterministes et méthodes documentées", "Deterministic calculations with documented methods"],
  ["Données publiées et calculées identifiées", "Reported and calculated figures clearly identified"],
  ["Limites de couverture signalées", "Coverage limitations made visible"],
] as const;

export function DataIntegrity({ english }: { english: boolean }) {
  return <section id="data-integrity" aria-labelledby="data-integrity-title" className="overflow-hidden rounded-2xl border border-cyan-300/20 bg-linear-to-br from-[#122438] to-[#0e1828] p-5 md:p-7">
    <h3 id="data-integrity-title" className="text-xl font-semibold text-slate-50">Data Integrity &amp; Transparency</h3>
    <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-300">{english ? "Check how each figure was obtained and what the available sources support." : "Vérifiez comment chaque chiffre a été obtenu et ce que les sources disponibles permettent d’établir."}</p>
    <ul className="mt-5 grid gap-px overflow-hidden rounded-xl border border-white/10 bg-white/10 md:grid-cols-2">
      {COMMITMENTS.map(([fr, en]) => <li key={fr} className="flex items-start gap-3 bg-[#101c2d] px-4 py-3 text-sm leading-relaxed text-slate-200"><span aria-hidden="true" className="mt-2 size-1.5 shrink-0 rounded-full bg-cyan-300" />{english ? en : fr}</li>)}
    </ul>
  </section>;
}
