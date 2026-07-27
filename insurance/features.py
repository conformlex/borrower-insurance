"""Rating factors and preprocessing.

Which variables may set a price, and which direction each is expected to
push. It lives in the library so that the pricing service, the leakage
study and the training script all reach the same definitions.

The exclusions here are not the same kind of object as in the other three
repositories. There, a variable was excluded because using it would be
unfair or would leak a label. Here two of them are excluded because a
court and a legislature said so, and one of those two is a genuinely
strong predictor whose absence makes the tariff measurably worse. That is
the trade the law made, deliberately, and the job of this file is to
implement it rather than to argue with it.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

# ----------------------------------------------------------------------
# The lawful rating factors
# ----------------------------------------------------------------------
VARIABLES = [
    # the person
    "age_at_signature", "occupation_code", "occupation_category", "manual_work",
    "smoker", "bmi", "hazardous_sport", "annual_income",
    # the operation
    "insured_capital", "term_months", "quotite_pct", "borrower_count",
    "property_type", "capital_to_income", "age_at_loan_end",
    "guarantee_count", "incapacity_cover",
    # the legal regime, and what was declared under it
    "medical_questionnaire_allowed", "declared_condition_count",
    "declared_worst_mortality_factor", "declared_worst_incapacity_factor",
    "declared_aeras_conditions",
    # exposure
    "exposure_months",
]

# The same set with everything medical removed. Not a modelling variant:
# it is the tariff the insurer is obliged to use on a third of its book,
# and training it separately is how you find out what that book costs.
VARIABLES_NO_MEDICAL = [c for c in VARIABLES
                        if not c.startswith("declared_")
                        and c != "medical_questionnaire_allowed"]

# ----------------------------------------------------------------------
# Excluded, and by whom
# ----------------------------------------------------------------------
EXCLUDED = {
    "sex":
        "BANNED BY LAW, not by judgement. CJEU C-236/09 (Test-Achats), in "
        "force 21 December 2012: sex may not differentiate premiums or "
        "benefits. It remains one of the strongest predictors of mortality "
        "in the file — men die at roughly 1.85 times the female rate at "
        "these ages — and excluding it makes the tariff worse. That is the "
        "trade the Court made. Note that the ban does NOT extend to "
        "reserving: v_technical_provisions uses sex, because the ruling "
        "governs what an individual is charged and not actuarial science.",
    "genetic_risk_marker":
        "prohibited outright by Code civil article 16-13 and Code de la "
        "santé publique L1141-1. Unlike sex it may not be used for "
        "anything at all, reserving included.",
    "family_history_early_death":
        "lawful to ask and routinely asked, and absent here because it is "
        "destroyed wholesale wherever the loi Lemoine applies. Including "
        "it would produce a tariff that works on two thirds of the book "
        "and cannot be computed on the other third.",
    "base_rate_pct":
        "what the incumbent tariff charged. It is the comparator, and a "
        "model given the comparator reproduces it.",
    "final_rate_pct":
        "same, after loading.",
    "surpremium_pct":
        "the incumbent's own answer, expressed as a percentage.",
    "underwriting_outcome":
        "the incumbent's decision. A model trained on it learns the "
        "underwriter, not the risk.",
    "months_in_force":
        "realised exposure, truncated AT the claim. Offsetting a frequency "
        "model on it teaches the model that short policies claim, which is "
        "true and backwards. `exposure_months` is the potential exposure "
        "and is the one to use.",
    "premiums_collected":
        "a function of the rate charged and of how long the cover lasted, "
        "both of which are outcomes.",
}

# ----------------------------------------------------------------------
# Expected coefficient signs
# ----------------------------------------------------------------------
# The target is always an adverse event, so "positive" means the variable
# pushes towards a claim.
#
# `capital_to_income` carries none either, and that one was a mistake the
# sign audit caught. It was declared positive by analogy with credit
# scoring, where a borrower stretched thin defaults more often. There is
# no such channel here: financial strain does not make anyone die, and the
# variable came back negative because it is collinear with occupation and
# income. Borrowing the intuition from a neighbouring domain is exactly
# how a sign expectation goes wrong.
#
# `annual_income` carries no expectation and the omission is deliberate:
# income predicts lower mortality through health and working conditions,
# and predicts higher incapacity claiming through the size of the
# instalment being protected. The two run in opposite directions and the
# net sign is an empirical question rather than a business rule.
EXPECTED_SIGNS = {
    "positive": ["age_at_signature", "age_at_loan_end", "smoker", "bmi",
                 "hazardous_sport", "manual_work", "declared_condition_count",
                 "declared_worst_mortality_factor",
                 "declared_worst_incapacity_factor", "declared_aeras_conditions",
                 "exposure_months"],
    "negative": [],
}

SIGN_THRESHOLD = 0.05


def preprocessor(X: pd.DataFrame) -> ColumnTransformer:
    numeric = X.select_dtypes(include=np.number).columns.tolist()
    categorical = [c for c in X.columns if c not in numeric]
    return ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")),
                          ("scale", StandardScaler())]), numeric),
        ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")),
                          ("enc", OneHotEncoder(handle_unknown="ignore",
                                                min_frequency=50,
                                                sparse_output=False))]), categorical)])


def variables(available, medical: bool = True) -> list[str]:
    wanted = VARIABLES if medical else VARIABLES_NO_MEDICAL
    available = set(available)
    return [c for c in wanted if c in available]


def audit_signs(model: Pipeline) -> list[tuple[str, float, str]]:
    clf = model.named_steps["clf"]
    if not hasattr(clf, "coef_"):
        return []
    names = [n.split("__", 1)[-1]
             for n in model.named_steps["pre"].get_feature_names_out()]
    coef = pd.Series(clf.coef_[0], index=names)
    anomalies = []
    for v in EXPECTED_SIGNS["positive"]:
        if v in coef and coef[v] < -SIGN_THRESHOLD:
            anomalies.append((v, float(coef[v]), "positive"))
    for v in EXPECTED_SIGNS["negative"]:
        if v in coef and coef[v] > SIGN_THRESHOLD:
            anomalies.append((v, float(coef[v]), "negative"))
    return anomalies
