"use client";

import { useEffect, useState, type ReactNode } from "react";
import { aggregate, pilotRows, validateIndex, withTools, type Index, type Version } from "../lib/evaluation";
import ExecutionBrowser, { strategyName } from "./evaluation-runs";
import WorkspaceIcon from "./workspace-icon";

const panel = "min-w-0 rounded-2xl border border-white/10 bg-[#101a2c] p-4 sm:p-5";
const note = "text-sm leading-relaxed text-slate-300";
const link = "cursor-pointer text-sm font-semibold text-cyan-200 hover:text-white hover:underline";
const palette = {v1:"bg-violet-400",v2:"bg-slate-400",v4:"bg-cyan-300"};
type Compare = keyof typeof palette;
type Explore = (v: Version, query?: string, status?: string) => void;

function Bar({label, value, max, caption, version}:{label:string;value:number;max:number;caption:string;version:Compare}) {
  return <div className="flex items-center gap-2 text-xs tabular-nums">
    <span className="w-5 shrink-0 font-semibold uppercase text-slate-300">{label}</span>
    <div aria-hidden className="h-2 min-w-6 flex-1 overflow-hidden rounded-full bg-white/[.07]">
      <div style={{width: max ? `${value/max*100}%` : 0}} className={`h-full rounded-full ${palette[version]}`} />
    </div>
    <span className="font-medium text-slate-100">{caption}</span>
  </div>;
}

function Overview({data, english, explore}:{data:Index;english:boolean;explore:Explore}) {
  const t = (fr:string,en:string) => english ? en : fr;
  const num = (n:number) => n.toLocaleString(english?"en-US":"fr-FR",{maximumFractionDigits:2});
  const {runs} = data;
  const all = aggregate(runs.v4);
  const history = (["v1","v2","v4"] as const).map(id => ({id, ...aggregate(runs[id])}));
  const before = aggregate(runs.v1.filter(withTools)), after = aggregate(runs.v4.filter(withTools));
  const novel = pilotRows(data), pilot = aggregate(novel);
  const example = runs.v4.find(r=> r.question === "What does WFC report about credit risk in 2022?");
  const [latency,setLatency] = useState(false);
  const metrics = [
    [t("Rejets","Rejections"),before.rejected,after.rejected],
    [t("Appels LLM","LLM calls"),before.calls,after.calls],
    [t("Révisions","Revisions"),before.revisions,after.revisions],
    [t("Replis","Fallbacks"),before.fallbacks,after.fallbacks],
  ] as const;
  return <div className="space-y-5" data-testid="evaluation-summary">
    <section className="rounded-2xl border border-cyan-300/20 bg-linear-to-br from-[#102c3f] via-[#101b30] to-[#1d1938] p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs font-semibold tracking-[.15em] text-cyan-200 uppercase">{t("Campagne finale","Final campaign")} · {runs.v4[0].protocol}</p>
        <button className={link} onClick={()=>explore("v4")}>{t("Explorer les résultats","Explore results")} →</button>
      </div>
      <div className="mt-5 grid items-center gap-6 xl:grid-cols-[1.1fr_1fr]">
        <div className="flex flex-wrap items-center gap-5">
          <div className="relative grid size-28 shrink-0 place-items-center">
            <svg className="absolute inset-0 size-full -rotate-90" viewBox="0 0 100 100" aria-hidden>
              <circle cx="50" cy="50" r="44" fill="none" stroke="#263d55" strokeWidth="7"/>
              <circle cx="50" cy="50" r="44" pathLength="100" fill="none" stroke="#55e4f4" strokeWidth="7" strokeDasharray={`${all.rate??0} 100`}/>
            </svg>
            <strong className="text-2xl tracking-tight text-cyan-100">{all.rate==null?"—":num(all.rate)+" %"}</strong>
          </div>
          <div className="min-w-40 flex-1">
            <p className="text-4xl font-bold tracking-tight tabular-nums">{all.success}<span className="text-2xl text-slate-400">/{all.scored}</span></p>
            <p className="mt-1 text-sm font-medium">{t("Exécutions évaluables réussies","Scored runs passed")}</p>
            <p className="mt-2 text-sm text-slate-300">{all.questions} questions · {all.count} {t("exécutions","runs")}</p>
          </div>
        </div>
        <dl className="space-y-3">
          {([[t("Valeurs financières conformes","Matching financial values"),all.values,all.total,"financial-comparison"],
             [t("Provenances conformes","Matching source records"),all.provenance,all.total,"ai-research"],
             [t("Citations authentifiées","Authenticated quotes"),all.authentic,all.citations,"evaluation-lab"]] as const).map(([title,value,total,icon])=>
            <div key={icon} className="flex items-center justify-between gap-3 rounded-xl border border-white/10 bg-[#08111f]/45 px-3 py-2.5">
              <dt className="flex items-center gap-2 text-sm text-slate-200"><span className="text-cyan-300"><WorkspaceIcon name={icon}/></span>{title}</dt>
              <dd className="text-lg font-semibold tabular-nums">{value==null?"—":value+"/"+total}</dd>
            </div>)}
        </dl>
      </div>
      <p className="mt-5 border-t border-white/10 pt-4 text-sm leading-relaxed text-slate-300">
        {t("Ce taux porte uniquement sur les contrôles automatiques du benchmark. Il ne certifie pas la pertinence sémantique.","This rate applies only to the automatic benchmark checks. It does not certify semantic relevance.")}{" "}
        <button className={link} onClick={()=>explore("v4","","unscored")}>{all.unscored} {t("réponses du LLM seul hors score","LLM-only answers excluded")} ↗</button>
      </p>
    </section>
    <div className="grid gap-5 xl:grid-cols-[1fr_1.25fr]">
      <figure className={panel}>
        <figcaption className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-lg font-semibold">{latency?t("Latence médiane","Median latency"):t("Taux de réussite","Pass rate")}</h3>
          <div className="flex rounded-lg bg-[#080f1e] p-1">{[false,true].map(item=>
            <button key={String(item)} aria-pressed={item===latency} onClick={()=>setLatency(item)}
              className="cursor-pointer rounded-md px-3 py-1.5 text-xs text-slate-300 aria-pressed:bg-cyan-400/15 aria-pressed:text-cyan-200">
              {item?t("Latences","Latency"):t("Résultats","Scores")}</button>)}</div>
        </figcaption>
        {!latency ? <div className="space-y-4">{history.map(r=><div key={r.id}>
          <div className="mb-1.5 flex justify-between gap-3 text-sm">
            <button className={link} onClick={()=>explore(r.id)}>{r.id==="v1"?t("Initiale","Baseline"):r.id==="v2"?t("Réévaluation","Rescore"):t("Finale","Final")} ↗</button>
            <span className="text-slate-300">{r.success}/{r.scored}</span>
          </div>
          <Bar label={r.id} value={r.rate??0} max={100} caption={r.rate==null?"—":num(r.rate)+" %"} version={r.id}/>
        </div>)}
        <p className={note}>{t("V2 réévalue les réponses de v1. V4 exécute les mêmes questions avec la sélection de phrases.","V2 rescores the v1 answers. V4 runs the same questions with sentence selection.")}</p></div>
        : <div className="space-y-3" data-testid="latencies">
          {["rag","tools_once","tools_reflection","llm_only"].map(strategy=>{
            const times = (["v1","v4"] as const).map(id=>({id,ms:aggregate(runs[id].filter(r=>r.strategy===strategy)).latency}));
            return <div className="space-y-1" key={strategy}><p className="text-sm">{strategyName(strategy,english)}</p>
              {times.map(x=><Bar key={x.id} label={x.id} version={x.id} value={x.ms??0} max={Math.max(...times.map(t=>t.ms??0))} caption={x.ms===null?"—":num(x.ms)+" ms"}/>)}</div>;
          })}
          <p className={note}>{t("Échelle propre à chaque stratégie. Chargement, ordre et cache influencent ces durées.","Each strategy has its own scale. Loading, order and caching affect timings.")}</p>
        </div>}
      </figure>
      <section className={panel}>
        <h3 className="text-lg font-semibold">{t("Sélection avec outils","Tool-assisted selection")}</h3>
        <p className="mt-1 text-sm text-slate-400">Tools Once · Tools + Reflection · {after.count} {t("exécutions","runs")}</p>
        <div className="my-5 grid gap-5 sm:grid-cols-2">{metrics.map(([label,a,b])=>
          <figure key={label} className="space-y-2"><figcaption className="text-sm font-medium">{label}</figcaption>
            <Bar label="v1" value={a} max={Math.max(a,b)} caption={num(a)} version="v1"/>
            <Bar label="v4" value={b} max={Math.max(a,b)} caption={num(b)} version="v4"/>
          </figure>)}</div>
        <button className={link} onClick={()=>explore("v1","","corrected")}>{before.corrections} {t("corrections réussies en v1","successful v1 corrections")} ↗</button>
        {!after.revisions && <p className={"mt-2 "+note}>{t("Aucune révision nécessaire en v4. Le bénéfice marginal de la Reflection n’a donc pas été mesuré.","No revision was needed in v4, so the marginal benefit of Reflection was not measured.")}</p>}
      </section>
    </div>
    <details className={panel} data-testid="strategy-comparison">
      <summary className={link}>{t("Comparer les réussites par stratégie","Compare passes by strategy")}</summary>
      <div className="mt-4 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {["rag","tools_once","tools_reflection"].map(strategy=><figure className="space-y-2" key={strategy}>
          <figcaption className="text-sm font-semibold">{strategyName(strategy,english)}</figcaption>
          {history.map(({id})=>{
            const scores=aggregate(runs[id].filter(r=>r.strategy===strategy));
            return <Bar key={id} label={id} value={scores.success} max={scores.scored} version={id} caption={scores.success+"/"+scores.scored}/>;
          })}
        </figure>)}
      </div>
      <p className={"mt-4 "+note}>{t("En v4, le RAG restitue les extraits sans modèle. Les deux autres stratégies sélectionnent des identifiants de phrases. Python restitue le texte original. Le LLM seul rédige librement sans vérification SEC et reste hors score.","In v4, RAG retrieves excerpts without a model. Both tool strategies select sentence IDs and Python returns the original text. Free LLM-only answers have no SEC verification and remain unscored.")}</p>
    </details>
    <div className="grid gap-5 xl:grid-cols-[1.3fr_1fr]">
      {example && <article className={panel}>
        <p className="text-xs font-semibold uppercase tracking-widest text-cyan-300">{t("Étude de cas","Case study")} · Q{example.case}</p>
        <h3 className="mt-2 text-xl font-semibold">Wells Fargo · {t("Risque de crédit","Credit risk")} 2022</h3>
        <p className={"my-3 "+note}>{t("V1 écartait l’annexe EX-13 liée au 10-K. V2 reconnaît le document. En v4, le modèle sélectionne les phrases et Python restitue leur texte original.","V1 excluded the EX-13 attached to the 10-K. V2 recognises the document. In v4 the model selects sentences and Python retrieves their original text.")}</p>
        <div className="grid grid-cols-3 gap-2">{history.map(({id})=>{
          const stats=aggregate(runs[id].filter(r=>r.case===example.case));
          return <button key={id} onClick={()=>explore(id,"Q"+example.case)} className="cursor-pointer rounded-xl border border-white/10 bg-white/5 p-3 text-left hover:border-cyan-300/65">
            <span className="text-sm uppercase text-slate-300">{id} ↗</span><strong className="block text-xl text-white">{stats.success}/{stats.scored}</strong>
          </button>})}</div>
        <p className="mt-2 text-xs text-slate-400">{t("Réussites parmi les stratégies avec sources SEC","Passes among strategies using SEC evidence")}</p>
      </article>}
      <article className={panel+" bg-linear-to-br from-violet-400/10 to-transparent"}>
        <p className="text-xs font-semibold uppercase tracking-widest text-violet-300">{t("Pilote v3 · Hors score final","V3 pilot · Outside final score")}</p>
        <h3 className="mt-2 text-xl font-semibold">{pilot.questions} {t("questions inédites","unseen questions")}</h3>
        <p className="my-4 flex flex-wrap items-center gap-3"><strong className="text-3xl">{pilot.success}/{pilot.scored}</strong>
          <span className="rounded-full bg-amber-300/10 px-3 py-1 text-sm text-amber-200">{pilot.fallbacks} {t("replis sécurisés","safe fallbacks")}</span></p>
        <p className={note}>{t("Pour JPMorgan, les phrases retenues ne suffisent pas à expliquer la variation du résultat net. Le repli reste un échec de génération.","For JPMorgan, the candidates do not establish what drove the change in net income. A fallback remains a generation failure.")}</p>
        <button className={"mt-4 "+link} onClick={()=>explore("v3","","pilot")}>{t("Consulter les cas inédits","Review unseen cases")} →</button>
      </article>
    </div>
  </div>;
}

function Method({data,english}:{data:Index;english:boolean}) {
  const t=(fr:string,en:string)=>english?en:fr;
  const {runs,conditions:c}=data;
  const all=aggregate(runs.v4);
  const tools=runs.v4.filter(withTools);
  const cold=tools.find(r=>r.resident===false);
  const items=[
    ["RAG",t("Restitution extractive. Le moteur recherche des passages SEC et affiche les extraits sans solliciter le modèle.","Extractive retrieval. The search engine returns SEC excerpts without calling the model.")],
    ["Tools Once",t("Le modèle choisit des identifiants de phrases. Python extrait le texte original et vérifie les références, la période et les positions.","The model selects sentence IDs. Python extracts the original text and checks references, periods and offsets.")],
    ["Tools + Reflection",t("La même sélection autorise une seconde tentative après rejet. Un repli ne vaut jamais une génération validée.","The same selection allows a second attempt after rejection. A fallback never counts as a validated generation.")],
    [t("LLM seul","LLM only"),t("Génération libre, sans corpus documentaire ni vérification SEC. Les réponses restent consultables et sont exclues du taux de réussite.","Free generation without the corpus or SEC evidence checks. Answers remain available but are excluded from the pass rate.")],
  ];
  return <div className="space-y-5">
    <section className={panel}><h3 className="text-lg font-semibold">{t("Ce que mesurent les stratégies","What the strategies measure")}</h3>
      <dl className="mt-4 grid gap-4 md:grid-cols-2">{items.map(([title,body])=><div className="rounded-xl bg-white/5 p-4" key={title}><dt className="mb-1 font-semibold text-cyan-200">{title}</dt><dd className={note}>{body}</dd></div>)}</dl>
    </section>
    <section className={panel+" space-y-3"}><h3 className="text-lg font-semibold">{t("Conditions de mesure","Measurement conditions")}</h3>
      <p className={note}>Ollama {c.ollama} · {c.model} · {t("température","temperature")} {c.options.temperature} · {t("contexte","context")} {c.options.num_ctx} · {c.options.num_predict} tokens · {c.timeout_s} s</p>
      <p className={note}>{t("Les stratégies avec outils passent à tour de rôle en premier. Paires avec entrées identiques","The tool strategies alternate first position. Pairs with identical inputs")} · {new Set(tools.filter(r=>r.pair_matched).map(r=>r.case)).size}/{new Set(tools.map(r=>r.case)).size}</p>
      {cold && <p className={note}>{t("Modèle non chargé au début de","Model not resident at the start of")} Q{cold.case} · {strategyName(cold.strategy,english)} · {cold.ms.toLocaleString(english?"en-US":"fr-FR")} ms.</p>}
      <p className={note}>{t("Ces durées locales excluent le rendu navigateur. L’ordre, le cache, la longueur de sortie et le chargement peuvent modifier les médianes. On ne peut pas attribuer les écarts à la Reflection. La mesure de v1 et le préchargement de v4 diffèrent.","Local timings exclude browser rendering. Order, cache, output length and model loading affect medians. Timing differences cannot be attributed to Reflection. V1 measurement and v4 preloading differ.")}</p>
    </section>
    <section className={panel+" space-y-3"}><h3 className="text-lg font-semibold">{t("Périmètre et limites","Scope and limitations")}</h3>
      <p className={note}>{t("Les contrôles XBRL portent sur les actifs et passifs totaux, l’unité, la période, le fait et le contexte. Ils ne couvrent pas l’ensemble des ratios.","XBRL checks cover total assets and liabilities, units, periods, facts and contexts. They do not cover all ratios.")}</p>
      <p className={note}>{all.topicHits} {t("correspondances lexicales pour","lexical matches across")} {all.citations} {t("citations. Un passage cité plusieurs fois compte une seule fois par réponse. Les contrôles automatiques ne constituent pas une certification sémantique indépendante.","quotes. Each cited passage counts once per answer. Automated checks do not constitute independent semantic certification.")}</p>
      <p className={note}>{t("Le pilote v3 inclut aussi Q26. Les questions inédites sont isolées du score final. Les formulations et les extraits restent dans leur langue d’origine.","The v3 pilot also includes Q26. Unseen questions are separate from the final score. Original questions and excerpts retain their recorded language.")}</p>
    </section>
  </div>;
}

export default function EvaluationDashboard({english,children}:{english:boolean;children:ReactNode}) {
  const [data,setData]=useState<Index|null>(null);
  const [error,setError]=useState(false);
  const [attempt,retry]=useState(0);
  const [page,setPage]=useState(0);
  const [initial,setInitial]=useState<{version:Version;query:string;status:string}>({version:"v4",query:"",status:""});
  useEffect(()=>{
    const ctl=new AbortController();
    fetch("/evaluation/index.json",{signal:ctl.signal}).then(r=>{if(!r.ok)throw Error();return r.json()})
      .then(validateIndex).then(d=>{if(!ctl.signal.aborted)setData(d)})
      .catch(()=>{if(!ctl.signal.aborted)setError(true)});
    return ()=>ctl.abort();
  },[attempt]);
  const t=(fr:string,en:string)=>english?en:fr;
  const explore:Explore=(version,query="",status="")=>{
    setInitial({version,query,status});setPage(1);
    document.getElementById("evaluation-lab")?.scrollIntoView({block:"start"});
  };
  const pages=[t("Résultats","Results"),t("Exécutions","Runs"),t("Méthode","Method"),"Archives"];
  return <div className="mt-6 min-w-0 space-y-5" lang={english?"en":"fr"}>
    <nav aria-label="Evaluation Lab" className="flex flex-wrap gap-1 rounded-xl border border-white/10 bg-[#101a2c] p-1">
      {pages.map((label,i)=><button type="button" key={i} data-lab-page={i} aria-pressed={i===page} className="flex-auto cursor-pointer rounded-lg px-2 py-2 text-xs font-medium text-slate-300 hover:bg-white/5 aria-pressed:bg-cyan-400/15 aria-pressed:text-cyan-200 sm:flex-initial sm:px-5 sm:text-sm" onClick={()=>{if(i===1)setInitial({version:"v4",query:"",status:""});setPage(i)}}>{label}</button>)}
    </nav>
    {page===3? children : error ? <div role="alert" className={panel}>{t("Résultats indisponibles ou incohérents.","Results unavailable or inconsistent.")} <button className={link} onClick={()=>{setError(false);retry(n=>n+1)}}>{t("Réessayer","Retry")}</button></div>
      :!data?<p role="status">{t("Lecture des résultats locaux…","Reading local results…")}</p>
      :page===0?<Overview data={data} english={english} explore={explore}/>:page===1?<ExecutionBrowser data={data} english={english} initial={initial}/>:<Method data={data} english={english}/>}
    {page!==3 && <div className="flex flex-wrap gap-x-6 gap-y-2 border-t border-white/10 pt-4 text-sm">
      {[["metriques-v4",t("Indicateurs","Metrics")],["comparaison-v1-v2-v4",t("Comparaison des campagnes","Campaign comparison")],["pilote-inedit-separe",t("Pilote inédit","Unseen pilot")]].map(([file,label])=>
        <a key={file} className={link} href={`/evaluation/${file}.csv`} download>↓ {label} · CSV</a>)}
    </div>}
  </div>;
}
