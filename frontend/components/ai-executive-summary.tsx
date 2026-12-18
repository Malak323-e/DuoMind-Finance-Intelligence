import type { ReactNode } from "react";

export type SummaryParagraph = {
  topic: "overview" | "comparison" | "trend" | "watch" | "conclusion";
  writer?: string;
  text: string;
  fact_ids: string[];
};

const TOPIC = {
  overview: ["", ""],
  comparison: ["Écarts entre banques", "Bank comparison"],
  trend: ["Tendances", "Trends"],
  watch: ["Points de vigilance", "Points to monitor"],
  conclusion: ["Lecture d’ensemble", "Overall assessment"],
} as const;

export function SummaryText({ paragraphs, english }: { paragraphs: SummaryParagraph[]; english: boolean }) {
  return <div className="space-y-3 leading-relaxed">
    {paragraphs.map((paragraph, index) => <div key={index}>
      {(index === 0 || paragraph.topic !== paragraphs[index - 1].topic) && TOPIC[paragraph.topic][0] &&
        <h5 className="mb-1 font-semibold text-violet-200">{TOPIC[paragraph.topic][english ? 1 : 0]}</h5>}
      <p>{paragraph.text}</p>
      {paragraph.writer && paragraphs.some(p => p.writer !== paragraph.writer) && <small className="text-slate-400">{paragraph.writer}</small>}
    </div>)}
  </div>;
}

export default function AIExecutiveSummary({ children, english, actions, title }: { title?: string; children: ReactNode; english: boolean; actions?: ReactNode }) {
  return <div className="rounded-xl border border-violet-400/25 bg-violet-400/[0.06] p-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <h4 className="flex items-center gap-2 font-semibold text-violet-100">
        <span aria-hidden="true" className="text-violet-300">✦</span>
        {title ?? (english ? "Executive summary" : "Synthèse exécutive")}
      </h4>
      {actions}
    </div>
    <div className="mt-2 space-y-3 text-sm leading-relaxed text-slate-200">{children}</div>
  </div>;
}
