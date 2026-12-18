"""Build an evidence-scoped registry; candidate names never become approvals."""
from __future__ import annotations

import json
from pathlib import Path

from duomind_analyst.quarterly_pilot import APPROVED
from quarterly_documents import cached_records

ROOT = Path(__file__).resolve().parent.parent


def build(candidates: dict, approved: dict = APPROVED) -> dict:
    entries = []
    for row in candidates["concepts"]:
        status = "configured_exact" if row["classification"] == "configured_exact" else "candidate_unreviewed"
        reason = "Nom candidat uniquement ; définition et périmètre à examiner."
        if row["metric_candidate"] == "cet1" and row["concept"] == "us-gaap:CommonEquityTierOneCapital" and row["unit"] == "iso4217:USD":
            status = "rejected_for_ratio"
            reason = "Montant en USD : ce concept de capital ne constitue pas le ratio CET1 exprimé en pourcentage."
        entries.append({**row, "status": status, "reason": reason})
    for (bank, metric), (accession, digest, concept, context, fact_id) in approved.items():
        record = cached_records(bank).get((2025, 2))
        entries.append({"bank": bank, "metric_candidate": metric, "concept": concept,
                        "status": "approved_document_scope", "period": "2025 Q2", "accession": accession,
                        "sha256": digest, "context_id": context, "fact_id": fact_id,
                        "source": record["url"] if record and record["accession"] == accession else None,
                        "reason": "Ligne, colonne et contexte du rapport pilote examinés ; aucune équivalence globale ni comparabilité interbanque."})
    return {"warning": "Registre documentaire, non certification financière ; les approbations sont limitées au document et contexte indiqués.", "entries": entries}


if __name__ == "__main__":
    candidates = json.loads((ROOT / "docs" / "dictionnaire_trimestriel_candidats.json").read_text(encoding="utf-8"))
    registry = build(candidates)
    path = ROOT / "docs" / "registre_concepts_trimestriels.json"
    path.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(registry['entries'])} entrées enregistrées : {path}")
