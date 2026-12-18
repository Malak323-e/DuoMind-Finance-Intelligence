const aliases: Record<string, RegExp> = {
  JPM: /\b(?:JPM|JPMorgan(?: Chase)?)\b/gi,
  BAC: /\b(?:BAC|Bank of America|BofA)\b/gi,
  WFC: /\b(?:WFC|Wells Fargo)\b/gi,
  C: /(?<![A-Za-z])C(?![A-Za-z'])|\b(?:Citigroup|Citibank|Citi)\b/gi,
  GS: /\b(?:GS|Goldman Sachs)\b/gi,
  MS: /\b(?:MS|Morgan Stanley)\b/gi,
};

/** Replace one explicit field or add a missing field; do not guess for multiples. */
export function applyClarification(question: string, choice: string, addBank = false): string {
  const text = question.trim().replace(/[?.!]+$/, "").trimEnd();
  if (/^20\d\d$/.test(choice)) {
    const years = text.match(/\b20\d\d\b/g) ?? [];
    if (new Set(years).size > 1) return question;
    return years.length ? text.replace(/\b20\d\d\b/, choice) : `${text} ${choice}`;
  }
  if (choice in aliases) {
    const found = Object.entries(aliases).filter(([, pattern]) => { pattern.lastIndex = 0; return pattern.test(text); });
    if (found.length > 1) return question;
    if (found.length === 1) {
      if (found[0][0] === choice) return text;
      if (addBank) return `${text} et ${choice}`;
      found[0][1].lastIndex = 0;
      return text.replace(found[0][1], choice);
    }
    return `${text} ${choice}`;
  }
  return text.toLowerCase().includes(choice.toLowerCase()) ? text : `${text} ${choice}`;
}
