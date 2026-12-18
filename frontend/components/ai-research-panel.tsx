"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import {
  clarificationText, DEFAULT_SCOPE, exampleIsIndexed, localized, RESEARCH_EXAMPLES,
  reportLabel, searchState,
  type ResearchCorpus, type ResearchExample, type ResearchMode, type ResearchReport, type ResearchScope,
} from "../lib/sec-research";
import { secFilingUrl } from "../lib/sec-links";
import { AnswerParagraphs, type AnswerParagraph } from "./assistant-synthesis";
import WorkspaceIcon from "./workspace-icon";

type Source = {
  source_id: string; bank: string; year: number; quarter?: number | null; doc_type: string;
  document: string; accession_number: string | null; official_url: string | null;
  sha256: string; chunk_id: number; excerpt: string;
};
type Answer = {
  status: string; reason?: string; answer?: string; sources: Source[]; scope: ResearchScope; topic?: string | null;
  search_terms: string[]; normalized_question: string; data_status?: "not_identified";
  verification?: { passed: boolean | null; partial?: boolean; reason?: string };
  documentary_summaries?: {mode: string; narrative: {fr: AnswerParagraph[]; en: AnswerParagraph[]}}[];
  llm_error?: string | null;
  agent_trace?: { agent: string; status: string; retrieved?: number; reason?: string; feedback_source?: string; rejected_claims?: { reason: string }[] }[];
};
type IndexState = { status: "loading" | "unavailable" | "ready"; data?: ResearchCorpus };

const BANKS = ["JPM", "BAC", "WFC", "C", "GS", "MS"];
const YEARS = [2025, 2024, 2023, 2022, 2021, 2020];
const REPORTS: ResearchReport[] = ["auto", "annual", "10-K", "EX-13", "10-Q"];
const input = "mt-1 w-full rounded-lg border border-slate-600/80 bg-[#0c1526] px-3 py-2 text-sm text-slate-100 placeholder:text-slate-400 focus-visible:outline-2 focus-visible:outline-cyan-300 disabled:opacity-60";
const button = "rounded-lg border border-white/15 px-3 py-2 text-sm text-slate-200 transition hover:border-cyan-400/40 hover:bg-white/5 focus-visible:outline-2 focus-visible:outline-cyan-300 disabled:opacity-60";

// Keep the exact full passage below. The preview only selects a contiguous span.
function preview(text: string) {
  const source = text.trim();
  const offset = /^[a-z]/.test(source) ? source.search(/(?<=[.!?])\s+(?=[A-Z])/) : -1;
  const start = offset >= 0 && offset < 180 ? offset + 1 : 0;
  const excerpt = source.slice(start, start + 360);
  const stop = Math.max(excerpt.lastIndexOf(". "), excerpt.lastIndexOf("? "), excerpt.lastIndexOf("! "));
  const end = stop > 75 ? stop + 1 : excerpt.length < source.length - start ? excerpt.lastIndexOf(" ") : excerpt.length;
  return (start || /^[a-z]/.test(source) ? "… " : "") + excerpt.slice(0, end > 0 ? end : undefined) +
    (end + start < source.length ? " …" : "");
}

function SourceCard({ source, english }: { source: Source; english: boolean }) {
  const direct = source.official_url?.startsWith("https://www.sec.gov/Archives/") ? source.official_url : null;
  const url = direct ?? (source.accession_number ? secFilingUrl(source.bank, source.accession_number) : null);
  return <article className="min-w-0 space-y-3 rounded-2xl border border-white/10 bg-[#0d182a] p-4 md:p-5">
    <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
      <h4 className="font-semibold text-slate-100">{source.bank} · {source.quarter ? "Q" + source.quarter + " " + source.year : "FY " + source.year} · {source.doc_type}</h4>
      <span className="font-mono text-xs text-cyan-200">[SEC:{source.source_id}]</span>
    </div>
    <p className="break-words text-xs text-slate-300">{english ? "SEC accession" : "Référence SEC"} · {source.accession_number ?? (english ? "unavailable" : "non renseignée")}</p>
    <blockquote lang="en" className="whitespace-pre-wrap break-words border-l-2 border-cyan-400/40 pl-3 text-sm leading-relaxed text-slate-200">{preview(source.excerpt)}</blockquote>
    <div className="flex flex-wrap gap-x-4 gap-y-2 text-sm">
      {url && <a href={url} target="_blank" rel="noreferrer" className="text-cyan-200 underline underline-offset-4">{direct ? (english ? "Open original SEC filing" : "Ouvrir le dépôt SEC original") : (english ? "Open SEC filing index" : "Ouvrir l’index du dépôt SEC")}</a>}
      <details className="min-w-0 basis-full text-xs text-slate-300">
        <summary className="cursor-pointer text-violet-200">{english ? "Full passage and reference" : "Passage complet et référence"}</summary>
        <p lang="en" className="mt-2 whitespace-pre-wrap leading-relaxed">{source.excerpt}</p>
        <p className="mt-2 break-all">{source.document} · SHA-256 {source.sha256} · passage {source.chunk_id}</p>
      </details>
    </div>
  </article>;
}

export default function AIResearchPanel({ apiBaseUrl, english = false }: { apiBaseUrl: string; english?: boolean }) {
  const queryId = useId();
  const queryField = useRef<HTMLTextAreaElement>(null);
  const [question, setQuestion] = useState("");
  const [scope, setScope] = useState<ResearchScope>(DEFAULT_SCOPE);
  const [index, setIndex] = useState<IndexState>({ status: "loading" });
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [result, setResult] = useState<Answer | null>(null);
  const [documentFilter, setDocumentFilter] = useState("");
  const [sectionFilter, setSectionFilter] = useState("");
  const base = apiBaseUrl.replace(/\/$/, "");

  useEffect(() => {
    const controller = new AbortController();
    fetch(base + "/api/research/corpus", { signal: controller.signal, cache: "no-store" })
      .then(async response => {
        if (!response.ok) throw new Error();
        const data = await response.json() as ResearchCorpus;
        if (!controller.signal.aborted) setIndex({ status: data.ready ? "ready" : "unavailable", data });
      })
      .catch(() => {
        if (!controller.signal.aborted) setIndex({ status: "unavailable" });
      });
    return () => controller.abort();
  }, [base, reload]);

  const filings = index.data ? [...index.data.corpus.annual, ...index.data.corpus.quarterly] : [];
  const visibleSources = (result?.sources ?? []).filter(source => {
    const doc = (source.document + " " + (source.accession_number ?? "")).toLowerCase();
    return doc.includes(documentFilter.trim().toLowerCase()) && source.excerpt.toLowerCase().includes(sectionFilter.trim().toLowerCase());
  });
  const hiddenByFilters = !!result?.sources.length && !visibleSources.length;
  const filtersActive = !!(documentFilter.trim() || sectionFilter.trim());
  const quarterly = scope.report === "10-Q";
  const availableExamples = RESEARCH_EXAMPLES.filter(example => index.data && exampleIsIndexed(example, index.data));
  const score = (example: ResearchExample, selection: ResearchScope) => Number(example.bank === selection.bank) * 4 +
    Number(example.year === selection.year) * 2 + Number(example.report === selection.report);
  const examples = availableExamples.sort((a, b) => score(b, scope) - score(a, scope));

  function clearPassageFilters() { setDocumentFilter(""); setSectionFilter(""); }

  function resetScope() {
    setScope(DEFAULT_SCOPE);
    clearPassageFilters();
    setResult(null);
    setError(false);
  }

  function applyExample(example: ResearchExample) {
    const { bank, year, report, quarter } = example;
    setScope({ bank, year, report, quarter, mode: report === "10-Q" ? "documentary" : scope.mode });
    setQuestion(localized(example.question, english));
    clearPassageFilters();
    setResult(null);
    setError(false);
    queryField.current?.focus();
  }

  function selectReport(report: ResearchReport) {
    setScope(current => ({ ...current, report, quarter: report === "10-Q" ? current.quarter : null,
      mode: report === "10-Q" ? "documentary" : current.mode }));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || question.trim().length < 3) return;
    setBusy(true);
    setError(false);
    setResult(null);
    try {
      const response = await fetch(base + "/api/research/explore", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: question.trim(), ...scope }),
      });
      if (response.status === 503) {
        setIndex({ status: "unavailable" });
        return;
      }
      if (!response.ok) throw new Error();
      setResult(await response.json() as Answer);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  function exampleCards(items: ResearchExample[]) {
    return <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {items.map(example => <button type="button" key={example.id} disabled={busy} className={button + " h-full min-w-0 bg-[#101c31] p-4 text-left"}
        onClick={() => applyExample(example)}>
        <span className="flex items-center gap-2 text-xs font-semibold text-cyan-200"><WorkspaceIcon name={example.icon} />{localized(example.label, english)}</span>
        <span className="mt-2 block leading-snug text-slate-100">{localized(example.question, english)}</span>
        <span className="mt-2 block text-xs text-slate-300">{example.bank} · {example.quarter ? "Q" + example.quarter + " " : "FY "}{example.year} · {reportLabel(example.report, english)}</span>
      </button>)}
    </div>;
  }

  return <section aria-labelledby={queryId + "-title"} className="min-w-0 space-y-6 rounded-2xl border border-cyan-400/20 bg-[#101a2c] p-4 md:p-7">
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div className="max-w-2xl space-y-2">
        <h2 id={queryId + "-title"} className="text-2xl font-semibold">{english ? "SEC Research" : "Recherche SEC"}</h2>
        <p className="text-sm text-slate-300">{english ? "Find passages in indexed filings and read the original sources. For financial calculations and conversational follow-ups, use DuoMind Assistant." : "Recherchez des passages dans les dépôts indexés et consultez les sources originales. Pour les calculs et les suivis conversationnels, utilisez DuoMind Assistant."}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <p role="status" className={"rounded-full border px-3 py-1.5 text-xs font-medium " + (index.status === "ready" ? "border-cyan-400/30 bg-cyan-400/10 text-cyan-100" : "border-white/15 bg-white/5 text-slate-200")}>
          {index.status === "ready" ? (english ? "Index ready" : "Index prêt") : index.status === "loading" ? (english ? "Loading index status…" : "Chargement de l’état de l’index…") : (english ? "Index unavailable" : "Index indisponible")}
        </p>
        {index.status === "unavailable" && <button type="button" className={button} onClick={() => { setIndex({ status: "loading" }); setReload(v => v + 1); }}>{english ? "Retry" : "Réessayer"}</button>}
      </div>
    </header>

    <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {([
        [english ? "Annual filings" : "Dépôts annuels", index.data?.corpus.annual.length],
        [english ? "10-Q filings" : "Dépôts 10-Q", index.data?.corpus.quarterly.length],
        [english ? "Indexed passages" : "Passages indexés", index.data ? filings.reduce((sum, filing) => sum + filing.chunk_count, 0) : undefined],
        [english ? "Indexed banks" : "Banques indexées", index.data ? new Set(filings.map(filing => filing.bank)).size : undefined],
      ] as const).map(([label, count]) => <div key={label} className="rounded-xl border border-white/10 bg-[#0d1729] p-3 md:p-4">
        <dt className="text-xs text-slate-300">{label}</dt>
        <dd className="mt-1 text-xl font-semibold tabular-nums text-cyan-100">{count?.toLocaleString(english ? "en-US" : "fr-FR") ?? "—"}</dd>
      </div>)}
    </dl>

    {examples.length > 0 && <section className="space-y-3" aria-label={english ? "Suggested questions" : "Questions suggérées"}>
      <h3 className="font-semibold">{english ? "Suggested questions" : "Questions suggérées"}</h3>
      {exampleCards(examples.slice(0, 6))}
      {examples.length > 6 && <details className="space-y-3"><summary className="cursor-pointer text-sm text-cyan-200">{english ? "More topics" : "Plus de sujets"}</summary>{exampleCards(examples.slice(6))}</details>}
    </section>}

    <form onSubmit={submit} className="space-y-4 rounded-2xl border border-white/10 bg-[#0d1729] p-4 md:p-5">
      <label htmlFor={queryId} className="font-semibold">{english ? "Question or keywords" : "Question ou mots-clés"}</label>
      <textarea id={queryId} ref={queryField} aria-describedby={queryId + "-help"} className={input + " min-h-24 resize-y"} rows={2} value={question} maxLength={1200} disabled={busy}
        onChange={event => setQuestion(event.target.value)} placeholder={english ? "What does JPM report about CET1 in 2025?" : "Que dit JPM sur le CET1 en 2025 ?"} />
      <p id={queryId + "-help"} className="text-xs text-slate-300">{english ? "Ask in French or English. A bank, year or quarter written in the question also limits the search." : "Posez votre question en français ou en anglais. Une banque, une année ou un trimestre indiqué dans la question limite aussi la recherche."}</p>

      <fieldset disabled={busy} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <legend className="mb-2 text-sm font-medium text-slate-200">{english ? "Filing filters" : "Filtres des dépôts"}</legend>
        <label className="text-sm">{english ? "Bank" : "Banque"}
          <select name="bank" className={input} value={scope.bank ?? ""} onChange={e => setScope({ ...scope, bank: e.target.value || null })}>
            <option value="">{english ? "All banks" : "Toutes les banques"}</option>{BANKS.map(bank => <option key={bank}>{bank}</option>)}
          </select>
        </label>
        <label className="text-sm">{english ? "Year" : "Année"}
          <select name="year" className={input} value={scope.year ?? ""} onChange={e => setScope({ ...scope, year: e.target.value ? Number(e.target.value) : null })}>
            <option value="">{english ? "All years" : "Tous les exercices"}</option>{YEARS.map(year => <option key={year}>{year}</option>)}
          </select>
        </label>
        <label className="text-sm">{english ? "Report type" : "Type de rapport"}
          <select name="report" className={input} value={scope.report} onChange={e => selectReport(e.target.value as ResearchReport)}>
            {REPORTS.map(report => <option key={report} value={report}>{reportLabel(report, english)}</option>)}
          </select>
        </label>
        {quarterly && <label className="text-sm">{english ? "Quarter" : "Trimestre"}
          <select name="quarter" className={input} value={scope.quarter ?? ""} onChange={e => setScope({ ...scope, quarter: e.target.value ? Number(e.target.value) : null })}>
            <option value="">{english ? "From the question" : "Déduit de la question"}</option>{[1, 2, 3].map(quarter => <option key={quarter} value={quarter}>Q{quarter}</option>)}
          </select>
        </label>}
      </fieldset>

      <fieldset disabled={busy} className="grid gap-3 md:grid-cols-2">
        <legend className="mb-2 text-sm font-medium text-slate-200">{english ? "Search mode" : "Mode de recherche"}</legend>
        {(["documentary", "agentic"] as const).map(mode => {
          const agentic = mode === "agentic";
          return <label key={mode} className={"flex items-start gap-3 rounded-xl border p-3 text-sm " + (scope.mode === mode ? "border-cyan-400/50 bg-cyan-400/5" : "border-white/10")}>
            <input className="mt-1 accent-cyan-400" type="radio" name="research-mode" value={mode} checked={scope.mode === mode} disabled={quarterly && agentic} onChange={e => setScope({ ...scope, mode: e.target.value as ResearchMode })} />
            <span><strong className={agentic ? "text-violet-200" : "text-cyan-200"}>{agentic ? (english ? "Agentic analysis" : "Analyse agentique") : (english ? "Documentary passages" : "Passages documentaires")}</strong>
              <span className="mt-1 block text-xs leading-relaxed text-slate-300">{agentic ?
                (english ? "Annual filings. Ollama proposes quoted excerpts, with textual checks and a possible extractive fallback." : "Rapports annuels. Ollama propose des extraits cités, avec contrôles textuels et repli extractif possible.") :
                (english ? "Annual and 10-Q filings. Retrieve original passages without calling a language model." : "Rapports annuels et 10-Q. Récupère des passages originaux sans appeler de modèle de langage.")}</span>
            </span>
          </label>;
        })}
      </fieldset>
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={busy || question.trim().length < 3} className={button + " border-cyan-400/40 bg-cyan-400/15 font-semibold text-cyan-100"}>
          {busy ? (english ? "Searching…" : "Recherche en cours…") : (english ? "Search SEC filings" : "Rechercher dans les dépôts SEC")}
        </button>
        <button type="button" disabled={busy} className={button} onClick={resetScope}>{english ? "Reset filters" : "Réinitialiser les filtres"}</button>
      </div>
    </form>

    {error && <p role="alert" className="rounded-lg border border-amber-400/30 p-3 text-sm text-amber-100">{english ? "The research service could not complete the request. Try again." : "Le service de recherche n’a pas pu traiter la demande. Réessayez."}</p>}
    {result && <section className="space-y-4" aria-label={english ? "Research results" : "Résultats de recherche"}>
      <div className="space-y-2 rounded-xl border border-white/10 bg-[#0d1729] p-4" role="status">
        <h3 className="font-semibold text-slate-100">{searchState(result.status, english, hiddenByFilters, result.verification?.partial, result.verification?.reason)}</h3>
        {result.status === "clarification_needed" && <p className="text-sm text-slate-300">{clarificationText(result.reason, english)}</p>}
        {result.status === "no_evidence" && <p className="text-sm text-slate-300">{english ? "The information may still appear in SEC filings. Try rephrasing or changing your filters." : "Cela ne signifie pas nécessairement que cette information est absente des rapports SEC. Essayez de reformuler votre question ou de modifier les filtres."}</p>}
        {result.status === "scope_empty" && <p className="text-sm text-slate-300">{english ? "Try another bank, year or report type, or reset the scope filters." : "Choisissez une autre banque, année ou un autre type de rapport, ou réinitialisez les filtres du corpus."}</p>}
        {result.data_status === "not_identified" && <p className="text-sm text-amber-100">{english ? "The requested financial value was not established by this search." : "La valeur financière demandée n’a pas été établie par cette recherche."}{" "}<a className="underline" href="#company-explorer">{english ? "Look up the value and its evidence in Analyst" : "Rechercher la valeur et sa preuve dans Analyst"}</a></p>}
        {result.status !== "clarification_needed" && <p className="text-xs text-slate-300">{result.scope.bank ?? (english ? "All banks" : "Toutes les banques")} · {result.scope.year ?? (english ? "All years" : "Tous les exercices")}{result.scope.quarter ? " · Q" + result.scope.quarter : ""} · {reportLabel(result.scope.report, english)} · {visibleSources.length}/{result.sources.length} {english ? "passages displayed" : "passages affichés"}</p>}
      </div>

      {result.status === "no_evidence" && <div className="flex flex-wrap gap-2">
        <button className={button} type="button" onClick={() => queryField.current?.focus()}>{english ? "Edit question" : "Reformuler la question"}</button>
        {(result.scope.bank || result.scope.year || result.scope.report !== "annual") && <button className={button} type="button" onClick={() => { setQuestion(result.search_terms[0] ?? question); resetScope(); queryField.current?.focus(); }}>
          {result.scope.report === "10-Q" ? (english ? "Try the same topic in annual filings" : "Essayer le même sujet dans les rapports annuels") : (english ? "Widen the scope for this topic" : "Élargir le périmètre pour ce sujet")}
        </button>}
        {[...examples].sort((a, b) => Number(b.id === result.topic) * 8 + score(b, result.scope) - Number(a.id === result.topic) * 8 - score(a, result.scope)).slice(0, 2).map(example => <button className={button} key={example.id} type="button" onClick={() => applyExample(example)}>
          {localized(example.label, english)} · {example.bank} {example.year}
        </button>)}
      </div>}
      {result.status === "scope_empty" && <button className={button} type="button" onClick={resetScope}>{english ? "Reset filing filters" : "Réinitialiser les filtres des dépôts"}</button>}

      {result.sources.length > 0 && <fieldset className="grid gap-3 rounded-xl border border-white/10 bg-[#0d1729] p-4 md:grid-cols-2">
        <legend className="px-1 text-sm font-medium">{english ? "Filter retrieved passages" : "Filtrer les passages récupérés"}</legend>
        <label className="text-sm">Document
          <input className={input} value={documentFilter} onChange={e => setDocumentFilter(e.target.value)} placeholder={english ? "Filename or SEC accession" : "Nom du fichier ou référence SEC"} />
        </label>
        <label className="text-sm">{english ? "Section text" : "Texte de section"}
          <input className={input} value={sectionFilter} onChange={e => setSectionFilter(e.target.value)} placeholder={english ? "English term, e.g. credit risk" : "Terme anglais, ex. credit risk"} />
        </label>
        <p className="text-xs leading-relaxed text-slate-300 md:col-span-2">{english ?
          "Document matches the filename or SEC accession. Section text matches words within the retrieved excerpts. These filters do not search the whole filing or identify section boundaries." :
          "Document filtre le nom du fichier ou la référence SEC. Texte de section cherche le texte saisi dans les extraits récupérés. Ces filtres ne parcourent pas tout le dépôt et ne repèrent pas les limites des sections."}</p>
        {filtersActive && <button type="button" className={button + " justify-self-start"} onClick={clearPassageFilters}>{english ? "Clear passage filters" : "Effacer les filtres des passages"}</button>}
      </fieldset>}

      {result.scope.mode === "agentic" && !filtersActive && result.documentary_summaries?.map((item, i) => {
        const items = item.narrative[english ? "en" : "fr"];
        return items.length > 0 && <article key={i} className="rounded-xl border border-violet-400/25 bg-violet-400/5 p-4 text-sm">
          <h4 className="mb-2 font-semibold text-violet-200">{item.mode === "ollama_selection" ? (english ? "Ollama-selected SEC evidence" : "Preuves SEC sélectionnées par Ollama") : item.mode === "extractive_fallback" ? (english ? "Extractive fallback" : "Repli extractif") : (english ? "Documentary summary" : "Synthèse documentaire")}</h4>
          <AnswerParagraphs items={items} english={english} /></article>;
      })}
      {result.scope.mode === "agentic" && result.answer && result.sources.length > 0 && !filtersActive && <details open={result.status === "documentary_table_fact_checked" || !result.documentary_summaries?.some(item => item.narrative.fr.length)} className="rounded-xl bg-violet-400/5 p-4 text-sm"><summary className="cursor-pointer text-violet-200">{english ? "Original pipeline response" : "Réponse originale du moteur"}</summary><p className="mt-2 whitespace-pre-wrap" data-testid="backend-answer">{result.answer}</p></details>}
      {visibleSources.length > 0 && <div className="grid gap-4 lg:grid-cols-2">{visibleSources.map(source => <SourceCard key={source.source_id} source={source} english={english} />)}</div>}
      {result.agent_trace && <details className="rounded-xl border border-white/10 p-4 text-xs text-slate-300">
        <summary className="cursor-pointer text-sm font-medium text-violet-200">{english ? "Search terms and execution trace" : "Termes de recherche et trace d’exécution"}</summary>
        <p className="mt-2 break-words">{english ? "Normalized question" : "Question normalisée"} · {result.normalized_question}</p>
        <p className="mt-2 break-words">{english ? "Terms searched" : "Termes recherchés"} · {result.search_terms.join(" · ")}</p>
        <p className="mt-2">{result.status}{result.verification?.reason ? " · " + result.verification.reason : ""}</p>
        <ul className="mt-2 space-y-1">{result.agent_trace.map((step, i) => <li key={i}>{step.agent} · {step.status}{step.retrieved !== undefined ? " · " + step.retrieved : ""} {step.reason} {step.feedback_source} {step.rejected_claims?.map(claim => claim.reason).join(", ")}</li>)}</ul>
        {result.llm_error && <p className="mt-2">{result.llm_error}</p>}
      </details>}
    </section>}
  </section>;
}
