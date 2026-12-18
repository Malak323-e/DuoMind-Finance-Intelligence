export type ResearchReport = "auto" | "annual" | "10-K" | "EX-13" | "10-Q";
export type ResearchMode = "documentary" | "agentic";
export type ResearchScope = { bank: string | null; year: number | null; report: ResearchReport; quarter: number | null; mode: ResearchMode };
export type IndexedFiling = { bank: string; year: number; chunk_count: number; doc_type?: string; quarter?: number };
export type ResearchCorpus = { ready: boolean; corpus: { annual: IndexedFiling[]; quarterly: IndexedFiling[] } };
type Localized = [fr: string, en: string];

export type ResearchExample = Pick<ResearchScope, "bank" | "year" | "report" | "quarter"> & {
  id: string; label: Localized; question: Localized; icon: string;
};

export const RESEARCH_EXAMPLES: ResearchExample[] = [
  { id: "credit", bank: "BAC", year: 2025, report: "10-Q", quarter: 2, icon: "risk-intelligence",
    label: ["Risque de crédit", "Credit risk"],
    question: ["Que dit BAC sur le risque de crédit au T2 2025 ?", "What does BAC report about credit risk in Q2 2025?"] },
  { id: "liquidity", bank: "JPM", year: 2024, report: "10-K", quarter: null, icon: "financial-comparison",
    label: ["Risque de liquidité", "Liquidity risk"],
    question: ["Quels risques de liquidité JPMorgan rapporte-t-elle dans son 10-K 2024 ?", "What liquidity risks does JPMorgan report in its 2024 10-K?"] },
  { id: "market", bank: "WFC", year: 2024, report: "annual", quarter: null, icon: "risk-intelligence",
    label: ["Risque de marché", "Market risk"],
    question: ["Quels risques de marché Wells Fargo signale-t-elle en 2024 ?", "What market risks does Wells Fargo disclose in 2024?"] },
  { id: "operational", bank: "WFC", year: 2025, report: "annual", quarter: null, icon: "settings",
    label: ["Risque opérationnel", "Operational risk"],
    question: ["Que dit Wells Fargo sur le risque opérationnel en 2025 ?", "What does Wells Fargo report about operational risk in 2025?"] },
  { id: "cybersecurity", bank: "MS", year: 2025, report: "annual", quarter: null, icon: "risk-intelligence",
    label: ["Cybersécurité", "Cybersecurity risk"],
    question: ["Quels risques de cybersécurité Morgan Stanley présente-t-elle en 2025 ?", "What cybersecurity risks does Morgan Stanley report in 2025?"] },
  { id: "regulatory", bank: "C", year: 2024, report: "annual", quarter: null, icon: "evaluation-lab",
    label: ["Risque réglementaire", "Regulatory risk"],
    question: ["Quels risques réglementaires Citigroup signale-t-elle en 2024 ?", "What regulatory risks does Citigroup disclose in 2024?"] },
  { id: "profitability", bank: "GS", year: 2025, report: "annual", quarter: null, icon: "financial-comparison",
    label: ["Rentabilité", "Profitability"],
    question: ["Quels facteurs ont pesé sur la rentabilité de Goldman Sachs en 2025 ?", "What factors affected Goldman Sachs profitability in 2025?"] },
  { id: "performance", bank: "BAC", year: 2025, report: "annual", quarter: null, icon: "company-explorer",
    label: ["Performance financière", "Financial performance"],
    question: ["Que dit BAC sur sa performance financière en 2025 ?", "What does BAC report about its financial performance in 2025?"] },
  { id: "cet1", bank: "JPM", year: 2025, report: "annual", quarter: null, icon: "evaluation-lab",
    label: ["Capital et solvabilité", "Capital and solvency"],
    question: ["Que dit JPM sur le CET1 en 2025 ?", "What does JPM report about Common Equity Tier 1 in 2025?"] },
];

export const DEFAULT_SCOPE: ResearchScope = { bank: null, year: null, report: "auto", quarter: null, mode: "documentary" };

export function localized(text: Localized, english: boolean) { return text[english ? 1 : 0]; }

export function reportLabel(report: ResearchReport, english: boolean) {
  if (report === "auto") return english ? "Automatic" : "Automatique";
  if (report === "annual") return english ? "Annual · 10-K / EX-13" : "Annuel · 10-K / EX-13";
  if (report === "10-Q") return english ? "Quarterly · 10-Q" : "Trimestriel · 10-Q";
  return report;
}

export function exampleIsIndexed(example: ResearchExample, corpus: ResearchCorpus) {
  const filings = example.report === "10-Q" ? corpus.corpus.quarterly : corpus.corpus.annual;
  return filings.some(f => f.bank === example.bank && f.year === example.year &&
    (example.report === "10-Q" ? f.quarter === example.quarter : example.report === "annual" || f.doc_type === example.report));
}

const CLARIFICATIONS: Record<string, Localized> = {
  bank_ambiguous: ["Précisez une seule banque. Par exemple, indiquez JPMorgan Chase ou Morgan Stanley plutôt que « Morgan ».", "Specify one bank. For example, use JPMorgan Chase or Morgan Stanley instead of “Morgan”."],
  bank_not_identified: ["La banque nommée n’a pas été reconnue. Indiquez une banque couverte, ou retirez son nom de la question et utilisez le filtre Banque.", "The named bank was not recognized. Use a covered bank name, or remove the name from the question and use the Bank filter."],
  bank_conflict: ["La banque dans la question diffère du filtre. Alignez les deux ou choisissez Toutes.", "The bank in the question differs from the filter. Align them or choose All banks."],
  year_conflict: ["Précisez un seul exercice et alignez-le sur le filtre d’année.", "Specify one reporting year and align it with the year filter."],
  outside_corpus: ["Choisissez une banque couverte et un exercice entre 2020 et 2025.", "Choose a covered bank and a reporting year from 2020 to 2025."],
  report_conflict: ["Le type de rapport dans la question diffère du filtre. Alignez-les ou choisissez Automatique.", "The report type in the question differs from the filter. Align them or select Automatic."],
  quarter_conflict: ["Précisez un trimestre unique et alignez-le sur le filtre.", "Specify one quarter and align it with the filter."],
  quarter_required: ["Pour un 10-Q, indiquez une banque, l’année et un trimestre de T1 à T3. Pour le T4, consultez le rapport annuel.", "For a 10-Q, specify a bank, year and Q1–Q3. For Q4, use the annual filing."],
  section_unsupported: ["Le filtre par section du 10-Q n’est pas validé. Reformulez sans mention de section ou utilisez le filtre Texte de section sur les extraits récupérés.", "Section-boundary filtering is unavailable for 10-Qs. Rephrase without a section or use the Section text filter on retrieved excerpts."],
  quarterly_documentary_only: ["Pour cette recherche 10-Q, sélectionnez Passages documentaires.", "Select Documentary passages for this 10-Q search."],
  topic_ambiguous: ["Plusieurs sujets sont mentionnés. Choisissez un sujet précis ou lancez une recherche pour chacun.", "Several topics were mentioned. Choose one or search for each separately."],
  topic_required: ["Précisez un sujet, par exemple risque de crédit, CET1 ou rentabilité. Vous pouvez partir d’une question suggérée.", "Specify a topic such as credit risk, CET1 or profitability. You can start with a suggested question."],
};

export function clarificationText(reason: string | undefined, english: boolean) {
  return localized(CLARIFICATIONS[reason ?? ""] ?? CLARIFICATIONS.topic_required, english);
}

export function searchState(status: string, english: boolean, hiddenByFilters: boolean, partial = false, reason?: string): string {
  if (hiddenByFilters) return english ? "The passage filters hide all retrieved results." : "Les filtres sur les passages masquent tous les résultats récupérés.";
  if (status === "extractive_fallback" && (reason === "LLM_UNAVAILABLE" || reason === "INVALID_LOCAL_MODEL_CONFIG")) {
    return english ? "The local model is unavailable. Browse the retrieved excerpts below." : "Le modèle local est indisponible. Les extraits récupérés restent consultables.";
  }
  const labels: Record<string, Localized> = {
    documentary_retrieval: ["Passages documentaires trouvés", "Documentary passages found"],
    generated_grounded_checks_passed: partial ? ["Vérification partielle des extraits", "Extracts partially verified"] : ["Extraits vérifiés textuellement", "Extracts passed textual checks"],
    documentary_table_fact_checked: ["Fait de tableau contrôlé", "Table fact checked"],
    extractive_fallback: ["La synthèse n’a pas passé la validation. Les extraits restent consultables.", "The synthesis did not pass validation. The excerpts are still available."],
    clarification_needed: ["Précision nécessaire", "Clarification needed"],
    scope_empty: ["Aucun dépôt indexé ne correspond à ce périmètre.", "No indexed filing matches this scope."],
    index_unavailable: ["Index documentaire indisponible", "Document index unavailable"],
    no_evidence: ["Aucun passage pertinent n’a été identifié dans les documents interrogés.", "No relevant passage was identified in the filings searched."],
  };
  return localized(labels[status] ?? ["Résultat de recherche", "Search result"], english);
}
