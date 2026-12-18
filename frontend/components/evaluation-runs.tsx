"use client";

import { useEffect, useRef, useState } from "react";
import { aggregate, filterRuns, pilotRows, runKey, verdict, versions, type Index, type Run, type Version } from "../lib/evaluation";
import { secFilingUrl } from "../lib/sec-links";

type Source = {source_id:string; bank:string; year:number; doc_type:string; document:string;
  accession_number:string; official_url?:string; sha256:string; excerpt:string; chunk_id:number};
type Fact = Pick<Source,"document"|"accession_number"|"official_url"|"sha256"> &
  {ticker:string;period:string;value:string;metric:string;unit:string;concept:string;fact_id?:string;context_id?:string};
type Step = {agent?:string;tool?:string;status:string;attempt?:number;elapsed_ms?:number;reason?:string;
  rejected_claims?:{reason:string;source_id?:string}[]};
type Block = {answer?:string; status:string; trace:Step[]; checks:Record<string,unknown>; sources:Source[];
  verification?:{reason?:string;passed?:boolean|null};claims?:{sentence_id?:string;source_id:string;document_fiscal_year?:number}[]};
type Detail = Block & {facts:Fact[]; research:Block[]; clarification?:string; selection_exact?:boolean;recorded_at_utc:string};
const control="min-w-0 max-w-full rounded-lg border border-white/15 bg-[#0b1423] px-3 py-2.5 text-sm text-slate-100 focus-visible:outline-cyan-300";
const button=control+" cursor-pointer hover:border-cyan-300/60 disabled:cursor-default disabled:opacity-40";
const link="cursor-pointer text-sm font-semibold text-cyan-200 hover:underline";
const box="rounded-xl border border-white/10 bg-[#0b1423] p-4";
const qid=(r:Run)=>typeof r.case==="number"?"Q"+r.case:r.case;
const statusNames={
  pass:["Réussi","Passed"],unscored:["Non évalué","Unscored"],fail:["Échec","Failed"],fallback:["Repli sécurisé","Safe fallback"],
  corrected:["Correction réussie","Corrected"],pilot:["Cas inédits","Unseen cases"],
};
export function strategyName(s:string,en:boolean) {
  return ({rag:en?"Extractive RAG":"RAG extractif",llm_only:en?"LLM only":"LLM seul",
    tools_once:"Tools Once",tools_reflection:"Tools + Reflection",assistant_documentary:en?"Assistant":"Assistant"} as Record<string,string>)[s]??s;
}
function Badge({r,en}:{r:Run;en:boolean}){
  const kind=verdict(r);
  const color={pass:"bg-teal-300/10 text-teal-200",fallback:"bg-amber-300/10 text-amber-200",fail:"bg-rose-300/10 text-rose-200",unscored:"bg-slate-400/15 text-slate-200"}[kind];
  return <span className={"inline-block rounded-full px-2.5 py-1 text-xs font-medium "+color}>{statusNames[kind][en?1:0]}</span>;
}
function Filing({s,bank,en}:{s:Fact|Source;bank:string;en:boolean}){
  const index=secFilingUrl(bank,s.accession_number??"");
  const url=index && s.official_url?.startsWith(index.slice(0,index.lastIndexOf("/")+1)) && /^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/\d+\/\d+\/[\w.-]+\.html?$/i.test(s.official_url) ? s.official_url : index;
  return <div className="mt-2 space-y-1 text-xs text-slate-400">
    {url && <a className={link} target="_blank" rel="noopener noreferrer" href={url}>{en?"Open SEC filing":"Ouvrir le dépôt SEC"} ↗</a>}
    <p>{s.document} · {s.accession_number}</p>
    <details><summary className="cursor-pointer">SHA-256</summary><code className="break-all">{s.sha256}</code></details>
  </div>;
}
function BlockView({block,en}:{block:Block;en:boolean}) {
  const t=(fr:string,eng:string)=>en?eng:fr;
  const {checks,trace,sources,answer}=block;
  const cited=sources.filter(s=>answer?.includes("[SEC:"+s.source_id+"]"));
  const ordered=[...cited,...sources.filter(s=>!cited.includes(s))];
  return <div className="space-y-3">
    {answer && <div className={box}>
      <h4 className="mb-2 font-semibold text-cyan-100">{t("Réponse enregistrée","Recorded answer")}</h4>
      <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-200">{answer}</p>
      {block.claims?.map((c,i)=>c.sentence_id && <span key={i} className="mt-3 mr-3 inline-block text-xs text-cyan-200">{c.sentence_id} · {t("Exercice du rapport","Report fiscal year")} {c.document_fiscal_year}</span>)}
    </div>}
    {checks.citations!=null && <div className={box}>
      <h4 className="font-semibold">{t("Vérifications documentaires","Document checks")}</h4>
      <div className="my-2 flex flex-wrap gap-3 text-sm text-slate-300">
        {typeof checks.citations==="number" && <>
          <span>{t("Références admises","Accepted references")} · {String(checks.citations_valid)}/{checks.citations}</span>
          {checks.displayed_quotes_valid!=null && <span>{t("Extraits authentifiés","Authenticated quotes")} · {String(checks.displayed_quotes_valid)}/{checks.citations}</span>}
          <span>{t("Correspondances lexicales","Lexical matches")} · {String(checks.topic_hits)}</span>
        </>}
      </div>
      <details><summary className={link}>{t("Critères techniques","Technical criteria")}</summary>
        {block.verification?.reason && <p className="mt-2 text-xs text-slate-300">{block.verification.reason}</p>}
        <dl className="mt-3 space-y-1 text-xs text-slate-300">{Object.entries(checks).map(([key,value])=><div key={key} className="flex justify-between gap-2"><dt>{key}</dt><dd>{typeof value==="boolean"?value?t("Oui","Yes"):t("Non","No"):String(value)}</dd></div>)}</dl>
      </details>
    </div>}
    {ordered.length>0 && <details className={box}><summary className={link}>{t("Sources SEC","SEC sources")} · {cited.length} {t("citées sur","cited out of")} {sources.length}</summary>
      {ordered.map(s=><details key={s.source_id} className="mt-3 border-t border-white/10 pt-3 text-sm">
        <summary className="cursor-pointer">{s.source_id} · {s.bank} · FY{s.year} · {s.doc_type} {cited.includes(s) && <span className="text-cyan-300"> · {t("Cité","Cited")}</span>}</summary>
        <Filing s={s} bank={s.bank} en={en}/>
        <p className="mt-3 text-sm leading-relaxed text-slate-300">#{s.chunk_id} · {s.excerpt}</p>
      </details>)}</details>}
    {!!trace.length && <details className={box}><summary className={link}>{t("Trace d’exécution","Execution trace")} · {trace.length}</summary>
      <ol className="mt-3 space-y-3 border-l border-violet-300/30 pl-4 text-sm">{trace.map((tr,i)=><li key={i}>
        <p className="text-violet-200">{i+1}. {tr.agent??tr.tool} · {tr.status} {tr.attempt && " · "+t("Essai","Attempt")+" "+tr.attempt} {tr.elapsed_ms!=null && " · "+tr.elapsed_ms+" ms"}</p>
        {tr.reason && <p className="text-xs text-slate-300">{tr.reason}</p>}
        {tr.rejected_claims?.map((item,j)=><p key={j} className="text-xs text-amber-200">{item.source_id} · {item.reason}</p>)}
      </li>)}</ol></details>}
  </div>;
}
function RunDialog({row,version,data,en,onClose}:{row:Run;version:Version;data:Index;en:boolean;onClose:()=>void}){
  const dialog=useRef<HTMLDialogElement>(null);
  const [details,setDetails]=useState<Detail|null>(null);
  const [error,setError]=useState(false);
  const t=(fr:string,eng:string)=>en?eng:fr;
  useEffect(()=>{
    const node=dialog.current!;
    const controller=new AbortController();
    node.showModal();
    fetch("/evaluation/"+version+".json",{signal:controller.signal}).then(r=>{if(!r.ok)throw Error();return r.json()})
      .then((records:Record<string,Detail>)=>{const d=records[runKey(row)];if(!d || d.status!==row.status)throw Error();setDetails(d)})
      .catch(()=>{if(!controller.signal.aborted)setError(true)});
    return ()=>{controller.abort();node.close()};
  },[version,row]);
  const p=data.pilot.find(r=>version==="v3" && runKey(r)===runKey(row));
  return <dialog ref={dialog} aria-labelledby="lab-title" onCancel={onClose} onClick={e=>{if(e.target===dialog.current)onClose()}}
    className="m-auto max-h-[90dvh] w-[min(48rem,94vw)] overflow-auto rounded-2xl border border-white/15 bg-[#101a2c] text-slate-100 shadow-2xl backdrop:bg-black/75">
    <div className="[overflow-wrap:anywhere]">
      <header className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-white/10 bg-[#101a2c] px-5 py-3">
        <span className="text-xs font-semibold tracking-wide text-cyan-200">{row.protocol} · {qid(row)}</span>
        <button className={button} onClick={onClose}>{t("Fermer","Close")} ×</button>
      </header>
      <div className="space-y-4 p-4 sm:p-6">
        <h3 id="lab-title" className="text-lg font-semibold">{row.question}</h3>
        <div className="flex flex-wrap items-center gap-3 text-sm"><Badge r={row} en={en}/>{strategyName(row.strategy,en)} · {row.ms.toLocaleString(en?"en-US":"fr-FR")} ms · {row.model_calls} {row.model_calls===1?t("appel LLM","LLM call"):t("appels LLM","LLM calls")}</div>
        {row.success===null && <p className="text-sm text-amber-100">{t("Génération libre sans preuve SEC. Cette réponse n’est pas notée.","Free generation without SEC evidence. This answer is unscored.")}</p>}
        {row.fallback && <p className="text-sm text-amber-100">{t("Repli extractif. Aucune génération validée.","Extractive fallback. No validated generation.")}</p>}
        {row.partial && <p className="text-sm text-amber-100">{t("Réponse partielle dans la campagne historique.","Partial answer in the historical campaign.")}</p>}
        {p && row.fallback && <p className="text-sm text-slate-300">{t("Relecture v4 du bandeau causal, extraits authentifiés","V4 review of the causal fallback, authenticated quotes")} · {p.displayed_valid_v4}/{row.citations}. {t("Verdict inchangé.","Verdict unchanged.")}</p>}
        {error?<p role="alert">{t("Fiche indisponible.","Record unavailable.")}</p>:!details?<p role="status">{t("Chargement…","Loading…")}</p>:<>
          {details.clarification && <p className={box}>{details.clarification}</p>}
          {!!details.facts.length && <div className={box}>
            <h4 className="font-semibold">{t("Valeurs enregistrées","Recorded figures")}</h4>
            <p className="mt-1 text-sm text-slate-300">{t("Valeurs conformes","Values matched")} · {row.numeric_hits}/{row.numeric_total} · {t("Provenance","Provenance")} · {row.numeric_provenance_hits}/{row.numeric_total}</p>
            {details.facts.map((f,i)=><article className="mt-3 border-t border-white/10 pt-3" key={i}>
              <p className="text-sm text-cyan-200">{f.ticker} · {f.period} · {f.concept}</p>
              <p className="text-lg font-medium tabular-nums">{/^-?\d+$/.test(f.value) ? BigInt(f.value).toLocaleString(en?"en-US":"fr-FR") : f.value} {f.unit}</p>
              <p className="text-xs text-slate-400">{[f.fact_id,f.context_id].filter(Boolean).join(" · ")}</p>
              <Filing s={f} bank={f.ticker} en={en}/>
            </article>)}
          </div>}
          {p && row.fallback && <p className="text-xs text-slate-300">{t("Les contrôles ci-dessous conservent le verdict brut du parseur v3, qui ne reconnaissait pas le bandeau causal.","The checks below preserve the raw v3 parser result. That parser did not recognise the causal fallback header.")}</p>}
          <BlockView block={details} en={en}/>
          {details.research.map((s,i)=><section key={i}><h4 className="mb-2 font-semibold text-violet-200">{s.sources[0]?.bank} · {t("Recherche documentaire","Documentary research")}</h4><BlockView block={s} en={en}/></section>)}
          <p className="text-xs text-slate-400">{[row.model,new Date(details.recorded_at_utc).toLocaleString(en?"en-GB":"fr-FR",{timeZone:"UTC"})+" UTC",row.status].filter(Boolean).join(" · ")}</p>
        </>}
      </div>
    </div>
  </dialog>;
}

export default function ExecutionBrowser({data,english:en,initial}:{data:Index;english:boolean;initial:{version:Version;query:string;status:string}}){
  const t=(fr:string,eng:string)=>en?eng:fr;
  const [version,setVersion]=useState(initial.version);
  const [query,setQuery]=useState(initial.query);
  const [status,setStatus]=useState(initial.status);
  const [strategy,setStrategy]=useState("");
  const [page,setPage]=useState(0);
  const [open,setOpen]=useState<Run|null>(null);
  const all=data.runs[version], stats=aggregate(all);
  const rows=filterRuns(status==="pilot"?pilotRows(data):all,query,strategy,status==="pilot"?"":status);
  const size=10, pages=Math.ceil(rows.length/size);
  const clear=()=>{setQuery("");setStatus("");setStrategy("");setPage(0)};
  return <section className="min-w-0 space-y-4" data-testid="run-browser">
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">{versions.map(v=><button key={v} aria-pressed={version===v} onClick={()=>{setVersion(v);clear()}}
      className={button+" text-left aria-pressed:border-cyan-300/60 aria-pressed:bg-cyan-400/10 aria-pressed:text-cyan-100"}>
      <strong className="uppercase">{v}</strong> · {{v1:t("Initiale","Baseline"),v2:t("Réévaluation","Rescore"),v3:t("Pilote","Pilot"),v4:t("Finale","Final")}[v]}
    </button>)}</div>
    <p className="text-sm text-slate-300">{all[0].protocol} · {stats.questions} questions · {stats.success}/{stats.scored} {t("réussites évaluables","scored passes")} · {stats.unscored} {t("hors score","unscored")}</p>
    <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-[1fr_auto_auto_auto]">
      <input className={control} type="search" aria-label={t("Rechercher","Search")} value={query} placeholder={t("Question, banque, numéro…","Question, bank, ID…")} onChange={e=>{setQuery(e.target.value);setPage(0)}}/>
      <select className={control} aria-label={t("Stratégie","Strategy")} value={strategy} onChange={e=>{setStrategy(e.target.value);setPage(0)}}>
        <option value="">{t("Toutes les stratégies","All strategies")}</option>
        {[...new Set(all.map(r=>r.strategy))].map(s=><option key={s} value={s}>{strategyName(s,en)}</option>)}
      </select>
      <select className={control} aria-label={t("Verdict","Outcome")} value={status} onChange={e=>{setStatus(e.target.value);setPage(0)}}>
        <option value="">{t("Tous les résultats","All outcomes")}</option>
        {Object.entries(statusNames).filter(([k])=>k!=="pilot"||version==="v3").map(([k,v])=><option value={k} key={k}>{v[en?1:0]}</option>)}
      </select>
      <button className={button} onClick={clear}>{t("Réinitialiser","Reset")}</button>
    </div>
    <div className="overflow-hidden rounded-xl border border-white/10 bg-[#101a2c]">
      <table className="block w-full text-left text-sm md:table">
        <caption className="sr-only">{t("Exécutions enregistrées","Recorded runs")}</caption>
        <thead className="hidden bg-white/5 text-slate-300 md:table-header-group"><tr>
          {["Question",t("Stratégie","Strategy"),t("Verdict","Outcome"),t("Durée","Time")].map(v=><th scope="col" key={v} className="px-4 py-3 font-medium">{v}</th>)}
        </tr></thead>
        <tbody className="block md:table-row-group">{rows.slice(page*size,(page+1)*size).map(r=>
          <tr key={runKey(r)} className="flex flex-wrap items-center gap-2 border-t border-white/10 px-4 py-3 first:border-0 hover:bg-white/5 md:table-row">
            <td className="w-full md:w-auto md:p-4"><button className={link+" text-left leading-relaxed"} onClick={()=>setOpen(r)}>
              <span className="mr-2 font-mono text-xs text-slate-400">{qid(r)}</span>{r.question} ↗</button></td>
            <td className="text-slate-300 md:p-4">{strategyName(r.strategy,en)}</td>
            <td className="md:p-4"><Badge r={r} en={en}/></td>
            <td className="whitespace-nowrap tabular-nums text-slate-300 md:p-4">{r.ms.toLocaleString(en?"en-US":"fr-FR")} ms</td>
          </tr>)}</tbody>
      </table>
      {!rows.length && <p className="p-6">{t("Aucune exécution ne correspond à ces filtres.","No runs match these filters.")}</p>}
    </div>
    <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
      <span role="status">{rows.length} {t("résultats","results")}</span>
      {pages>1 && <div className="flex items-center gap-3">
        <button className={button} disabled={!page} onClick={()=>setPage(page-1)} aria-label={t("Page précédente","Previous page")}>←</button>
        {page+1} / {pages}
        <button className={button} disabled={page+1>=pages} onClick={()=>setPage(page+1)} aria-label={t("Page suivante","Next page")}>→</button>
      </div>}
    </div>
    {open && <RunDialog row={open} data={data} version={version} en={en} onClose={()=>setOpen(null)}/>}
  </section>;
}
