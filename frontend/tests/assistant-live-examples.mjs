// Runs actual requests against a locally running backend; no expected financial values.
import { isEnglish } from "../lib/answer-language.ts";

const questions = [
  "Compare la rentabilité de JPMorgan et Bank of America en 2025.",
  "Montre l'évolution du résultat net de Wells Fargo entre 2020 et 2025.",
  "Compare les revenus, le résultat net et le ROE de JPMorgan et Bank of America en 2025.",
  "Quels sont les principaux risques de crédit mentionnés par Citigroup en 2025 ?",
  "Que dit Goldman Sachs sur le risque de marché en 2023 ?",
  "Compare la rentabilité de JPMorgan et Bank of America en 2025 et explique les principaux risques mentionnés dans leurs rapports.",
  "Compare les résultats financiers de Citigroup et Wells Fargo en 2024 et explique leur exposition au risque de crédit.",
  "Compare JPMorgan and Bank of America's profitability in 2025.",
  "What does Citigroup report about credit risk in 2025?",
  "Compare JPMorgan and Bank of America's financial performance in 2025 and explain their major reported risks.",
  "Que dit le rapport ?",
  "Compare le CET1 de JPMorgan et Bank of America en 2024.",
];

async function run(question, index) {
  const started = Date.now();
  try {
    const response = await fetch((process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000") + "/api/assistant/ask", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }), signal: AbortSignal.timeout(180000),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    return {
      number: index + 1, question, language: isEnglish(question) ? "EN" : "FR",
      status: data.status, time_ms: Date.now() - started, clarification: data.plan.clarification,
      tools: data.trace,
      results: data.results.map(({ tool, arguments: args, data: item }) => ({
        tool, bank: args.bank, status: item.status, answer: item.narrative ?? item.answer,
        issues: item.issues, verification: item.verification, comparability: item.comparability,
        cells: item.results?.flatMap(block => block.cells.map(cell => ({ metric: block.metric, ticker: cell.ticker, period: cell.period, status: cell.status }))),
        sources: item.sources?.map(s => ({ id: s.source_id, bank: s.bank, year: s.year, excerpt: s.excerpt.slice(0, 300) })),
        trace: item.agent_trace,
      })),
    };
  } catch (error) { return { number: index + 1, question, error: String(error), time_ms: Date.now() - started }; }
}

// One request at a time limits Ollama load and preserves meaningful timings.
const selected = process.env.DUOMIND_CASES?.split(",").map(Number);
for (const [index, question] of questions.entries()) {
  if (selected && !selected.includes(index + 1)) continue;
  const output = await run(question, index);
  if (process.env.DUOMIND_SUMMARY && output.results) {
    output.results = output.results.map(item => ({
      tool: item.tool, bank: item.bank, status: item.status,
      verification: item.verification?.reason ?? item.verification?.passed,
      partial: item.verification?.partial, missing: item.cells?.filter(c => c.status !== "ok").length,
      answer: item.answer?.slice(0, 500), issues: item.issues, comparability: item.comparability,
    }));
  }
  console.log(JSON.stringify(output));
}
