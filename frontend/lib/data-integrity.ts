const STATUS = {
  published: ["Publié — source SEC", "Reported — SEC source"],
  calculated: ["Calculé — source SEC", "Calculated — SEC source"],
  review: ["À vérifier", "Review required"],
  unidentified: ["Non identifié dans les sources exploitées", "Not identified in the sources reviewed"],
  notPublished: ["Non publié", "Not published"],
  notComparable: ["Non comparable", "Not comparable"],
} as const;

export type IntegrityStatus = keyof typeof STATUS;

export function statusLabel(status: IntegrityStatus, english: boolean) {
  return STATUS[status][english ? 1 : 0];
}

const REVIEW_STATES = /review|provisional|blocked|a_valider|a_verifier|not_validated|conflict|ambiguous|mismatch|unreachable|error/i;
const MISSING_DETAILS: Record<string, readonly [string, string]> = {
  NOT_REPORTED: ["Aucun fait correspondant au concept et à la période demandés n’a été identifié dans les sources exploitées.", "No matching fact for the requested concept and period was identified in the sources reviewed."],
  NOT_IN_REFERENCE: ["Aucune valeur exploitable pour ce ratio dans le jeu de références DuoMind.", "No usable value for this ratio in the DuoMind reference set."],
  NOT_VALIDATED: ["La revue documentaire ou les contrôles sont insuffisants pour afficher cette valeur.", "Documentary review or checks are insufficient to display this value."],
  BLOCKED_SOURCE_INTEGRITY: ["Le contrôle d’intégrité de la source a échoué.", "The source integrity check failed."],
  INVALID_RATIO: ["Le pourcentage de la source a échoué au contrôle de validité.", "The source percentage failed validation."],
  CONFLICTING_VALUES: ["La source contient des valeurs divergentes pour le même concept et la même période.", "The source contains conflicting values for the same concept and period."],
  AMBIGUOUS_CONCEPT: ["Plusieurs faits ou concepts candidats divergent. La valeur ne peut pas être sélectionnée.", "Candidate facts or concepts disagree. A value cannot be selected."],
  NO_LOCAL_FILING: ["Aucun dépôt local utilisable pour cette banque et cet exercice.", "No usable local filing for this bank and year."],
  NOT_IXBRL: ["Le dépôt local ne contient pas de balisage iXBRL exploitable par ce lecteur.", "The local filing has no iXBRL markup usable by this reader."],
  FILING_PERIOD_MISMATCH: ["Le dépôt local déclare un exercice différent de celui demandé.", "The local filing declares a different reporting year."],
  NO_FISCAL_END: ["La date de clôture n’a pas pu être identifiée dans le dépôt.", "The reporting date could not be identified in the filing."],
  QUARTERLY_SOURCE_UNAVAILABLE: ["La source de données trimestrielles est indisponible.", "The quarterly data source is unavailable."],
  SEC_USER_AGENT_MISSING: ["La configuration requise pour l’accès à SEC Company Facts est absente.", "Required configuration for access to SEC Company Facts is missing."],
  SEC_UNREACHABLE: ["La source SEC Company Facts n’a pas pu être consultée.", "The SEC Company Facts source could not be accessed."],
  UNKNOWN_CIK: ["L’identifiant SEC du déclarant n’est pas connu du lecteur.", "The reader could not identify the registrant’s SEC CIK."],
  RATIO_SOURCE_ERROR: ["La source du ratio n’a pas pu être vérifiée ou lue.", "The ratio source could not be read or verified."],
  NOT_ADDITIVE: ["Le BPA du T4 ne peut pas être calculé par addition ou soustraction des périodes.", "Q4 earnings per share cannot be derived by adding or subtracting periods."],
  CANNOT_COMPUTE: ["Une donnée d’entrée manque ou le dénominateur est nul.", "An input is missing or the denominator is zero."],
};

const MESSAGES: Record<string, string> = {
  "Données trimestrielles insuffisantes pour une ou deux banques.": "Insufficient quarterly data for one or both banks.",
  "Périodes, unités ou concepts différents : comparabilité non démontrée.": "The periods, units or concepts differ. Comparability has not been established.",
  "Périodes ou unités incompatibles": "Incompatible periods or units.",
  "Une des deux périodes est indisponible ou hors plage.": "One period is unavailable or outside the covered range.",
  "Périodes, unités ou sources incompatibles ou insuffisantes.": "Periods, units or sources are incompatible or insufficient.",
  "Les dépôts peuvent contenir des versions ou retraitements différents ; vérifier les sources. Pour une base nulle ou négative, le pourcentage n'est pas affiché.": "Filings may contain different versions or restatements. Check the sources. A percentage is unavailable for a zero or negative baseline.",
  "Donnée manquante": "A value is missing from the comparison.",
  "Valeurs insuffisantes ou indisponibles.": "Insufficient or unavailable values.",
  "Périodes différentes.": "Different periods.",
  "Définitions ou méthodologies incompatibles.": "Incompatible definitions or methodologies.",
  "Définition ou preuve méthodologique revue manquante.": "A reviewed definition or methodology is missing.",
  "Périmètre, période, méthodologie ou provenance insuffisamment établis.": "Scope, period, methodology or provenance has not been established.",
  "Approche CET1 non établie.": "The CET1 approach has not been established.",
  "Base FTE ou managed/non managed non établie.": "The FTE or managed/non-managed basis has not been established.",
  "Définitions, périmètres et méthodes non démontrés comme comparables par des preuves structurées revues.": "Reviewed structured evidence of compatible definitions, scopes and methods is missing.",
  "NIM non etabli comme comparable pour cet etablissement; ne pas le remplacer par un spread.": "A comparable NIM definition has not been established for this institution. An interest spread cannot substitute for it.",
  "Ratio non valide dans notre jeu de donnees. Examiner les passages SEC candidats.": "The ratio has not been validated in the reference set. Review candidate excerpts in the SEC filings.",
  "Ligne publiée vérifiée dans le document pilote ; comparabilité entre banques non certifiée.": "The reported line was checked in the pilot filing. Comparability between banks has not been certified.",
  "Une ou plusieurs observations SEC n'ont pas ete trouvees.": "One or more SEC observations could not be identified.",
  "La decomposition des ecarts ne se reconcilie pas.": "The component differences do not reconcile with the total.",
  "FY du calcul Q4 different du FY comparatif le plus recent. Verifier les publications et notes.": "The full year used to calculate Q4 differs from the latest comparative full year. Check the filings and notes.",
  "Concordance SEC = coherence entre publications, pas audit independant.": "Agreement between SEC filings is an internal cross-check, without independent certification.",
};

const FRENCH_MESSAGES: Record<string, string> = {
  "Une ou plusieurs observations SEC n'ont pas ete trouvees.": "Une ou plusieurs observations SEC n’ont pas été identifiées.",
  "La decomposition des ecarts ne se reconcilie pas.": "La somme des écarts ne correspond pas à l’écart total.",
  "FY du calcul Q4 different du FY comparatif le plus recent. Verifier les publications et notes.": "L’exercice utilisé pour calculer le T4 diffère de l’exercice comparatif le plus récent. Consultez les dépôts et leurs notes.",
  "NIM non etabli comme comparable pour cet etablissement; ne pas le remplacer par un spread.": "La comparabilité du NIM n’est pas établie pour cette banque. Un écart de taux d’intérêt ne remplace pas ce ratio.",
  "Ratio non valide dans notre jeu de donnees. Examiner les passages SEC candidats.": "Ce ratio reste à valider dans le référentiel. Consultez les passages SEC proposés.",
};

/** Only application-authored financial prose. SEC excerpts are rendered verbatim. */
export function financialText(text: string) {
  return text
    .replace(/concept non publié/g, "concept non identifié dans les sources exploitées")
    .replace("exercice complet moins T1+T2+T3 (non publié directement)", "exercice complet moins T1+T2+T3")
    .replace(" ; non publié par la banque.", ".");
}

export function financialReason(reason: string | null | undefined, english: boolean, code?: string) {
  if (code === "NOT_SUPPORTED_QUARTERLY") {
    if (!english) return reason ?? undefined;
    return reason?.includes("NIM/CET1") ? "This NIM/CET1 reader handles annual ratios only." : "This method does not calculate quarterly ROA/ROE averages.";
  }
  // Keep documented source-specific limitations when the API provides them.
  if (reason && code === "NOT_IN_REFERENCE") {
    const note = Object.keys(MESSAGES).find(message => reason.endsWith(message));
    if (note) return english ? MESSAGES[note] : FRENCH_MESSAGES[note] ?? note;
    if (!english) return financialText(reason);
  }
  if (code && MISSING_DETAILS[code]) return MISSING_DETAILS[code][english ? 1 : 0];
  if (!reason) return undefined;
  return (english ? MESSAGES[reason] : FRENCH_MESSAGES[reason]) ?? financialText(reason);
}

export function comparisonStatus(reason: string | undefined): IntegrityStatus {
  return reason && ["Périodes ou unités incompatibles", "Périodes différentes.", "Définitions ou méthodologies incompatibles.",
    "Périodes, unités ou concepts différents : comparabilité non démontrée."].includes(reason) ? "notComparable" : "review";
}

type ValueMetadata = {
  hasValue: boolean;
  hasSecSource?: boolean;
  method?: string | null;
  quality?: string | null;
  reviewRequired?: boolean;
  code?: string;
  publicationAbsenceVerified?: boolean;
};

export function valueStatus({ hasValue, hasSecSource, method, quality, reviewRequired, code, publicationAbsenceVerified }: ValueMetadata): IntegrityStatus[] {
  if (!hasValue) {
    if (publicationAbsenceVerified === true) return ["notPublished"];
    if (code && code !== "NOT_REPORTED" && code !== "NOT_IN_REFERENCE" && code in MISSING_DETAILS) return ["review"];
    return reviewRequired ? ["unidentified", "review"] : ["unidentified"];
  }
  const origin = hasSecSource && method?.startsWith("reported") ? "published" :
    hasSecSource && method?.startsWith("derived") ? "calculated" : null;
  if (!origin) return ["review"];
  return reviewRequired || REVIEW_STATES.test(quality ?? "") ? [origin, "review"] : [origin];
}

const METHODS: Record<string, readonly [string, string]> = {
  reported_3_months: ["Valeur publiée sur trois mois (10-Q).", "Three-month value reported in the 10-Q."],
  reported_ixbrl_10q: ["Fait publié et repéré dans le balisage iXBRL du 10-Q.", "Reported fact identified in the 10-Q iXBRL markup."],
  reported_instant: ["Solde publié à la date de clôture.", "Reported balance at the period end."],
  reported_xbrl: ["Fait balisé dans le dépôt SEC.", "Tagged fact in the SEC filing."],
  reported_companyfacts: ["Fait extrait de SEC Company Facts.", "Fact extracted from SEC Company Facts."],
  derived_ytd_difference: ["Différence entre deux cumuls publiés.", "Difference between two reported year-to-date amounts."],
  derived_annual_minus_9m: ["Exercice complet (10-K) moins le cumul neuf mois (10-Q).", "Full year (10-K) minus the nine-month amount (10-Q)."],
  derived_q4: ["Exercice complet moins les trois premiers trimestres.", "Full year minus the first three quarters."],
  reference_dataset: ["Référence documentaire DuoMind. Voir le dépôt et les réserves.", "DuoMind reference set. See the filing and its qualifications."],
};

export function methodDetail(method: string | null | undefined, english: boolean) {
  return method ? METHODS[method]?.[english ? 1 : 0] : undefined;
}
