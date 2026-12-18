const CIK: Record<string, string> = {
  JPM: "19617", BAC: "70858", WFC: "72971", C: "831001", GS: "886982", MS: "895421",
};
/** SEC filing index constructed only for supported banks and valid accession numbers. */
export function secFilingUrl(bank: string, accession: string): string | null {
  const cik = CIK[bank.toUpperCase()];
  if (!cik || !/^\d{10}-\d{2}-\d{6}$/.test(accession)) return null;
  return `https://www.sec.gov/Archives/edgar/data/${cik}/${accession.replaceAll("-", "")}/${accession}-index.html`;
}
