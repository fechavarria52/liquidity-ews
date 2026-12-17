"""Loaders for the packaged reference CSVs (FR 2052a value lists and mapping tables).

Plain-English summary:
    The reference CSVs (comma-separated value files, plain-text tables) hold the
    FR 2052a value lists and the Appendix VI / VII / VIII mapping tables with their
    factors. This module reads them, checks each has the expected number of rows,
    and hands out copies. It is the one place supervisory factors are loaded from:
    engines read rates and weights through it rather than writing them in code.

Regulatory basis:
    FR 2052a instructions dated 2025-02-26: Appendices I to V (value lists),
    Appendix VI (LCR mapping), VII (wSTWF mapping), VIII (NSFR mapping); the
    supplementary rules are this project's additions (Decision D-50).

How it fits:
    Used by vocab.py, schema.py, rules.py, the engines, the EWS catalog and the
    workbook.

Details:

All files live in ``liquidity_ews/reference`` and are read with
:mod:`importlib.resources`, so they work from an installed wheel as well as from
a source checkout. Every loader returns a fresh copy of a cached DataFrame with
all columns as ``str`` and empty cells as ``""`` (never NaN), so that callers can
compare literal values without NaN surprises.

Sources: FR 2052a instructions dated 2025-02-26 (Appendices I-V for the value
lists, Appendix VI for ``lcr_mapping.csv``, VII for ``stwf_mapping.csv`` and VIII
for ``nsfr_mapping.csv``), as parsed into the design spec (``docs/spec``).
"""

from __future__ import annotations

import io
from functools import lru_cache
from importlib import resources

import pandas as pd

# Short name -> file name of every packaged reference table.
REFERENCE_FILES: dict[str, str] = {
    "products": "products.csv",
    "fields": "fields.csv",
    "field_values": "field_values.csv",
    "asset_categories": "asset_categories.csv",
    "maturity_buckets": "maturity_buckets.csv",
    "counterparty_types": "counterparty_types.csv",
    "lcr_mapping": "lcr_mapping.csv",
    "nsfr_mapping": "nsfr_mapping.csv",
    "stwf_mapping": "stwf_mapping.csv",
    "indicators": "indicators.csv",
    "indicator_plain_words": "indicator_plain_words.csv",
    "explanation_caveats": "explanation_caveats.csv",
    "supplementary_rules": "supplementary_rules.csv",
    "regulatory_parameters": "regulatory_parameters.csv",
}

#: Expected row counts, asserted on load (the spec states these counts).
EXPECTED_ROWS: dict[str, int] = {
    "products": 147,
    "asset_categories": 91,
    "maturity_buckets": 76,
    "counterparty_types": 19,
    "lcr_mapping": 212,
    "nsfr_mapping": 121,
    "stwf_mapping": 125,
    "indicators": 25,
    "indicator_plain_words": 29,
}


class ReferenceDataError(RuntimeError):
    """Raised when a packaged reference file is missing or inconsistent."""


# Reading tip: ``@lru_cache`` is a decorator (a line starting with @ that adds
# behavior to the function below) that remembers results, so each file is read
# from disk only once per run.
@lru_cache(maxsize=None)
def _read_text(name: str) -> str:
    """Read one packaged reference file as text; an unknown name or missing file raises ReferenceDataError."""
    if name not in REFERENCE_FILES:
        raise ReferenceDataError(f"unknown reference file {name!r}; known: {sorted(REFERENCE_FILES)}")
    path = resources.files("liquidity_ews.reference").joinpath(REFERENCE_FILES[name])
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:  # pragma: no cover - packaging error
        raise ReferenceDataError(f"reference file {REFERENCE_FILES[name]} is not packaged") from exc


@lru_cache(maxsize=None)
def _load_cached(name: str) -> pd.DataFrame:
    """Parse one reference file into a DataFrame (a table of rows and columns, from the pandas library), all text, and check its row count.

    Why: a control. If a file was cut short or extended by mistake the run stops,
    for example lcr_mapping.csv must have exactly 212 rows.
    """
    df = pd.read_csv(io.StringIO(_read_text(name)), dtype=str, keep_default_na=False)
    expected = EXPECTED_ROWS.get(name)
    if expected is not None and len(df) != expected:
        raise ReferenceDataError(f"{REFERENCE_FILES[name]} has {len(df)} rows, expected {expected}")
    return df


def load(name: str) -> pd.DataFrame:
    """Return the reference table ``name`` (a key of :data:`REFERENCE_FILES`) as a copy."""
    return _load_cached(name).copy()


def products() -> pd.DataFrame:
    """The 147 FR 2052a products (Appendix II-a to II-d encodings)."""
    return load("products")


def fields() -> pd.DataFrame:
    """Field list per table with the Appendix I mandatory/dependent color."""
    return load("fields")


def field_values() -> pd.DataFrame:
    """Enumerated field values (currency, flags, encumbrance type, ...)."""
    return load("field_values")


def asset_categories() -> pd.DataFrame:
    """The 91 Appendix III collateral classes with their HQLA level."""
    return load("asset_categories")


def maturity_buckets() -> pd.DataFrame:
    """The 76 Appendix IV-a maturity buckets with day bounds."""
    return load("maturity_buckets")


def counterparty_types() -> pd.DataFrame:
    """The 19 counterparty types (18 plus Municipalities for VRDN Structures)."""
    return load("counterparty_types")


def mapping(framework: str) -> pd.DataFrame:
    """The mapping table for ``framework`` in {"LCR", "NSFR", "STWF"}."""
    key = {"LCR": "lcr_mapping", "NSFR": "nsfr_mapping", "STWF": "stwf_mapping"}.get(framework.upper())
    if key is None:
        raise ReferenceDataError(f"unknown framework {framework!r}")
    return load(key)


def supplementary_rules() -> pd.DataFrame:
    """Engine-added mapping rules (step 3): coverage gaps of Appendices VI/VIII resolved from the rule text.

    Not Fed-derived. Same 16 columns as the mapping tables (``component`` /
    ``factor`` instead of the framework-specific names) plus ``framework`` and
    ``rationale``. See ``docs/decisions.md`` D-50.
    """
    return load("supplementary_rules")


def regulatory_parameters() -> pd.DataFrame:
    """Named supervisory parameters (rates, caps, weights) the engines use outside the mapping tables, each with its cite.

    Why: CLAUDE.md rule 3, no supervisory parameter is hardcoded in an engine.
    Columns: ``parameter``, ``framework``, ``value``, ``cfr_cite``, ``source``, ``notes``.
    """
    return load("regulatory_parameters")


def parameter(name: str) -> float:
    """The value of one named parameter in ``regulatory_parameters.csv`` as a number.

    Example: ``parameter("nsfr_adjustment_fallback_asset_increase_rsf")`` -> 1.0.
    An unknown or blank name raises ``ReferenceDataError`` instead of guessing.
    """
    df = _load_cached("regulatory_parameters")
    hit = df.loc[df["parameter"] == name, "value"]
    if len(hit) != 1 or hit.iloc[0] == "":
        raise ReferenceDataError(f"regulatory_parameters.csv has no single value for {name!r}")
    return float(hit.iloc[0])


def indicators() -> pd.DataFrame:
    """The 25 early-warning indicators (design catalog, spec 04 Part B)."""
    return load("indicators")
