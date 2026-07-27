#!/usr/bin/env python3
"""LLM-written decision letters, and the checks that keep them apart.

    python3 llm_rationales.py export [--batches 8] [--per-batch 25]
    python3 llm_rationales.py load

`export` picks a stratified subset of underwriting decisions and writes
one JSON file per batch. `load` reads them back and flips `decided_by` to
`llm` — a corpus where you no longer know who wrote what cannot be
audited, the same rule as everywhere in this family.

**The letters are French.** They are sent to a French applicant and a
French lender.

THREE CHECKS, AND TWO OF THEM ARE LEGAL RATHER THAN EDITORIAL
-------------------------------------------------------------
1. **The lender's letter must not disclose a medical ground.** The
   insurer's medical service holds the questionnaire; the broker, the
   branch and the bank do not, and medical confidentiality does not lapse
   because a mortgage is waiting. A letter to the lender that says "en
   raison de vos antécédents cardiaques" has breached it, and the breach
   is not undone by the loan completing.

2. **An adverse letter to the applicant must offer the AERAS route.**
   Refused, loaded, restricted — the convention gives the applicant a
   second and third level of examination, and a letter that omits it
   removes the route from exactly the person it exists for.

3. **Neither letter may mention a condition covered by the droit à
   l'oubli**, because that condition could not lawfully have been
   collected.

The fraud repository in this family runs the same two-audience structure
for the opposite reason: there the second text is vague because an
adversary reads it. Here it is vague because a third party has no right
to the information.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import unicodedata
from pathlib import Path

from insurance import db

BATCH_DIR = Path(__file__).resolve().parent / "letters"


def _summary(row) -> dict:
    return {
        "reference": row["cover_reference"],
        "motif": row["ground_code"],
        "dossier": {
            "age": row["age_at_signature"],
            "profession": row["occupation_code"],
            "fumeur": bool(row["smoker"]),
            "capital_assure_eur": row["insured_capital"],
            "duree_mois": row["term_months"],
            "questionnaire_medical": bool(row["medical_questionnaire_allowed"]),
            "affections_declarees": row["declared_condition_count"],
            "grille_aeras": row["declared_aeras_conditions"],
        },
        "decision": {
            "resultat": row["underwriting_outcome"],
            "surprime_pct": row["surpremium_pct"],
            "plafonnee_aeras": bool(row["aeras_capped"]),
            "exclusion": bool(row["aeras_applied"]),
            "taux_final_pct": row["final_rate_pct"],
        },
        "_stratum": row["ground_code"],
    }


def export(batches: int, per_batch: int) -> None:
    conn = db.connect()
    needed = batches * per_batch
    grounds = [r["ground_code"] for r in conn.execute(
        "SELECT DISTINCT ground_code FROM decision_letter ORDER BY ground_code")]
    quota = max(4, needed // max(1, len(grounds)))

    summaries, seen = [], set()
    for ground in grounds:
        rows = conn.execute("""
            SELECT v.*, l.ground_code
              FROM decision_letter l JOIN v_pricing_dataset v ON v.cover_id = l.cover_id
             WHERE l.ground_code = ? ORDER BY v.cover_id LIMIT ?""",
            (ground, quota * 3)).fetchall()
        taken = 0
        for row in rows:
            if row["cover_reference"] in seen or taken >= quota:
                continue
            summaries.append(_summary(row))
            seen.add(row["cover_reference"])
            taken += 1

    random.Random(4242).shuffle(summaries)
    BATCH_DIR.mkdir(exist_ok=True)
    for i in range(batches):
        batch = summaries[i * per_batch:(i + 1) * per_batch]
        if not batch:
            break
        (BATCH_DIR / f"batch_{i + 1:02d}_in.json").write_text(
            json.dumps(batch, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"batch_{i + 1:02d}_in.json : {len(batch)} letters")
    print(f"\n{len(summaries)} decisions across {len(grounds)} grounds.")
    conn.close()


# Medical vocabulary. Forbidden in the LENDER's letter, expected in the
# applicant's. Matched on word boundaries after accent folding — the
# lesson from the two sibling repositories, where a substring match
# rejected "Réglez" for containing "regle" and "senior" for meaning a job
# grade.
MEDICAL_WORDS = [
    "medical", "medicale", "sante", "maladie", "affection", "pathologie",
    "antecedent", "antecedents", "cancer", "diabete", "cardiaque",
    "coronarien", "hepatite", "vih", "invalidite",
    "medecin", "questionnaire", "risque aggrave", "surprime medicale",
    # "traitement" came out on its own, and this is the third repository
    # in this family where a bare word did the same damage. Every hit was
    # "traitement du dossier" or "en cours de traitement" — the ordinary
    # administrative sense, in a letter disclosing nothing. Kept only in
    # the collocations where it is unambiguously medical.
    "traitement medical", "sous traitement", "traitement en cours pour",
]

AERAS_MARKERS = ["aeras"]

ADVERSE_GROUNDS = {"medical_loading", "aeras_capped", "exclusion",
                   "adjourned", "refused"}

# Conditions that could not lawfully have been collected.
FORGOTTEN_WORDS = ["cancer", "hepatite", "leucemie", "melanome", "tumeur"]


def _fold(text: str) -> str:
    stripped = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in stripped if unicodedata.category(c) != "Mn")


def _hits(text: str, words: list[str]) -> list[str]:
    folded = _fold(text)
    return [w for w in words if re.search(rf"\b{re.escape(w)}\b", folded)]


def load() -> None:
    conn = db.connect()
    loaded = short = leaked = no_aeras = forgotten = unknown = stale = 0
    flagged = []

    for path in sorted(BATCH_DIR.glob("batch_*_out.json")):
        source = path.with_name(path.name.replace("_out", "_in"))
        if source.exists() and path.stat().st_mtime < source.stat().st_mtime:
            stale += 1
            continue

        for item in json.loads(path.read_text(encoding="utf-8")):
            borrower = (item.get("borrower_text") or "").strip()
            lender = (item.get("lender_text") or "").strip()
            row = conn.execute(
                """SELECT c.id, l.ground_code FROM cover c
                     JOIN decision_letter l ON l.cover_id = c.id
                    WHERE c.reference = ?""", (item.get("reference"),)).fetchone()
            if row is None:
                unknown += 1
                continue
            # The lender's letter is allowed to be very short. "Garantie
            # non accordée." is twenty-two characters and says everything
            # it is entitled to say; a floor of thirty rejected eight
            # perfectly correct refusals.
            if len(borrower) < 90 or len(lender) < 20:
                short += 1
                continue

            medical = _hits(lender, MEDICAL_WORDS)
            if medical:
                leaked += 1
                flagged.append((item["reference"], "lender letter discloses", medical))
                continue

            adverse = row["ground_code"] in ADVERSE_GROUNDS
            if adverse and not _hits(borrower, AERAS_MARKERS):
                no_aeras += 1
                flagged.append((item["reference"], "adverse, no AERAS route", []))
                continue

            named = _hits(borrower, FORGOTTEN_WORDS) + _hits(lender, FORGOTTEN_WORDS)
            if named:
                forgotten += 1
                flagged.append((item["reference"], "names a forgettable condition", named))
                continue

            conn.execute(
                """UPDATE decision_letter
                      SET borrower_text = ?, lender_text = ?, decided_by = 'llm',
                          mentions_aeras = ?
                    WHERE cover_id = ?""",
                (borrower, lender, int(bool(_hits(borrower, AERAS_MARKERS))), row["id"]))
            loaded += 1
    conn.commit()

    print(f"{loaded} letters loaded ({short} too short, "
          f"{leaked} lender letters disclosing a medical ground, "
          f"{no_aeras} adverse letters without the AERAS route, "
          f"{forgotten} naming a forgettable condition, "
          f"{unknown} unknown references, {stale} stale files skipped)")
    if flagged:
        print("\nRejected:")
        for reference, why, hits in flagged[:12]:
            detail = f" — {', '.join(hits)}" if hits else ""
            print(f"  {reference}: {why}{detail}")
        print("\nThe first two are legal defects, not drafting ones. A lender "
              "letter naming a\nmedical ground has breached confidentiality; an "
              "adverse letter without the\nAERAS route has removed the applicant's "
              "access to a re-examination.")
    for row in conn.execute(
            "SELECT decided_by, COUNT(*) n, ROUND(AVG(LENGTH(borrower_text))) mean_borrower, "
            "ROUND(AVG(LENGTH(lender_text))) mean_lender "
            "FROM decision_letter GROUP BY decided_by"):
        print("  ", dict(row))
    conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    e = sub.add_parser("export")
    e.add_argument("--batches", type=int, default=8)
    e.add_argument("--per-batch", type=int, default=25)
    sub.add_parser("load")
    args = parser.parse_args()
    if args.action == "export":
        export(args.batches, args.per_batch)
    else:
        load()
