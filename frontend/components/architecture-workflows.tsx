"use client";
import { useState } from "react";

type LocaleText = [string, string];
type Node = { name: LocaleText; kind: "python" | "model" | "data"; detail: LocaleText; code: string };
const nodes: Record<string, Node> = {
  routing: {name:["Orchestrateur", "Orchestrator"],kind:"python",detail:["La question et le contexte de la page alimentent un plan Python. Il peut demander une précision, appeler Analyst, Recherche, ou les deux. La mémoire de suivi disparaît au rechargement.", "The question and page context feed a Python plan. It can clarify, call Analyst, Research or both. Follow-up memory is cleared on reload."],code:"duomind_assistant.py · resolve_question / make_plan / _execute"},
  analyst: {name:["DuoMind Analyst", "DuoMind Analyst"],kind:"python",detail:["Le plan sélectionne banques, périodes et indicateurs. Les outils Python lisent les faits XBRL et les tableaux documentés, calculent les ratios et vérifient la comparabilité.", "The plan selects banks, periods and metrics. Python tools read XBRL facts and documented tables, calculate ratios and check comparability."],code:"duomind_analyst/planner.py · duomind_analyst/"},
  finance: {name:["Faits financiers", "Financial facts"],kind:"data",detail:["Chaque observation rattache valeur, unité et période aux sources disponibles. Une valeur manquante conserve son statut.", "Each observation ties its value, unit and period to the available sources. Missing values retain their status."],code:"duomind_insights/collection.py · analysis.py"},
  index: {name:["Index SEC · RAG", "SEC index · RAG"],kind:"data",detail:["Les filtres de dépôt et SQLite FTS5 restituent des passages SEC EDGAR avec accession, texte original et empreinte.", "Filing filters and SQLite FTS5 return SEC EDGAR passages with accession, original text and hash."],code:"duomind_research/indexer.py · quarterly_index.py"},
  ollama: {name:["Ollama · Recherche", "Ollama · Research"],kind:"model",detail:["En mode agentique le modèle local sélectionne des phrases ou propose des affirmations selon la question. La recherche documentaire simple lit directement les passages.", "In agentic mode the local model selects sentences or proposes claims depending on the question. Documentary search reads the passages directly."],code:"grounded_pipeline.py · StructuredAnalystAgent"},
  verifier: {name:["Preuves et révision", "Evidence and revision"],kind:"python",detail:["Le vérificateur contrôle citations, nombres et période. Son verdict fournit une rétroaction au modèle pour une révision bornée. Si elle échoue, le moteur restitue les extraits disponibles.", "The verifier checks quotes, numbers and period. Its verdict gives the model feedback for a bounded revision. On failure the pipeline returns available excerpts."],code:"grounded_pipeline.py · ClaimVerifier / ResearchOrchestrator"},
  groq: {name:["Groq · Rédaction", "Groq · Briefing"],kind:"model",detail:["Groq sélectionne des faits référencés. Le rédacteur Groq ou Ollama peut reformuler les constats. Python contrôle chaque proposition, insère les valeurs et conserve les formulations déterministes en cas de rejet. Le badge indique la provenance servie, y compris le cache.", "Groq selects sourced facts. A Groq or Ollama writer can phrase financial observations. Python verifies each clause, supplies the figures and retains deterministic wording on rejection. The badge identifies authorship and cache reuse."],code:"duomind_insights/orchestrator.py · AIInsightsAgent"},
  reports: {name:["Validation et rapports", "Validation and reports"],kind:"python",detail:["Le validateur contrôle les identifiants et le contexte financier. Les PDF reprennent la synthèse validée ou un repli étiqueté. Excel et CSV exportent les données du périmètre.", "The validator checks identifiers and financial context. PDFs use the validated briefing or a labeled fallback. Excel and CSV export the scoped data."],code:"InsightValidator · FinancialReportAgent"},
  mcp: {name:["Serveur MCP", "MCP server"],kind:"python",detail:["Un client local découvre deux outils en lecture seule par stdio. financial_metric interroge Analyst et search_sec demande des passages à FastAPI.", "A local client discovers two read-only tools over stdio. financial_metric queries Analyst and search_sec requests passages from FastAPI."],code:"duomind_mcp.py · financial_metric / search_sec"},
};
const paths: [LocaleText, string[]][] = [
  [["Question financière", "Financial question"], ["routing","analyst","finance"]],
  [["Synthèse financière de l’Assistant (demande complexe)", "Assistant briefing (complex request)"], ["routing","analyst","finance","groq","reports"]],
  [["Question documentaire", "Documentary question"], ["routing","index","ollama","verifier"]],
  [["Synthèse et export", "Briefing and export"], ["finance","groq","reports"]],
  [["Client externe local", "External local client"], ["mcp","analyst"]],
];
type Trace = {case: number; question: string; strategy: string; corrected?: boolean; trace?: {agent?:string; status:string; reason?:string; feedback_source?:string}[]};

export function AgentSystem({english = false}: {english?:boolean}) {
  const lang = english ? 1 : 0;
  const [active,setActive] = useState("routing");
  const [trace,setTrace] = useState<Trace | null>(null);
  const [state,setState] = useState<"idle"|"loading"|"error">("idle");
  async function loadTrace() {
    setState("loading");
    try {
      const res = await fetch("/evaluation-20.json");
      if (!res.ok) throw new Error();
      const rows: Trace[] = await res.json();
      const row = rows.find(item => item.strategy === "tools_reflection" && item.corrected === true && item.trace?.length);
      if (!row) throw new Error();
      setTrace(row); setState("idle");
    } catch {setState("error");}
  }
  const colors = {python:"border-cyan-400/35 text-cyan-100",model:"border-violet-400/50 text-violet-200",data:"border-slate-400/40 text-slate-200"};
  return <section id="ai-agent-system" className="mt-10 space-y-5 rounded-2xl border border-white/10 bg-[#101a2c] p-5 md:p-8">
    <h2 className="text-2xl font-semibold">{english ? "Agentic architecture" : "Architecture agentique"}</h2>
    <p className="text-sm text-slate-300">{english ? "Select a component to inspect its role and implementation." : "Sélectionnez un composant pour consulter son rôle et son implémentation."}</p>
    <div className="flex flex-wrap gap-2 text-xs">{(["python","model","data"] as const).map((kind,i) => <span key={kind} className={`rounded-full border px-3 py-1 ${colors[kind]}`}>{(english ? ["Deterministic Python","Language model","Sourced data"] : ["Python déterministe","Modèle de langage","Données sourcées"])[i]}</span>)}</div>
    <div className="divide-y divide-white/10 rounded-xl border border-white/10 bg-[#0b1526] px-4">{paths.map(([label,ids]) => <div className="grid gap-2 py-4 md:grid-cols-[10rem_1fr] md:items-center" key={label[0]}>
      <h3 className="text-sm font-medium text-slate-300">{label[lang]}</h3>
      <div className="flex flex-wrap items-center gap-2">{ids.map((id,i) => <span key={id} className="inline-flex items-center gap-2">{i>0 && <span aria-hidden className="text-slate-500">→</span>}<button type="button" aria-pressed={active===id} onClick={() => setActive(id)} className={`rounded-lg border px-3 py-2 text-sm ${colors[nodes[id].kind]} ${active===id ? "bg-white/10 ring-1 ring-white/40" : "hover:bg-white/5"}`}>{nodes[id].name[lang]}</button></span>)}</div></div>)}</div>
    <article aria-live="polite" className="rounded-xl border-l-2 border-cyan-400 bg-cyan-400/5 p-4"><h3 className="font-semibold">{nodes[active].name[lang]}</h3><p className="mt-2 text-sm">{nodes[active].detail[lang]}</p><code className="mt-2 block break-words text-xs text-cyan-200">{nodes[active].code}</code></article>
    <button type="button" className="rounded-lg border border-violet-400/40 px-3 py-2 text-sm text-violet-200" disabled={state==="loading"} onClick={loadTrace}>{state==="loading" ? "…" : english ? "Inspect a recorded revision" : "Consulter une révision enregistrée"}</button>
    {state==="error" && <p role="alert">{english ? "Recorded trace unavailable." : "Trace enregistrée indisponible."}</p>}
    {trace && <div className="rounded-xl border border-violet-400/25 p-4"><p className="text-sm">{trace.question}</p><ol className="mt-3 space-y-1">{trace.trace?.map((step,i)=><li className="break-words text-xs text-slate-300" key={i}>{i+1}. {step.agent} · {step.status} {step.feedback_source ?? step.reason}</li>)}</ol></div>}
    <nav className="flex flex-wrap gap-4 text-sm text-cyan-200 underline"><a href="#duomind-assistant">DuoMind Assistant</a><a href="#ai-research">{english ? "SEC Research" : "Recherche SEC"}</a><a href="#evaluation-lab">{english ? "Measured outcomes" : "Résultats mesurés"}</a></nav>
  </section>;
}
