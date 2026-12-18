export const versions = ["v4", "v3", "v2", "v1"] as const;
export type Version = typeof versions[number];
export type Run = {
  protocol: string; case: number | string; group: string; strategy: string; question: string;
  banks: string[]; status: string; success: boolean | null; ms: number; model?: string;
  model_calls: number; tool_calls?: number; partial: boolean; corrected?: boolean | null;
  fallback?: boolean; revisions: number; rejections: number; resident: boolean | null;
  numeric_total?: number; numeric_hits?: number; numeric_provenance_hits?: number;
  citations?: number; citations_valid?: number; displayed_quotes_valid?: number; topic_hits?: number;
  pair_matched?: boolean;
};
export type Index = {
  runs: Record<Version, Run[]>;
  conditions: { model: string; ollama: string; timeout_s: number; attempts: Record<string, number>;
    options: {temperature: number; num_ctx: number; num_predict: number}; free_options: {num_predict: number} };
  pilot: {case: string; strategy: string; displayed_valid_v4: string; success_v4: string}[];
};
export const runKey = (r: Pick<Run, "case" | "strategy">) => r.case + "-" + r.strategy;
export const withTools = (r: Run) => ["tools_once", "tools_reflection"].includes(r.strategy);
export const isFallback = (r: Run) => !!r.fallback || r.status === "extractive_fallback";
export const passed = (r: Run) => r.success === true && !isFallback(r);
export function verdict(r: Run) {
  return isFallback(r) ? "fallback" : r.success === null ? "unscored" : passed(r) ? "pass" : "fail";
}
export function median(values: number[]) {
  const sorted = [...values].sort((a,b) => a-b);
  if (!sorted.length) return null;
  const half = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[half] : (sorted[half-1] + sorted[half]) / 2;
}
export function aggregate(rows: Run[]) {
  const sum = (get: (r: Run) => number | undefined) => rows.reduce((n,r) => n + (get(r) ?? 0), 0);
  const assessed = rows.filter(r => typeof r.success === "boolean");
  const success = assessed.filter(passed).length;
  return {
    questions: new Set(rows.map(r => r.case)).size, count: rows.length,
    scored: assessed.length, success, unscored: rows.length-assessed.length,
    rate: assessed.length ? 100*success/assessed.length : null,
    values: sum(r => r.numeric_hits), total: sum(r => r.numeric_total),
    provenance: sum(r => r.numeric_provenance_hits), citations: sum(r => r.citations),
    authentic: rows.some(r => r.citations && r.displayed_quotes_valid == null) ? null : sum(r => r.displayed_quotes_valid),
    topicHits: sum(r => r.topic_hits), corrections: rows.filter(r => r.corrected && passed(r)).length,
    fallbacks: rows.filter(isFallback).length, rejected: sum(r => r.rejections), revisions: sum(r => r.revisions),
    calls: sum(r => r.model_calls), latency: median(rows.map(r => r.ms)),
  };
}
export function pilotRows(data: Index) {
  const original = new Set(data.runs.v1.map(r => r.question));
  const keys = new Set(data.pilot.map(runKey));
  return data.runs.v3.filter(r => !original.has(r.question) && keys.has(runKey(r)));
}
export function filterRuns(rows: Run[], query: string, strategy: string, status: string) {
  const words = query.trim().toLowerCase().split(/\s+/);
  return rows.filter(r => {
    const label = [r.question, r.case, "Q"+r.case, ...r.banks, r.strategy].join(" ").toLowerCase();
    return words.every(w => label.includes(w)) && (!strategy || r.strategy === strategy)
      && (!status || verdict(r) === status || (status === "corrected" && r.corrected && passed(r)));
  });
}
export function validateIndex(data: Index) {
  for (const key of versions) {
    const rows = data.runs[key];
    if (!rows.length || new Set(rows.map(runKey)).size !== rows.length ||
      rows.some(r => !r.protocol || !Number.isFinite(r.ms) || r.ms < 0 ||
        (r.success !== null && typeof r.success !== "boolean") || (isFallback(r) && r.success))) throw Error("invalid results");
  }
  const original = new Map(data.runs.v1.map(r => [runKey(r), r.question]));
  for (const rows of [data.runs.v2, data.runs.v4]) {
    if (rows.length !== original.size || rows.some(r => original.get(runKey(r)) !== r.question)) throw Error("inconsistent runs");
  }
  if (!data.pilot.length || pilotRows(data).length !== data.pilot.length) throw Error("invalid pilot");
  return data;
}
