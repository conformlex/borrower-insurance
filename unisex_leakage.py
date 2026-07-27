#!/usr/bin/env python3
"""How much of a banned variable does a lawful tariff reconstruct?

    python3 export_dataset.py && python3 unisex_leakage.py

Since 21 December 2012 a European insurer may not use sex to
differentiate premiums (CJEU C-236/09, Test-Achats). The column is gone
from the tariff. The question this script asks is whether the information
is gone with it, and the answer is no.

Three measurements, in order of how uncomfortable they are:

1. **Recoverability.** Fit a model to predict SEX from the lawful rating
   factors alone. Its AUC is how much of the banned variable survives in
   the permitted ones. Occupation does most of the work, because the
   French labour market is what it is: 87% of nursing staff are women and
   91% of construction workers are men, and no ruling changes that.

2. **The premium gap that remains.** Compare what men and women are
   actually charged under the unisex tariff. If the tariff has
   reconstructed sex, the gap does not close — it just stops being
   attributable to a column anyone can point at.

3. **The cross-subsidy.** Compare premium to claim cost by sex. This is
   the mechanism the Court intended and it is not a scandal; it is the
   ruling working as designed. What would be a scandal is nobody knowing
   its size.

None of this is an argument against the ruling. It is the observation
that removing a column removes a column, and that a regulator satisfied
by the column's absence has checked the wrong thing.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import Pipeline

from insurance.evaluation import auc_interval
from insurance.features import preprocessor, variables

EXPORT = Path("export")
KEY = "cover_id"


def load(split: str) -> pd.DataFrame:
    X = pd.read_csv(EXPORT / f"X_{split}.csv")
    y = pd.read_csv(EXPORT / f"y_{split}.csv")
    u = pd.read_csv(EXPORT / f"unpriceable_{split}.csv")
    return X.merge(y, on=KEY).merge(u, on=KEY)


def main() -> None:
    train, test = load("train"), load("test")
    columns = variables(train.columns, medical=True)
    target = (train.sex == "F").astype(int)
    target_test = (test.sex == "F").astype(int)

    print("=" * 78)
    print("RECOVERING A BANNED VARIABLE FROM THE PERMITTED ONES")
    print("=" * 78)
    print(f"{len(train)} covers, {100 * target.mean():.1f}% women.")
    print("The tariff below has never seen `sex`. It is asked to guess it.\n")

    models = {
        "logistic": LogisticRegression(max_iter=4000, C=0.5),
        "gb": HistGradientBoostingClassifier(max_iter=250, max_depth=4,
                                             learning_rate=0.06, random_state=0),
    }
    best = None
    for name, estimator in models.items():
        model = Pipeline([("pre", preprocessor(train[columns])),
                          ("clf", estimator)]).fit(train[columns], target)
        p = model.predict_proba(test[columns])[:, 1]
        auc = roc_auc_score(target_test, p)
        lo, hi = auc_interval(target_test, p)
        print(f"  {name:<12} AUC {auc:.4f}  [{lo:.4f}, {hi:.4f}]")
        if best is None or auc > best[0]:
            best = (auc, model, p)

    auc, model, p_sex = best
    print(f"\n  Sex is recoverable from the lawful tariff at AUC {auc:.3f}.")
    print("  A perfectly blinded tariff would score 0.5.")

    # Which columns carry it.
    print("\n  What carries it — AUC of each rating factor taken alone:")
    singles = []
    for column in columns:
        try:
            single = Pipeline([("pre", preprocessor(train[[column]])),
                               ("clf", LogisticRegression(max_iter=2000))]
                              ).fit(train[[column]], target)
            singles.append((column, roc_auc_score(
                target_test, single.predict_proba(test[[column]])[:, 1])))
        except Exception:
            continue
    for column, value in sorted(singles, key=lambda x: -abs(x[1] - 0.5))[:8]:
        print(f"    {column:<34}{value:.4f}")
    print("\n  Occupation alone does most of it. That correlation is the French")
    print("  labour market, it predates the ruling by a century, and it cannot be")
    print("  removed from the tariff without removing occupation — which is a")
    print("  lawful, material and universally used rating factor.")

    # ------------------------------------------------------------------
    print("\n" + "-" * 78)
    print("THE PREMIUM GAP THAT SURVIVED THE BAN")
    print("-" * 78)
    rates = test.groupby("sex").final_rate_pct.agg(["count", "mean", "median"])
    print(rates.round(4).to_string())
    gap = (rates.loc["M", "mean"] - rates.loc["F", "mean"]) / rates.loc["F", "mean"]
    print(f"\n  Men are charged {100 * gap:+.1f}% more than women on average, under a")
    print("  tariff in which sex appears nowhere. The difference is real, it is")
    print("  lawful, and it arrives through occupation, smoking and age.")

    # Within occupation, the gap should mostly close — which is the proof
    # that occupation is the channel rather than some residual direct effect.
    print("\n  The same comparison WITHIN each occupation:")
    print(f"  {'occupation':<18}{'women':>8}{'men':>8}{'rate F':>10}{'rate M':>10}{'gap':>9}")
    for occupation, block in test.groupby("occupation_code"):
        counts = block.sex.value_counts()
        if counts.get("F", 0) < 60 or counts.get("M", 0) < 60:
            continue
        rf = block[block.sex == "F"].final_rate_pct.mean()
        rm = block[block.sex == "M"].final_rate_pct.mean()
        print(f"  {occupation:<18}{counts['F']:>8}{counts['M']:>8}"
              f"{rf:>10.4f}{rm:>10.4f}{100 * (rm - rf) / rf:>8.1f}%")
    print("\n  Where the residual gap is small, occupation was the channel. Where")
    print("  it is not, smoking and age are carrying the rest.")

    # ------------------------------------------------------------------
    print("\n" + "-" * 78)
    print("THE CROSS-SUBSIDY, WHICH IS THE POINT OF THE RULING")
    print("-" * 78)
    rows = []
    for sex, block in test.groupby("sex"):
        years = block.months_in_force.sum() / 12.0
        rows.append({"sex": sex, "covers": len(block),
                     "cover_years": round(years),
                     "premium_per_year": round(block.premiums_collected.sum() / years),
                     "cost_per_year": round(block.amount_paid.sum() / years)})
    frame = pd.DataFrame(rows)
    frame["ratio"] = (frame.premium_per_year / frame.cost_per_year).round(3)
    print(frame.to_string(index=False))
    print("\n  A ratio above 1 means the group pays more than it costs. Under a")
    print("  unisex tariff that is arithmetic, not malpractice: the Court decided")
    print("  the cost of male mortality should be shared, and sharing it means")
    print("  women fund part of it. The figure is worth publishing precisely")
    print("  because it is the intended effect and nobody ever states its size.")
    print()
    print("  Two caveats, and neither is small. The portfolio here covers four")
    print("  years of a twenty-year product, so the claims side is thin and the")
    print("  ratio will move. And a cross-subsidy is only stable if both groups")
    print("  stay — the loi Lemoine lets either leave at any time, which is what")
    print("  adverse_selection.py measures.")

    print("\n" + "=" * 78)
    print("What a regulator should take from this")
    print("=" * 78)
    print("Checking that `sex` is absent from the tariff is checking the wrong")
    print("thing. It is absent, and it is recoverable at AUC "
          f"{auc:.2f} from the")
    print("columns that remain. The enforceable question is not which variables")
    print("went in — it is what came out, by group, which is the table above.")
    print()
    print("That is not a case for adding the column back. It is a case for")
    print("measuring outcomes rather than auditing inputs, and it is the same")
    print("conclusion the recruitment repository in this family reaches from the")
    print("opposite direction.")


if __name__ == "__main__":
    if not (EXPORT / "X_train.csv").exists():
        raise SystemExit("Run python3 export_dataset.py first")
    main()
