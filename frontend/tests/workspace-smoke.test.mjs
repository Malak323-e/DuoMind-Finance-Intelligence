// Integration smoke tests: start the frontend and backend before running node --test.
import test from "node:test";
import assert from "node:assert/strict";

const frontend = process.env.DUOMIND_TEST_FRONTEND ?? "http://localhost:3000";
const backend = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

test("workspace links have matching destinations in the rendered page", async () => {
  const response = await fetch(frontend);
  assert.equal(response.status, 200);
  const html = await response.text();
  for (const id of ["overview", "company-explorer", "financial-comparison", "duomind-assistant", "ai-research", "risk-intelligence", "evaluation-lab", "ai-agent-system"]) {
    assert.ok(html.includes(`href="#${id}"`), `missing link ${id}`);
    assert.ok(html.includes(`id="${id}"`), `missing destination ${id}`);
  }
});

test("company explorer and evaluation use real Analyst data and checks", async () => {
  const response = await fetch(`${backend}/api/analyst/ask`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question: "Total assets de JPM en 2025", bank: "JPM", year: 2025, include_research: false }),
  });
  assert.equal(response.status, 200);
  const data = await response.json();
  assert.ok(["ok", "partial", "no_data", "clarification_needed"].includes(data.status));
  assert.ok(Array.isArray(data.verification.checks));
  assert.ok(Array.isArray(data.agent_trace));
  assert.ok(Array.isArray(data.evidence));
  for (const check of data.verification.checks) assert.ok([true, false, null].includes(check.passed));
});

test("risk search uses the documentary endpoint with explicit limitations", async () => {
  const response = await fetch(`${backend}/api/research/ask`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question: "What does the annual report say about credit risk?", bank: "JPM", year: 2025 }),
  });
  assert.equal(response.status, 200);
  const data = await response.json();
  assert.ok(Array.isArray(data.sources));
  assert.ok(Array.isArray(data.agent_trace));
  assert.equal(typeof data.warning, "string");
});
