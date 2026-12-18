// Optional live check; uses the same question, bank, year and local index for all modes.
import assert from "node:assert/strict";
const base = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
const question = process.env.DUOMIND_TEST_QUESTION ?? "What does Citigroup report about credit risk in 2025?";
const expectedBank = process.env.DUOMIND_TEST_BANK ?? "C";
const expectedYear = Number(process.env.DUOMIND_TEST_YEAR ?? 2025);
const results = [];
for (const research_mode of ["auto", "documentary", "agentic"]) {
  const response = await fetch(base + "/api/assistant/ask", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, research_mode }),
    signal: AbortSignal.timeout(90000),
  });
  assert.equal(response.status, 200);
  const output = await response.json();
  const result = output.results[0];
  assert.ok(result, JSON.stringify(output));
  const evidence = result.data.sources.map(s => [s.bank, s.year, s.document, s.sha256, s.chunk_id]);
  assert.ok(evidence.every(s => s[0] === expectedBank && s[1] === expectedYear));
  const trace = result.data.agent_trace;
  if (research_mode === "documentary") {
    assert.equal(result.data.execution_mode, "documentary");
    assert.equal(trace.some(t => t.agent === "AnalystAgent"), false);
  } else assert.equal(result.data.execution_mode, "agentic");
  results.push({ research_mode, tool: result.tool, status: result.data.status, evidence, trace });
}
assert.ok(results[0].evidence.length, "No local evidence; test is inconclusive");
assert.deepEqual(results[0].evidence, results[1].evidence);
assert.deepEqual(results[1].evidence, results[2].evidence);
console.log(JSON.stringify(results.map(({ research_mode, tool, status, evidence, trace }) =>
  ({ research_mode, tool, status, sources: evidence.length, trace })), null, 2));
