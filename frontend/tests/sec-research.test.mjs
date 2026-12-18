import test from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_SCOPE, RESEARCH_EXAMPLES, exampleIsIndexed, searchState } from "../lib/sec-research.ts";

const base = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
async function explore(question, filters = {}) {
  const response = await fetch(base + "/api/research/explore", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, ...DEFAULT_SCOPE, ...filters }),
  });
  assert.equal(response.status, 200, question);
  return response.json();
}

test("every proposed SEC research question retrieves real scoped passages in FR and EN", async () => {
  const index = await (await fetch(base + "/api/research/corpus")).json();
  assert.equal(index.ready, true);
  for (const example of RESEARCH_EXAMPLES) {
    assert.ok(exampleIsIndexed(example, index), example.id);
    const { bank, year, report, quarter } = example;
    for (const question of example.question) {
      const result = await explore(question, { bank, year, report, quarter });
      assert.equal(result.status, "documentary_retrieval", question);
      assert.ok(result.sources.length > 0, question);
      assert.ok(!result.agent_trace.some(step => step.agent === "AnalystAgent"), question);
      for (const source of result.sources) {
        assert.equal(source.bank, bank, question);
        assert.equal(source.year, year, question);
        if (report !== "annual") assert.equal(source.doc_type, report, question);
        if (quarter) assert.equal(source.quarter, quarter, question);
        assert.match(source.sha256, /^[a-f0-9]{64}$/, question);
        assert.ok(source.excerpt.trim(), question);
      }
    }
  }
});

test("reviewed misspellings and financial aliases keep the same sources and scope", async () => {
  const correct = await explore("What does BAC report about credit risk in Q2 2025?");
  const typo = await explore("Que dit BAC sur le risuqe de credti au T2 2025 ?");
  assert.equal(typo.status, "documentary_retrieval");
  assert.deepEqual(typo.scope, correct.scope);
  assert.deepEqual(typo.sources, correct.sources);
  const [full, acronym] = await Promise.all([
    explore("What does JPM report about Common Equity Tier 1 in 2025?"),
    explore("Que dit JPM sur le CTE1 en 2025 ?"),
  ]);
  assert.equal(acronym.status, "documentary_retrieval");
  assert.deepEqual(acronym.sources, full.sources);
  const annual = await explore("What liquidity risks does JPMorgan report in its 2024 10-K?", { report: "annual" });
  assert.equal(annual.scope.report, "10-K");
  assert.ok(annual.sources.length && annual.sources.every(source => source.doc_type === "10-K"));
});

test("clarification, empty corpus scope and missing evidence are distinct without generated claims", async () => {
  for (const [question, filters, status, reason] of [
    ["Que dit le rapport ?", {}, "clarification_needed", "topic_required"],
    ["What does Morgan say about credit risk?", {}, "clarification_needed", "bank_ambiguous"],
    ["Que dit Deutsche Bank sur le risque de crédit ?", {}, "clarification_needed", "bank_not_identified"],
    ["Credit risk BAC 2025", { bank: "JPM" }, "clarification_needed", "bank_conflict"],
    ["Risque de crédit BAC Q4 2025", {}, "clarification_needed", "quarter_required"],
    ["Credit risk BAC 2025 10-K and EX-13", {}, "clarification_needed", "report_conflict"],
    ["What does BAC report about credit risk in Q2 2025?", { mode: "agentic" }, "clarification_needed", "quarterly_documentary_only"],
    ["Risque de crédit BAC T2 2025 dans la section Facteurs de risque", {}, "clarification_needed", "section_unsupported"],
    ["Credit risk BAC 2025", { report: "EX-13" }, "scope_empty", undefined],
    ["sinusoidequasar bancoplanete", {}, "no_evidence", undefined],
  ]) {
    const result = await explore(question, filters);
    assert.equal(result.status, status, question);
    assert.equal(result.reason, reason, question);
    assert.deepEqual(result.sources, [], question);
    assert.ok(!result.agent_trace?.some(step => step.agent === "AnalystAgent"), question);
  }
  const numeric = await explore("Quel est le ratio CET1 de JPM en 2025 ?");
  assert.equal(numeric.status, "documentary_retrieval");
  assert.equal(numeric.data_status, "not_identified");
  assert.match(searchState("no_evidence", false, false), /Aucun passage pertinent/);
  assert.match(searchState("documentary_retrieval", false, true), /masquent tous/);
  assert.match(searchState("extractive_fallback", false, false), /validation/);
  assert.match(searchState("extractive_fallback", false, false, false, "LLM_UNAVAILABLE"), /indisponible/);
});
