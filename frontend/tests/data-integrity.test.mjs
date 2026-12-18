import test from "node:test";
import assert from "node:assert/strict";
import { comparisonStatus, financialReason, financialText, statusLabel, valueStatus } from "../lib/data-integrity.ts";

test("financial status separates SEC origin, calculation and review", () => {
  assert.deepEqual(valueStatus({ hasValue: true, hasSecSource: true, method: "reported_3_months" }), ["published"]);
  assert.deepEqual(valueStatus({ hasValue: true, hasSecSource: true, method: "derived_annual_minus_9m", quality: "review_required" }), ["calculated", "review"]);
  assert.deepEqual(valueStatus({ hasValue: true, method: "reported_3_months" }), ["review"]);
  assert.deepEqual(valueStatus({ hasValue: true, hasSecSource: true, method: "unknown" }), ["review"]);
  assert.equal(statusLabel("published", false), "Publié — source SEC");
  assert.equal(statusLabel("calculated", true), "Calculated — SEC source");
});

test("a missing XBRL fact never asserts non-publication", () => {
  assert.deepEqual(valueStatus({ hasValue: false, code: "NOT_REPORTED" }), ["unidentified"]);
  assert.deepEqual(valueStatus({ hasValue: false, code: "BLOCKED_SOURCE_INTEGRITY" }), ["review"]);
  assert.deepEqual(valueStatus({ hasValue: false, publicationAbsenceVerified: true }), ["notPublished"]);
  assert.match(financialReason("concept non publié pour la période", false, "NOT_REPORTED"), /sources exploitées/);
  assert.match(financialReason("concept non publié", true, "NOT_REPORTED"), /sources reviewed/);
  assert.equal(financialReason(undefined, false), undefined);
  assert.equal(financialText("concept non publié"), "concept non identifié dans les sources exploitées");
});

test("missing comparability evidence differs from a confirmed incompatibility", () => {
  assert.equal(comparisonStatus("Définition ou preuve méthodologique revue manquante."), "review");
  assert.equal(comparisonStatus("Périodes, unités ou sources incompatibles ou insuffisantes."), "review");
  assert.equal(comparisonStatus("Définitions ou méthodologies incompatibles."), "notComparable");
});
