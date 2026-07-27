#!/usr/bin/env python3
"""Fill the database with synthetic borrower-insurance business.

    python3 populate.py 30000 --rebuild

Deterministic from the seed: the same command produces the same database
every time, which is why nothing generated is versioned.

The legal parameters are read FROM THE DATABASE and passed into the
generator, never hardcoded. That is what makes the counterfactual cheap:
change the Lemoine threshold in `legal_parameter`, rebuild, and the whole
portfolio reorganises around the new line.
"""

from __future__ import annotations

import argparse
import math
import random
import sys
from datetime import date, timedelta

from insurance import db as db_mod
from insurance import letter as letter_mod
from insurance.generator import DATE_MAX, DATE_MIN, Generator

FORMULA_VERSION = "v1"


def _fmt(value: date) -> str:
    return value.isoformat()


def run(count: int, seed: int, rebuild: bool, selection_intensity: float = 1.0) -> None:
    conn = db_mod.rebuild() if rebuild else db_mod.connect()
    cur = conn.cursor()

    gen = Generator(
        seed, selection_intensity,
        lemoine_capital_threshold=db_mod.legal(conn, "LEMOINE_CAPITAL_THRESHOLD"),
        lemoine_age_at_end=int(db_mod.legal(conn, "LEMOINE_AGE_AT_END")),
        right_to_be_forgotten_years=int(db_mod.legal(conn, "RIGHT_TO_BE_FORGOTTEN_YEARS")),
        aeras_cap_pct=db_mod.legal(conn, "AERAS_SURPREMIUM_CAP_PCT"))
    rng = random.Random(seed + 99)

    stats = {"covers": 0, "refused": 0, "surpremium": 0, "aeras_capped": 0,
             "claims": 0, "claims_undisclosed": 0, "substituted": 0,
             "hidden_lemoine": 0, "hidden_oubli": 0, "hidden_concealed": 0,
             "no_questionnaire": 0, "foregone_surpremium": 0.0}

    borrower_id = 0
    cover_id = 0
    span = (DATE_MAX - DATE_MIN).days

    for loan_id in range(1, count + 1):
        signed_on = DATE_MIN + timedelta(days=rng.randrange(0, span - 60))
        borrower_count = 2 if rng.random() < 0.58 else 1

        people = [gen.borrower(signed_on) for _ in range(borrower_count)]
        histories = [gen.health_history(p, signed_on) for p in people]
        loan = gen.loan(people, histories, signed_on)

        t = gen.rng_split.random()
        split = "train" if t < 0.70 else "val" if t < 0.85 else "test"

        cur.execute(
            """INSERT INTO loan (id, reference, signed_on, amount, term_months,
                                 nominal_rate_pct, property_type, borrower_count)
               VALUES (?,?,?,?,?,?,?,?)""",
            (loan_id, f"PRT-{signed_on.year}-{loan_id:06d}", _fmt(signed_on),
             loan["amount"], loan["term_months"], loan["nominal_rate_pct"],
             loan["property_type"], borrower_count))

        for person, history, quotite in zip(people, histories, loan["quotites"]):
            borrower_id += 1
            cover_id += 1
            _write_cover(cur, gen, conn, loan_id, borrower_id, cover_id, person,
                         history, loan, quotite, split, signed_on, stats, rng)

        if loan_id % 2000 == 0:
            conn.commit()

    cur.execute(
        """INSERT INTO generation_metadata
           (n_loans, n_covers, seed, selection_intensity, reference_date,
            formula_version, comment)
           VALUES (?,?,?,?,?,?,?)""",
        (count, cover_id, seed, selection_intensity, _fmt(DATE_MAX), FORMULA_VERSION,
         "borrower response to the thresholds as observed in the market"
         if selection_intensity == 1.0
         else f"strategic response scaled to {selection_intensity}: the bunching "
              "and substitution figures are NOT the published ones"))
    conn.commit()
    _report(conn, stats, count, cover_id)
    conn.close()


def _write_cover(cur, gen, conn, loan_id, borrower_id, cover_id, person, history,
                 loan, quotite, split, signed_on, stats, rng) -> None:
    insured_capital = round(loan["amount"] * quotite / 100.0, 2)
    age_at_end = person["age"] + math.ceil(loan["term_months"] / 12)
    regime = gen.regime(insured_capital, age_at_end)

    cur.execute(
        """INSERT INTO borrower (id, reference, birth_date, occupation_code,
                                 smoker, bmi, hazardous_sport, annual_income)
           VALUES (?,?,?,?,?,?,?,?)""",
        (borrower_id, f"EMP-{borrower_id:07d}", _fmt(person["birth_date"]),
         person["occupation_code"], person["smoker"], person["bmi"],
         person["hazardous_sport"], person["annual_income"]))
    cur.execute(
        """INSERT INTO borrower_unpriceable
           (borrower_id, sex, genetic_risk_marker, family_history_early_death)
           VALUES (?,?,?,?)""",
        (borrower_id, person["sex"], person["genetic_risk_marker"],
         person["family_history_early_death"]))

    # Guarantees. Death and PTIA always; incapacity cover is demanded by
    # most lenders and refused by some borrowers on cost.
    guarantees = ["DEATH", "PTIA"]
    incapacity = int(rng.random() < 0.83 and person["age"] < 60)
    if incapacity:
        guarantees += ["ITT", "IPT"]

    cur.execute(
        """INSERT INTO cover (id, reference, loan_id, borrower_id, quotite_pct,
                              insured_capital, age_at_signature, age_at_loan_end,
                              medical_questionnaire_allowed, lemoine_capital_ok,
                              lemoine_age_ok, split)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (cover_id, f"CVR-{signed_on.year}-{cover_id:06d}", loan_id, borrower_id,
         quotite, insured_capital, person["age"], age_at_end,
         regime["medical_questionnaire_allowed"], regime["lemoine_capital_ok"],
         regime["lemoine_age_ok"], split))
    for code in guarantees:
        cur.execute("INSERT INTO cover_guarantee (cover_id, guarantee_code) VALUES (?,?)",
                    (cover_id, code))
    stats["covers"] += 1
    if not regime["medical_questionnaire_allowed"]:
        stats["no_questionnaire"] += 1

    # What the insurer was told, and what it was not.
    disclosed = gen.disclosure(history, regime, signed_on)
    for condition in disclosed:
        cur.execute(
            """INSERT INTO borrower_health_truth
               (borrower_id, health_condition_code, diagnosed_on, treatment_ended_on,
                disclosed_to_insurer, non_disclosure_reason)
               VALUES (?,?,?,?,?,?)""",
            (borrower_id, condition["code"], _fmt(condition["diagnosed_on"]),
             _fmt(condition["treatment_ended_on"]) if condition["treatment_ended_on"]
             else None,
             int(condition["disclosed"]), condition["non_disclosure_reason"]))
        if condition["disclosed"]:
            cur.execute(
                """INSERT INTO health_declaration (cover_id, health_condition_code, declared_on)
                   VALUES (?,?,?)""", (cover_id, condition["code"], _fmt(signed_on)))
        else:
            key = {"lemoine_no_questionnaire": "hidden_lemoine",
                   "right_to_be_forgotten": "hidden_oubli",
                   "concealed": "hidden_concealed"}[condition["non_disclosure_reason"]]
            stats[key] += 1

    declared = [c for c in disclosed if c["disclosed"]]
    base_rate = gen.base_rate(person, {"incapacity_cover": incapacity})
    decision = gen.underwrite(declared, base_rate)

    cur.execute(
        """INSERT INTO underwriting (cover_id, decided_on, outcome_code, surpremium_pct,
                                     aeras_applied, aeras_capped, exclusion_applied,
                                     base_rate_pct, final_rate_pct)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (cover_id, _fmt(signed_on + timedelta(days=rng.randrange(2, 25))),
         decision["outcome_code"], decision["surpremium_pct"],
         decision["aeras_applied"], decision["aeras_capped"],
         decision["exclusion_applied"], base_rate, decision["final_rate_pct"]))
    # The letters. Written for EVERY decision, including the refusals —
    # a refused applicant is the one the AERAS route exists for, and a
    # dataset that only kept letters for accepted files would have lost
    # exactly the cases the convention was written about.
    ground = letter_mod.ground_for(decision, bool(regime["medical_questionnaire_allowed"]))
    borrower_text, lender_text, mentions_aeras = letter_mod.write(
        ground, decision["final_rate_pct"], rng)
    cur.execute(
        """INSERT INTO decision_letter (cover_id, issued_on, ground_code,
                                       decided_by, borrower_text, lender_text,
                                       mentions_aeras)
           VALUES (?,?,?,?,?,?,?)""",
        (cover_id, _fmt(signed_on + timedelta(days=rng.randrange(3, 28))), ground,
         "template", borrower_text, lender_text, mentions_aeras))

    if decision["outcome_code"] in ("REFUSED", "ADJOURNED"):
        stats["refused"] += 1
        return                      # no cover, no policy, no claim
    if decision["surpremium_pct"] > 0:
        stats["surpremium"] += 1
    if decision["aeras_capped"]:
        stats["aeras_capped"] += 1
        # The loading the insurer measured and was not allowed to charge.
        foregone = decision.get("_raw_surpremium_pct", 0) - decision["surpremium_pct"]
        stats["foregone_surpremium"] += base_rate * foregone / 100.0 * insured_capital / 100.0

    _write_policy(cur, gen, cover_id, person, history, loan, decision, insured_capital,
                  incapacity, signed_on, disclosed, stats, rng)


def _write_policy(cur, gen, cover_id, person, history, loan, decision, insured_capital,
                  incapacity, signed_on, disclosed, stats, rng) -> None:
    """Run the policy forward to the observation date."""
    exposure_months = min(loan["term_months"],
                          max(1, round((DATE_MAX - signed_on).days / 30.44)))
    annual_premium = decision["final_rate_pct"] / 100.0 * insured_capital

    q_capital, q_incap = gen.true_risk(person, history)
    if not incapacity:
        q_incap = 0.0

    claim = None
    months_survived = exposure_months
    for month in range(1, exposure_months + 1):
        if rng.random() < q_capital / 12.0:
            claim = ("DEATH" if rng.random() < 0.88 else "PTIA", month)
            break
        if q_incap and rng.random() < q_incap / 12.0:
            claim = ("ITT" if rng.random() < 0.78 else "IPT", month)
            break
    if claim:
        months_survived = claim[1]

    # Substitution, if no claim came first.
    end_reason = None
    if claim is None and gen.substitutes(person, decision, exposure_months):
        end_reason = "substitution"
        months_survived = max(1, int(exposure_months * rng.uniform(0.15, 0.9)))
        stats["substituted"] += 1
    elif claim is None and exposure_months >= loan["term_months"]:
        end_reason = "term"

    premiums = round(annual_premium * months_survived / 12.0, 2)
    ended_on = (signed_on + timedelta(days=int(months_survived * 30.44))
                if (claim or end_reason) else None)
    cur.execute(
        """INSERT INTO policy (cover_id, started_on, ended_on, end_reason,
                               months_in_force, premiums_collected)
           VALUES (?,?,?,?,?,?)""",
        (cover_id, _fmt(signed_on), _fmt(ended_on) if ended_on else None,
         "claim" if claim else end_reason, months_survived, premiums))

    if not claim:
        return

    claim_type, month = claim
    occurred = signed_on + timedelta(days=int(month * 30.44))
    if claim_type in ("DEATH", "PTIA"):
        # Outstanding capital, straight-line for simplicity. The real
        # amortisation schedule would be a little higher early on.
        outstanding = insured_capital * max(0.0, 1.0 - month / loan["term_months"])
        amount = round(outstanding, 2)
    else:
        # Instalments for the duration of the incapacity.
        months_paid = min(rng.randint(2, 30), max(1, loan["term_months"] - month))
        monthly = insured_capital / loan["term_months"]
        amount = round(monthly * months_paid, 2)

    # Did an undisclosed condition cause it? Only meaningful when there
    # was one, and it is attributed probabilistically in proportion to how
    # much extra risk it carried.
    hidden = [c for c in disclosed if not c["disclosed"]]
    caused_by_undisclosed = 0
    if hidden:
        from insurance.generator import CONDITION_FACTORS
        excess = max(CONDITION_FACTORS[c["code"]][0] for c in hidden) - 1.0
        caused_by_undisclosed = int(rng.random() < min(0.85, excess / (1.0 + excess)))
        if caused_by_undisclosed:
            stats["claims_undisclosed"] += 1

    cur.execute(
        """INSERT INTO claim (cover_id, claim_type_code, occurred_on,
                              months_from_start, amount_paid, caused_by_undisclosed)
           VALUES (?,?,?,?,?,?)""",
        (cover_id, claim_type, _fmt(occurred), month, amount, caused_by_undisclosed))
    stats["claims"] += 1


def _report(conn, stats: dict, loans: int, covers: int) -> None:
    print(f"{loans} loans, {covers} covers\n")
    for key, label in (("no_questionnaire", "no medical questionnaire (Lemoine)"),
                       ("surpremium", "accepted with a surpremium"),
                       ("aeras_capped", "surpremium capped by AERAS"),
                       ("refused", "refused or adjourned"),
                       ("claims", "claims"),
                       ("claims_undisclosed", "claims from an undisclosed condition"),
                       ("substituted", "switched insurer (Lemoine)")):
        print(f"  {label:<38}{stats[key]:>8}  {100.0 * stats[key] / covers:5.2f} %")
    print()
    print("  Conditions the insurer never learned about:")
    for key, label in (("hidden_lemoine", "no questionnaire was allowed"),
                       ("hidden_oubli", "droit à l'oubli"),
                       ("hidden_concealed", "concealed by the borrower")):
        print(f"    {label:<36}{stats[key]:>8}")
    print(f"\n  Surpremium measured and not chargeable under AERAS: "
          f"{stats['foregone_surpremium']:,.0f} EUR".replace(",", " "))
    print()
    for row in conn.execute("SELECT * FROM v_class_balance"):
        print("  ", dict(row))
    print()
    for row in conn.execute("SELECT * FROM v_legal_blindness"):
        print("  ", dict(row))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("count", type=int, nargs="?", default=30000)
    parser.add_argument("--seed", type=int, default=20260727)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument(
        "--selection-intensity", type=float, default=1.0,
        help="How strongly borrowers arrange their cover around the legal "
             "thresholds, and how readily the healthy switch insurer. 1.0 is "
             "the documented world; 0 makes both behaviours vanish and the two "
             "regimes should converge. Recorded in generation_metadata.")
    args = parser.parse_args(argv)
    run(args.count, args.seed, args.rebuild, args.selection_intensity)
    return 0


if __name__ == "__main__":
    sys.exit(main())
