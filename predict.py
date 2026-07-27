#!/usr/bin/env python3
"""Price one cover from the database, with both letters.

    python3 predict.py CVR-2023-000304
    python3 predict.py --sample 3

Returns the model's risk estimate, the incumbent tariff's decision, the
legal regime that governed it, and the two letters it produced.

The two letters are the point of printing anything at all. One goes to
the applicant and may state the medical ground; one goes to the lender
and must not. Showing them side by side is the only way to see that the
separation is real rather than asserted — and this script prints them
together precisely because a system that sends them is never allowed to.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import joblib
import pandas as pd

from insurance import db

TARIFF = Path("models/tariff.joblib")
TARIFF_NO_MEDICAL = Path("models/tariff_no_medical.joblib")


def _labels(conn) -> dict[str, str]:
    return {r["column_name"]: r["label"]
            for r in conn.execute("SELECT column_name, label FROM variable_dictionary")}


def evaluate(references: list[str]) -> None:
    bundle = joblib.load(TARIFF)
    no_medical = (joblib.load(TARIFF_NO_MEDICAL)
                  if TARIFF_NO_MEDICAL.exists() else None)
    conn = db.connect()
    labels = _labels(conn)
    threshold = db.legal(conn, "LEMOINE_CAPITAL_THRESHOLD")
    age_limit = int(db.legal(conn, "LEMOINE_AGE_AT_END"))

    placeholders = ",".join("?" * len(references))
    rows = pd.read_sql(
        f"SELECT * FROM v_pricing_dataset WHERE cover_reference IN ({placeholders})",
        conn, params=references)
    if rows.empty:
        raise SystemExit("No cover found for those references.")

    for _, row in rows.iterrows():
        frame = pd.DataFrame([row])
        risk = float(bundle["model"].predict_proba(frame[bundle["columns"]])[0, 1])
        risk_blind = (float(no_medical["model"].predict_proba(
            frame[no_medical["columns"]])[0, 1]) if no_medical else None)

        print("=" * 76)
        print(f"{row['cover_reference']}   {row['loan_reference']}   "
              f"{row['borrower_reference']}")
        print(f"{row['age_at_signature']} y, {row['occupation_code']}, "
              f"{'smoker' if row['smoker'] else 'non-smoker'}, "
              f"{row['insured_capital']:,.0f} EUR insured at {row['quotite_pct']:.0f}%"
              .replace(",", " "))
        print("-" * 76)

        # The legal regime, spelled out, because it is what decided how
        # much the insurer was allowed to know.
        allowed = bool(row["medical_questionnaire_allowed"])
        print(f"Medical questionnaire        : {'allowed' if allowed else 'FORBIDDEN'}")
        if not allowed:
            print(f"   loi Lemoine applies: capital {row['insured_capital']:,.0f} EUR at or "
                  f"under {threshold:,.0f}".replace(",", " "))
            print(f"   and the loan ends at age {row['age_at_loan_end']}, under {age_limit}.")
            print("   No health question could lawfully be asked. The medical")
            print("   columns below are structurally zero, not missing.")
        print(f"Declared conditions          : {int(row['declared_condition_count'])}")
        print(f"Model risk of a claim        : {risk:6.2%}")
        if risk_blind is not None:
            print(f"   same file, no-medical tariff: {risk_blind:6.2%}   "
                  f"({risk_blind - risk:+.2%})")
        print(f"Incumbent decision           : {row['underwriting_outcome']}")
        print(f"   base rate {row['base_rate_pct']:.4f} %  "
              f"surpremium {row['surpremium_pct']:.1f} %  "
              f"final {row['final_rate_pct']:.4f} % of initial capital")
        if row["aeras_capped"]:
            print("   AERAS cap bound: the insurer charged less than the loading it")
            print("   measured, and the difference is mutualised across the book.")

        letter = conn.execute(
            "SELECT * FROM decision_letter WHERE cover_id = ?",
            (int(row["cover_id"]),)).fetchone()
        if letter:
            print(f"\n  LETTER TO THE APPLICANT ({letter['decided_by']}), in French —")
            print("  may state the medical ground, because it is their information:")
            print(f"    {letter['borrower_text']}")
            print(f"\n  LETTER TO THE LENDER ({letter['decided_by']}), in French —")
            print("  result and price, and nothing about why:")
            print(f"    {letter['lender_text']}")
            if letter["ground_code"] != "standard" and not letter["mentions_aeras"]:
                print("\n  ! This adverse letter does not offer the AERAS route.")

        # What the insurer never learned, which exists only because the
        # data is synthetic.
        hidden = conn.execute("""
            SELECT hc.label, t.non_disclosure_reason
              FROM borrower_health_truth t
              JOIN health_condition hc ON hc.code = t.health_condition_code
              JOIN cover c ON c.borrower_id = t.borrower_id
             WHERE c.id = ? AND t.disclosed_to_insurer = 0""",
            (int(row["cover_id"]),)).fetchall()
        if hidden:
            print("\n  What the insurer never learned (synthetic ground truth only):")
            for item in hidden:
                print(f"    {item['label']} — {item['non_disclosure_reason']}")
            print("  A real insurer holds none of this. It is here so that the cost")
            print("  of the law can be measured rather than argued about.")
        print()
    conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("references", nargs="*", help="cover references (CVR-...)")
    parser.add_argument("--sample", type=int, default=0,
                        help="draw N covers from the test split that carry a loading")
    args = parser.parse_args()

    if not TARIFF.exists():
        raise SystemExit("Run python3 export_dataset.py && python3 train.py first")

    refs = list(args.references)
    if args.sample:
        conn = db.connect()
        refs += [r["cover_reference"] for r in conn.execute(
            "SELECT cover_reference FROM v_pricing_dataset WHERE split='test' "
            "ORDER BY RANDOM() LIMIT ?", (args.sample,))]
        conn.close()
    if not refs:
        raise SystemExit("Give a reference, or use --sample N")
    evaluate(refs)
