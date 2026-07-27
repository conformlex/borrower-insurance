"""Evaluation for a tariff.

Ranking metrics are here because they are asked for. They are not what an
insurance model is judged on. A tariff is judged on whether the money
coming in covers the money going out, in every segment it is sold to, and
a model that ranks beautifully while charging one group twice its cost and
another half of it is a model that will lose the second group and keep the
first — which is the definition of a spiral.

So `premium_adequacy` is the deliverable, and it is deliberately reported
by the variables the law forbids pricing on. Not to price on them, but
because "does the unisex tariff over-charge women" is a question the
Court's ruling makes it necessary to be able to answer.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

MIN_SEGMENT = 200


def metrics(y, p) -> dict:
    auc = roc_auc_score(y, p)
    base = float(np.mean(y))
    ap = float(average_precision_score(y, p))
    return {"auc": round(float(auc), 4),
            "average_precision": round(ap, 4),
            "ap_lift": round(ap / base, 1) if base else None,
            "base_rate": round(base, 5),
            "n": int(len(y)), "events": int(np.sum(y))}


def auc_interval(y, p, n_boot: int = 300, seed: int = 0) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    y, p = np.asarray(y), np.asarray(p)
    scores = []
    for _ in range(n_boot):
        idx = rng.integers(0, len(y), len(y))
        if len(np.unique(y[idx])) < 2:
            continue
        scores.append(roc_auc_score(y[idx], p[idx]))
    if not scores:
        return (float("nan"), float("nan"))
    return (round(float(np.percentile(scores, 2.5)), 4),
            round(float(np.percentile(scores, 97.5)), 4))


def calibration_by_decile(y, p, n_bands: int = 10) -> pd.DataFrame:
    d = pd.DataFrame({"p": p, "y": np.asarray(y)})
    d["band"] = pd.qcut(d.p.rank(method="first"), n_bands,
                        labels=[f"D{i}" for i in range(1, n_bands + 1)])
    g = d.groupby("band", observed=True).agg(
        n=("y", "size"), claims=("y", "sum"),
        mean_p=("p", "mean"), observed=("y", "mean")).reset_index()
    g["gap"] = (g.mean_p - g.observed).abs()
    return g.round(4)


def premium_adequacy(frame: pd.DataFrame) -> pd.DataFrame:
    """Premium against claim cost, by segment, including the banned ones.

    `ratio` above 1 means the segment pays more than it costs and is
    subsidising; below 1 means it is subsidised. Under a unisex tariff
    those two numbers are exactly the mechanism the Court intended, and
    measuring them is not a challenge to the ruling — it is the only way
    to know whether the cross-subsidy is the size anyone expected.

    Cost per cover-year, not a loss ratio. See the note in the schema
    above v_legal_blindness: on a four-year window over a twenty-year
    product, claims over premiums collected so far is not a result.
    """
    rows = []
    dimensions = [
        ("sex", frame.sex),
        ("smoker", frame.smoker.map({0: "non_smoker", 1: "smoker"})),
        ("questionnaire", frame.medical_questionnaire_allowed.map(
            {0: "forbidden_lemoine", 1: "allowed"})),
        ("genetic_marker", frame.genetic_risk_marker.map({0: "absent", 1: "present"})),
        ("hidden_condition", (frame.hidden_condition_count > 0).map(
            {False: "none", True: "at_least_one"})),
    ]
    for name, series in dimensions:
        for group, idx in pd.Series(range(len(frame))).groupby(series.values):
            block = frame.iloc[idx.values]
            years = block.months_in_force.sum() / 12.0
            if len(block) < MIN_SEGMENT or years <= 0:
                continue
            premium = block.premiums_collected.sum()
            cost = block.amount_paid.sum()
            rows.append({
                "dimension": name, "group": str(group), "covers": len(block),
                "cover_years": round(years, 0),
                "premium_per_cover_year": round(premium / years, 0),
                "cost_per_cover_year": round(cost / years, 0),
                "ratio": round(premium / cost, 3) if cost else None,
            })
    return pd.DataFrame(rows)
