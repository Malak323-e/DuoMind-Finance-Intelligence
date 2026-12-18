"use client";

import { useEffect, useState } from "react";
import { DataIntegrity } from "./data-integrity";
import AIFinancialInsights from "./ai-financial-insights";

const definitions = [
  "Earnings relative to average equity. The calculation can differ from the published ratio.",
  "Earnings relative to average assets. Check the calculation method.",
  "Net interest income relative to average earning assets. Definitions and adjustments vary.",
  "Interest income less interest expense, expressed in currency.",
  "Common equity tier 1 capital relative to risk-weighted assets. Check the regulatory approach.",
  "Profit or loss after expenses and tax for the period.",
  "Income for a period. Check definitions across banks.",
  "Book value of assets at a given date.",
  "Residual interest in assets after deducting liabilities.",
  "Operating expenses relative to revenue. Definitions can vary.",
  "Risk of a borrower or counterparty failing to meet obligations.",
  "Risk of losses from changes in prices, rates or market conditions.",
  "Risk of losses from processes, people, systems or external events.",
  "Retrieval of supporting documents. Documentary search alone does not use a language model.",
  "Structured reporting format used to identify published financial facts.",
];
const glossary = [
  ["ROE", "Return on equity", "Résultat net rapporté aux capitaux propres moyens ; pourcentage. Une estimation peut différer du ratio publié."],
  ["ROA", "Return on assets", "Résultat net rapporté aux actifs moyens ; pourcentage. La méthode utilisée doit être précisée."],
  ["NIM", "Net interest margin", "Marge nette d'intérêt rapportée à une base d'actifs productifs ; pourcentage. Définitions et ajustements varient."],
  ["NII", "Net interest income", "Revenus d'intérêts diminués des charges d'intérêts ; montant monétaire, différent du NIM."],
  ["CET1", "Common Equity Tier 1", "Capital réglementaire de base rapporté aux actifs pondérés des risques ; pourcentage. Périmètre et approche comptent."],
  ["Résultat net", "Net income", "Bénéfice ou perte sur une période après charges et impôts ; montant monétaire."],
  ["Revenus", "Revenue", "Produits sur une période ; montant monétaire. Vérifier les définitions employées par chaque banque."],
  ["Total des actifs", "Total assets", "Valeur comptable des ressources à une date donnée ; montant monétaire."],
  ["Capitaux propres", "Equity", "Part résiduelle des actifs après déduction des passifs ; montant monétaire."],
  ["Coefficient d'exploitation", "Efficiency ratio", "Charges rapportées aux revenus ; pourcentage. Un ratio plus faible peut indiquer des charges moins élevées par unité de revenu."],
  ["Risque de crédit", "Credit risk", "Risque de perte si un emprunteur ou une contrepartie ne respecte pas ses engagements."],
  ["Risque de marché", "Market risk", "Risque lié aux variations de taux, prix, cours ou autres conditions de marché."],
  ["Risque opérationnel", "Operational risk", "Risque de perte lié aux processus, personnes, systèmes ou événements externes."],
  ["RAG", "Retrieval-augmented generation", "Recherche de passages documentaires ; la recherche documentaire seule ne fait pas appel au modèle de langage."],
  ["XBRL", "eXtensible Business Reporting Language", "Format structuré utilisé pour identifier des faits publiés dans les rapports financiers."],
];

export default function OverviewHome({ apiBaseUrl, english = false, focus = "overview" }: { apiBaseUrl: string; english?: boolean; focus?: string }) {
  const [status, setStatus] = useState("Vérification des services…");
  const [snapshot, setSnapshot] = useState<Record<string, string>>({});
  const [available, setAvailable] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const base = apiBaseUrl.replace(/\/$/, "");
    Promise.allSettled([
      fetch(base + "/api/health", { signal: controller.signal }).then(r => { if (!r.ok) throw new Error(); return r.json(); }),
      fetch(base + "/api/research/index/status", { signal: controller.signal }).then(r => { if (!r.ok) throw new Error(); return r.json(); }),
    ]).then(([health, index]) => {
      if (controller.signal.aborted) return;
      const backend = health.status === "fulfilled" && health.value.status === "healthy" ? (english ? "Backend available" : "Backend accessible") : (english ? "Backend unavailable" : "Backend indisponible");
      const research = index.status === "fulfilled" ? (index.value.ready ? `${english ? "Research index" : "Index documentaire"} · ${index.value.documents} ${english ? "filing years" : "exercices"}` : (english ? "Research index unavailable" : "Index Research indisponible")) : (english ? "Research status unavailable" : "État Research indisponible");
      setSnapshot(health.status === "fulfilled" ? health.value.corpus?.last_companyfacts_filed ?? {} : {});
      setAvailable(health.status === "fulfilled" && health.value.status === "healthy");
      setStatus(`${backend} · ${research}`);
    });
    return () => controller.abort();
  }, [apiBaseUrl, english]);
  const links = english ? [["company-explorer","Explore a bank","View published facts and supporting evidence."],["financial-comparison","Compare","Compare metrics and trends with their limitations."],["duomind-assistant","Ask the Assistant","Ask a financial or documentary question."],["risk-intelligence","Explore risks","Read passages from SEC filings."]] : [
    ["company-explorer", "Explorer une banque", "Choisir une banque et consulter les faits et sources disponibles."],
    ["financial-comparison", "Comparer", "Comparer les indicateurs, ratios et tendances avec leurs réserves."],
    ["duomind-assistant", "Poser une question", "Demander une analyse chiffrée ou documentaire."],
    ["risk-intelligence", "Explorer les risques", "Consulter des passages provenant des rapports SEC."],
  ];
  return <div className="mt-8 space-y-6">
    <div hidden={focus !== "overview"} className="space-y-6"><p role="status" className="rounded-xl border border-cyan-400/20 bg-cyan-400/5 p-4 text-sm text-cyan-100">{status} · {english ? "Checks are not independent certification." : "Les contrôles ne constituent pas une certification indépendante."}</p>
    {!!Object.keys(snapshot).length && <details className="rounded-xl border border-violet-400/25 bg-violet-400/5 px-4 py-3 text-sm text-slate-200">
      <summary className="cursor-pointer text-violet-200">{english ? "Frozen SEC corpus · FY2020–2025 · No live updates" : "Corpus SEC figé · Exercices 2020–2025 · Sans actualisation en ligne"}</summary>
      <p className="my-2">{english ? "Latest filing date found in each Company Facts snapshot. This is not a download date." : "Dernière date de dépôt relevée dans chaque instantané Company Facts. La date de téléchargement n’est pas déduite."}</p>
      <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{Object.entries(snapshot).map(([name,date]) => <li key={name}>{name} · {date}</li>)}</ul>
    </details>}
    <DataIntegrity english={english} />
    {available && focus === "overview" && <AIFinancialInsights apiBaseUrl={apiBaseUrl} english={english} executive manual
      scope={{ view: "executive", banks: ["JPM", "BAC", "WFC", "C", "GS", "MS"], year: 2025 }} />}
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">{links.map(([id, title, description]) => <a key={id} href={`#${id}`} className="rounded-2xl border border-white/10 bg-[#101a2c] p-5 transition hover:border-cyan-400/40 focus-visible:outline-2 focus-visible:outline-cyan-300"><h3 className="font-semibold text-cyan-200">{title} →</h3><p className="mt-2 text-sm leading-6 text-slate-300">{description}</p></a>)}</div>
    <section className="rounded-2xl border border-white/10 bg-[#101a2c] p-5">
      <h3 className="text-lg font-semibold">{english ? "Banks and indicators" : "Banques et indicateurs couverts"}</h3>
      <p className="mt-2 text-sm leading-6 text-slate-300">JPMorgan Chase · Bank of America · Wells Fargo · Citigroup · Goldman Sachs · Morgan Stanley. {english ? "Fiscal years 2020–2025, subject to availability." : "Exercices 2020–2025, selon disponibilité."}</p>
      <p className="mt-2 text-sm leading-6 text-slate-300">{english ? "Assets, liabilities, earnings, revenue, NII, NIM, CET1, ROA and ROE depend on bank and period." : "La disponibilité des actifs, passifs, résultats, revenus et ratios dépend de la banque et de la période."}</p>
    </section></div>
    <details id="guide" hidden={focus === "glossary"} open={focus === "guide" || undefined} className="rounded-2xl border border-white/10 bg-[#101a2c] p-5"><summary className="cursor-pointer font-semibold">{english ? "Quick guide" : "Comment ça marche ? · Guide rapide"}</summary><ol className="mt-3 list-decimal space-y-2 pl-5 text-sm leading-6 text-slate-300"><li>{english ? "Choose a bank or configure a comparison." : "Choisissez une banque ou configurez une comparaison."}</li><li>{english ? "Review values, periods and warnings." : "Examinez les valeurs, les périodes et les avertissements."}</li><li>{english ? "Ask DuoMind Assistant and open the SEC sources." : "Posez une question à DuoMind Assistant et ouvrez les sources SEC."}</li><li>{english ? "Review checks before interpreting. A quote alone cannot establish a financial conclusion." : "Examinez les contrôles. Une citation seule ne certifie pas une conclusion financière."}</li></ol></details>
    <details id="glossary" hidden={focus === "guide"} open={focus === "glossary" || undefined} className="rounded-2xl border border-white/10 bg-[#101a2c] p-5"><summary className="cursor-pointer font-semibold">{english ? "Financial and technical glossary · FR / EN" : "Glossaire financier et technique · FR / EN"}</summary><dl className="mt-3 grid gap-3 md:grid-cols-2">{glossary.map(([fr, en, definition], i) => <div key={fr} className="rounded-lg border border-white/10 p-3"><dt className="font-semibold text-cyan-200">{fr} · {en}</dt><dd className="mt-1 text-sm leading-6 text-slate-300">{english ? definitions[i] : definition}</dd></div>)}</dl></details>
  </div>;
}
