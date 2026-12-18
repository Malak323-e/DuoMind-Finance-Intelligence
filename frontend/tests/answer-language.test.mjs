import test from "node:test";
import assert from "node:assert/strict";
import { bankColor, displayValue, isEnglish, metricLabel, metricNote } from "../lib/answer-language.ts";

test("identifies representative English and French questions", () => {
  for (const question of [
    "Compare JPMorgan and Bank of America's profitability in 2025.",
    "What does Citigroup report about credit risk in 2025?",
    "Compare JPMorgan and Bank of America's financial performance in 2025 and explain their major reported risks.",
  ]) assert.equal(isEnglish(question), true, question);
  for (const question of [
    "Compare la rentabilité de JPMorgan et Bank of America en 2025.",
    "Quels sont les principaux risques de crédit mentionnés par Citigroup en 2025 ?",
    "Compare la rentabilité de JPM et BAC en 2025 et explique les risques.",
    "Que dit le rapport ?",
  ]) assert.equal(isEnglish(question), false, question);
});

test("bank colors are distinct and stable regardless of chart order", () => {
  const banks = ["JPM", "BAC", "WFC", "C", "GS", "MS"];
  assert.equal(new Set(banks.map(bankColor)).size, banks.length);
  assert.equal(bankColor("bac"), bankColor("BAC"));
  assert.equal(bankColor("other"), undefined);
});

test("translates known metric labels without altering unknown labels", () => {
  assert.equal(metricLabel("Total des actifs", true), "Total assets");
  assert.equal(metricLabel("Total des actifs", false), "Total des actifs");
  assert.equal(metricLabel("Unknown", true), "Unknown");
  assert.match(metricNote("Calcul DuoMind simplifié ; différent du ROE/ROTCE publié par chaque banque.", true), /differs/);
  assert.equal(displayValue("57,0 Md$", true), "$57.0 billion");
  assert.equal(displayValue("16,1 %", true), "16.1%");
  assert.equal(displayValue("57,0 Md$", false), "57,0 Md$");
});
