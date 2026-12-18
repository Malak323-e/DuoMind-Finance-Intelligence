"use client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import AIExecutiveSummary from "./ai-executive-summary";
import { AnswerParagraphs, type AnswerParagraph } from "./assistant-synthesis";

const CATEGORIES = [
  ["credit risk", "Crédit", "Credit", "credit"], ["market risk", "Marché", "Market", "market"],
  ["liquidity risk", "Liquidité", "Liquidity", "liquidity"], ["operational risk", "Opérationnel", "Operational", "operational"],
  ["cybersecurity risk", "Cybersécurité", "Cybersecurity", "cybersecurity"],
  ["regulatory capital", "Réglementation", "Regulatory capital", "regulatory"],
] as const;
type Source = { source_id: string; bank: string; year: number; document: string; excerpt: string; official_url?: string | null };
type DocumentarySummary = {
  level: string; mode: string;
  narrative: { fr: AnswerParagraph[]; en: AnswerParagraph[] };
  excerpts: { reference: string; quote: string; url?: string | null }[];
};

export default function RiskExplorer({ apiBaseUrl, english = false }: { apiBaseUrl: string; english?: boolean }) {
  const [bank, setBank] = useState("JPM"), [year, setYear] = useState("2025");
  const [quarter, setQuarter] = useState("");
  const [useOllama, setUseOllama] = useState(true);
  const [category, setCategory] = useState<string>("credit risk");
  const [sources, setSources] = useState<Source[] | null>(null), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const [summary, setSummary] = useState<DocumentarySummary | null>(null);
  const requestVersion = useRef(0);
  useEffect(() => {
    function prefill(event: Event) {
      const { bank: selectedBank, year: selectedYear } = (event as CustomEvent<{ bank: string; year: number }>).detail;
      if (["JPM", "BAC", "WFC", "C", "GS", "MS"].includes(selectedBank) && selectedYear >= 2020 && selectedYear <= 2025) {
        requestVersion.current++; setBank(selectedBank); setYear(String(selectedYear)); setQuarter("");
        setSources(null); setSummary(null); setError(""); setBusy(false);
      }
    }
    window.addEventListener("duomind-prefill-risk", prefill);
    return () => window.removeEventListener("duomind-prefill-risk", prefill);
  }, []);
  const paragraphs = summary?.narrative[english ? "en" : "fr"] ?? [];
  const clear = () => { setSources(null); setSummary(null); setError(""); };
  function downloadSummary() {
    const blocks = paragraphs.flatMap(paragraph => [paragraph.text, paragraph.quote ?? ""]).filter(Boolean);
    const references = summary?.excerpts.map(item => `[${item.reference}] ${item.url ?? ""}`) ?? [];
    const url = URL.createObjectURL(new Blob([[...blocks, ...references].join("\n\n")], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `DuoMind-SEC-${bank}-${year}${quarter ? `-Q${quarter}` : ""}.txt`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 30000);
  }

  async function search(e?: FormEvent) {
    e?.preventDefault(); const version = ++requestVersion.current; setBusy(true); clear();
    try {
      const response = await fetch(apiBaseUrl.replace(/\/$/, "") + (quarter ? "/api/research/quarterly/search" : useOllama ? "/api/research/agents/ask" : "/api/research/ask"), {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ bank, year: Number(year), question: category,
          ...(quarter ? { quarter: Number(quarter), risk_category: CATEGORIES.find(([phrase]) => phrase === category)?.[3] } : {}) }),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json() as { sources: Source[]; documentary_summary?: DocumentarySummary };
      if (requestVersion.current === version) {
        const seen = new Set<string>();
        setSummary(data.documentary_summary ?? null);
        setSources(data.sources.map((s, index) => ({ ...s, source_id: s.source_id ?? `S${index + 1}` })).filter(s => {
          if (s.bank !== bank || s.year !== Number(year)) return false;
          const key = `${s.document}/${s.excerpt.trim().replace(/\s+/g, " ")}`;
          if (seen.has(key)) return false;
          seen.add(key); return true;
        }));
      }
    } catch { if (requestVersion.current === version) setError(english ? "Search unavailable." : "Recherche indisponible."); }
    finally { if (requestVersion.current === version) setBusy(false); }
  }
  return <section id="risk-intelligence" className="mt-10 space-y-4 rounded-2xl border border-white/10 bg-[#101a2c] p-5 md:p-8">
    <h2 className="text-2xl font-semibold">{english ? "Documented risk analysis" : "Analyse des risques documentés"}</h2>
    <p className="text-sm text-slate-300">{english ? "Search SEC filings by bank, period and risk category." : "Recherchez dans les rapports SEC par banque, période et catégorie de risque."}</p>
    <form onSubmit={search} className="flex flex-wrap items-end gap-3">
      <label className="text-sm">{english ? "Bank" : "Banque"} <select disabled={busy} value={bank} onChange={e => { setBank(e.target.value); clear(); }} className="ml-2 rounded border border-slate-600 bg-[#0d1424] p-2">{["JPM", "BAC", "WFC", "C", "GS", "MS"].map(b => <option key={b}>{b}</option>)}</select></label>
      <label className="text-sm">{english ? "Year" : "Année"} <select disabled={busy} value={year} onChange={e => { setYear(e.target.value); clear(); }} className="ml-2 rounded border border-slate-600 bg-[#0d1424] p-2">{[2025, 2024, 2023, 2022, 2021, 2020].map(y => <option key={y}>{y}</option>)}</select></label>
      <label className="text-sm">{english ? "Period" : "Période"} <select disabled={busy} value={quarter} onChange={e => { setQuarter(e.target.value); clear(); }} className="ml-2 rounded border border-slate-600 bg-[#0d1424] p-2"><option value="">{english ? "Annual filings" : "Dépôts annuels"}</option>{[1, 2, 3].map(q => <option key={q} value={q}>{english ? "Q" : "T"}{q}</option>)}</select></label>
      <label className="text-sm">{english ? "Category" : "Catégorie"} <select disabled={busy} value={category} onChange={e => { setCategory(e.target.value); clear(); }} className="ml-2 rounded border border-slate-600 bg-[#0d1424] p-2">{CATEGORIES.map(([value, fr, en]) => <option key={value} value={value}>{english ? en : fr}</option>)}</select></label>
      {!quarter && <label className="flex items-center gap-2 rounded-lg bg-violet-400/10 p-2 text-sm"><input type="checkbox" checked={useOllama} disabled={busy} onChange={e => {setUseOllama(e.target.checked); clear();}}/>{english ? "Select evidence with Ollama" : "Sélection des preuves avec Ollama"}</label>}
      <button disabled={busy} className="rounded-lg border border-cyan-400/30 bg-cyan-400/10 px-4 py-2 text-sm text-cyan-200 disabled:opacity-50">{busy ? (english ? "Searching…" : "Recherche…") : (english ? "Find passages" : "Consulter les passages")}</button>
    </form>
    <p className="text-xs text-slate-400">{english ? "Search expression" : "Expression recherchée"} « {category} »</p>
    {error && <p role="alert" className="text-rose-300">{error}</p>}
    {paragraphs.length > 0 && <AIExecutiveSummary english={english} title={english ? "Documented risk briefing" : "Synthèse des risques documentés"}
      actions={<div className="flex gap-3">
        <button type="button" onClick={() => void search()} className="text-xs text-violet-200 underline">{english ? "Regenerate" : "Régénérer"}</button>
        <button type="button" onClick={downloadSummary} className="text-xs text-violet-200 underline">{english ? "Download" : "Télécharger"}</button>
      </div>}>
      <p className="text-xs text-slate-300">{summary?.mode === "ollama_selection" ? (english ? "Ollama-selected evidence · checked quotes, bilingual rendering" : "Preuves sélectionnées par Ollama · citations contrôlées et restitution bilingue") : summary?.mode === "extractive_fallback" ? (english ? "Extractive fallback · original SEC passages" : "Repli extractif · passages SEC originaux") : (english ? "Extractive briefing · SEC passages" : "Synthèse extractive · passages SEC")}</p>
      <AnswerParagraphs items={paragraphs} english={english} />
      <p className="text-xs text-amber-100">{english ? "The excerpts describe the bank’s disclosures. They do not measure risk severity." : "Les extraits décrivent les informations publiées par la banque. Ils ne mesurent pas la gravité du risque."}</p>
      <details><summary className="cursor-pointer text-xs text-cyan-200">{english ? "SEC sources" : "Sources SEC"}</summary>
        {summary?.excerpts.map(item => <figure key={item.reference + item.quote} className="mt-2 text-xs">
          <blockquote lang="en">{item.quote}</blockquote>
          {item.url?.startsWith("https://www.sec.gov/Archives/") && <a className="underline" href={item.url} target="_blank" rel="noreferrer">[{item.reference}] SEC</a>}
        </figure>)}
      </details>
    </AIExecutiveSummary>}
    {sources && <div aria-live="polite" className="space-y-3">{sources.length === 0 ? <p className="text-amber-200">
      {english ? "No passage matched these filters." : "Aucun passage correspondant aux filtres n’a été retrouvé."}
    </p> : sources.map(s => { const quotes = summary?.excerpts.filter(e => e.reference === "SEC-" + s.source_id && s.excerpt.includes(e.quote)) ?? []; return <article key={s.source_id} className="rounded-xl border border-white/10 p-4 text-sm">
      <p className="font-medium text-cyan-200">[SEC:{s.source_id}] {s.bank} · {s.year} · {s.document}</p>
      {quotes.map(e => <blockquote key={e.quote} lang="en" className="mt-2 whitespace-pre-wrap text-slate-300">{e.quote}</blockquote>)}
      <details open={quotes.length === 0} className="mt-2"><summary className="cursor-pointer text-xs text-cyan-200">{english ? "Retrieved context" : "Contexte récupéré"}</summary><p lang="en" className="mt-2 whitespace-pre-wrap text-slate-300">{s.excerpt}</p></details>
      {s.official_url?.startsWith("https://www.sec.gov/Archives/") && <a className="mt-2 inline-block underline" href={s.official_url} target="_blank" rel="noreferrer">{english ? "Original SEC filing" : "Rapport SEC original"}</a>}
    </article>; })}</div>}
  </section>;
}
