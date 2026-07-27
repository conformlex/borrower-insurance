#!/usr/bin/env python3
"""What happens when the insured can choose, and the insurer cannot ask.

    python3 export_dataset.py && python3 adverse_selection.py

The loi Lemoine did two things at once, and they compound.

It forbade the medical questionnaire below a capital threshold and before
an age at loan end. And it allowed any borrower to terminate and switch
insurer at any moment, with no notice and no anniversary date.

Each is defensible alone. Together they create a market in which the
insurer cannot ask and the customer can always leave, which is the
textbook setup for adverse selection — and the textbook is not a criticism
of the reform, it is a description of what has to be priced for.

Three measurements:

1. **Bunching.** Does the capital distribution pile up just under the
   threshold, and do the piled-up covers carry more health history?
2. **Who leaves.** Are the switchers the cheap risks?
3. **What both do to the book**, and what would have to be charged to
   stand still.

`--selection-intensity 0` at generation time turns off both behaviours.
If the findings below survive that, they came from somewhere else and this
script is wrong.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from insurance import db

EXPORT = Path("export")


def main() -> None:
    conn = db.connect()
    threshold = db.legal(conn, "LEMOINE_CAPITAL_THRESHOLD")
    frame = pd.read_sql("""
        SELECT c.insured_capital, c.medical_questionnaire_allowed, c.age_at_signature,
               u.final_rate_pct, u.surpremium_pct,
               p.months_in_force, p.premiums_collected, p.end_reason,
               COALESCE(cl.amount_paid, 0) AS amount_paid,
               (SELECT COUNT(*) FROM borrower_health_truth t
                 WHERE t.borrower_id = c.borrower_id) AS true_conditions,
               (SELECT COUNT(*) FROM borrower_health_truth t
                 WHERE t.borrower_id = c.borrower_id AND t.disclosed_to_insurer = 0)
                                                      AS hidden_conditions
          FROM cover c
          LEFT JOIN underwriting u ON u.cover_id = c.id
          LEFT JOIN policy p ON p.cover_id = c.id
          LEFT JOIN claim cl ON cl.cover_id = c.id
         WHERE p.months_in_force IS NOT NULL
    """, conn)
    meta = pd.read_sql("SELECT * FROM generation_metadata LIMIT 1", conn).iloc[0]
    conn.close()

    print("=" * 78)
    print("ADVERSE SELECTION UNDER THE LOI LEMOINE")
    print("=" * 78)
    print(f"{len(frame)} in-force covers. Threshold "
          f"{threshold:,.0f}".replace(",", " ")
          + f" EUR. Selection intensity {meta.selection_intensity}.")
    print()

    # ------------------------------------------------------------------
    print("-" * 78)
    print("1. BUNCHING AT THE THRESHOLD")
    print("-" * 78)
    window = frame[(frame.insured_capital >= threshold * 0.7)
                   & (frame.insured_capital <= threshold * 1.3)].copy()
    window["band"] = (window.insured_capital // 10000 * 10).astype(int)
    table = window.groupby("band").agg(
        covers=("insured_capital", "size"),
        with_condition_pct=("true_conditions", lambda s: round(100 * (s > 0).mean(), 1)),
        mean_conditions=("true_conditions", lambda s: round(s.mean(), 2)),
        questionnaire_pct=("medical_questionnaire_allowed",
                           lambda s: round(100 * s.mean(), 1))).reset_index()
    print(table.to_string(index=False))

    at_threshold = int(threshold // 10000 * 10)
    # Compare against the ADJACENT bands, not the mean of everything
    # below. The capital distribution slopes downwards across the window,
    # so averaging in the bands at 140k understates the local spike by
    # comparing it to a fatter part of the curve. A bunching estimator
    # compares to the density extrapolated from the immediate neighbours,
    # and the immediate neighbours are what this uses.
    neighbours = table[(table.band == at_threshold - 10)
                       | (table.band == at_threshold + 10)].covers.mean()
    spike = table[table.band == at_threshold].covers
    if len(spike):
        excess = spike.iloc[0] / neighbours - 1
        health_here = table[table.band == at_threshold].with_condition_pct.iloc[0]
        health_around = table[table.band != at_threshold].with_condition_pct.mean()
        print(f"\n  The band at {at_threshold}k holds {100 * excess:+.0f}% more covers "
              "than the bands below it,")
        print(f"  and {health_here:.1f}% of them carry a health condition against "
              f"{health_around:.1f}% elsewhere")
        print("  in the window. Volume alone could be a round-number effect. Volume")
        print("  AND a health gradient is people using the law as written.")

    # ------------------------------------------------------------------
    print("\n" + "-" * 78)
    print("2. WHO LEAVES")
    print("-" * 78)
    frame["left"] = frame.end_reason == "substitution"
    rows = []
    for left, block in frame.groupby("left"):
        years = block.months_in_force.sum() / 12.0
        rows.append({
            "group": "switched insurer" if left else "stayed",
            "covers": len(block),
            "with_condition_pct": round(100 * (block.true_conditions > 0).mean(), 1),
            "with_surpremium_pct": round(100 * (block.surpremium_pct > 0).mean(), 1),
            "mean_rate_pct": round(block.final_rate_pct.mean(), 4),
            "cost_per_cover_year": round(block.amount_paid.sum() / years),
        })
    print(pd.DataFrame(rows).to_string(index=False))
    stayed = frame[~frame.left]
    left = frame[frame.left]
    print(f"\n  Those who leave are {100 * (left.surpremium_pct > 0).mean():.1f}% loaded "
          f"against {100 * (stayed.surpremium_pct > 0).mean():.1f}% of those who stay,")
    print(f"  and pay {100 * (left.final_rate_pct.mean() / stayed.final_rate_pct.mean() - 1):+.1f}% "
          "less. The insurer is not losing customers at random.")
    print("  It is losing the ones it was making money on, and keeping the ones it")
    print("  priced at a cap it was not allowed to exceed.")

    # ------------------------------------------------------------------
    print("\n" + "-" * 78)
    print("3. WHAT IT COSTS TO STAND STILL")
    print("-" * 78)
    total_years = frame.months_in_force.sum() / 12.0
    stayed_years = stayed.months_in_force.sum() / 12.0
    cost_all = frame.amount_paid.sum() / total_years
    cost_stayed = stayed.amount_paid.sum() / stayed_years
    # Format the number, then thin-space its thousands separator. Applying
    # the replacement to the whole line ate the commas in the label too.
    def _eur(value):
        return f"{value:>10,.0f}".replace(",", " ")

    print(f"  Claim cost per cover-year, whole book        {_eur(cost_all)} EUR")
    print(f"  Claim cost per cover-year, after departures  {_eur(cost_stayed)} EUR")
    if cost_all:
        print(f"  The book the insurer keeps costs "
              f"{100 * (cost_stayed / cost_all - 1):+.1f}% more per cover-year than")
        print("  the book it wrote. That gap has to be recovered from the remaining")
        print("  customers, which raises their price, which gives the cheapest of")
        print("  THEM a reason to leave. That is the spiral, and it does not need")
        print("  anyone to behave badly — every party here is acting reasonably and")
        print("  within the law.")

    print("\n  What actually stops it is not clever pricing. It is that switching")
    print("  costs effort, that lenders impose equivalence requirements, and that")
    print("  most borrowers never look again after signing. A market held together")
    print("  by customer inertia is held together, but it is worth being honest")
    print("  about what is doing the holding.")

    # ------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("The honest limits of everything above")
    print("=" * 78)
    print("This portfolio runs from mid-2022, because that is when the loi Lemoine")
    print("came into force, on a product with a twenty-year term. Four years of")
    print("claims on a twenty-year contract is not an underwriting result, and")
    print("neither the French market nor this dataset can yet say what the reform")
    print("costs. Anyone who tells you otherwise is extrapolating.")
    print()
    print("What CAN be said now is structural rather than financial: the bunching")
    print("is visible immediately, the composition of who leaves is visible")
    print("immediately, and both are measurable on data an insurer already holds.")
    print("Those are the early-warning signs, and they are available years before")
    print("the loss ratio is.")


if __name__ == "__main__":
    main()
