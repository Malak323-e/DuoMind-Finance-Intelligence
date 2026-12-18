import test from "node:test";
import assert from "node:assert/strict";
import { applyClarification } from "../lib/conversation.ts";

test("clarification adds or replaces one field without duplicate banks or years", () => {
  assert.equal(applyClarification("Que dit le rapport BAC 2021 ?", "BAC"), "Que dit le rapport BAC 2021");
  assert.equal(applyClarification("Risque de credit citigroup 2021 ?", "C"), "Risque de credit citigroup 2021");
  assert.equal(applyClarification("Que dit le rapport BAC 2021 ?", "JPM"), "Que dit le rapport JPM 2021");
  assert.equal(applyClarification("Résultat net BAC 2030 ?", "2025"), "Résultat net BAC 2025");
  assert.equal(applyClarification("Que dit le rapport BAC 2021 ?", "risque de crédit"), "Que dit le rapport BAC 2021 risque de crédit");
  assert.equal(applyClarification("Comparer BAC et JPM 2025 ?", "WFC"), "Comparer BAC et JPM 2025 ?");
  assert.equal(applyClarification("Compare le résultat net de BAC en 2025 ?", "JPM", true), "Compare le résultat net de BAC en 2025 et JPM");
});
