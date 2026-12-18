import { financialReason } from "../lib/data-integrity";
import { metricLabel } from "../lib/answer-language";

type Value = { bank: string; status: "available" | "unavailable"; display?: string; reason?: string; code?: string; references?: string[] };
type FinancialRow = {
  label: string; metric: string; period: string; values: Value[];
  comparison_status?: "available" | "blocked" | "insufficient";
  differences?: { first: string; second: string; display: string }[];
};
type Excerpt = { reference: string; quote: string; url?: string | null; document: string; accession?: string | null };
export type AnswerParagraph = { writer?: string; text: string; references: string[]; quote?: string };
type Documentary = {
  bank: string; year: number; quarter?: number | null; level: "text_checked" | "documentary" | "fallback" | "unavailable";
  facets: Record<string, string[]>; excerpts: Excerpt[];
  topics?: Record<string, string[]>;
  income_driver_not_established?: boolean;
  factors?: { driver: string; direction: "increase" | "decrease"; reference: string }[];
};
export type AssistantSynthesis = {
  briefing?: {origin:string; model?:string; reason?:string};
  financial_provenance?: Record<"fr" | "en", {label: Record<"fr" | "en", string>}>;
  coverage?: {expected_cells: number; available_cells: number; unavailable_cells: number};
  financial: FinancialRow[]; documentary: Documentary[]; shared_facets: Record<string, string[]>;
  financial_expected: boolean; comparison: boolean;
  narrative?: { fr: AnswerParagraph[]; en: AnswerParagraph[] };
};

const FACETS: Record<string, [string, string]> = {
  exposure: ["Exposition", "Exposure"], consequence: ["Conséquences possibles", "Possible consequences"],
  management: ["Gestion du risque", "Risk management"],
};
const TOPICS: Record<string, [string, string]> = {
  credit: ["Crédit", "Credit"], market: ["Marché", "Market"], liquidity: ["Liquidité", "Liquidity"],
  operational: ["Opérations", "Operations"], cybersecurity: ["Cybersécurité", "Cybersecurity"],
  regulatory: ["Réglementation", "Regulation"], interest_rate: ["Taux d’intérêt", "Interest rates"],
  capital: ["Capital et solvabilité", "Capital and solvency"],
};
const LEVELS = {
  text_checked: ["Extraits vérifiés textuellement", "Text-checked excerpts"],
  documentary: ["Extraits documentaires", "Documentary excerpts"],
  fallback: ["Repli sur les extraits SEC", "Fallback to SEC excerpts"],
  unavailable: ["Aucun extrait exploitable pour cette synthèse", "No usable excerpt for this summary"],
};
const DRIVERS: Record<string, [string, string]> = {
  noninterest_income: ["des revenus hors intérêts", "in noninterest income"], interest_income: ["du revenu net d’intérêts", "in net interest income"],
  credit_loss_provision: ["de la provision pour pertes de crédit", "in the provision for credit losses"],
  noninterest_expense: ["des charges hors intérêts", "in noninterest expense"], income_tax_expense: ["de la charge d’impôt", "in income tax expense"],
};

function References({ references }: { references?: string[] }) {
  return references?.map(ref => <span key={ref} className="ml-1 inline-block text-xs text-cyan-200">[{ref}]</span>);
}

export function AnswerParagraphs({ items, english }: { items: AnswerParagraph[]; english: boolean }) {
  return <div className="space-y-3 leading-relaxed">{items.map((item, index) => <div key={index}>
    <p>{item.text}</p>
    {item.writer && items.some(p => p.writer && p.writer !== item.writer) && <small className="text-slate-400">{item.writer}</small>}
    {item.quote && <blockquote lang="en" className="mt-2 border-l-2 border-violet-400/50 pl-3 text-slate-300">{item.quote}</blockquote>}
    {item.references.length > 0 && <details className="mt-1 text-xs">
      <summary className="cursor-pointer text-cyan-200">{english ? "Supporting references" : "Références utilisées"}</summary>
      <References references={item.references} />
    </details>}
  </div>)}</div>;
}

export function Synthesis({ value, english, partial }: { value: AssistantSynthesis; english: boolean; partial: boolean }) {
  const { financial, documentary, shared_facets, financial_expected, comparison } = value;
  const lang = english ? 1 : 0;
  const noValue = english ? "Value unavailable" : "Valeur indisponible";
  const common = Object.entries(shared_facets);
  const paragraphs = value.narrative?.[english ? "en" : "fr"] ?? [];
  return <div className="mt-3 space-y-4 rounded-xl border border-cyan-400/25 bg-[#0d182a] p-4" aria-label={english ? "Evidence-based summary" : "Synthèse fondée sur les preuves"}>
    {financial_expected && value.financial_provenance && <p className="text-xs text-violet-200" data-testid="financial-provenance">
      {value.financial_provenance[english ? "en" : "fr"].label[english ? "en" : "fr"]}
    </p>}
    {value.coverage && financial_expected && <p className="text-xs text-slate-300">
      {english ? "Documented financial values" : "Valeurs financières documentées"} · {value.coverage.available_cells}/{value.coverage.expected_cells}
      {value.coverage.unavailable_cells > 0 && ` · ${value.coverage.unavailable_cells} ${english ? "unavailable" : "indisponible(s)"}`}
    </p>}
    {paragraphs.length > 0 && <div data-testid="assistant-narrative">
      <h4 className="mb-2 font-semibold text-cyan-100">{english ? "Answer" : "Réponse"}</h4>
      <AnswerParagraphs items={paragraphs} english={english} />
    </div>}
    {partial && <p className="text-amber-200">{english ? "Partial answer. Available evidence is shown for each metric and bank." : "Réponse partielle. Les preuves disponibles sont indiquées pour chaque indicateur et chaque banque."}</p>}
    {financial.length > 0 && <details open={paragraphs.length === 0}><summary className="cursor-pointer text-cyan-200">
      {english ? "Findings by indicator" : "Constats par indicateur"}
    </summary><ul className="mt-2 grid gap-2 md:grid-cols-2">
      {financial.map(row => <li className="rounded-lg border border-white/10 p-3" key={row.metric + row.period}>
        <p className="font-medium">{metricLabel(row.label, english)} · {row.period}</p>
        {row.values.map(v => <p key={v.bank} className="mt-1">{v.bank} · {v.display ?? noValue}{v.reason && ` · ${financialReason(v.reason, english, v.code)}`}<References references={v.references} /></p>)}
        {row.differences?.map(d => <p className="mt-2 text-slate-300" key={d.second}>{english ? "Difference" : "Écart"} {d.first} / {d.second} · {d.display}</p>)}
        {row.comparison_status === "blocked" && <p className="mt-2 text-amber-200">{english ? "Comparison blocked by comparability checks" : "Comparaison bloquée par les contrôles de comparabilité"}</p>}
        {row.comparison_status === "insufficient" && <p className="mt-2 text-slate-300">{english ? "Insufficient comparable values" : "Valeurs comparables insuffisantes"}</p>}
      </li>)}
    </ul></details>}
    {financial_expected && !financial.length && <p>{english ? "No financial result passed the checks for this summary." : "Aucun résultat financier exploitable pour cette synthèse."}</p>}
    {documentary.length > 0 && <div className="space-y-2">
      <h4 className="font-medium">{comparison ? (english ? "Comparison of SEC disclosures" : "Comparaison des informations SEC") : (english ? "What the SEC filing says" : "Ce que le rapport SEC indique")}</h4>
      {common.length > 0 && <p>{english ? "Aspects cited in both sets of excerpts" : "Aspects cités dans les extraits des deux banques"} · {common.map(([k, refs], i) => <span key={k}>{i > 0 && " · "}{FACETS[k]?.[lang] ?? k}<References references={refs} /></span>)}</p>}
      {comparison && !common.length && <p className="text-slate-300">{english ? "The selected excerpts do not establish a shared aspect." : "Les extraits retenus ne permettent pas d’établir un aspect commun."}</p>}
      <div className={documentary.length > 1 ? "grid gap-3 lg:grid-cols-2" : "max-w-3xl"}>{documentary.map(d => <div key={d.bank} className="min-w-0 space-y-2 rounded-lg border border-white/10 p-3">
        <p className="font-medium">{d.bank} · {d.quarter ? `Q${d.quarter} ${d.year}` : `FY${d.year}`}</p>
        <p className="text-xs text-slate-300">{LEVELS[d.level][lang]}</p>
        {d.income_driver_not_established && <p className="text-xs text-amber-200">{english ? "The excerpts give context. No explicit explanation of the change in net income was established." : "Les extraits donnent du contexte. Aucune explication explicite de la variation du résultat net n’a été établie."}</p>}
        {d.topics && Object.keys(d.topics).length > 0 && <p className="text-xs text-slate-200">
          {english ? "Topics covered by these passages" : "Thèmes abordés dans ces passages"}
          {Object.entries(d.topics).filter(([topic]) => topic in TOPICS).map(([topic, refs]) => <span key={topic}> · {TOPICS[topic][lang]}<References references={refs} /></span>)}
        </p>}
        {d.factors?.length ? <div>
          <p className="text-xs font-medium">{english ? "Factors named in the filing" : "Facteurs cités dans le rapport"}</p>
          <ul className="mt-1 list-inside list-disc text-xs text-slate-200">{d.factors.map(factor => <li key={factor.driver + factor.direction + factor.reference}>
            {factor.direction === "increase" ? (english ? "Increase" : "Hausse") : (english ? "Decrease" : "Baisse")} {DRIVERS[factor.driver]?.[lang]}<References references={[factor.reference]} />
          </li>)}</ul>
        </div> : null}
        {Object.entries(d.facets).filter(([facet]) => !shared_facets[facet]).map(([facet, refs]) => <p key={facet} className="text-xs">{FACETS[facet]?.[lang] ?? facet}<References references={refs} /></p>)}
        {d.excerpts.map((e, i) => <figure key={e.reference + i} className="space-y-1">
          <blockquote lang="en" className="border-l-2 border-violet-400/50 pl-3 text-slate-200">{e.quote}</blockquote>
          <figcaption className="break-words text-xs text-cyan-200">{e.url?.startsWith("https://www.sec.gov/Archives/") ? <a href={e.url} target="_blank" rel="noreferrer" className="underline">[{e.reference}] {english ? "Original SEC filing" : "Dépôt SEC original"}</a> : `[${e.reference}] ${e.document}`}</figcaption>
        </figure>)}
      </div>)}</div>
      {financial.length > 0 && documentary.some(d => !d.factors?.length) && <p className="text-xs text-slate-300">{english ? "A link between these disclosures and the financial results requires separate evidence." : "Un lien entre ces passages et les résultats financiers exige une preuve distincte."}</p>}
    </div>}
  </div>;
}
