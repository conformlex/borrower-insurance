#!/usr/bin/env python3
"""Ten applications for the pricing service.

    uvicorn api:app --port 8000 &
    python3 demo_applications.py

Writes the ten payloads to `examples/` — reusable with curl — then sends
them and prints what the service decided.

They are chosen to sit on both sides of every line the law draws: just
under and just over the Lemoine capital threshold, ending just before and
just after the age limit, with and without a condition in the AERAS grid,
and one that declares a cancer treated long enough ago that the droit à
l'oubli applies. A set where every application is ordinary is worth
nothing here, because the whole subject is what happens at the edges.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

EXAMPLES_DIR = Path("examples")
URL = "http://localhost:8000"


def _app(reference, title_en, title_fr, **kw):
    base = {"_title_en": title_en, "_title_fr": title_fr, "reference": reference,
            "smoker": False, "bmi": 24.5, "hazardous_sport": False,
            "quotite_pct": 100.0, "borrower_count": 1,
            "property_type": "primary_residence", "incapacity_cover": True,
            "declarations": []}
    base.update(kw)
    return base


APPLICATIONS = [
    _app("DEMO-01", "Just UNDER the Lemoine threshold — no questionnaire",
         "Juste SOUS le seuil Lemoine — aucun questionnaire",
         age=34, occupation_code="CLERICAL", annual_income=32000,
         loan_amount=195000, term_months=240),
    _app("DEMO-02", "Just OVER it — the questionnaire applies",
         "Juste AU-DESSUS — le questionnaire s'applique",
         age=34, occupation_code="CLERICAL", annual_income=32000,
         loan_amount=210000, term_months=240),
    _app("DEMO-03", "Under the capital line, but the loan ends at 61",
         "Sous le seuil de capital, mais le prêt finit à 61 ans",
         age=41, occupation_code="TEACHER", annual_income=36000,
         loan_amount=180000, term_months=240),
    _app("DEMO-04", "Split 50/50 — each share falls under the threshold",
         "Réparti 50/50 — chaque quotité passe sous le seuil",
         age=36, occupation_code="EXEC_ENG", annual_income=56000,
         loan_amount=380000, term_months=240, quotite_pct=50.0,
         borrower_count=2),
    _app("DEMO-05", "Type 2 diabetes, in the AERAS grid",
         "Diabète de type 2, dans la grille AERAS",
         age=48, occupation_code="RETAIL", annual_income=27000,
         loan_amount=260000, term_months=240,
         declarations=[{"condition_code": "DIABETES_2"}]),
    _app("DEMO-06", "Coronary disease — the loading meets the AERAS cap",
         "Maladie coronarienne — la majoration atteint le plafond AERAS",
         age=52, occupation_code="CONSTRUCTION", annual_income=29000,
         loan_amount=240000, term_months=180, smoker=True,
         declarations=[{"condition_code": "CORONARY"}]),
    _app("DEMO-07", "Treated hypertension — declared, and not loaded",
         "Hypertension traitée — déclarée, et non majorée",
         age=45, occupation_code="CIVIL_SERVANT", annual_income=32000,
         loan_amount=230000, term_months=240,
         declarations=[{"condition_code": "HYPERTENSION"}]),
    _app("DEMO-08", "Cancer treated in 2016 — the droit à l'oubli applies",
         "Cancer traité en 2016 — le droit à l'oubli s'applique",
         age=43, occupation_code="LIBERAL", annual_income=62000,
         loan_amount=300000, term_months=240,
         declarations=[{"condition_code": "BREAST_CANCER",
                        "treatment_ended_on": "2016-09-30"}]),
    _app("DEMO-09", "Health declared where the loi Lemoine forbids asking",
         "Santé déclarée là où la loi Lemoine interdit de demander",
         age=30, occupation_code="NURSE", annual_income=33000,
         loan_amount=150000, term_months=240,
         declarations=[{"condition_code": "ASTHMA_SEVERE"}]),
    _app("DEMO-10", "Manual trade, smoker, large capital, long term",
         "Métier manuel, fumeur, capital élevé, longue durée",
         age=39, occupation_code="DRIVER", annual_income=30000,
         loan_amount=340000, term_months=300, smoker=True, bmi=31.2),
]


def _post(path, payload):
    request = urllib.request.Request(
        f"{URL}{path}", data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def main() -> int:
    EXAMPLES_DIR.mkdir(exist_ok=True)
    for i, payload in enumerate(APPLICATIONS, start=1):
        (EXAMPLES_DIR / f"application_{i:02d}.json").write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(APPLICATIONS)} payloads written to {EXAMPLES_DIR}/\n")

    try:
        urllib.request.urlopen(f"{URL}/health", timeout=5)
    except urllib.error.URLError:
        print(f"Service unreachable at {URL}. Start it with:")
        print("    uvicorn api:app --port 8000")
        return 1

    print("=" * 78)
    print("TEN APPLICATIONS")
    print("=" * 78)
    print(f"{'ref':<9}{'capital':>10}{'quest.':>8}{'outcome':>14}{'rate %':>9}"
          f"{'premium':>10}  file")
    results = []
    for payload in APPLICATIONS:
        body = {k: v for k, v in payload.items() if not k.startswith("_")}
        try:
            r = _post("/quote", body)
        except urllib.error.HTTPError as exc:
            detail = json.loads(exc.read()).get("detail", "")
            print(f"{payload['reference']:<9}{'':>10}{'':>8}{'REFUSED':>14}"
                  f"{'':>9}{'':>10}  {payload['_title_en'][:34]}")
            results.append((payload, None, detail))
            continue
        results.append((payload, r, None))
        print(f"{r['reference']:<9}{r['insured_capital']:>10,.0f}"
              f"{('yes' if r['medical_questionnaire_allowed'] else 'NO'):>8}"
              f"{r['outcome']:>14}{r['final_rate_pct']:>9.4f}"
              f"{r['annual_premium_eur']:>10,.0f}  {payload['_title_en'][:34]}"
              .replace(",", " "))

    print("\nRequests the service REFUSED to process:")
    for payload, r, detail in results:
        if detail:
            print(f"\n  {payload['reference']} — {detail}")

    print("\nWarnings raised:")
    for payload, r, _d in results:
        if r and r["warnings"]:
            print(f"\n  {r['reference']} — {payload['_title_en']}")
            for w in r["warnings"]:
                print(f"    - {w}")

    print("\n" + "=" * 78)
    print("THE SAME DECISION, TWO RECIPIENTS")
    print("=" * 78)
    loaded = next((x for x in results if x[1] and x[1]["surpremium_pct"] > 0), None)
    if loaded:
        payload, r, _d = loaded
        note = _post("/lender-note",
                     {k: v for k, v in payload.items() if not k.startswith("_")})
        print(f"{r['reference']} — {payload['_title_en']}\n")
        print("  TO THE APPLICANT (may state the ground, it is their information):")
        print(f"    {r['borrower_letter']}")
        print(f"\n  AERAS re-examination offered: {r['mentions_aeras']}")
        print("\n  TO THE LENDER (result and price, never why):")
        print(f"    {note['lender_text']}")
        print("\n  The bank learns that cover was granted and at what rate. It does")
        print("  not learn why, and it has no right to. Medical confidentiality")
        print("  does not lapse because a mortgage is waiting to complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
