"""Test the Reg YY buffer for concentrations by issuer group, sector, region and currency (12 CFR 252.35(b)(3)(v)).

Plain-English summary:
    The liquidity buffer must not hold significant concentrations "by issuer,
    business sector, region, or other factor", except cash and securities
    issued or guaranteed by the U.S., a U.S. agency or a U.S. GSE. FR 2052a has
    no issuer field, so the issuer, sector, region and currency of each buffer
    holding come from the firm's securities master: a security attribute table
    joined to the buffer holdings (FR 2052a I.A records) through a link table.

    For each scenario and each dimension, the test adds up the discounted value
    (market value after the scenario's haircut) of the NON-EXEMPT holdings in
    each group and divides it by the whole discounted buffer. Connected issuers
    are grouped through the ``issuer_group`` column (only a grouping key: no
    single-counterparty credit limit rule is applied).

    Worked example: buffer 1,000 in total; non-exempt holdings of issuer group
    G1 worth 300; limit 25%. Share 30%, BREACH; excess 300 - 0.25 x 1,000 = 50.
    With the treatment ``exclude_excess`` the buffer becomes 950; with
    ``flag_only`` it stays 1,000 and the breach is reported.

    Each result row says one of:

    * ``NOT TESTED: no issuer data`` when the attribute or link file is missing
      (a visible finding, never a pass), or for holdings the files do not cover;
    * ``PLACEHOLDER: not approved`` when the limit value is blank (the shares are
      still shown);
    * ``WITHIN LIMIT`` or ``BREACH`` when a value is present.

Regulatory basis:
    12 CFR 252.35(b)(3)(v) and the per-class exemption, as recorded in counsel
    register Q-058 (owner option 3, Decision D-159). CB-1-Q is treated as
    non-exempt pending counsel's confirmation (option 3). The limits live in
    ``config/limits.yaml`` (section ``buffer_concentration``), blank until
    users enter them.

How it fits:
    Called by :func:`liquidity_ews.ilst.buffer.buffer_requirement` for every
    scenario, so the ILST, the early-warning indicators EWI-07 / EWI-20, the
    validation and the reverse stress all see the same buffer. Output table:
    ``ilst_buffer_concentration``.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from .. import limits as LIM

ROOT = Path(__file__).resolve().parents[3]
DIMENSIONS = ("issuer_group", "sector", "region", "currency")
ATTRIBUTE_COLUMNS = ("security_id", "issuer", "issuer_group", "sector", "region", "currency")
LINK_COLUMNS = ("record_id", "security_id")
TREATMENTS = ("exclude_excess", "flag_only")
NOT_TESTED = "NOT TESTED: no issuer data"
NO_DATA_GROUP = "(no attribute data)"
COLUMNS = ["scenario", "limit_id", "dimension", "group", "non_exempt_value", "buffer_total", "share_of_buffer", "limit_value", "utilisation",
           "excess", "excluded", "status", "approval_state", "treatment", "escalation", "citation"]


def check_section(sec: Mapping[str, Any], where: str = "limits.yaml buffer_concentration") -> None:
    """Check the ``buffer_concentration`` section: known treatment and dimensions, share units, numeric values, ISO dates.

    Why: control. A typo must stop the run, not silently skip a test.
    """
    if not sec:
        return
    if sec.get("treatment", "exclude_excess") not in TREATMENTS:
        raise LIM.LimitError(f"{where}: treatment {sec.get('treatment')!r} not in {TREATMENTS}")
    seen = set()
    for e in sec.get("limits") or []:
        w = f"{where} {e.get('id')}"
        if e.get("dimension") not in DIMENSIONS:
            raise LIM.LimitError(f"{w}: dimension {e.get('dimension')!r} not in {DIMENSIONS}")
        if e.get("dimension") in seen:
            raise LIM.LimitError(f"{w}: two limits on dimension {e.get('dimension')}")
        seen.add(e.get("dimension"))
        LIM.check_entry({**e, "metric_definition": "share of buffer", "direction": "max"}, w, units=("share",))


def settings(ls: LIM.LimitSet | None = None) -> dict[str, Any]:
    """The ``buffer_concentration`` section of the limit file (default config/limits.yaml), checked, with defaults."""
    ls = ls or LIM.load()
    sec = ls.section("buffer_concentration")
    check_section(sec)
    return {"treatment": sec.get("treatment", "exclude_excess"), "security_attributes_file": sec.get("security_attributes_file") or "",
            "holding_link_file": sec.get("holding_link_file") or "", "limits": list(sec.get("limits") or []), "limits_sha256": ls.sha256}


@lru_cache(maxsize=1)
def _default_settings(mtime: float) -> dict[str, Any]:
    """The shipped settings, read once per change of config/limits.yaml (``mtime`` is its modification time)."""
    return settings()


def default_settings() -> dict[str, Any]:
    """The shipped settings (config/limits.yaml), cached until the file changes.

    Reading tip: ``@lru_cache`` remembers a function's answer for the same
    arguments; passing the file's modification time makes a change reload it.
    """
    return _default_settings(LIM.DEFAULT_LIMITS.stat().st_mtime)


def _path(p: str) -> Path:
    """A path from the settings, relative to the repository root unless absolute."""
    q = Path(p)
    return q if q.is_absolute() else ROOT / q


def load_attributes(st: Mapping[str, Any], as_of: str | None = None) -> pd.DataFrame | None:
    """The attributes of each linked buffer holding (record_id, weight and the attribute columns), or None when a file is missing.

    Why: the interface to the securities master (Decision D-159). Both files
    must exist; a missing column is an error, not a silent skip. One FR 2052a
    record can stand for several securities (the snapshot sums source rows):
    the link then needs a ``market_value`` column and the record's value is
    split in proportion to it (``weight``). Without that column a record linked
    to two securities is refused, because picking one would be a guess.
    Example: link (I.A-000001, SM-1, 60) and (I.A-000001, SM-2, 40) give
    weights 0.6 and 0.4 for record I.A-000001.
    """
    a, k = st.get("security_attributes_file") or "", st.get("holding_link_file") or ""
    if not a or not k or not _path(a).exists() or not _path(k).exists():
        return None
    attrs = pd.read_csv(_path(a), dtype=str)
    link = pd.read_csv(_path(k), dtype={"record_id": str, "security_id": str, "as_of_date": str})
    for df, cols, name in ((attrs, ATTRIBUTE_COLUMNS, a), (link, LINK_COLUMNS, k)):
        miss = [c for c in cols if c not in df.columns]
        if miss:
            raise ValueError(f"{name}: missing columns {miss}")
    if "as_of_date" in link.columns and as_of is not None:
        link = link[link["as_of_date"].isna() | (link["as_of_date"] == str(as_of))]
    if attrs["security_id"].duplicated().any():
        raise ValueError(f"{a}: duplicate security_id")
    # Reading tip: ``groupby(...).transform("sum")`` gives each row the total of its group, so
    # dividing by it turns amounts into shares that add up to 1 within each record.
    if "market_value" in link.columns:
        mv = pd.to_numeric(link["market_value"], errors="raise")
        tot = mv.groupby(link["record_id"]).transform("sum")
        link = link.assign(weight=(mv / tot).where(tot > 0, 1.0 / link.groupby("record_id")["record_id"].transform("size")))
    else:
        dup = link["record_id"][link["record_id"].duplicated()]
        if not dup.empty:
            raise ValueError(f"{k}: record {dup.iloc[0]} links to several securities; add a market_value column to split it")
        link = link.assign(weight=1.0)
    return link[["record_id", "security_id", "weight"]].merge(attrs[list(ATTRIBUTE_COLUMNS)], on="security_id", how="left")


def holdings(inventory: pd.DataFrame, cash: float, haircuts: Mapping[str, float]) -> tuple[pd.DataFrame, float]:
    """Discounted value of each buffer holding under one scenario, and the whole discounted buffer (cash included).

    Example: a 100 holding of class L2A with a 15% haircut is worth 85.
    """
    h = inventory.copy()
    h["haircut"] = h["asset_class"].map(lambda c: float(haircuts[c]))
    h["buffer_value"] = h["mv_usd"] * (1.0 - h["haircut"])
    return h, float(cash) + float(h["buffer_value"].sum())


def assess(h: pd.DataFrame, total: float, attrs: pd.DataFrame | None, st: Mapping[str, Any], scenario: str = "") -> dict[str, Any]:
    """Run the concentration tests on one scenario's holdings.

    Inputs: the holdings with ``record_id``, ``diversification_exempt`` and
    ``buffer_value`` (see :func:`holdings`), the whole discounted buffer, the
    attribute table of :func:`load_attributes` (None = no issuer data) and the
    settings. Output: a dict with the result rows, the amount excluded in
    total, whether the test ran and the share of the non-exempt value the
    attribute data cover.
    Why the exclusion takes the largest amount per holding across dimensions:
    one holding can be in an over-limit issuer group and an over-limit region;
    it is left out once, not twice.
    """
    ne = h[~h["diversification_exempt"].astype(bool)][["record_id", "buffer_value"]].copy()
    rows: list[dict[str, Any]] = []
    limits = {e["dimension"]: e for e in st["limits"]}
    # Step 1: no issuer data: one visible NOT TESTED row per dimension.
    if attrs is None:
        for dim in DIMENSIONS:
            rows.append(_row(scenario, limits.get(dim, {}), dim, NO_DATA_GROUP, float(ne["buffer_value"].sum()), total, NOT_TESTED, st))
        return {"rows": pd.DataFrame(rows, columns=COLUMNS), "excluded_total": 0.0, "tested": False, "coverage": 0.0}
    # Step 2: one row per holding and security; a record split over several securities is weighted.
    ne = ne.merge(attrs, on="record_id", how="left").reset_index(drop=True)
    ne["buffer_value"] = ne["buffer_value"] * ne["weight"].fillna(1.0)
    ig = ne["issuer_group"]
    ne["issuer_group"] = ig.where(ig.notna() & (ig.astype(str).str.strip() != ""), ne["issuer"])
    covered = ne["security_id"].notna()
    ne_total = float(ne["buffer_value"].sum())
    coverage = float(ne.loc[covered, "buffer_value"].sum() / ne_total) if ne_total > 0 else 1.0
    apply = st["treatment"] == "exclude_excess"
    excl = pd.Series(0.0, index=ne.index)
    for dim in DIMENSIONS:
        e = limits.get(dim, {})
        lim = e.get("value")
        key = ne[dim].fillna("(blank)").astype(str)
        g = ne[covered].groupby(key[covered])["buffer_value"].sum()
        for grp, v in g.sort_values(ascending=False).items():
            if LIM.is_blank(lim):
                rows.append(_row(scenario, e, dim, grp, float(v), total, LIM.PLACEHOLDER, st))
                continue
            # Step 3: test against the limit; the excess is the value above limit x buffer.
            L = float(lim)
            excess = max(0.0, float(v) - L * total)
            status = LIM.BREACH if excess > 0 else LIM.WITHIN
            if excess > 0 and apply:
                members = covered & (key == grp)
                alloc = excess * ne.loc[members, "buffer_value"] / float(v)
                excl.loc[members] = np.maximum(excl.loc[members], alloc)
            rows.append(_row(scenario, e, dim, grp, float(v), total, status, st, L, excess, excess if apply else 0.0))
        # Step 4: holdings the files do not cover are reported as NOT TESTED, never passed.
        if (~covered).any():
            rows.append(_row(scenario, e, dim, NO_DATA_GROUP, float(ne.loc[~covered, "buffer_value"].sum()), total, NOT_TESTED, st))
    return {"rows": pd.DataFrame(rows, columns=COLUMNS), "excluded_total": float(excl.sum()), "tested": True, "coverage": coverage}


def _row(scenario: str, e: Mapping[str, Any], dim: str, grp: str, v: float, total: float, status: str, st: Mapping[str, Any],
         lim: float | None = None, excess: float = 0.0, excluded: float = 0.0) -> dict[str, Any]:
    """One result row (see :data:`COLUMNS`)."""
    share = v / total if total > 0 else np.nan
    return {"scenario": scenario, "limit_id": e.get("id", ""), "dimension": dim, "group": grp, "non_exempt_value": v, "buffer_total": total,
            "share_of_buffer": share, "limit_value": np.nan if lim is None else lim, "utilisation": share / lim if lim else np.nan,
            "excess": excess, "excluded": excluded, "status": status, "approval_state": LIM.approval_state(e) if e else LIM.NOT_APPROVED,
            "treatment": st["treatment"], "escalation": LIM.ESCALATION_NOT_SET if LIM.is_blank(e.get("escalation")) else str(e["escalation"]),
            "citation": e.get("citation", "12 CFR 252.35(b)(3)(v)")}


def for_scenario(inputs: Any, scenario: Mapping[str, Any], st: Mapping[str, Any] | None = None, scenario_id: str = "") -> dict[str, Any]:
    """Run the concentration tests for one ILST scenario of one as-of date.

    Inputs: the :class:`~liquidity_ews.ilst.inputs.IlstInputs`, the scenario's
    YAML content (for its haircuts) and the settings (None = the shipped
    config/limits.yaml). Output: the dict of :func:`assess` plus the whole
    discounted buffer. Used by the buffer requirement and the reverse stress,
    so both see the same buffer.
    """
    st = st if st is not None else default_settings()
    haircuts = {c: float(v["haircut"]) for c, v in scenario["hqla_monetisation"]["classes"].items()}
    h, total = holdings(inputs.inventory, inputs.cash0, haircuts)
    res = assess(h, total, load_attributes(st, inputs.as_of), st, scenario_id)
    res["buffer_total"] = total
    return res
