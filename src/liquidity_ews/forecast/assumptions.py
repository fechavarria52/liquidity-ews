"""Load and check the versioned behavioural assumptions table (spec 04 B.2.2) and the forecast settings.

Plain-English summary:
    Behavioural assumptions say how balances behave beyond their contract:
    how much of a deposit runs off, how much maturing funding is rolled over,
    how much of an undrawn facility is drawn. They live in a CSV file under
    version control, with owner and approval columns, never in code. This
    module loads that table and ``config/forecast.yaml`` (horizons, internal
    LCR / NSFR targets, baseline settings), validates them, and finds the
    right assumption row for each record.

    What goes in: ``config/assumptions/behavioural_assumptions.csv`` and
    ``config/forecast.yaml`` (YAML: a plain-text settings format). What
    comes out: a validated table (DataFrame), a ``Settings`` object, and
    per-record matches. Any problem raises ``AssumptionError``: there is no
    silent default.

Regulatory basis:
    Spec 04 B.2.2; 12 CFR 252.35(a)(5)(iii) (no inflow from committed lines
    purchased within 30 days, Decision D-72); Decision D-71 (two scenarios,
    BAU and REG_STRESS, version ``2026.12-v1``). The BAU rates are
    illustrative and await owner approval (D-71, D-80).

How it fits:
    Used by the ladder (behavioural adjustment), the projection, the deposit
    baseline (settings) and the backtest.

Table layout:
    One row per product x counterparty group x insured flag x collateral level x
scenario (``config/assumptions/behavioural_assumptions.csv``). Columns:

* ``behaviour`` - ``flow`` (open-maturity balances run off; term balances age
  and are rolled at maturity), ``commitment`` (undrawn amounts are drawn),
  ``static`` (held at the reported amount and bucket), ``monetise`` (securities
  sold when projected reserves would be negative).
* ``runoff_30d`` / ``runoff_90d`` - cumulative share of an open-maturity balance
  gone by day 30 / day 90 (linear in between, linear from 0 before day 30).
* ``rollover_30d`` / ``rollover_90d`` - share of a maturing term balance renewed
  like-for-like; the non-rolled share 1 - rollover is cumulative in the same way.
* ``draw_30d`` / ``draw_90d`` - cumulative share of an undrawn commitment drawn.
* ``rate_basis`` - ``TABLE`` (use the numbers) or ``LCR_RATE`` (30-day value =
  the record's own Part 249 rate from the LCR engine; 90-day value =
  min(1, ``ext_90d_multiplier`` x 30-day); the numbers are the fallback for
  records with no LCR rate).
* ``haircut`` - applied to securities monetised (``monetise`` rows).

``product`` is a product id, a table code (``O.D``) or a ``|`` list of
product ids. Matching takes the most specific row (product id > table;
named counterparty group / insured / collateral > ANY); two equally specific
rows for the same record are an error. A record with no matching row is an
error (no silent default). The hard rule of 12 CFR 252.35(a)(5)(iii) - no
inflow from committed lines purchased (I.O.4) within 30 days - is validated
for every scenario.

Worked example (matching): an O.D.1 retail deposit insured by the FDIC. A
row for product "O.D.1", group RETAIL, insured FDIC scores 16 + 2 + 1 = 19;
a row for table "O.D" with every key ANY scores 8. The O.D.1 row wins.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

from .. import rules
from ..common import counterparty_group

# Repository root: three folders up from this file (src/liquidity_ews/forecast/).
# ``Path`` (from pathlib) represents a file path; ``/`` joins path parts.
ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SETTINGS = ROOT / "config" / "forecast.yaml"

# Required columns of the assumptions CSV, and the allowed values of the key columns.
COLUMNS = ("version", "scenario", "product", "counterparty_group", "insured", "collateral", "behaviour", "rate_basis",
           "runoff_30d", "runoff_90d", "rollover_30d", "rollover_90d", "draw_30d", "draw_90d", "ext_90d_multiplier", "haircut",
           "cite", "source", "owner", "approval_date", "notes")
BEHAVIOURS = ("flow", "commitment", "static", "monetise")
CP_GROUPS = ("ANY", "RETAIL", "FSE", "NFWE", "CENTRAL_BANK", "NULL")
INSURED = ("ANY", "FDIC", "Uninsured", "Other")
COLLATERAL = ("ANY", "L1", "L2A", "L2B", "NON_HQLA", "NONE")
RATE_COLS = ("runoff_30d", "runoff_90d", "rollover_30d", "rollover_90d", "draw_30d", "draw_90d", "haircut")
#: Tables whose records are projected (stock tables and supplemental tables are held constant).
FLOW_TABLES = ("I.U", "I.S", "I.O", "O.W", "O.S", "O.D", "O.O")


class AssumptionError(ValueError):
    """The assumptions table or settings are invalid, or a record has no (or no unique) assumption row."""

    # ``pass`` means "nothing more to add": the class only needs its name and docstring.
    pass


# Reading tip: ``@dataclass(frozen=True)`` is a decorator (a line starting with @
# that adds behaviour) making the class a dataclass (a simple named container
# for related fields) that cannot be changed once created.
@dataclass(frozen=True)
class Settings:
    """The contents of ``config/forecast.yaml``, with convenient accessors.

    Reading tip: ``@property`` makes a method readable like a field:
    ``settings.lcr_target`` (no brackets).
    """

    raw: dict[str, Any]

    @property
    def lcr_target(self) -> float:
        """Internal LCR target (e.g. 1.10 = 110%) from ``internal_targets.lcr``; illustrative (Decision D-80)."""
        return float(self.raw["internal_targets"]["lcr"])

    @property
    def nsfr_target(self) -> float:
        """Internal NSFR target from ``internal_targets.nsfr``; illustrative (Decision D-80)."""
        return float(self.raw["internal_targets"]["nsfr"])

    def section(self, name: str) -> dict[str, Any]:
        """One top-level section of the YAML (e.g. "projection"), as a copy."""
        return dict(self.raw.get(name, {}))

    @property
    def assumptions_path(self) -> Path:
        """Location of the assumptions CSV named in the settings (relative paths are from the repository root)."""
        p = Path(self.raw["assumptions_file"])
        return p if p.is_absolute() else ROOT / p


def load_settings(path: str | Path | None = None) -> Settings:
    """Read ``config/forecast.yaml`` (or ``path``) and check the required sections exist.

    Reading tip: ``with open(...) as f:`` opens the file and closes it
    automatically at the end of the block (a context manager).
    """
    with open(path or DEFAULT_SETTINGS) as f:
        raw = yaml.safe_load(f)
    for k in ("assumptions_file", "assumptions_version", "internal_targets", "projection", "baseline", "backtest"):
        if k not in raw:
            raise AssumptionError(f"forecast settings: missing key {k!r}")
    return Settings(raw)


def collateral_level(cc: object) -> str:
    """HQLA level of a collateral class for assumption matching: L1, L2A, L2B, NON_HQLA, or NONE if blank."""
    if not isinstance(cc, str) or cc == "":
        return "NONE"
    for k in ("L1", "L2A", "L2B"):
        if cc in rules.COLLATERAL_SETS[k]:
            return k
    return "NON_HQLA"


def validate(df: pd.DataFrame, version: str | None = None) -> pd.DataFrame:
    """Check the assumptions table; return it with numeric columns as numbers, or raise listing every problem.

    Why: a control. The table drives every behavioural number, so it is
    checked on each load (Decision D-71): version matches the settings, rates
    within [0, 1], 90-day values at least as severe as 30-day values, cite and
    source present, no duplicate keys, and the 12 CFR 252.35(a)(5)(iii) rule
    for I.O.4 (Decision D-72).
    """
    missing = set(COLUMNS) - set(df.columns)
    if missing:
        raise AssumptionError(f"assumptions table lacks columns {sorted(missing)}")
    df = df.copy()
    for c in RATE_COLS:
        df[c] = pd.to_numeric(df[c], errors="raise").astype(float)
        if ((df[c] < 0) | (df[c] > 1)).any():
            raise AssumptionError(f"{c} must be within [0, 1]")
    df["ext_90d_multiplier"] = pd.to_numeric(df["ext_90d_multiplier"].replace("", np.nan), errors="raise")
    # Collect every problem first, then raise once, so the owner sees the full list.
    # ``i + 2`` turns the table position into the CSV line number (header is line 1).
    probs = []
    for i, r in df.iterrows():
        tag = f"row {i + 2} ({r['scenario']}, {r['product']}, {r['counterparty_group']}, {r['insured']}, {r['collateral']})"
        if version is not None and r["version"] != version:
            probs.append(f"{tag}: version {r['version']!r} != settings {version!r}")
        if r["behaviour"] not in BEHAVIOURS:
            probs.append(f"{tag}: behaviour {r['behaviour']!r}")
        if r["rate_basis"] not in ("TABLE", "LCR_RATE"):
            probs.append(f"{tag}: rate_basis {r['rate_basis']!r}")
        if r["rate_basis"] == "LCR_RATE" and r["behaviour"] in ("flow", "commitment") and not (r["ext_90d_multiplier"] >= 1):
            probs.append(f"{tag}: LCR_RATE rows need ext_90d_multiplier >= 1")
        if r["counterparty_group"] not in CP_GROUPS or r["insured"] not in INSURED or r["collateral"] not in COLLATERAL:
            probs.append(f"{tag}: unknown key value")
        if r["runoff_90d"] < r["runoff_30d"] or r["draw_90d"] < r["draw_30d"] or r["rollover_90d"] > r["rollover_30d"]:
            probs.append(f"{tag}: 90-day values must be at least as severe as 30-day values")
        if not str(r["cite"]).strip() or not str(r["source"]).strip():
            probs.append(f"{tag}: cite and source are required")
        # hard rule, 12 CFR 252.35(a)(5)(iii): no inflow from committed lines purchased within 30 days, any scenario
        if "I.O.4" in str(r["product"]).split("|") and (r["behaviour"] != "commitment" or r["draw_30d"] > 0 or r["rate_basis"] != "TABLE"):
            probs.append(f"{tag}: I.O.4 must be a TABLE commitment row with draw_30d = 0 (12 CFR 252.35(a)(5)(iii))")
    keys = df[["scenario", "product", "counterparty_group", "insured", "collateral"]].astype(str).agg("|".join, axis=1)
    dup = keys[keys.duplicated()]
    if not dup.empty:
        probs.append(f"duplicate keys: {sorted(set(dup))}")
    if probs:
        raise AssumptionError("assumptions table invalid:\n  " + "\n  ".join(probs))
    return df


# Reading tip: ``@lru_cache`` is a decorator that remembers results, so the CSV
# is read and validated once per run (up to 4 different files).
@lru_cache(maxsize=4)
def _load_cached(path: str, version: str | None) -> pd.DataFrame:
    """Read the CSV as text (no automatic type guessing, blanks stay blank) and validate it."""
    return validate(pd.read_csv(path, dtype=str, keep_default_na=False), version)


def load_assumptions(settings: Settings | None = None, path: str | Path | None = None) -> pd.DataFrame:
    """The validated assumptions table named in the settings (a copy, so callers cannot change the cached one)."""
    s = settings or load_settings()
    p = Path(path) if path else s.assumptions_path
    return _load_cached(str(p), str(s.raw["assumptions_version"])).copy()


def scenarios(table: pd.DataFrame) -> list[str]:
    """Scenario names in the order they first appear (e.g. ["BAU", "REG_STRESS"])."""
    return list(dict.fromkeys(table["scenario"]))


def match(records: pd.DataFrame, table: pd.DataFrame, scenario: str) -> pd.DataFrame:
    """Assign each record (columns table, product, counterparty, insured, collateral_class) its assumption row.

    Returns ``records`` with the row's columns appended (prefixed ``a_``) and ``a_row``.
    Raises :class:`AssumptionError` for unmatched records or ambiguous best matches.

    How the most specific row is chosen: a score per (record, row). Product id
    match 16, table match 8, otherwise the row does not apply (-1). A named
    counterparty group adds 2, a named insured flag or collateral level adds 1;
    a named key that does not match makes the row not apply. Highest score wins.
    The scores live in a grid (numpy array) with one row per record and one
    column per assumption row.
    """
    t = table[table["scenario"] == scenario].reset_index(drop=True)
    if t.empty:
        raise AssumptionError(f"no assumption rows for scenario {scenario!r}")
    cpg = records["counterparty"].map(counterparty_group) if "counterparty" in records.columns else pd.Series("NULL", index=records.index)
    ins = records["insured"].fillna("") if "insured" in records.columns else pd.Series("", index=records.index)
    col = records["collateral_class"].map(collateral_level) if "collateral_class" in records.columns else pd.Series("NONE", index=records.index)
    prod, tab = records["product"].astype(str), records["table"].astype(str)
    score = np.full((len(records), len(t)), -1, dtype=int)
    for j, r in t.iterrows():
        plist = str(r["product"]).split("|")
        exact = prod.isin(plist).to_numpy()
        table_m = tab.isin(plist).to_numpy()
        s = np.where(exact, 16, np.where(table_m, 8, -1))
        for colname, vals, w in (("counterparty_group", cpg, 2), ("insured", ins, 1), ("collateral", col, 1)):
            key = r[colname]
            if key != "ANY":
                ok = (vals == key).to_numpy()
                s = np.where(ok, s + w, -1)
        score[:, j] = s
    best = score.max(axis=1)
    if (best < 0).any():
        bad = records[best < 0][["table", "record_id", "product"]].head(10).to_dict("records")
        raise AssumptionError(f"scenario {scenario}: {int((best < 0).sum())} records match no assumption row, e.g. {bad}")
    n_best = (score == best[:, None]).sum(axis=1)
    if (n_best > 1).any():
        bad = records[n_best > 1][["table", "record_id", "product"]].head(5).to_dict("records")
        raise AssumptionError(f"scenario {scenario}: ambiguous assumption rows for {bad}")
    idx = score.argmax(axis=1)
    a = t.iloc[idx].reset_index(drop=True).add_prefix("a_")
    a["a_row"] = idx
    return pd.concat([records.reset_index(drop=True), a], axis=1)


def curve(day: np.ndarray | float, v30: np.ndarray | float, v90: np.ndarray | float) -> np.ndarray:
    """Cumulative curve: 0 at day 0, ``v30`` at day 30, ``v90`` at day 90, linear in between, flat after 90.

    Excel: =IF(d<=30, v30*d/30, v30 + (v90-v30)*(MIN(d,90)-30)/60)

    Example: v30 = 10%, v90 = 25%. Day 15 -> 5%; day 30 -> 10%; day 60 ->
    10% + 15% x 30/60 = 17.5%; day 120 -> 25%.
    """
    d = np.asarray(day, dtype=float)
    v30 = np.asarray(v30, dtype=float)
    v90 = np.asarray(v90, dtype=float)
    return np.where(d <= 30, v30 * d / 30.0, v30 + (v90 - v30) * (np.minimum(d, 90.0) - 30.0) / 60.0)
