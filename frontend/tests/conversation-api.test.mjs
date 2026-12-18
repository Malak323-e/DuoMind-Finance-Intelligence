import test from "node:test";
import assert from "node:assert/strict";

const base = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
async function ask(payload) {
  const response = await fetch(base + "/api/assistant/ask", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  });
  assert.equal(response.status, 200);
  return response.json();
}

test("a real follow-up retains BAC and the financial topic while changing the year", async () => {
  const initial = await ask({ question: "Résultat net de BAC en 2021" });
  assert.deepEqual(initial.conversation_context.banks, ["BAC"]);
  assert.deepEqual(initial.conversation_context.years, [2021]);
  assert.deepEqual(initial.conversation_context.metrics, ["net_income"]);
  const followup = await ask({ question: "Et en 2025 ?", context: initial.conversation_context });
  assert.deepEqual(followup.conversation_context.banks, ["BAC"]);
  assert.deepEqual(followup.conversation_context.years, [2025]);
  assert.deepEqual(followup.conversation_context.metrics, ["net_income"]);
  assert.equal(followup.plan.steps[0].tool, "analyst");
});

test("the demo conversation keeps both banks across quarterly follow-ups and exposes a single fact's source", async () => {
  const comparison = await ask({ question: "Compare JPM et BAC en 2025", research_mode: "documentary" });
  assert.equal(comparison.status, "completed");
  const current = await ask({ question: "Compare leurs actifs au Q2 2025", context: comparison.conversation_context });
  const previous = await ask({ question: "Et au trimestre précédent ?", context: current.conversation_context });
  for (const [result, quarter] of [[current, 2], [previous, 1]]) {
    assert.equal(result.status, "completed");
    assert.deepEqual(result.plan.banks, ["JPM", "BAC"]);
    assert.deepEqual(result.plan.quarters, [[2025, quarter]]);
    const cells = result.results[0].data.results.flatMap(block => block.cells);
    assert.deepEqual(cells.map(cell => [cell.ticker, cell.period, cell.status]),
      [["JPM", `Q${quarter} 2025`, "ok"], ["BAC", `Q${quarter} 2025`, "ok"]]);
  }
  const assets = await ask({ question: "Total assets JPM 2025" });
  const source = await ask({ question: "Quelle est la source de cette valeur ?", context: assets.conversation_context });
  assert.equal(source.status, "completed");
  assert.ok(source.results[0].data.evidence.some(item => item.fact_id === "f-315" &&
    item.value === "4424900000000" && item.period === "FY2025" && item.doc_type === "10-K"));
});
