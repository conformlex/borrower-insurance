#!/usr/bin/env python3
"""Export the dataset to training-ready CSV files.

    python3 export_dataset.py [--out export/]

Driven by `variable_dictionary`, never by `SELECT *`. Any column of
v_pricing_dataset missing from the dictionary fails the export rather than
silently entering X.

Produces, per split (`train` / `val` / `test`):

  X_<split>.csv            columns with role `feature` — the lawful tariff
  y_<split>.csv            columns with role `target`
  unpriceable_<split>.csv  what the law forbids pricing on, for study only

The third file is built from a different query and is the reason this
repository exists. It contains sex, the genetic marker, the family
history and the true health record — every one of them a real predictor,
every one of them out of bounds for the premium, and one of them (sex)
lawful in reserving.

Any model fitted on it is a study of what the law costs, never a tariff.
`unisex_leakage.py` uses it to measure how much of the banned variable the
lawful tariff reconstructs by itself, which is a question an insurer can
and should ask about its own book — and which nobody can answer without
holding the banned column.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from insurance import db

KEY = "cover_id"

UNPRICEABLE_QUERY = """
SELECT c.id                                              AS cover_id,
       bu.sex                                            AS sex,
       bu.genetic_risk_marker                            AS genetic_risk_marker,
       bu.family_history_early_death                     AS family_history_early_death,
       (SELECT COUNT(*) FROM borrower_health_truth t
         WHERE t.borrower_id = c.borrower_id)            AS true_condition_count,
       (SELECT COUNT(*) FROM borrower_health_truth t
         WHERE t.borrower_id = c.borrower_id AND t.disclosed_to_insurer = 0)
                                                         AS hidden_condition_count,
       (SELECT COALESCE(MAX(hc.mortality_factor), 1.0)
          FROM borrower_health_truth t
          JOIN health_condition hc ON hc.code = t.health_condition_code
         WHERE t.borrower_id = c.borrower_id)            AS true_worst_mortality_factor,
       (SELECT COALESCE(MAX(hc.mortality_factor), 1.0)
          FROM borrower_health_truth t
          JOIN health_condition hc ON hc.code = t.health_condition_code
         WHERE t.borrower_id = c.borrower_id AND t.disclosed_to_insurer = 0)
                                                         AS hidden_worst_mortality_factor,
       (SELECT GROUP_CONCAT(DISTINCT t.non_disclosure_reason)
          FROM borrower_health_truth t
         WHERE t.borrower_id = c.borrower_id AND t.disclosed_to_insurer = 0)
                                                         AS non_disclosure_reasons,
       COALESCE(cl.caused_by_undisclosed, 0)             AS claim_caused_by_undisclosed
  FROM cover c
  JOIN borrower_unpriceable bu ON bu.borrower_id = c.borrower_id
  LEFT JOIN claim cl ON cl.cover_id = c.id
 WHERE c.split = ?
 ORDER BY c.id
"""


class InconsistentExport(RuntimeError):
    pass


def _write(path: Path, fields: list[str], rows) -> tuple[str, int, int]:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(fields)
        n = 0
        for row in rows:
            writer.writerow(["" if row[c] is None else row[c] for c in fields])
            n += 1
    return path.name, n, len(fields)


def export(out: Path) -> None:
    conn = db.connect()
    columns = [r["name"] for r in conn.execute("PRAGMA table_info(v_pricing_dataset)")]
    dictionary = {r["column_name"]: r["role"]
                  for r in conn.execute("SELECT column_name, role FROM variable_dictionary")}

    orphans = [c for c in columns if c not in dictionary]
    if orphans:
        raise InconsistentExport(
            "v_pricing_dataset columns missing from the dictionary: "
            + ", ".join(orphans))
    stale = [c for c in dictionary if "." not in c and c not in columns]
    if stale:
        raise InconsistentExport(
            "dictionary entries with no matching column: " + ", ".join(stale))

    # The last gate before a CSV leaves the building. A tariff computed
    # from any of these is not merely unfair, it is unlawful.
    forbidden = {r["name"] for r in conn.execute("PRAGMA table_info(borrower_unpriceable)")}
    leaked = [c for c in columns if c in forbidden]
    if leaked:
        raise InconsistentExport(
            "unpriceable variables reached the pricing view: " + ", ".join(leaked))

    by_role = {role: [c for c in columns if dictionary[c] == role]
               for role in ("feature", "target")}

    out.mkdir(parents=True, exist_ok=True)
    summary: list[tuple] = []

    for split in ("train", "val", "test"):
        rows = conn.execute(
            "SELECT * FROM v_pricing_dataset WHERE split = ? ORDER BY cover_id",
            (split,)).fetchall()
        for role, prefix in (("feature", "X"), ("target", "y")):
            fields = [KEY] + [c for c in by_role[role] if c != KEY]
            summary.append(_write(out / f"{prefix}_{split}.csv", fields, rows))

        study = conn.execute(UNPRICEABLE_QUERY, (split,)).fetchall()
        if len(study) != len(rows):
            raise InconsistentExport(
                f"{split}: {len(rows)} covers but {len(study)} unpriceable records")
        summary.append(_write(out / f"unpriceable_{split}.csv",
                              list(study[0].keys()) if study else [KEY], study))

    print(f"Exported to {out}/\n")
    print(f"{'file':<28} {'rows':>9} {'columns':>9}")
    for name, n, c in summary:
        print(f"{name:<28} {n:>9} {c:>9}")

    print("\nOffset any frequency model on `exposure_months`, which is the")
    print("POTENTIAL exposure. `months_in_force` is truncated at the claim and is")
    print("in y_*, not X_*: a model offset on it learns that short policies claim.")
    print("\nThe medical columns of X are structurally zero wherever")
    print("`medical_questionnaire_allowed` is 0. That is not missingness and must")
    print("not be imputed — it is the loi Lemoine, and about a third of the book.")
    print("\nunpriceable_*.csv is for studying what the law costs. Fitting a tariff")
    print("on it would be unlawful, not merely unwise.")
    conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("export"))
    export(parser.parse_args().out)
