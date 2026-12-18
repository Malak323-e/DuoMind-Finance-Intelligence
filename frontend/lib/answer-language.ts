/** Conservative language detection for financial questions, not a translation model. */
export function isEnglish(question: string): boolean {
  const text = question.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const en = (text.match(/\b(what|which|how|does|between|from|the|and|their|profitability|financial|report|risk|net income|revenues)\b/g) ?? []).length;
  const fr = (text.match(/\b(que|quel|quels|quelle|quelles|entre|avec|pour|dans|les|des|une|leurs|et|risques|rentabilite|resultat|revenus|rapport|montre|explique)\b/g) ?? []).length;
  return en > fr;
}

const LABELS: Record<string, string> = {
  "Revenus nets totaux": "Total net revenue",
  "Résultat net (part du groupe)": "Net income attributable to the parent",
  "ROE (résultat net / capitaux propres moyens)": "ROE (net income / average equity)",
  "ROA (résultat net / actifs moyens)": "ROA (net income / average assets)",
  "Coefficient d'exploitation": "Efficiency ratio",
  "Total des actifs": "Total assets",
  "Total des passifs": "Total liabilities",
  "Bénéfice par action dilué": "Diluted earnings per share",
  "Revenu net d'intérêts (NII)": "Net interest income (NII)",
  "Revenus hors intérêts": "Noninterest income",
  "Charges hors intérêts": "Noninterest expense",
  "Résultat avant impôt": "Pretax income",
  "Dépôts": "Deposits",
  "Ratio CET1 (publié)": "Published CET1 ratio",
  "Marge nette d'intérêt (NIM, publiée)": "Published net interest margin",
};
export function metricLabel(label: string, english: boolean): string {
  return english ? (LABELS[label] ?? label) : label;
}
const NOTES: Record<string, string> = {
  "Valeur publiée (reported), non ajustée sur base FTE/managed.": "Reported value, without FTE or managed-basis adjustments.",
  "Revenus nets des charges d'intérêts ; le concept XBRL utilisé diffère selon la banque.": "Revenue net of interest expense; the XBRL concept differs by bank.",
  "Une valeur négative correspond à une reprise nette. Disponible seulement pour les banques qui balisent cette ligne avec le concept standard ; sinon non calculée.": "A negative value is a net release. Available only when the bank tags this line with the standard concept; otherwise not calculated.",
  "Définition propre à chaque banque (base FTE ou non) : comparer avec prudence.": "Each bank uses its own definition, which may be FTE-adjusted; compare cautiously.",
  "Approche réglementaire propre à chaque banque (standardisée ou avancée).": "Each bank uses its own regulatory approach (standardized or advanced).",
  "Calcul DuoMind simplifié (moyenne début/fin d'exercice) ; non publié par la banque.": "Simplified DuoMind calculation using opening and closing averages.",
  "Calcul DuoMind simplifié ; différent du ROE/ROTCE publié par chaque banque.": "Simplified DuoMind calculation; it differs from the ROE/ROTCE reported by each bank.",
};
export function metricNote(note: string, english: boolean): string {
  return english ? (NOTES[note] ?? note) : note.replace(" ; non publié par la banque.", ".");
}
/** Format already-rendered values; does not recompute or round financial data. */
export function displayValue(value: string | undefined, english: boolean): string {
  if (!value) return "";
  if (!english) return value;
  const normalized = value.replace(/[\u00a0\u202f ]/g, "");
  const billion = normalized.match(/^(-?[\d.,]+)Md\$$/);
  if (billion) return `$${billion[1].replace(/,/g, ".")} billion`;
  const pct = normalized.match(/^(-?[\d.,]+)%$/);
  if (pct) return `${pct[1].replace(/,/g, ".")}%`;
  return value;
}

const BANK_COLORS: Record<string, string> = {
  JPM: "#22d3ee", BAC: "#a78bfa", WFC: "#f59e0b",
  C: "#34d399", GS: "#fb7185", MS: "#60a5fa",
};
export function bankColor(name: string): string | undefined {
  return BANK_COLORS[name.toUpperCase()];
}
