import test from "node:test";
import assert from "node:assert/strict";
import { secFilingUrl } from "../lib/sec-links.ts";
test("SEC filing links require a known CIK and valid accession", () => {
  assert.equal(secFilingUrl("JPM", "0000019617-25-000270"), "https://www.sec.gov/Archives/edgar/data/19617/000001961725000270/0000019617-25-000270-index.html");
  assert.equal(secFilingUrl("OTHER", "0000019617-25-000270"), null);
  assert.equal(secFilingUrl("JPM", "../secret"), null);
});
