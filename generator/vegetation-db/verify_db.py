#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_db.py — verify vegetation.db: row counts, provenance-flag sanity,
and the three worked example lookups from SCHEMA.md, executed through the
reference implementation of the documented query contract.

Run:  python3 verify_db.py        (exit code 0 = all checks pass)
"""

import sqlite3
import sys
from pathlib import Path

DB = Path(__file__).resolve().parent / "vegetation.db"

GRADE_ORDER = [405, 406, 407, 408, 409, 410, 411]


# ------------------------------------------------- reference query contract
# (Mirrors SCHEMA.md §Query contract. The generator will implement its own
# version later; this one exists so the contract is testable today.)

def lookup(con, *, subzone=None, site_series=None, canopy=None,
           understory=None, species_form=None):
    """Return dict(grade_min, grade_max, confidence, evidence_chain,
    survey_doubt, doubt_reason).

    Resolution order: (1) direct species/form prior; (2) BEC chain by
    subzone+site_series; (3) BEC chain by canopy context; (4) understory
    prior via the chain's expected understory. Habitat-only (L2) evidence
    is capped by the double-evidence gate: it yields a grade RANGE marked
    survey_doubt=True ('possibly present, density unknown')."""
    con.row_factory = sqlite3.Row
    chain_evidence = []

    def prior_for(term):
        if not term:
            return None
        rows = con.execute(
            "SELECT * FROM grade_priors WHERE subject LIKE ? "
            "AND grade_min IS NOT NULL", (f"%{term}%",)).fetchall()
        return rows[0] if rows else None

    # (1) direct species x form prior
    if species_form:
        row = prior_for(species_form)
        if row:
            return {
                "grade_min": row["grade_min"], "grade_max": row["grade_max"],
                "confidence": row["confidence"],
                "evidence_chain": [
                    f"grade_priors[{row['subject']}] basis={row['evidence_basis']}"],
                "survey_doubt": row["confidence"] == "low",
                "doubt_reason": ("low-confidence prior" if row["confidence"] == "low" else ""),
            }

    # (2)/(3) BEC chain
    chain = None
    if subzone and site_series:
        chain = con.execute(
            "SELECT * FROM bec_chains WHERE subzone LIKE ? AND site_series=? "
            "AND expected_understory != ''", (f"%{subzone}%", site_series)).fetchone()
    if chain is None and canopy:
        chain = con.execute(
            "SELECT * FROM bec_chains WHERE canopy_context LIKE ? "
            "AND expected_understory != ''", (f"%{canopy}%",)).fetchone()
    if chain is not None:
        chain_evidence.append(
            f"bec_chains[{chain['subzone']} {chain['site_series']} "
            f"{chain['series_name']}] -> {chain['expected_understory']}")
        if chain["grade_min"] is not None:
            return {
                "grade_min": chain["grade_min"], "grade_max": chain["grade_max"],
                "confidence": chain["confidence"],
                "evidence_chain": chain_evidence,
                "survey_doubt": True,
                "doubt_reason": ("double-evidence gate: habitat (L2) only, "
                                 "density unknown until L3/L4 evidence"),
            }
        # (4) chain without its own grade -> understory species prior
        if understory or chain["expected_understory"]:
            row = prior_for(understory or chain["expected_understory"].split(" ")[0])
            if row:
                chain_evidence.append(
                    f"grade_priors[{row['subject']}] basis={row['evidence_basis']}")
                return {
                    "grade_min": row["grade_min"], "grade_max": row["grade_max"],
                    "confidence": "low",
                    "evidence_chain": chain_evidence,
                    "survey_doubt": True,
                    "doubt_reason": ("double-evidence gate: habitat (L2) only, "
                                     "density unknown until L3/L4 evidence"),
                }
        return {
            "grade_min": None, "grade_max": None, "confidence": "low",
            "evidence_chain": chain_evidence, "survey_doubt": True,
            "doubt_reason": "chain matched but no grade is stated in the sources for it",
        }

    return {
        "grade_min": None, "grade_max": None, "confidence": "none",
        "evidence_chain": chain_evidence, "survey_doubt": True,
        "doubt_reason": "no prior or chain matched — no evidence, field judgement required",
    }


# ------------------------------------------------------------------- checks

def main():
    failures = []

    def check(label, ok, detail=""):
        print(f"[{'PASS' if ok else 'FAIL'}] {label} {detail}")
        if not ok:
            failures.append(label)

    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row

    counts = {}
    for tbl in ["species_attributes", "grade_priors", "bec_chains",
                "field_samples", "rules"]:
        counts[tbl] = con.execute(f"SELECT COUNT(*) c FROM {tbl}").fetchone()["c"]
        print(f"rows: {tbl} = {counts[tbl]}")
    check("species_attributes == 27", counts["species_attributes"] == 27)
    check("grade_priors >= 24", counts["grade_priors"] >= 24)
    check("bec_chains >= 13", counts["bec_chains"] >= 13)
    check("field_samples == 15 (4 UBC gold + 1 batch + 10 QE gold, 2026-11-18)", counts["field_samples"] == 15)
    check("rules >= 40", counts["rules"] >= 40)

    # provenance discipline
    r = con.execute("SELECT COUNT(*) c FROM species_attributes "
                    "WHERE body_band_derived != 1").fetchone()["c"]
    check("body_band derived flag set on all 27 species", r == 0)
    r = con.execute("SELECT COUNT(*) c FROM species_attributes "
                    "WHERE cover_sourced = 0").fetchone()["c"]
    check("cover benchmark unsourced for 21 species (honest gap kept)", r == 21,
          f"(got {r})")
    r = con.execute("SELECT kind, COUNT(*) c FROM rules GROUP BY kind").fetchall()
    kinds = {row["kind"]: row["c"] for row in r}
    print("rule kinds:", kinds)
    check("retracted salal rule recorded",
          con.execute("SELECT COUNT(*) c FROM rules WHERE kind='retracted' "
                      "AND rule_key='salal_vigour_peak_rule'").fetchone()["c"] == 1)
    check("retracted 410 absolute-density gate recorded (2026-11-18)",
          con.execute("SELECT COUNT(*) c FROM rules WHERE kind='retracted' "
                      "AND rule_key='cand410_absolute_density_retired'").fetchone()["c"] == 1)
    r = con.execute("SELECT * FROM field_samples WHERE sample_id='s35'").fetchone()
    check("gold sample s35: prior 406 -> field 405",
          r["prior_grade"] == 406 and r["field_grade"] == 405)
    r = con.execute("SELECT * FROM field_samples WHERE sample_id LIKE 'batch%'").fetchone()
    check("batch determination kept separate (surveyor-generalized, n=168)",
          "surveyor-generalized" in r["evidence_class"] and r["n_items"] == 168)

    # ---- the three worked example lookups (SCHEMA.md) ----
    ex1 = lookup(con, subzone="CWHdm", site_series="03")
    print("EX1 CWHdm 03 FdHw-Salal ->", ex1)
    check("EX1 grade 406-408",
          ex1["grade_min"] == 406 and ex1["grade_max"] == 408)
    check("EX1 flagged as survey doubt (double-evidence gate)",
          ex1["survey_doubt"] is True)

    ex2 = lookup(con, species_form="铁杉")
    print("EX2 mature hemlock stand ->", ex2)
    check("EX2 grade 405", ex2["grade_min"] == 405 and ex2["grade_max"] == 405)

    ex3 = lookup(con, species_form="黑莓")
    print("EX3 open-edge blackberry ->", ex3)
    check("EX3 grade reaches 410", ex3["grade_max"] == 410)

    con.close()
    if failures:
        print(f"\n{len(failures)} CHECK(S) FAILED: {failures}")
        return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
