#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_db.py — compile the vegetation knowledge database from the prose
research resources of 2026-11-16.

Sources (all relative to ../reference/ unless noted):
  - shrub-ecological-attributes-2026-11-16.md   (27 species x 9 attributes)
  - species-passability-priors-2026-11-16.md    (species x form grade priors)
  - vegetation-identification-system-2026-11-16.md (adjudication rules,
    BEC association chains, quantitative literature values)
  - data-audit-pacific-spirit-2026-11-16.md     (BEC subzone facts, pilot area)
  - ../datasets/dataset-v0-ubc-2026-11-16.json  (field-labelled samples v0.1)

Provenance discipline:
  - Source tags ([EF], [FEIS], [LMH28], [UBC-CP], [CNVC], [FNA], ...) are
    preserved verbatim per attribute cell.
  - [D] = compiler-derived values. They are flagged `derived=1` and are
    NEVER rewritten as sourced values.
  - "Not sourced" cells stay flagged `not_sourced=1`; nothing is filled in
    from general knowledge.
  - Tables that exist in the markdown are PARSED. Prose-only material is
    transcribed as explicit literals in this script, each citing its
    source document + section, so a rebuild stays reproducible and a diff
    against the sources stays auditable.

Outputs (this directory):
  - vegetation.db      (SQLite)
  - vegetation_db.json (every table exported)

Run:  python3 build_db.py
"""

import json
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REF = HERE.parent / "reference"
DATASETS = HERE.parent / "datasets"

SHRUB_MD = REF / "shrub-ecological-attributes-2026-11-16.md"
PRIORS_MD = REF / "species-passability-priors-2026-11-16.md"
IDSYS_MD = REF / "vegetation-identification-system-2026-11-16.md"
AUDIT_MD = REF / "data-audit-pacific-spirit-2026-11-16.md"
DATASET_JSON = DATASETS / "dataset-v0-ubc-2026-11-16.json"

DB_PATH = HERE / "vegetation.db"
JSON_PATH = HERE / "vegetation_db.json"

SOURCE_DOCS = {
    "shrub": "shrub-ecological-attributes-2026-11-16.md",
    "priors": "species-passability-priors-2026-11-16.md",
    "idsys": "vegetation-identification-system-2026-11-16.md",
    "audit": "data-audit-pacific-spirit-2026-11-16.md",
    "dataset": "datasets/dataset-v0-ubc-2026-11-16.json",
}

# ---------------------------------------------------------------- utilities

TAG_RE = re.compile(r"\[([^\]]{1,24})\]")


def cell_tags(cell: str):
    """Extract source tags from a markdown cell. Returns (tags, derived,
    not_sourced). '[D]' sets derived; wording 'not sourced' sets the flag."""
    tags = []
    derived = 0
    for t in TAG_RE.findall(cell or ""):
        t = t.strip()
        if t == "D":
            derived = 1
        elif t:
            tags.append(t)
    low = (cell or "").lower()
    not_sourced = 1 if ("not sourced" in low or "not reliably sourced" in low
                        or "**not sourced**" in low) else 0
    return tags, derived, not_sourced


def clean(cell: str) -> str:
    return re.sub(r"\s+", " ", (cell or "").strip())


def parse_grade_range(text: str):
    """'408' -> (408,408); '406–408' -> (406,408); '408/410' -> (408,410);
    '整块 410' -> (410,410); returns (None,None) when no ISOM code present."""
    codes = [int(c) for c in re.findall(r"\b(40[5-9]|410|411)\b", text or "")]
    if not codes:
        return None, None
    return min(codes), max(codes)


def parse_height_m(cell: str):
    """Best-effort numeric height range in metres from the start of a
    height/form cell. Returns (min, max) or (None, None). Raw text is
    always kept alongside, so a failed parse loses nothing."""
    # Take the FIRST range in string order (either unit): e.g. English ivy's
    # cell leads with the passability-relevant ground mat (5-20 cm) before
    # the climbing length (20-30 m).
    cands = []
    m = re.search(r"(\d+(?:\.\d+)?)\s*[–-]\s*(\d+(?:\.\d+)?)\s*m\b", cell or "")
    if m:
        cands.append((m.start(), float(m.group(1)), float(m.group(2))))
    m = re.search(r"(\d+(?:\.\d+)?)\s*[–-]\s*(\d+(?:\.\d+)?)\s*cm\b", cell or "")
    if m:
        cands.append((m.start(), float(m.group(1)) / 100.0, float(m.group(2)) / 100.0))
    if cands:
        cands.sort()
        return cands[0][1], cands[0][2]
    m = re.search(r"\bto\s+~?(\d+(?:\.\d+)?)\s*m\b", cell or "")
    if m:
        return None, float(m.group(1))
    m = re.search(r"\b(\d+(?:\.\d+)?)\s*m\b", cell or "")
    if m:
        return None, float(m.group(1))
    return None, None


BAND_RE = re.compile(r"(0\s*[–-]\s*0\.3|0\.3\s*[–-]\s*1\.0|1\.0\s*[–-]\s*2\.0|2\s*m\+)")


def parse_body_bands(cell: str):
    out = []
    for b in BAND_RE.findall(cell or ""):
        b = re.sub(r"\s+", "", b).replace("–", "-")
        out.append("2+" if b.startswith("2") else b)
    # keep canonical order, dedupe
    order = ["0-0.3", "0.3-1.0", "1.0-2.0", "2+"]
    return [b for b in order if b in out]


def split_md_row(line: str):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def md_tables(text: str):
    """Yield lists of rows (each a list of cells) for every pipe table."""
    tables, cur = [], []
    for line in text.splitlines():
        if line.strip().startswith("|"):
            cur.append(split_md_row(line))
        else:
            if cur:
                tables.append(cur)
                cur = []
    if cur:
        tables.append(cur)
    return tables


def is_separator(row):
    return all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in row)


# ------------------------------------------------------- species_attributes

# markdown column index -> (attribute key, label)
ATTR_COLS = [
    (2, "height_form", "Height & form"),
    (3, "shade_tolerance", "Shade tolerance"),
    (4, "moisture_sites", "Moisture (BEC SMR) & typical sites"),
    (5, "regeneration_spread", "Regeneration / spread; thickets?"),
    (6, "obstruction_traits", "Obstruction traits"),
    (7, "body_band", "Body-height band (compiler-derived column)"),
    (8, "seasonal_passability", "Seasonal / winter passability"),
    (9, "site_series_indicator", "BEC site series & indicator value"),
    (10, "cover_benchmark", "Cover benchmark"),
]


def build_species_attributes():
    text = SHRUB_MD.read_text(encoding="utf-8")
    rows = []
    for line in text.splitlines():
        if re.match(r"^\| \d+ \|", line):
            cells = split_md_row(line)
            assert len(cells) == 11, f"shrub row with {len(cells)} cells: {line[:80]}"
            rows.append(cells)
    assert len(rows) == 27, f"expected 27 species rows, got {len(rows)}"

    out = []
    for cells in rows:
        sp_cell = cells[1]
        is_addition = 1 if "★ ADDITION" in sp_cell else 0
        sp_clean = sp_cell.replace("★ ADDITION —", "").replace("★", "").strip()
        m_name = re.search(r"\*\*(.+?)\*\*", sp_clean)
        common = m_name.group(1).strip() if m_name else sp_clean
        m_lat = re.search(r"\*(.+?)\*", sp_clean.replace(f"**{common}**", ""))
        latin = m_lat.group(1).strip() if m_lat else ""
        introduced = 1 if "(introduced)" in sp_clean else 0
        rec = {
            "species_no": int(cells[0]),
            "common_name": common,
            "latin_name": latin,
            "introduced": introduced,
            "is_flagged_addition": is_addition,
            "source_doc": SOURCE_DOCS["shrub"],
        }
        for idx, key, _label in ATTR_COLS:
            cell = clean(cells[idx])
            tags, derived, not_sourced = cell_tags(cells[idx])
            rec[key] = cell
            rec[key + "_sources"] = json.dumps(tags, ensure_ascii=False)
            rec[key + "_derived"] = derived
            rec[key + "_not_sourced"] = not_sourced
        # Column 6 (body band) is derived BY DEFINITION in the source doc.
        rec["body_band_derived"] = 1
        rec["body_bands"] = json.dumps(parse_body_bands(rec["body_band"]),
                                       ensure_ascii=False)
        hmin, hmax = parse_height_m(rec["height_form"])
        rec["height_min_m"] = hmin
        rec["height_max_m"] = hmax
        rec["cover_sourced"] = 0 if rec["cover_benchmark_not_sourced"] else 1
        out.append(rec)
    return out


# ------------------------------------------------------------- grade_priors

FIELD_BASIS = ("field_sample: 11 labelled photo groups, UBC survey "
               "2026-11-16 (priors doc, 样本出处)")
FIELD_CONF = "medium"   # field-verified, but single site / single day / n=11
LIT_CONF = "medium"     # corroborated by authoritative literature (v0.2)
CHAIN_CONF = "low"      # BEC association inference only (L2) — no structure evidence


def build_grade_priors():
    text = PRIORS_MD.read_text(encoding="utf-8")
    out = []

    # --- main table (parsed): 种类/长法 | 地面识别 | 卫星识别 | 先验等级 | 备注
    for tbl in md_tables(text):
        hdr = tbl[0]
        if len(hdr) == 5 and "先验等级" in hdr[3]:
            for row in tbl[1:]:
                if is_separator(row):
                    continue
                subject = clean(row[0])
                grade_txt = clean(row[3])
                gmin, gmax = parse_grade_range(grade_txt)
                out.append({
                    "subject": subject,
                    "form_context": clean(row[0]),
                    "grade_min": gmin,
                    "grade_max": gmax,
                    "grade_text": grade_txt,
                    "confidence": FIELD_CONF,
                    "evidence_basis": FIELD_BASIS,
                    "ground_identification": clean(row[1]),
                    "canopy_identification": clean(row[2]),
                    "notes": clean(row[4]),
                    "source_doc": SOURCE_DOCS["priors"],
                    "source_section": "先验表 (v0.1)",
                })

    # --- understory / BEC companion table (parsed): 伴生种 | 高度 | 立地 | 先验
    for tbl in md_tables(text):
        hdr = tbl[0]
        if len(hdr) == 4 and hdr[0].strip() == "伴生种":
            for row in tbl[1:]:
                if is_separator(row):
                    continue
                grade_txt = clean(row[3])
                gmin, gmax = parse_grade_range(grade_txt)
                out.append({
                    "subject": clean(row[0]),
                    "form_context": f"understory layer; height {clean(row[1])}; site: {clean(row[2])}",
                    "grade_min": gmin,
                    "grade_max": gmax,
                    "grade_text": grade_txt,
                    "confidence": CHAIN_CONF,
                    "evidence_basis": "BEC association chain (L2) + literature supplement v0.2",
                    "ground_identification": "",
                    "canopy_identification": "understory — not visible under closed canopy",
                    "notes": clean(row[2]),
                    "source_doc": SOURCE_DOCS["priors"],
                    "source_section": "v0.2 林下/伴生新增行",
                })

    # --- v0.2 prose corrections (transcribed literals; prose, not tabular)
    transcribed = [
        # subject, form/context, grade text, conf, basis, notes
        ("西部红雪松 · 开阔地单株", "open-grown single tree, foliage to ground",
         "410", LIT_CONF, "literature v0.2 (BC photo-interpretation appendix)",
         "Corroborates v0.1 field row; cedar hedge prior 410 unchanged."),
        ("云杉 (Sitka spruce) · 幼龄/开阔", "young or open-grown spruce, branches commonly reach ground, dead branches persist",
         "408–410", LIT_CONF, "literature v0.2 (Silvics-type sources via research round 1)",
         "405 applies ONLY to lifted mature stand trees (the 12:45 field sample)."),
        ("西部铁杉 · 成年林", "mature hemlock stand, self-pruned; emptiest local understory",
         "405", LIT_CONF, "literature v0.2",
         "New row in v0.2; young hemlock is a dense cone — age/form condition applies."),
        ("花旗松 (Douglas-fir) · 中幼龄林", "mid/young Douglas-fir stand",
         None, "low", "literature v0.2 — SOURCE CONFLICT",
         "Self-pruning is SLOW (Silvics: ~77 yr to clear 5 m) so mid/young stands must NOT default to lifted-crown 405; BC Compendium rates self-pruning H — conflict unresolved, local samples needed. No grade asserted."),
        ("花旗松 (Douglas-fir) · 成年抬冠林分", "mature stand, self-pruned crowns",
         "405", LIT_CONF, "literature v0.2 + field samples",
         "Age-graded prior: grade by stand age/form, not species alone."),
        ("赤杨 (red alder) · 湿地", "wet-site alder; clear bole but high light beneath -> developed understory (salmonberry)",
         "408", CHAIN_CONF, "literature v0.2 + BEC chain",
         "Inverse pattern: clean canopy does NOT mean open floor — understory decides."),
    ]
    for subject, ctx, grade_txt, conf, basis, notes in transcribed:
        gmin, gmax = parse_grade_range(grade_txt or "")
        out.append({
            "subject": subject,
            "form_context": ctx,
            "grade_min": gmin,
            "grade_max": gmax,
            "grade_text": grade_txt or "",
            "confidence": conf,
            "evidence_basis": basis,
            "ground_identification": "",
            "canopy_identification": "",
            "notes": notes,
            "source_doc": SOURCE_DOCS["priors"],
            "source_section": "v0.2 调研补强（树种长法）",
        })
    return out


# --------------------------------------------------------------- bec_chains

def build_bec_chains():
    text = IDSYS_MD.read_text(encoding="utf-8")
    out = []

    # --- L2 association chain table (parsed): 树层＋立地 | 预期林下 | 先验
    for tbl in md_tables(text):
        hdr = tbl[0]
        if len(hdr) == 3 and "预期林下" in hdr[1]:
            for row in tbl[1:]:
                if is_separator(row):
                    continue
                left, understory, grade_txt = clean(row[0]), clean(row[1]), clean(row[2])
                gmin, gmax = parse_grade_range(grade_txt)
                m = re.search(r"CWHdm\s*(\d+)", left)
                out.append({
                    "subzone": "CWHdm" if m else "",
                    "site_series": m.group(1) if m else "",
                    "series_name": "",
                    "canopy_context": left,
                    "expected_understory": understory,
                    "grade_min": gmin,
                    "grade_max": gmax,
                    "grade_text": grade_txt,
                    "confidence": CHAIN_CONF,
                    "notes": "L2 chain only (habitat suitability). Per the double-evidence gate, habitat alone yields 'possibly present, density unknown' -> survey doubt item until structure evidence (L3) or field verdict (L4).",
                    "source_doc": SOURCE_DOCS["idsys"],
                    "source_section": "§五 L2 伴生推断链",
                })

    # --- LMH 28 CWHdm site series (transcribed from ID system §八, which
    #     reproduces Green & Klinka 1994 LMH 28). Grades only where a
    #     source states them; otherwise NULL (honest gap).
    series = [
        ("01", "Hw–Flat moss", "western hemlock zonal",
         "salal / red huckleberry / sword fern / vine maple / dull Oregon-grape",
         None, "Zonal series. No grade stated in sources for the series as a whole; grade follows the understory priors actually present."),
        ("03", "FdHw–Salal", "Douglas-fir + hemlock, dry/poor",
         "salal (+ dwarf Oregon-grape, red huckleberry)",
         "406–408", "Matches the L2 chain row for CWHdm 03."),
        ("05", "Cw–Sword fern", "western red cedar, fresh–moist rich",
         "sword fern",
         None, "No series-level grade stated in sources. Sword fern body band is 0.3–1.0 m in discrete crowns (species table) — do not infer a grade from the series name alone."),
        ("08", "Ss–Salmonberry", "Sitka spruce floodplain",
         "salmonberry",
         "408", "Floodplain series; matches the alder/wet and floodplain salmonberry priors."),
        ("12", "CwSs–Skunk cabbage", "cedar + spruce, very wet",
         "skunk cabbage swamp",
         None, "Wetland — judged as wetland, not as a shrub grade (priors doc: 臭菘 = 湿地判读，非灌木层)."),
    ]
    for code, name, canopy, understory, grade_txt, note in series:
        gmin, gmax = parse_grade_range(grade_txt or "")
        out.append({
            "subzone": "CWHdm",
            "site_series": code,
            "series_name": name,
            "canopy_context": canopy,
            "expected_understory": understory,
            "grade_min": gmin,
            "grade_max": gmax,
            "grade_text": grade_txt or "",
            "confidence": CHAIN_CONF if grade_txt else "low",
            "notes": note,
            "source_doc": SOURCE_DOCS["idsys"],
            "source_section": "§八 (LMH 28 site series, Green & Klinka 1994)",
        })

    # --- devil's club subzone restriction (correction, ID system §八)
    out.append({
        "subzone": "CWHvm1/CWHvm2",
        "site_series": "08",
        "series_name": "BaSs (devil's club series in vm subzones)",
        "canopy_context": "cedar/hemlock, wet seepage",
        "expected_understory": "devil's club (near-pure stands)",
        "grade_min": 408,
        "grade_max": 410,
        "grade_text": "408–410",
        "confidence": CHAIN_CONF,
        "notes": "CORRECTION: CWHdm has NO devil's-club site series; the 'cedar wet -> devil's club' chain applies only in CWHvm1/vm2 and local seepage micro-sites in dm. Do not apply in CWHdm by default.",
        "source_doc": SOURCE_DOCS["idsys"],
        "source_section": "§八 恶魔棍分布修正",
    })

    # --- pilot-area subzone fact (data audit, BEC v13.1 verified live)
    out.append({
        "subzone": "CWHdm1",
        "site_series": "",
        "series_name": "",
        "canopy_context": "Pacific Spirit Park / UBC Endowment Lands (pilot area)",
        "expected_understory": "",
        "grade_min": None,
        "grade_max": None,
        "grade_text": "",
        "confidence": "high",
        "notes": "Subzone fact, not a chain: park verified CWHdm1 (CWH dry maritime, central variant 1, NDT2) by point queries at 7 locations against BEC v13.1 (2026-07-08) corporate layer. CONFLICTS on record: round-3 sources classed the park CWHxm1; a Dec 2025 UBC Planning consultant report claims CDFmm for the Acadia site; a CDFmm polygon clips the study bbox (unlocated sliver, no sampled land point inside). Corporate layer governs. Also: VRI has effectively NO usable coverage of this area (only ocean + 1970 urban placeholder polygons) — L2 chains here cannot lean on VRI.",
        "source_doc": SOURCE_DOCS["audit"],
        "source_section": "Q7 (BEC / VRI)",
    })
    return out


# ------------------------------------------------------------ field_samples

DATASET_QE_JSON = DATASETS / "dataset-qe-2026-11-18.json"


def build_field_samples():
    out = []
    for _ds_path in (DATASET_JSON, DATASET_QE_JSON):
        if _ds_path.exists():
            out.extend(_samples_from_dataset(_ds_path))
    return out


def _samples_from_dataset(_ds_path):
    data = json.loads(_ds_path.read_text(encoding="utf-8"))
    _src = data.get("source_doc", SOURCE_DOCS["dataset"])
    out = []
    for s in data.get("vegetation_samples", []):
        pg = re.search(r"\b(40[5-9]|410)\b", s.get("prior_grade", ""))
        fg = re.search(r"\b(40[5-9]|410)\b", s.get("field_verdict", ""))
        out.append({
            "sample_id": s["sample_id"],
            "date": s.get("date", ""),
            "site": s.get("site", ""),
            "lat": s.get("lat"),
            "lon": s.get("lon"),
            "context": "vegetation polygon (generator survey item)",
            "prior_grade": int(pg.group(1)) if pg else None,
            "prior_basis": s.get("prior_basis", ""),
            "field_grade": int(fg.group(1)) if fg else None,
            "evidence_class": "gold (individually judged in the field)",
            "n_items": 1,
            "detail": json.dumps({
                "prior_grade_text": s.get("prior_grade", ""),
                "prior_reason": s.get("prior_reason", ""),
                "field_verdict_text": s.get("field_verdict", ""),
                "shrub_height_class": s.get("shrub_height_class", ""),
                "note": s.get("note", ""),
            }, ensure_ascii=False),
            "source_doc": _src,
        })
    b = data.get("batch_determination", {})
    if b:
        out.append({
            "sample_id": "batch-determination-2026-11-16",
            "date": b.get("date", ""),
            "site": "UBC map frame (all unjudged items)",
            "lat": None,
            "lon": None,
            "context": "surveyor blanket determination over remaining items (vegetation items -> 405; paths/private/rock -> as mapped)",
            "prior_grade": None,
            "prior_basis": "mixed generator priors (per-item)",
            "field_grade": 405,
            "evidence_class": b.get("evidence_class",
                                     "surveyor-generalized"),
            "n_items": b.get("applied_to_items"),
            "detail": json.dumps({
                "statement": b.get("statement", ""),
                "scope": b.get("scope", ""),
                "by": b.get("by", ""),
            }, ensure_ascii=False),
            "source_doc": _src,
        })
    return out


# -------------------------------------------------------------------- rules
# kind: 'parameter' (quantitative, machine-usable) | 'qualitative' (text
# rule) | 'retracted' (explicitly withdrawn — recorded so it is never
# re-introduced). value/unit NULL for qualitative rows.

def build_rules():
    P, Q, R = "parameter", "qualitative", "retracted"
    rows = [
        # --- target variable & grade anchors (ISOM 2017-2 via ID system §五)
        ("target_body_band", P, 0.3, 2.0, "m",
         "Target variable = occupancy of the 0.3–2 m body-height band, NOT vegetation type. All evidence layers serve this variable.",
         "idsys §一/§五 (L0)"),
        ("grade_speed_405", P, 80, 100, "% of full speed",
         "ISOM 405 white: runnable forest, 80–100% speed.", "idsys §五 (ISOM 2017-2)"),
        ("grade_speed_406", P, 60, 80, "% of full speed",
         "ISOM 406: 60–80%, low visibility.", "idsys §五"),
        ("grade_speed_407", P, 60, 80, "% of full speed",
         "ISOM 407: 60–80%, good visibility (undergrowth screen).", "idsys §五"),
        ("grade_speed_408", P, 20, 60, "% of full speed",
         "ISOM 408: 20–60%.", "idsys §五"),
        ("grade_speed_409", P, 20, 60, "% of full speed",
         "ISOM 409: good-visibility variant of 408.", "idsys §五"),
        ("grade_speed_410", P, 0, 20, "% of full speed",
         "ISOM 410: <20% speed, 'extremely difficult / fight' — CROSSABLE. Only ISSprOM 411 is impassable. Wording everywhere: 极难通过, never 不可通过.",
         "idsys §五; research round 1 correction"),
        # --- defaults
        ("shrub_default_grade", P, 410, 410, "ISOM grade",
         "Shrubs default to 410 (the reversed prior): lightening must be earned by evidence (knee-height or sparse/gappy -> 408/406 with seen evidence).",
         "priors doc 灌木类通则; idsys §三"),
        ("no_evidence_forest_default", P, 405, 405, "ISOM grade",
         "Forest with no runnability evidence defaults to white 405; green must be earned by evidence. Canopy cover alone is at most conservative density evidence.",
         "idsys §三; project four-layer vegetation rule"),
        # --- development-stage U-curve (ID system §六/§七)
        ("ucurve_peak_age", P, 15, 25, "yr since disturbance",
         "Understory biomass peaks ~15–25 yr after disturbance (establishment phase).",
         "idsys §七 (Alaback 1982; Franklin et al. 2002)"),
        ("ucurve_min_age", P, 25, 100, "yr",
         "Stem-exclusion (closed-canopy competition) phase: understory biomass collapses to <0.1 Mg/ha — the emptiest phase, 405's golden window.",
         "idsys §七"),
        ("ucurve_min_biomass", P, None, 0.1, "Mg/ha",
         "Understory biomass ceiling during stem exclusion (<0.1 Mg/ha).", "idsys §七"),
        ("ucurve_redensify_age", P, 140, 160, "yr",
         "Reinitiation: understory re-densifies after ~140–160 yr. 'Mature = empty' holds only for the middle phase; priors need a stage multiplier.",
         "idsys §七; §六.1"),
        ("stage_over_age", Q, None, None, "",
         "Structure predicts understory better than stand age (Kane 2010; Gerzon 2011: old-forest attributes need 112–250+ yr, poorly correlated with age). Use the structural indicator set, not age alone.",
         "idsys §七"),
        # --- edge & opening laws (ID system §六/§七)
        ("edge_effect_depth", P, 30, 60, "m",
         "Light/shrub edge effect penetrates ~30–60 m into the stand (Chen, Franklin & Spies 1995). Map the edge band as its own layer at this width. (>240 m figures are microclimate, not vegetation.)",
         "idsys §七"),
        ("road_fringe_only_max", P, None, 2, "m opening width",
         "Paths/openings <=2 m wide: shrub fringe at the tread edge only, no belt prior.",
         "idsys §七 (road-width law, mapping rule)"),
        ("road_edge_prior_min", P, 4, None, "m opening width",
         "Forest roads >=4 m: give the sun-side edge a shrub prior.",
         "idsys §七"),
        ("road_belt_prior_min", P, 6, None, "m opening width",
         "Openings >=6 m: full shrub-belt prior + 10 m penetration into the stand.",
         "idsys §七"),
        ("road_belt_penetration", P, 10, 10, "m",
         "Light effect of wide openings penetrates up to ~10 m into the stand.", "idsys §七"),
        ("wide_opening_centre_light", P, 1.5, 1.5, "x narrow-line centre",
         "Wide (6–8 m) opening centres receive >=1.5x the light of narrow (3–4 m) line centres, up to 3.8x the stand interior.",
         "idsys §七 (Franklin/Filicetti/Nielsen 2021; Dabros et al. 2017)"),
        ("ew_opening_north_edge_light_wide", P, 2.8, 2.8, "x south-edge light",
         "E-W openings: the north (south-facing) edge gets 2.8x the light of the south edge in wide openings — the two sides of one road are different habitats; the sun-side edge carries the denser shrub prior.",
         "idsys §七"),
        ("ew_opening_north_edge_light_narrow", P, 1.7, 1.7, "x south-edge light",
         "Same E-W asymmetry in narrow openings: 1.7x.", "idsys §七"),
        ("regeneration_light_response", P, 5.8, 5.8, "x regeneration per 10x light",
         "Regeneration increases ~5.8x per 10x light increase (seismic-line experiments).",
         "idsys §七"),
        # --- structure metrics & LiDAR limits
        ("gini_even_uneven_threshold", P, 0.5, 0.5, "Gini coefficient",
         "Gini 0.5 separates even-aged/uniform stands from uneven/mixed stands (Lexerød & Eid 2006) — the computable form of the 'size uniformity' indicator.",
         "idsys §七"),
        ("lidar_understory_omission_als", P, 42, 64, "% of understory shrubs missed",
         "Airborne LiDAR misses 42–64% of understory shrubs (ALS up to 64%, UAS ~42%). Absence of low returns is WEAK evidence only — never proof of no shrubs.",
         "idsys §五/§六.5/§七 (Campbell et al. 2018 R²=0.44 best model; Henkenius 2025)"),
        ("lidar_grade_grain_floor", P, 30, 30, "m cell",
         "Do not grade finer than ~30 m from ALS: Goodwin et al. 2007 predicted <4 m understory cover at r²=0.87 on 30x30 m cells, 0.68 at 15x15 m.",
         "idsys §八 (Goodwin/Coops/Bater/Gergel 2007)"),
        ("lidar_crown_base_height_accuracy", P, 0.63, 0.63, "R² (RMSE ~18–21%)",
         "Canopy base height is recoverable from LiDAR (Arkin et al. 2023, R²=0.63); DBH is not.",
         "idsys §八"),
        ("karttapullautin_thresholds", P, 0.41, 0.47, "density threshold",
         "Karttapullautin default low-band density thresholds ~0.41–0.47 (bands 0.2–2/2–6/6–16/16–20/20+ m, LAS only, no species input); field usability only ~40–47% and thresholds transfer poorly between forest types — local calibration required.",
         "idsys §五 (Petrovič 2018)"),
        ("stride_best_band", P, 0.85, 1.20, "m",
         "STRIDE 2024 walking-speed model: best-performing vegetation band 0.85–1.20 m; slope + low-veg density + roughness -> speed, cross-validated R²=0.806. Walking model, not running — local calibration needed.",
         "idsys §七 (STRIDE 2024; Campbell et al. 2017)"),
        # --- salal specifics
        ("salal_cwh_mean_cover", P, 38, 38, "% cover",
         "CWH sample plots: salal mean cover 38%; shrub layer mean cover 64% (P90 95%).",
         "idsys §五"),
        ("salal_survival_light", P, 0.3, 3.3, "% of full sun",
         "Salal survives at 0.3–3.3% of full sun; growth at full light ~5x that at 5% light (Messier). Cover decouples from vigour: cover can stay 25–50% while leaf biomass falls to 400–700 kg/ha — remote 'cover' overstates obstruction in shade; what blocks a runner is biomass/density, not cover.",
         "idsys §七 (Messier & Kimmins 1991)"),
        ("salal_flowering_closure_max", P, None, 33, "% canopy closure",
         "Salal flowers only at canopy closure <=33% (Bunnell 1990).", "idsys §七"),
        ("salal_shoot_height_peak_closure", P, 65, 80, "% canopy cover",
         "Salal SHOOT HEIGHT peaks at 65–80% canopy cover (Vales 1986, UBC MSc). Height only — NOT a density/vigour peak; do not convert into a density rule.",
         "idsys §八"),
        ("salal_vigour_peak_rule", R, None, None, "",
         "RETRACTED: 'salal vigour/density peaks under 65–80% canopy' (research round 1 restatement) was not verified and is withdrawn. Only the shoot-height statement (Vales 1986) stands.",
         "idsys §七 (correction of round 1)"),
        # --- adjudication (qualitative)
        ("double_evidence_gate", Q, None, None, "",
         "Habitat suitability (L2) ALONE -> output only 'possibly present, density unknown'; such patches are exactly what the generator must emit as survey doubt items. Habitat + low-layer structure evidence (L3) -> raise obstruction probability. Field verdict (L4) decides.",
         "idsys §二"),
        ("evidence_precedence", Q, None, None, "",
         "Direct observation beats inference beats proxy: body-band measurement (L3/L4) > association inference (L2) > crown-form proxy (L1). Newer data beats older; a feature disappearing in newer data is NOT auto-deleted — it becomes a survey item. Conflicting evidence is never force-judged: it becomes a survey doubt item.",
         "idsys §二"),
        ("output_triple", Q, None, None, "",
         "Every identification outputs (grade, confidence, evidence chain) — never a bare grade.",
         "idsys §二/§九"),
        ("judging_unit_patch", Q, None, None, "",
         "The judging unit is the patch/stand, not the plant and not the pixel: whichever layer fills the body band governs the whole patch. Grade by stands with hard edges.",
         "idsys §三"),
        ("proxy_local_calibration", Q, None, None, "",
         "Every proxy<->target relation (near-stream != wet; south slope != suitable) must be locally calibrated before use; literature values are priors only.",
         "idsys §二"),
        ("lidar_absence_weak", Q, None, None, "",
         "'No low returns detected' != 'no shrubs' (occlusion + point density; omission 42–64%). L3 negative results are weak evidence, isomorphic to 'disappeared != gone' in the data-freshness doctrine.",
         "idsys §六.5"),
        ("three_height_check", Q, None, None, "",
         "Field protocol: check three bands separately — ground (0–0.3 m: downed wood, vines, low shrubs), waist (0.3–1.2 m: shrub body), head (1.5 m+: low branches, visibility). 'Can see far' != 'can move through'. Eye-level photos sample only the head band.",
         "idsys §六.2"),
        ("crown_base_first", Q, None, None, "",
         "In the field, look at the crown base (lowest live branches) first — more useful than tree height or the crown top. Crown width/roundness and spire shape are satellite/DSM-visible proxies for crown base height.",
         "idsys §六.3; priors doc 冠形代理规则"),
        ("crown_form_failure_modes", Q, None, None, "",
         "Crown-form proxy fails twice: (1) big crown over a shrub bed — tree-layer rule void, judge the shrub layer separately; (2) mature spire conifers in closed stands self-prune and lift — the spire rule is most accurate for open-grown, hedge and landscape trees.",
         "priors doc 冠形代理规则"),
        ("boundary_sampling", Q, None, None, "",
         "Transitions (stand edge -> interior, gap -> closed forest) carry the most information; concentrate doubt items there. Edges inform edges, interiors inform interiors — a roadside strip cannot represent the interior.",
         "idsys §六.4/§六.7"),
        ("indicator_set", Q, None, None, "",
         "Rapid field indicators (use in combination, each has a failure mode): (1) canopy closure — denser shade suppresses light-demanding shrubs, but shade-tolerant salal/saplings persist; (2) size uniformity — even sizes suggest one regeneration cohort and possibly an empty floor after closure, but natural even-aged stands exist too; (3) size mixture — complex vertical structure, but small trees may be suppressed, not young; (4) gaps & downed trees — light promotes regeneration, but fresh gaps have not grown in yet (time lag); (5) edge vs interior — edges are denser, but an edge strip cannot represent the interior. Deciding question: 'is the low layer filled with branches/leaves?' Tree height alone is the weakest variable.",
         "idsys §六.7"),
        ("seasonal_bracken", Q, None, None, "",
         "Bracken fronds die back completely in winter -> near-zero winter obstruction; grade seasonally. Salmonberry is the opposite: leaf-off stems still obstruct (stem-area index, Bigley 1988) — never downgrade salmonberry for leaf-off.",
         "shrub table rows 7/2; idsys §八"),
        ("devils_club_subzone_restriction", Q, None, None, "",
         "Devil's club is NOT a named site-series species in CWHdm/CWHxm1/CDFmm (its named series is CWHds1 07; in the Vancouver region it belongs to wetter CWHvm1/vm2). The 'cedar wet -> devil's club' prior applies in dm only at local seepage micro-sites.",
         "idsys §八; shrub table row 3"),
        ("regional_species_table", Q, None, None, "",
         "The species/attribute tables are REGIONAL (coastal BC). They do not transfer to other climate zones; a new region needs its own local samples before priors apply.",
         "idsys §十"),
        ("gap_light_scaling", Q, None, None, "",
         "Gap effect scales with gap size relative to canopy height: closed-forest understorey light (GLI) is only 0.5–5%, and small gaps in tall Douglas-fir–hemlock forest barely change floor light (Canham et al. 1990) — small gaps do not count as openings.",
         "idsys §七"),
        # --- L3 low-band fixed values, City 2022 re-run (approved
        # 2026-11-18 by Lijian; sources: lowband-city2022-rerun report
        # + identification system v1.6). These supersede the 2016
        # sparse-cloud provisional numbers wherever they conflict.
        ("lb_stand_discrimination_406_408", P, 0.72, 0.76, "balanced accuracy",
         "Stand-aggregated (18–27 m) low-band occupancy separates 406 vs 408 at BA 0.72–0.76 (City 2022 fixed value; cell level only 0.56–0.59). Weak-to-moderate: may tilt a grade, never grade alone; boundary stands go to field survey.",
         "rerun2022 §六#2; idsys v1.6 §五"),
        ("cand410_gate_lb_share_c3", P, 0.06, 0.10, "share of all returns",
         "410 candidate gate on the density-normalised share lb_share_c3 (vendor class-3 returns / all returns): >= 0.06 generates a 410 candidate (recall 0.744, true-405 false-positive 0.180, KEW cells); >= 0.10 marks high confidence (FP 0.10, recall 0.584). Stand scale: generate candidates at cell level with this gate, THEN aggregate — block-mean cuts are forbidden (non-410 block FP >= 0.95 at every cut).",
         "rerun2022 §五/§六#3; idsys v1.6 §五"),
        ("cand410_absolute_density_retired", R, None, None, "",
         "RETIRED: absolute low-band density gates for 410 candidates (the 2016-cloud lb_dens >= ~0.5/m^2). Absolute density floors drift with cloud density (~10x between the 2016 and 2022 clouds; the old gate false-positives 89.7% of true 405 cells in the 2022 cloud). The 2022-cloud absolute cut (lb_dens >= 6.1/m^2) is valid for that cloud only and must never be ported across clouds.",
         "rerun2022 §五; idsys v1.6 §五"),
        ("ground_gate_gnd_dens", P, 0.15, 0.15, "ground pts/m^2",
         "Ground-return gate: cells with ground-point density < 0.15/m^2 have interpolation-dominated DTMs; low-band features there are down-weighted / marked unknown. Function FIXED by the 2022 re-run: it flags only 2.2% of cells in the 2022 cloud and changes no BA conclusion — a rare-hole marker, no longer a routine filter.",
         "rerun2022 §四/§六#4; idsys v1.6 §三"),
        ("omission_relative_terms", Q, None, None, "",
         "Omission under closed canopy, City 2022 cloud (measured, not a bound): share of true 408/410 cells with near-zero low band = 0.0% / 0.0% (class-3 caliber 0.2% / 0.1%). The near-zero criterion itself fails as cloud density rises (all grades' low-band floors lift ~10x), so omission must be expressed in relative terms (share / quantiles), never as absolute near-zero counts. The 2016 sparse-cloud figures (18.2% / 10.3%) remain the sparse-cloud record. This supersedes the 42–64% literature figure in lidar_absence_weak for local work.",
         "rerun2022 §四/§六#1; idsys v1.6 §三"),
        ("dtm_ground_fill_2022", P, 93.2, 95.2, "% of cells",
         "DTM ground fill in the City 2022 cloud: KEW 95.2% / QE 93.2% of cells carry real ground returns (2016 cloud KEW was 63.3%); 5–7% of cells still rely on interpolation.",
         "rerun2022 §六#5; idsys v1.6 §三"),
        ("dual_caliber_lb_share_c3", Q, None, None, "",
         "Dual caliber for low-band features: vendor class-3 points fall 82–90% inside the 0.3–2 m height band, so the class-3 share (lb_share_c3) and the height-band features measure roughly the same body. lb_share_c3 is the PRIMARY 410-candidate feature; height-band features are parallel evidence — agreement of both calibers raises confidence.",
         "rerun2022 §六#7; idsys v1.6 §三"),
        ("src410_mature_forest_residual", Q, None, None, "",
         "Fourth 410 source ENABLED as a candidate source (approved 2026-11-18): mature-forest understorey (salal type) — the residual after sunny-edge / wetland / young-dense attribution. City 2022 fixed values: residual = 78.9% of 410 cells; residual 410 vs 405 BA 0.74–0.77 (lb_share_c3 0.765; residual lb_dens median 11.70 vs 405 control 3.11; residual near-zero 0.0%). Detection route = low-band residual (R4c) + BEC habitat chain, recorded separately from the wetland and young-dense sources.",
         "rerun2022 §五/§六#6; idsys v1.6 §十一"),
        ("default_grade_stand_lb", Q, None, None, "",
         "Where a point cloud covers the frame, the no-evidence default grade of a stand is set by its stand-scale low-band occupancy — never by a single frame-wide default (the four blind rounds' no-evidence wells were 405 / 406 / 405+406 / 408: the default is a frame property, not a constant). Refines no_evidence_forest_default for cloud-covered frames; without cloud coverage the context rules and 'unknown' remain. (Blind-test candidate C1, approved 2026-11-18.)",
         "idsys v1.6 §五; blind rounds 1–4"),
        ("cand_connectivity_dimension", Q, None, None, "",
         "CANDIDATE (registered 2026-11-18 on Lijian's 落库 approval; NOT engine-active): low-band share alone under-determines grade — spatial CONNECTIVITY of the shrub mass matters. QE field pair: qe01 continuous hedge wall at share 0.328 judged 410 vs qe08 scattered patches at share 0.503 judged 405. A connectivity statistic (largest-component fraction of signal cells at stand/clump scale) is the proposed second dimension; needs more labelled pairs before any threshold is set.",
         "QE verification 2026-11-18 (qe01/qe08); ref qe-photo-verification-results-2026-11-18.md"),
        ("cand_fern_layer_below_03m", Q, None, None, "",
         "CANDIDATE (registered 2026-11-18; NOT engine-active): the 0.3 m low-band floor misses the 0–0.5 m sword-fern layer. QE qe02/qe03: finished map 406 and low-band share ≈0.05 both underestimated a knee-high sword-fern floor judged 410 in the field. Any fix (lower band floor, fern prior from BEC/moisture) must be validated against the occlusion cost before adoption.",
         "QE verification 2026-11-18 (qe02/qe03); ref qe-photo-verification-results-2026-11-18.md"),
        ("cand_ornamental_beds_default_survey", Q, None, None, "",
         "CANDIDATE (registered 2026-11-18; NOT engine-active): in park context, ornamental planting beds are the epicentre of map-vs-sensor disagreement (QE qe04 map right / sensor blind; qe06 both right; qe09/qe10 split along one band). Default for planted-bed polygons: raise survey items, do not auto-grade from low-band alone.",
         "QE verification 2026-11-18 (qe04/qe06/qe09/qe10); ref qe-photo-verification-results-2026-11-18.md"),
    ]
    return [{
        "rule_key": k, "kind": kind, "value_min": vmin, "value_max": vmax,
        "unit": unit, "statement": stmt, "source": src,
    } for (k, kind, vmin, vmax, unit, stmt, src) in rows]


# ------------------------------------------------------------------ schema

SCHEMA_SQL = """
CREATE TABLE meta (
    key TEXT PRIMARY KEY, value TEXT
);
CREATE TABLE species_attributes (
    species_no INTEGER PRIMARY KEY,
    common_name TEXT, latin_name TEXT,
    introduced INTEGER, is_flagged_addition INTEGER,
    height_form TEXT, height_form_sources TEXT, height_form_derived INTEGER, height_form_not_sourced INTEGER,
    height_min_m REAL, height_max_m REAL,
    shade_tolerance TEXT, shade_tolerance_sources TEXT, shade_tolerance_derived INTEGER, shade_tolerance_not_sourced INTEGER,
    moisture_sites TEXT, moisture_sites_sources TEXT, moisture_sites_derived INTEGER, moisture_sites_not_sourced INTEGER,
    regeneration_spread TEXT, regeneration_spread_sources TEXT, regeneration_spread_derived INTEGER, regeneration_spread_not_sourced INTEGER,
    obstruction_traits TEXT, obstruction_traits_sources TEXT, obstruction_traits_derived INTEGER, obstruction_traits_not_sourced INTEGER,
    body_band TEXT, body_band_sources TEXT, body_band_derived INTEGER, body_band_not_sourced INTEGER,
    body_bands TEXT,
    seasonal_passability TEXT, seasonal_passability_sources TEXT, seasonal_passability_derived INTEGER, seasonal_passability_not_sourced INTEGER,
    site_series_indicator TEXT, site_series_indicator_sources TEXT, site_series_indicator_derived INTEGER, site_series_indicator_not_sourced INTEGER,
    cover_benchmark TEXT, cover_benchmark_sources TEXT, cover_benchmark_derived INTEGER, cover_benchmark_not_sourced INTEGER,
    cover_sourced INTEGER,
    source_doc TEXT
);
CREATE TABLE grade_priors (
    id INTEGER PRIMARY KEY,
    subject TEXT, form_context TEXT,
    grade_min INTEGER, grade_max INTEGER, grade_text TEXT,
    confidence TEXT, evidence_basis TEXT,
    ground_identification TEXT, canopy_identification TEXT,
    notes TEXT, source_doc TEXT, source_section TEXT
);
CREATE TABLE bec_chains (
    id INTEGER PRIMARY KEY,
    subzone TEXT, site_series TEXT, series_name TEXT,
    canopy_context TEXT, expected_understory TEXT,
    grade_min INTEGER, grade_max INTEGER, grade_text TEXT,
    confidence TEXT, notes TEXT, source_doc TEXT, source_section TEXT
);
CREATE TABLE field_samples (
    sample_id TEXT PRIMARY KEY,
    date TEXT, site TEXT, lat REAL, lon REAL,
    context TEXT,
    prior_grade INTEGER, prior_basis TEXT,
    field_grade INTEGER,
    evidence_class TEXT, n_items INTEGER,
    detail TEXT, source_doc TEXT
);
CREATE TABLE rules (
    rule_key TEXT PRIMARY KEY,
    kind TEXT, value_min REAL, value_max REAL, unit TEXT,
    statement TEXT, source TEXT
);
"""


def insert_rows(cur, table, rows):
    if not rows:
        return
    cols = list(rows[0].keys())
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
    cur.executemany(sql, [[r[c] for c in cols] for r in rows])


def main():
    species = build_species_attributes()
    priors = build_grade_priors()
    chains = build_bec_chains()
    samples = build_field_samples()
    rules = build_rules()

    if DB_PATH.exists():
        DB_PATH.unlink()
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.executescript(SCHEMA_SQL)
    insert_rows(cur, "meta", [
        {"key": "db_name", "value": "orienteering-map vegetation knowledge database"},
        {"key": "compiled", "value": "2026-11-18"},
        {"key": "sources", "value": json.dumps(SOURCE_DOCS, ensure_ascii=False)},
        {"key": "provenance_rule", "value": "[D] compiler-derived values are flagged derived=1 and never rewritten as sourced; 'not sourced' cells stay flagged."},
        {"key": "grade_codes", "value": "ISOM 2017-2 runnability grades 405/406/407/408/409/410 (411 = impassable, ISSprOM)."},
    ])
    insert_rows(cur, "species_attributes", species)
    insert_rows(cur, "grade_priors", priors)
    insert_rows(cur, "bec_chains", chains)
    insert_rows(cur, "field_samples", samples)
    insert_rows(cur, "rules", rules)
    con.commit()

    # JSON export of every table
    con.row_factory = sqlite3.Row
    export = {}
    for tbl in ["meta", "species_attributes", "grade_priors", "bec_chains",
                "field_samples", "rules"]:
        export[tbl] = [dict(r) for r in con.execute(f"SELECT * FROM {tbl}")]
    con.close()
    JSON_PATH.write_text(json.dumps(export, ensure_ascii=False, indent=1),
                         encoding="utf-8")

    for name, rows in [("species_attributes", species), ("grade_priors", priors),
                       ("bec_chains", chains), ("field_samples", samples),
                       ("rules", rules)]:
        print(f"{name}: {len(rows)} rows")
    print(f"wrote {DB_PATH} and {JSON_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
