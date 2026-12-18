# Vegetation Knowledge Database — Schema & Query Contract

Compiled 2026-11-16 from the day's prose research resources, at Lijian's
request ("把植被的资源放入数据库作为比对出底图用"). **Data compilation
only** — no generator code reads this database yet; engine wiring is a
later version. Rebuild any time with `python3 build_db.py`; check with
`python3 verify_db.py`.

Files in this directory:

| File | What |
|---|---|
| `vegetation.db` | SQLite database (the deliverable) |
| `vegetation_db.json` | JSON export of every table (incl. `meta`) |
| `build_db.py` | Regenerates both from the markdown sources |
| `verify_db.py` | Row counts + provenance checks + the 3 worked lookups below |
| `SCHEMA.md` | This document |

## Provenance discipline (read before trusting any value)

- Every attribute cell of `species_attributes` carries its **source tags**
  verbatim from the research document (`[EF]` E-Flora BC, `[FEIS]` USDA
  FEIS, `[LMH28]` Green & Klinka 1994, `[UBC-CP]` UBC Coastal Indicator
  Plants, `[CNVC]`, `[FNA]`, plus secondary tags). Tags are stored as JSON
  arrays in the `<attribute>_sources` columns.
- **`[D]` = compiler-derived.** Stored as `<attribute>_derived = 1`.
  Column 6 (body-height band) and parts of column 7 (winter passability)
  are derived *by design* in the source document and are flagged on every
  row. A derived value must never be presented downstream as a sourced
  rating.
- **"Not sourced" stays "not sourced"** (`<attribute>_not_sourced = 1`).
  Nothing in this database was filled in from general knowledge. Where a
  value is absent, the honest state is a flag, not a guess — see *Known
  gaps* below.
- Tables present in the markdown sources are **parsed** by `build_db.py`;
  prose-only material (v0.2 corrections, LMH 28 series list, rules) is
  transcribed as explicit literals inside the script, each citing its
  source document and section, so a rebuild stays reproducible and
  auditable against the sources.
- Grades are ISOM 2017-2 runnability codes: 405 (80–100% speed), 406/407
  (60–80%, low/good visibility), 408/409 (20–60%), **410 (<20%,
  "extremely difficult / fight" — crossable; only ISSprOM 411 is
  impassable)**. Speed anchors are stored as rules (`grade_speed_*`).

## Tables

### `species_attributes` — 27 rows (25 requested species + 2 flagged additions)

One row per species from the shrub ecological attribute table
(CWHdm / CWHxm1 / CDFmm understory shrubs).

| Column | Meaning |
|---|---|
| `species_no`, `common_name`, `latin_name` | Row number and names as in the source (latin includes synonyms/notes) |
| `introduced` | 1 for introduced species (Himalayan blackberry, English ivy, English holly) — these have no BEC documentation |
| `is_flagged_addition` | 1 for the two ★ ADDITION species (evergreen huckleberry, red elderberry) |
| `height_form` + `_sources/_derived/_not_sourced` | Attribute 1: height & growth form (raw text preserved) |
| `height_min_m`, `height_max_m` | Best-effort numeric parse of the first height range in the cell (raw text remains authoritative) |
| `shade_tolerance` … | Attribute 2. **Caution:** the Indicator Plants category "shade-tolerant/intolerant" is a single category (tolerates shade, also grows in the open) — do not collapse it to "tolerant" |
| `moisture_sites` … | Attribute 3: BEC SMR + typical sites |
| `regeneration_spread` … | Attribute 4: regeneration/spread, thicket-forming? |
| `obstruction_traits` … | Attribute 5: thorns, stem density, foliage |
| `body_band`, `body_bands` | Attribute 6 **[D]**: obstruction bands occupied, raw text + parsed JSON list drawn from `0-0.3 / 0.3-1.0 / 1.0-2.0 / 2+` (metres). `body_band_derived = 1` on all rows |
| `seasonal_passability` … | Attribute 7: winter behaviour (evergreen-constant vs dieback vs stems-persist); partly **[D]** |
| `site_series_indicator` … | Attribute 8: named BEC site series + indicator value |
| `cover_benchmark`, `cover_sourced` | Attribute 9: quantitative cover benchmark; `cover_sourced = 0` for 21 of 27 species (see gaps) |

### `grade_priors` — 24 rows

Species × growth-form/context → grade priors. **Priors, not conclusions** —
the field verdict (L4) is final.

| Column | Meaning |
|---|---|
| `subject` | Species/form or composite, e.g. `桦 · 丛生多干（园景种法）` |
| `form_context` | The form/context the grade is conditioned on |
| `grade_min`, `grade_max`, `grade_text` | Grade range (NULL when a source states no grade — e.g. the Douglas-fir conflict row) + verbatim text |
| `confidence` | `medium` = field-sample-backed (n=11, single site/day) or literature-corroborated; `low` = BEC-chain inference only, or a source conflict. Confidence encodes **evidence class**, not a measured probability |
| `evidence_basis` | Where the grade comes from (field samples / literature v0.2 / BEC chain / conflict) |
| `ground_identification`, `canopy_identification` | Recognition cues (ground / satellite-canopy) from the priors table |
| `notes`, `source_doc`, `source_section` | Caveats and citation |

Composition: 11 rows parsed from the v0.1 field table, 7 rows parsed from
the v0.2 understory/BEC table, 6 rows transcribed from the v0.2 prose
corrections (incl. the Sitka spruce age condition, mature hemlock 405, the
Douglas-fir self-pruning conflict with **no grade asserted**).

### `bec_chains` — 13 rows

L2 association inference: canopy + site → expected understory → grade
inference. The layer that turns "cannot see under the canopy" into
"can infer, with stated confidence".

| Column | Meaning |
|---|---|
| `subzone`, `site_series`, `series_name` | BEC subzone and LMH 28 site series (e.g. CWHdm, `03`, `FdHw–Salal`) |
| `canopy_context` | Canopy species + site condition the chain starts from |
| `expected_understory` | Expected understory community |
| `grade_min/max/text` | Inferred grade range; NULL where no source states one (series 01, 05, 12) |
| `confidence`, `notes` | Chain-only rows are `low` by construction (see the double-evidence gate in the contract) |

Composition: 6 rows parsed from the identification system's L2 table,
5 LMH 28 CWHdm series rows (01/03/05/08/12), 1 devil's-club correction row
(vm subzones only), 1 pilot-area subzone fact row (CWHdm1 per BEC v13.1,
with the CWHxm1/CDFmm conflicts recorded in its notes).

### `field_samples` — 5 rows (the calibration seed)

Field-labelled ground truth from `datasets/dataset-v0-ubc-2026-11-16.json`.

| Column | Meaning |
|---|---|
| `sample_id` | Survey item id (`s25`…) or the batch-determination id |
| `lat`, `lon`, `site`, `date`, `context` | Where/when/what |
| `prior_grade`, `prior_basis` | What the generator predicted and why |
| `field_grade` | The field verdict |
| `evidence_class` | **`gold (individually judged)`** for the 4 vegetation samples; **`surveyor-generalized`** for the batch row — the two classes are never mixed |
| `n_items` | 1 for gold samples; 168 for the batch determination |
| `detail` | JSON: original verdict texts, shrub height class, batch statement/scope |

Current calibration content: 4 gold samples, all canopy-inference priors
(406/408) overturned to **405** in the field (understory was ankle-height)
— the first measured evidence that canopy-only inference overestimates
obstruction on this terrain. The batch determination (all remaining UBC
items, vegetation → 405) is stored separately and must not be pooled with
the gold samples when computing hit rates.

### `rules` — 49 rows (32 parameter / 16 qualitative / 1 retracted)

Machine-readable parameters and adjudication rules from the
identification system.

| Column | Meaning |
|---|---|
| `rule_key` | Stable identifier, e.g. `edge_effect_depth` |
| `kind` | `parameter` (quantitative, machine-usable) · `qualitative` (text rule) · `retracted` (explicitly withdrawn — recorded so it is never reintroduced) |
| `value_min`, `value_max`, `unit` | Numeric range for parameter rows; NULL for qualitative rows |
| `statement` | The rule in words, with its conditions and failure modes |
| `source` | Document + section (and literature citation where the doc gives one) |

Highlights: body band 0.3–2 m (`target_body_band`); shrub default 410 /
no-evidence forest default 405; development U-curve ages
(peak 15–25 yr, minimum 25–100 yr at <0.1 Mg/ha, re-densification
140–160 yr); edge depth 30–60 m; road-width law (≤2 m fringe only, ≥4 m
sun-side edge prior, ≥6 m belt prior + 10 m penetration, E–W north-edge
light ×2.8/×1.7); Gini 0.5; LiDAR limits (understory omission 42–64%,
30 m grain floor, crown-base R²=0.63, Karttapullautin thresholds
0.41–0.47, STRIDE best band 0.85–1.20 m); salal numbers incl. the
**retracted** 65–80% vigour rule (only the Vales 1986 shoot-*height*
statement stands).

### `meta`

Build provenance: source documents, the provenance rule, grade-code note.

## Query contract (for the future generator wiring)

**Input** — a vegetation polygon's context, any subset of:
`subzone`, `site_series`, `canopy` (canopy species/stand description),
`understory` (understory species, if observed/modelled), `species_form`
(species × growth-form key), plus optional structure evidence when it
exists (LiDAR body-band density, field verdicts).

**Output** — always the triple, never a bare grade:

```
{ grade_min, grade_max, confidence, evidence_chain[], survey_doubt, doubt_reason }
```

**Resolution order**

1. **Direct species × form prior** (`grade_priors`): if the polygon's
   species/form matches a row, use its grade and confidence.
2. **BEC chain by subzone + site series** (`bec_chains`).
3. **BEC chain by canopy context** (text match on `canopy_context`).
4. **Understory prior via the chain's expected understory** (chain row
   without its own grade → look the understory species up in
   `grade_priors`).

**Doubt rules (when to emit a survey doubt item instead of trusting the grade)**

- **Double-evidence gate:** a result resting on habitat suitability (L2)
  alone is capped at `confidence = low` and returned with
  `survey_doubt = true` — "possibly present, density unknown". Only
  structure evidence (L3 LiDAR body-band) or a field verdict (L4) clears
  the doubt.
- **Conflict:** two matched sources disagreeing by ≥2 grade steps →
  doubt item, no forced grade (evidence precedence: direct observation >
  inference > proxy).
- **No match / NULL grade:** a matched chain whose grade is NULL in the
  sources (e.g. CWHdm 05) is a doubt item, not a licence to guess.
- **Defaults are not evidence:** `no_evidence_forest_default` (405) and
  `shrub_default_grade` (410) apply only as labelled priors; a patch
  graded by default alone in a competition area should still be
  doubt-listed per the generator's existing doubt policy.
- Field verdicts in `field_samples` always override priors for their
  polygon; gold and surveyor-generalized evidence classes are weighted
  separately.

A reference implementation of this contract lives in `verify_db.py`
(`lookup()`), so the contract is testable today.

### Worked examples (executed by `verify_db.py`, all passing)

1. **CWHdm, site series 03 (FdHw–Salal)** →
   `bec_chains` gives expected understory "salal + dwarf Oregon-grape +
   red huckleberry", grade **406–408**, confidence `low`,
   `survey_doubt = true` (double-evidence gate: habitat only, density
   unknown until L3/L4).
2. **Mature hemlock stand** (`species_form = 铁杉`) →
   `grade_priors[西部铁杉 · 成年林]`: grade **405**, confidence `medium`
   (literature v0.2: mature hemlock has the emptiest local understory),
   no doubt flag. Note the form condition — young hemlock is a dense
   cone and is *not* covered by this row.
3. **Open-edge blackberry** (`species_form = 黑莓`) →
   `grade_priors[黑莓荆棘带]` (field-sample-backed): grade **408–410**
   (the band itself 410; mixed with young trees 408), confidence
   `medium`, no doubt flag.

## Known gaps — source data that is NOT machine-compilable (kept honest, not forced in)

1. **Cover benchmarks missing for 21 of 27 species.** Only 6 species have
   any sourced mean cover, and only the Bowen Island CWHdm/03 plots
   (n=3, single site, bracken ranging 5–70% between plots) are from a
   target subzone; CNVC means are wetter-subzone analogues (CWHvh,
   CWHds1), stored with their provenance but not transferable as CWHdm
   values.
2. **LMH 28's own vegetation tables are image-based grids** — their cover
   values could not be text-extracted by the research. Re-reading LMH 28
   in image form is the single highest-value follow-up; until then,
   site-series-level cover means do not exist in this database.
3. **Stem density is quantified for exactly one species** (Himalayan
   blackberry, 525 canes/m² — a reported *maximum*, not a mean). All
   other density statements in the table are qualitative.
4. **Shade ratings absent or provisional:** beaked hazelnut (no coastal
   Indicator Plants text retrieved — unrated), Labrador tea
   (horticultural sources only), western bog laurel (one propagation
   protocol), skunk cabbage (a one-line E-Flora statement).
5. **Regeneration/spread not sourced** for oceanspray, Pacific ninebark,
   red huckleberry, western bog laurel, evergreen huckleberry, red
   elderberry — flagged `not_sourced`, deliberately left blank.
6. **Source disagreements preserved, not resolved:** red-osier dogwood
   spread mechanism (E-Flora layering vs FNA not-stoloniferous) and
   height (1–6 m vs ≤4 m); evergreen huckleberry shade (Indicator Plants
   "intolerant" vs USDA "full sun to full shade"); bracken shade and
   height ranges; English holly height (age artefact); vine maple shade
   wording.
7. **Douglas-fir self-pruning conflict:** Silvics (~77 yr to clear 5 m)
   vs BC Compendium (rating H). The priors row asserts **no grade** for
   mid/young Douglas-fir until local samples settle it.
8. **Devil's club in CWHdm:** not a named site-series species there —
   the "cedar wet → devil's club" chain is restricted to CWHvm1/vm2 and
   local seepage micro-sites. The database encodes this as a correction
   row rather than letting the dm chain stand.
9. **Pilot-area subzone label is contested:** BEC v13.1 corporate layer
   says CWHdm1 (verified at 7 points); round-3 literature classed the
   park CWHxm1; a Dec 2025 UBC consultant report claims CDFmm for the
   Acadia site; a CDFmm polygon clips the study bbox at an unlocated
   sliver. The corporate layer governs in this database, with the
   conflict recorded on the fact row.
10. **VRI has no usable coverage of the pilot area** (only ocean and
    1970 urban placeholder polygons), so L2 chains for Pacific Spirit
    cannot be driven by VRI stand attributes — BEC + Thompson (1985)
    plots + own samples carry it. Thompson's plot-level resurvey data
    (2007) could not be verified as openly downloadable.
11. **No series-level grades for CWHdm 01 / 05 / 12** in any source —
    stored as NULL grades. Inferring them from understory priors is the
    generator's documented step-4 fallback, not a database fact.
12. **Priors rest on small samples:** the v0.1 table is 11 labelled
    photo groups from one day at one site; confidence values encode
    evidence class, not statistical reliability. The calibration table
    (`field_samples`) has 4 gold vegetation samples so far.
13. **Salal height × site-series table does not exist publicly** (noted
    in the identification system) — local calibration is the only route.
14. **The species tables are regional** (coastal BC, CWHdm/CWHxm1/
    CDFmm). They do not transfer to other climate zones.
15. **Nothing in the shrub research was verified live in a browser** —
    all of it derives from the 2026-11-16 web index (search results and
    page fetches), as flagged in the source document itself.
