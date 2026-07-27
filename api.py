#!/usr/bin/env python3
"""Borrower insurance pricing service.

    uvicorn api:app --port 8000
    open http://localhost:8000/          # bilingual console
    open http://localhost:8000/docs      # generated OpenAPI docs

The service takes an application, decides which legal regime governs it,
and prices it under that regime. The regime is not a caller option: it
follows from the insured capital and the age at the end of the loan, and
the thresholds are read from `legal_parameter` rather than hardcoded.

Four refusals, and three of them are legal rather than editorial.

**It refuses health data where the loi Lemoine forbids collecting it.**
Below the capital threshold and before the age limit, a submitted health
declaration is rejected with a 422. Not ignored — rejected, because
ignoring it would mean the service had received and held data it was not
allowed to ask for.

**It has no field for sex.** Test-Achats has banned it from premiums
since December 2012, so there is nothing to send. `/reserving-note`
explains why the same variable is still lawful in technical provisions.

**It will not disclose a medical ground to the lender.** `/quote`
returns the applicant's letter; `/lender-note` returns the bank's, and
they are separate endpoints so that sending the wrong one takes effort.

**It will not issue an adverse decision without the AERAS route.** A
refusal or a loading carries the re-examination notice, or the response
is an error.
"""

from __future__ import annotations

import json
import math
import random
import uuid
from pathlib import Path
from typing import Literal

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from insurance import db
from insurance import letter as letter_mod

MODELS = Path("models")
EXAMPLES = Path("examples")
CONSOLE = Path("console.html")


def _reference() -> dict:
    conn = db.connect()
    try:
        return {
            "legal": {r["code"]: dict(r) for r in
                      conn.execute("SELECT * FROM legal_parameter")},
            "occupation": {r["code"]: dict(r) for r in
                           conn.execute("SELECT * FROM occupation")},
            "condition": {r["code"]: dict(r) for r in
                          conn.execute("SELECT * FROM health_condition")},
            "labels": {r["column_name"]: r["label"] for r in
                       conn.execute("SELECT column_name, label FROM variable_dictionary")},
        }
    finally:
        conn.close()


try:
    REF = _reference()
    TARIFF = joblib.load(MODELS / "tariff.joblib")
    NO_MEDICAL = joblib.load(MODELS / "tariff_no_medical.joblib")
    METRICS = json.loads((MODELS / "metrics.json").read_text(encoding="utf-8"))
except FileNotFoundError as exc:  # pragma: no cover
    raise SystemExit(
        f"Not found ({exc}). Run: python3 populate.py --rebuild && "
        "python3 export_dataset.py && python3 train.py") from exc

LEMOINE_CAPITAL = float(REF["legal"]["LEMOINE_CAPITAL_THRESHOLD"]["value"])
LEMOINE_AGE = int(REF["legal"]["LEMOINE_AGE_AT_END"]["value"])
AERAS_CAP = float(REF["legal"]["AERAS_SURPREMIUM_CAP_PCT"]["value"])

MODEL_VERSION = {
    "tariff": METRICS["models"]["lawful"]["model"],
    "tariff_auc": METRICS["models"]["lawful"]["test"]["auc"],
    "tariff_no_medical_auc": METRICS["models"]["lawful_no_medical"]["test"]["auc"],
    "cost_of_law_auc": METRICS["cost_of_law_auc"],
    "cost_of_lemoine_auc": METRICS["cost_of_lemoine_auc"],
    "lemoine_capital_threshold_eur": LEMOINE_CAPITAL,
    "lemoine_age_at_end": LEMOINE_AGE,
    "aeras_surpremium_cap_pct": AERAS_CAP,
}


class HealthDeclaration(BaseModel):
    condition_code: str = Field(examples=["DIABETES_2"])
    treatment_ended_on: str | None = Field(
        default=None,
        description="ISO date. Where the droit à l'oubli applies and this is "
                    "more than five years ago, the condition must NOT be "
                    "declared and the service will reject it.")


class Application(BaseModel):
    """An application. There is no field for sex, and that is deliberate.

    CJEU C-236/09 (Test-Achats) has banned sex from differentiating
    premiums since 21 December 2012, so there is nothing for a caller to
    send. See /reserving-note for why the same variable remains lawful in
    technical provisions — the ruling governs what an individual is
    charged, not actuarial science.
    """

    reference: str | None = None
    age: int = Field(ge=18, le=85)
    occupation_code: str = Field(examples=["CLERICAL"])
    smoker: bool = False
    bmi: float | None = Field(default=None, ge=12, le=70)
    hazardous_sport: bool = False
    annual_income: float = Field(gt=0)

    loan_amount: float = Field(gt=0)
    term_months: int = Field(ge=60, le=360)
    quotite_pct: float = Field(default=100.0, gt=0, le=100)
    borrower_count: Literal[1, 2] = 1
    property_type: Literal["primary_residence", "secondary_residence", "rental"] = \
        "primary_residence"
    incapacity_cover: bool = True

    declarations: list[HealthDeclaration] = Field(
        default_factory=list,
        description="Leave empty where the loi Lemoine forbids the "
                    "questionnaire. Sending them anyway is a 422.")


class QuoteResponse(BaseModel):
    quote_id: str
    reference: str | None
    insured_capital: float
    age_at_loan_end: int
    medical_questionnaire_allowed: bool
    regime_explanation: str
    risk_estimate: float
    outcome: str
    surpremium_pct: float
    aeras_capped: bool
    final_rate_pct: float
    annual_premium_eur: float
    borrower_letter: str
    mentions_aeras: bool
    model: dict
    warnings: list[str]


def _regime(insured_capital: float, age_at_loan_end: int) -> dict:
    capital_ok = insured_capital <= LEMOINE_CAPITAL
    age_ok = age_at_loan_end < LEMOINE_AGE
    allowed = not (capital_ok and age_ok)
    if allowed:
        why = []
        if not capital_ok:
            why.append(f"insured capital {insured_capital:,.0f} EUR is above the "
                       f"{LEMOINE_CAPITAL:,.0f} EUR threshold".replace(",", " "))
        if not age_ok:
            why.append(f"the loan ends at age {age_at_loan_end}, at or over {LEMOINE_AGE}")
        explanation = ("The medical questionnaire is allowed: "
                       + " and ".join(why) + ".")
    else:
        explanation = (
            f"The loi Lemoine forbids the questionnaire: insured capital "
            f"{insured_capital:,.0f} EUR is at or under {LEMOINE_CAPITAL:,.0f} "
            f"and the loan ends at age {age_at_loan_end}, before {LEMOINE_AGE}."
        ).replace(",", " ")
    return {"allowed": allowed, "capital_ok": int(capital_ok),
            "age_ok": int(age_ok), "explanation": explanation}


app = FastAPI(title="Borrower insurance pricing", version="1.0.0", description=__doc__)


@app.get("/", include_in_schema=False)
def console():
    if not CONSOLE.exists():
        raise HTTPException(404, "console.html not found")
    return FileResponse(CONSOLE)


@app.get("/examples", tags=["operations"])
def examples() -> list[dict]:
    out = []
    for path in sorted(EXAMPLES.glob("application_*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        out.append({"file": path.name, "reference": payload.get("reference"),
                    "title_en": payload.get("_title_en", path.stem),
                    "title_fr": payload.get("_title_fr", path.stem),
                    "application": payload})
    return out


@app.get("/health", tags=["operations"])
def health() -> dict:
    return {"status": "ok", "model": MODEL_VERSION}


@app.get("/model", tags=["operations"])
def model_card() -> dict:
    return {
        **MODEL_VERSION,
        "rating_factors": TARIFF["columns"],
        "banned_from_pricing": {
            "sex": "CJEU C-236/09 (Test-Achats), in force 21 December 2012. "
                   "Lawful in technical provisions; see /reserving-note.",
            "genetic_risk_marker": "Code civil article 16-13. Unlawful for "
                                   "any purpose, reserving included.",
        },
        "known_limits": [
            "The banned variables are real predictors AND largely "
            f"recoverable from the permitted ones. Removing all of them costs "
            f"{METRICS['cost_of_law_auc']} AUC. A model that never sees sex "
            "recovers it from occupation at AUC 0.82 — run unisex_leakage.py.",
            "Under a unisex tariff women pay about 1.32 times their claim cost "
            "and men 0.80 times theirs. That cross-subsidy is the Court's "
            "intended effect, not a defect, and it is worth stating because "
            "nobody ever states its size.",
            "The portfolio is four years old on a twenty-year product. No loss "
            "ratio is reported anywhere in this repository and none should be "
            "quoted from it.",
            "The service prices. It does not decide whether to lend.",
        ],
    }


@app.get("/reserving-note", tags=["operations"])
def reserving_note() -> dict:
    """Why sex is absent from pricing and present in reserving."""
    return {
        "pricing": "Sex may not differentiate premiums or benefits for an "
                   "individual. CJEU C-236/09, applicable 21 December 2012. "
                   "The application model has no field for it.",
        "reserving": "The ruling does not abolish the fact that women live "
                     "longer. An insurer ignoring that in its technical "
                     "provisions would mis-state its liabilities and breach "
                     "Solvency II from the other direction.",
        "in_this_repository": "v_technical_provisions joins sex. "
                              "v_pricing_dataset does not, and sql/checks.sql "
                              "verifies both halves.",
    }


@app.post("/quote", response_model=QuoteResponse, tags=["pricing"])
def quote(application: Application) -> QuoteResponse:
    insured_capital = round(application.loan_amount * application.quotite_pct / 100.0, 2)
    age_at_end = application.age + math.ceil(application.term_months / 12)
    regime = _regime(insured_capital, age_at_end)
    warnings: list[str] = []

    # The refusal that matters most. Health data sent where it may not be
    # collected is rejected rather than ignored: ignoring it would mean
    # the service had received and held it.
    if application.declarations and not regime["allowed"]:
        raise HTTPException(
            status_code=422,
            detail=(f"{len(application.declarations)} health declaration(s) were "
                    "submitted, and the loi Lemoine forbids the medical "
                    f"questionnaire on this application. {regime['explanation']} "
                    "The declarations are refused, not ignored — accepting them "
                    "would mean holding data that could not lawfully be asked "
                    "for."))

    # The droit à l'oubli. A condition whose treatment ended long enough
    # ago must not be declared, and a service that priced on it would be
    # pricing on information it was not entitled to hold.
    forgotten_years = float(REF["legal"]["RIGHT_TO_BE_FORGOTTEN_YEARS"]["value"])
    usable = []
    for declaration in application.declarations:
        condition = REF["condition"].get(declaration.condition_code)
        if condition is None:
            raise HTTPException(422, f"unknown condition {declaration.condition_code}")
        if condition["right_to_be_forgotten"] and declaration.treatment_ended_on:
            years = (pd.Timestamp("today")
                     - pd.Timestamp(declaration.treatment_ended_on)).days / 365.25
            if years > forgotten_years:
                warnings.append(
                    f"{condition['label']}: treatment ended {years:.0f} years ago, "
                    f"beyond the {forgotten_years:.0f}-year droit à l'oubli. It has "
                    "been DISCARDED and plays no part in the price. It should not "
                    "have been declared, and the questionnaire should not have "
                    "asked.")
                continue
        usable.append(condition)

    worst = max((c["mortality_factor"] for c in usable), default=1.0)
    in_grid = any(c["aeras_grid"] for c in usable)

    row = {
        "age_at_signature": application.age,
        "occupation_code": application.occupation_code,
        "occupation_category": REF["occupation"].get(
            application.occupation_code, {}).get("category", "employee"),
        "manual_work": REF["occupation"].get(
            application.occupation_code, {}).get("manual_work", 0),
        "smoker": int(application.smoker), "bmi": application.bmi,
        "hazardous_sport": int(application.hazardous_sport),
        "annual_income": application.annual_income,
        "insured_capital": insured_capital, "term_months": application.term_months,
        "quotite_pct": application.quotite_pct,
        "borrower_count": application.borrower_count,
        "property_type": application.property_type,
        "capital_to_income": round(insured_capital / application.annual_income, 2),
        "age_at_loan_end": age_at_end,
        "guarantee_count": 4 if application.incapacity_cover else 2,
        "incapacity_cover": int(application.incapacity_cover),
        "medical_questionnaire_allowed": int(regime["allowed"]),
        "declared_condition_count": len(usable),
        "declared_worst_mortality_factor": worst,
        "declared_worst_incapacity_factor": max(
            (c["incapacity_factor"] for c in usable), default=1.0),
        "declared_aeras_conditions": sum(1 for c in usable if c["aeras_grid"]),
        "exposure_months": application.term_months,
    }
    bundle = TARIFF if regime["allowed"] else NO_MEDICAL
    frame = pd.DataFrame([row]).reindex(columns=bundle["columns"])
    risk = float(bundle["model"].predict_proba(frame)[0, 1])

    # The incumbent tariff's shape, reproduced so the response is a price
    # and not only a score.
    base_rate = round(0.10 + 0.0062 * max(0, application.age - 25)
                      + 0.0009 * max(0, application.age - 45) ** 1.6, 4)
    base_rate *= 1.55 if application.smoker else 1.0
    base_rate *= 1.38 if application.incapacity_cover else 1.0
    base_rate = round(min(1.60, max(0.05, base_rate)), 4)

    raw_surpremium = 100.0 * (worst - 1.0) if worst >= 1.45 else 0.0
    aeras_capped = bool(in_grid and raw_surpremium > AERAS_CAP)
    surpremium = min(raw_surpremium, AERAS_CAP) if aeras_capped else raw_surpremium
    outcome = ("STANDARD" if surpremium == 0 else
               "AERAS_CAPPED" if aeras_capped else "SURPREMIUM")
    final_rate = round(base_rate * (1 + surpremium / 100.0), 4)

    if aeras_capped:
        warnings.append(
            f"the measured loading of {raw_surpremium:.0f}% was reduced to the "
            f"{AERAS_CAP:.0f}% AERAS ceiling. The difference is mutualised "
            "across the book, which is what the convention is for.")
    if not regime["allowed"]:
        warnings.append(
            "priced on the no-medical tariff. Every applicant in this segment "
            "pays the same medical loading, which is none — including the ones "
            "who would have been loaded, and including the ones who would have "
            "been refused.")

    ground = letter_mod.ground_for(
        {"outcome_code": outcome, "surpremium_pct": surpremium,
         "aeras_capped": int(aeras_capped), "exclusion_applied": 0},
        regime["allowed"])
    borrower_text, _lender, mentions_aeras = letter_mod.write(
        ground, final_rate, random.Random(0))

    if ground != "standard" and not mentions_aeras:
        raise HTTPException(
            500, "adverse decision without the AERAS re-examination notice")

    return QuoteResponse(
        quote_id=str(uuid.uuid4()), reference=application.reference,
        insured_capital=insured_capital, age_at_loan_end=age_at_end,
        medical_questionnaire_allowed=regime["allowed"],
        regime_explanation=regime["explanation"],
        risk_estimate=round(risk, 5), outcome=outcome,
        surpremium_pct=round(surpremium, 2), aeras_capped=aeras_capped,
        final_rate_pct=final_rate,
        annual_premium_eur=round(final_rate / 100.0 * insured_capital, 2),
        borrower_letter=borrower_text, mentions_aeras=bool(mentions_aeras),
        model=MODEL_VERSION, warnings=warnings)


@app.post("/lender-note", tags=["pricing"])
def lender_note(application: Application) -> dict:
    """The letter to the bank. Result and price, and nothing about why.

    A separate endpoint from `/quote`, which returns the applicant's
    letter. The insurer's medical service holds the questionnaire; the
    broker, the branch and the lender do not, and medical confidentiality
    does not lapse because a mortgage is waiting.
    """
    quoted = quote(application)
    ground = letter_mod.ground_for(
        {"outcome_code": quoted.outcome, "surpremium_pct": quoted.surpremium_pct,
         "aeras_capped": int(quoted.aeras_capped), "exclusion_applied": 0},
        quoted.medical_questionnaire_allowed)
    _borrower, lender_text, _aeras = letter_mod.write(
        ground, quoted.final_rate_pct, random.Random(1))
    return {
        "reference": application.reference,
        "lender_text": lender_text,
        "states_a_medical_ground": False,
        "note": ("This text says whether cover was granted and at what rate. "
                 "It does not say why, and the applicant's letter on /quote "
                 "does. The two must not be swapped: the lender has no right "
                 "to the medical ground, and the right does not lapse because "
                 "a loan is waiting to complete."),
    }
