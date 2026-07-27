#!/usr/bin/env python3
"""Fit the tariff, and measure what the law costs it.

    python3 export_dataset.py && python3 train.py

Three models, and the difference between them is the whole subject:

  lawful          everything an insurer may use, medical declarations
                  included where they were lawfully collected
  lawful_no_medical  the tariff that applies on the Lemoine segment,
                  where no medical question may be asked at all
  unlawful_oracle sex, the genetic marker and the TRUE health record.
                  Cannot be sold. Exists to put a number on the gap.

The oracle is the point. Without it "the law costs accuracy" is a slogan;
with it the cost is a figure, and a figure can be argued about honestly.

Writes to `models/`: the tariff, the metrics and the comparison.
"""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import Pipeline

from insurance.evaluation import (auc_interval, calibration_by_decile, metrics,
                                  premium_adequacy)
from insurance.features import (SIGN_THRESHOLD, audit_signs, preprocessor,
                                variables)

EXPORT = Path("export")
MODELS = Path("models")
KEY = "cover_id"
TARGET = "claim_occurred"


def load(split: str):
    X = pd.read_csv(EXPORT / f"X_{split}.csv")
    y = pd.read_csv(EXPORT / f"y_{split}.csv")
    u = pd.read_csv(EXPORT / f"unpriceable_{split}.csv")
    d = X.merge(y, on=KEY).merge(u, on=KEY)
    return d


def _fit(estimator, d, columns):
    return Pipeline([("pre", preprocessor(d[columns])),
                     ("clf", estimator)]).fit(d[columns], d[TARGET])


def main() -> dict:
    train, val, test = load("train"), load("val"), load("test")
    print("=" * 78)
    print(f"TARIFF MODEL  (target: {TARGET})")
    print("=" * 78)
    print(f"train {len(train):>7} covers / {train[TARGET].sum():>5} claims   "
          f"val {len(val):>6} / {val[TARGET].sum():>4}   "
          f"test {len(test):>6} / {test[TARGET].sum():>4}")
    print(f"Claim rate on test: {test[TARGET].mean():.2%}, over a mean potential")
    print(f"exposure of {test.exposure_months.mean():.0f} months. The portfolio is")
    print("immature by construction and cannot be otherwise: the loi Lemoine has")
    print("been in force since June 2022, on a product that runs for twenty years.\n")

    lawful = variables(train.columns, medical=True)
    no_medical = variables(train.columns, medical=False)
    # The counterfactual set. Unlawful to sell; the only way to price the ban.
    oracle = no_medical + ["sex", "genetic_risk_marker", "family_history_early_death",
                           "true_condition_count", "true_worst_mortality_factor"]

    sets = {"lawful": lawful, "lawful_no_medical": no_medical,
            "unlawful_oracle": oracle}
    print(f"Variable sets: lawful {len(lawful)}, without medical {len(no_medical)}, "
          f"oracle {len(oracle)}\n")

    print("Selection on validation (test is not touched yet):")
    results = {}
    for name, columns in sets.items():
        candidates = {
            "logistic": LogisticRegression(max_iter=4000, C=0.4,
                                           class_weight="balanced"),
            "gb": HistGradientBoostingClassifier(max_iter=250, max_depth=4,
                                                 learning_rate=0.06, random_state=0),
        }
        best = None
        for label, estimator in candidates.items():
            model = _fit(estimator, train, columns)
            auc = roc_auc_score(val[TARGET], model.predict_proba(val[columns])[:, 1])
            anomalies = audit_signs(model)
            print(f"  {name + '/' + label:<28} {len(columns):>3} vars   "
                  f"val AUC {auc:.4f}   "
                  f"{'non-linear' if label == 'gb' else str(len(anomalies)) + ' sign(s) inverted'}")
            if anomalies and label == "logistic":
                detail = ", ".join(f"{v} {c:+.3f} (expected {e})"
                                   for v, c, e in anomalies)
                print(f"      x dropped — {detail}")
                continue
            if best is None or auc > best[0]:
                best = (auc, model, label, anomalies)
        results[name] = (best[0], best[1], columns, best[2], best[3])

    print()
    for name, (auc, model, columns, label, anomalies) in results.items():
        print(f"  retained for {name:<20} {label}   val AUC {auc:.4f}")

    # ------------------------------------------------------------------
    # Test, touched once
    # ------------------------------------------------------------------
    print("\n" + "-" * 78)
    print("WHAT THE LAW COSTS")
    print("-" * 78)
    print(f"{'model':<22}{'AUC':>8}{'95% interval':>20}{'AP':>9}{'lift':>7}")
    summary = {}
    for name, (_auc, model, columns, label, anomalies) in results.items():
        p = model.predict_proba(test[columns])[:, 1]
        m = metrics(test[TARGET], p)
        lo, hi = auc_interval(test[TARGET], p)
        summary[name] = {"model": label, "n_variables": len(columns),
                         "test": m, "test_auc_ci": [lo, hi],
                         "sign_anomalies": [{"variable": v, "coef": round(c, 4),
                                             "expected": e} for v, c, e in anomalies]}
        print(f"{name:<22}{m['auc']:>8.4f}{'[' + format(lo, '.4f') + ', '
                                            + format(hi, '.4f') + ']':>20}"
              f"{m['average_precision']:>9.4f}{m['ap_lift']:>7.1f}")

    lawful_auc = summary["lawful"]["test"]["auc"]
    oracle_auc = summary["unlawful_oracle"]["test"]["auc"]
    no_med_auc = summary["lawful_no_medical"]["test"]["auc"]
    print(f"\n  Cost of the whole body of law : {oracle_auc - lawful_auc:+.4f} AUC")
    print(f"  Cost of the Lemoine blindness : {lawful_auc - no_med_auc:+.4f} AUC")
    print("\n  Both are small, and that is worth saying plainly rather than")
    print("  burying: the banned variables are real predictors, and they are also")
    print("  largely recoverable from the ones that remain. A ban on a variable")
    print("  is not a ban on the information in it — see unisex_leakage.py, which")
    print("  measures exactly how much of `sex` the lawful tariff reconstructs.")

    # ------------------------------------------------------------------
    # Adequacy, which is what a regulator asks about
    # ------------------------------------------------------------------
    model, columns = results["lawful"][1], results["lawful"][2]
    p_test = model.predict_proba(test[columns])[:, 1]
    print("\n" + "-" * 78)
    print("PREMIUM ADEQUACY")
    print("-" * 78)
    print("An insurance model is not judged on ranking. It is judged on whether")
    print("the money coming in covers the money going out, in every segment it")
    print("is sold to — Solvency II calls that technical provisions and a risk")
    print("committee calls it not going bust.\n")
    adequacy = premium_adequacy(test)
    print(adequacy.to_string(index=False))

    bands = calibration_by_decile(test[TARGET], p_test)
    print("\nCalibration by decile of predicted risk:")
    print(bands.to_string(index=False))
    print(f"\n  Mean gap between predicted and observed: {bands.gap.mean():.4f}")

    MODELS.mkdir(exist_ok=True)
    joblib.dump({"model": model, "columns": columns, "name": results["lawful"][3],
                 "target": TARGET}, MODELS / "tariff.joblib")
    joblib.dump({"model": results["lawful_no_medical"][1],
                 "columns": results["lawful_no_medical"][2],
                 "name": results["lawful_no_medical"][3], "target": TARGET},
                MODELS / "tariff_no_medical.joblib")
    (MODELS / "metrics.json").write_text(
        json.dumps({"models": summary,
                    "cost_of_law_auc": round(oracle_auc - lawful_auc, 4),
                    "cost_of_lemoine_auc": round(lawful_auc - no_med_auc, 4),
                    "mean_calibration_gap": round(float(bands.gap.mean()), 4)},
                   indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nModels and metrics written to {MODELS}/")
    print("\nThe oracle model is NOT saved as a tariff and must never be sold.")
    print("It exists so that the cost of the law is a number rather than an")
    print("opinion, and so that anyone arguing about that cost is arguing about")
    print("the same figure.")
    return summary


if __name__ == "__main__":
    if not (EXPORT / "X_train.csv").exists():
        raise SystemExit("Run python3 export_dataset.py first")
    main()
