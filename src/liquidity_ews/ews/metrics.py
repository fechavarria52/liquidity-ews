"""Per-date indicator metrics and their additive components (spec 04 B.1, B.3.2).

Plain-English summary:
    This is where the 25 early-warning indicators (EWI-01 to EWI-25, listed in
    reference/indicators.csv) get their numbers for one date. For each indicator it
    produces (a) the level metrics, such as the LCR, the uninsured deposit balance
    or the share of wholesale funding maturing within 30 days, and (b) a breakdown
    of that metric into pieces (components) so a later step can say which
    products, counterparties or currencies drove a change.

    Input: one date's FR 2052a snapshot plus the engine results for that date.
    Output: a dict of metrics and a dict of component tables. It does not decide
    any status (GREEN / AMBER / RED); that is :mod:`liquidity_ews.ews.status`, using
    the thresholds in config/thresholds.yaml.

Regulatory basis:
    The indicator definitions follow spec 04 B.1 and Decision D-98 (indicator set
    and inputs). Formula cites used below: LCR §249.21 (Level 2 caps), §249.30(a)
    (75% inflow cap), §249.30(b) (maturity mismatch add-on); NSFR §249.107
    (derivatives RSF); Reg YY buffer and ILST for EWI-07 / EWI-20; FR Y-15
    Schedule G weights for EWI-14. Settings (significance level, EWI-19 scope) come
    from config/thresholds.yaml ``settings`` (Decisions D-101, D-102).

How it fits:
    :mod:`liquidity_ews.ews.run` calls :func:`build_inputs` and
    :func:`compute_date_metrics` for every date (in parallel), then
    :mod:`.trend` derives changes, :mod:`.status` applies thresholds and
    :mod:`.attribution` decomposes changes using the component tables.

Details:

For every as-of date, :func:`compute_date_metrics` turns the snapshot and the
engine results (LCR, NSFR, wSTWF, ILST PRE run, BAU projection, contractual
ladder) into

* ``metrics`` - ``{(indicator_id, metric): value}``: the *level* metrics of the
  catalog (trend metrics such as Δ5d or the 60-day z-score are derived later
  from the history, :mod:`liquidity_ews.ews.trend`);
* ``components`` - one frame per indicator with the additive pieces of its
  *attribution base* (:data:`BASES`): either a ratio N / D (rows with
  ``side`` = N or D) or an additive amount S (``side`` = S). Every row carries
  the attribution dimensions :data:`DIMS` (table, product, counterparty type,
  currency, maturity bucket and one indicator-specific ``detail`` such as the
  insured flag or the encumbrance type). Items with no record behind them (caps,
  add-on, derivatives term, ILST module totals) are explicit rows with
  ``table`` in parentheses. The rows sum **exactly** to N, D or S, so the
  attribution of :mod:`liquidity_ews.ews.attribution` is exact for additive
  bases and leaves only the second-order term as residual for ratios.

Only aggregated dimensions leave this module: the internal ``counterparty_id``
is used for the EWI-15 top-single-name share and never appears in a component
frame (spec 04 B.1 data extension; B.3.3 no counterparty-level data).
All amounts are USD millions (fixed synthetic FX rates, D-41); intragroup
records between consolidated entities are excluded (D-42).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from .. import buckets, lcr as L, nsfr as N, nsfr_flags, rules, storage, stwf as W
from ..common import RETAIL, consolidated_entities, usd_rate
from ..config import WSTWF_CAT4_THRESHOLD_BN, WSTWF_DAILY_THRESHOLD_BN, FirmConfig
from ..forecast import assumptions as FA
from ..forecast import ladder as LAD

# The attribution dimensions: every component row is labeled by these six columns,
# so a change can be broken down "by table", "by product", "by currency" and so on.
DIMS = ("table", "product", "counterparty", "currency", "maturity_bucket", "detail")
# Column layout of a component table: side (N = numerator, D = denominator,
# S = additive sum), the six dimensions and the value in USD millions.
COMP_COLUMNS = ["side", *DIMS, "value"]
NA = "n/a"

#: Attribution base of each indicator: kind (ratio N/D or additive S), what it is, and the metric it equals.
BASES: dict[str, dict[str, str]] = {
    "EWI-01": {"kind": "ratio", "base": "LCR = HQLA amount / total net cash outflows", "metric": "lcr"},
    "EWI-02": {"kind": "ratio", "base": "LCR = HQLA amount / total net cash outflows (the change of the LCR is decomposed)", "metric": "lcr"},
    "EWI-03": {"kind": "ratio", "base": "NSFR = ASF / RSF (after the RSF adjustment)", "metric": "nsfr"},
    "EWI-04": {"kind": "ratio", "base": "NSFR = ASF / RSF (the change of the NSFR is decomposed)", "metric": "nsfr"},
    "EWI-05": {"kind": "additive", "base": "HQLA surplus = HQLA amount - TNCO (USD mn)", "metric": "surplus_usd"},
    "EWI-06": {"kind": "ratio", "base": "Level 1 share = Level 1 / (Level 1 + 2A + 2B), after haircuts, before caps", "metric": "l1_share"},
    "EWI-07": {"kind": "ratio", "base": "ULA coverage = Reg YY buffer / 30-day net stressed need (binding ILST scenario, PRE actions)", "metric": "ula_coverage"},
    "EWI-08": {"kind": "ratio", "base": "Encumbrance = I.A.7 / (I.A.1 + I.A.7), market value", "metric": "enc_ratio"},
    "EWI-09": {"kind": "additive", "base": "Retail and small business deposits O.D.1-3, O.D.15 (USD mn)", "metric": "balance"},
    "EWI-10": {"kind": "additive", "base": "Uninsured deposits (USD mn)", "metric": "uninsured_balance"},
    "EWI-11": {"kind": "additive", "base": "Wholesale operational and non-operational deposits O.D.4-7, non-retail (USD mn)", "metric": "balance"},
    "EWI-12": {"kind": "additive", "base": "Brokered, sweep and third-party deposits O.D.8-14 (USD mn)", "metric": "balance"},
    "EWI-13": {"kind": "ratio", "base": "Trigger-bearing deposits / HQLA amount", "metric": "trigger_ratio"},
    "EWI-14": {"kind": "additive", "base": "Daily wSTWF (FR Y-15 Schedule G weights, USD mn)", "metric": "wstwf"},
    # "unit": how the explanation drafts show this base's changes (D-180); an HHI is an index, not USD mn.
    "EWI-15": {"kind": "additive", "base": "HHI = sum of squared counterparty-type shares (each type's contribution is its squared share)", "metric": "hhi",
               "unit": "index"},
    "EWI-16": {"kind": "ratio", "base": "Share of O.W + O.S maturing within 30 days", "metric": "m30_share"},
    "EWI-17": {"kind": "ratio", "base": "WAM = sum(balance x midpoint days) / sum(balance), O.W", "metric": "wam_days"},
    "EWI-18": {"kind": "ratio", "base": "Share of O.S (<= 30 days) secured by non-HQLA collateral", "metric": "nonhqla_share"},
    "EWI-19": {"kind": "ratio", "base": "Negative 30-day contractual cumulative gap (excl. non-maturity deposits) / ULA", "metric": "gap30_ratio"},
    "EWI-20": {"kind": "additive", "base": "Reg YY buffer surplus of the scenario with the shortest survival (buffer - 30-day need, USD mn); survival days themselves are not additive", "metric": "survival_scenario_surplus"},
    "EWI-21": {"kind": "ratio", "base": "Maturity mismatch add-on (peak-day cumulative outflow above day 30) / HQLA amount", "metric": "peak_ratio"},
    "EWI-22": {"kind": "ratio", "base": "FX coverage of the weakest significant currency = (HQLA + inflows + net FX settlements) / outflows (LCR-weighted)", "metric": "min_fx_coverage"},
    "EWI-23": {"kind": "ratio", "base": "(Net collateral called + 3-notch downgrade collateral) / HQLA amount", "metric": "contingent_collateral_ratio"},
    "EWI-24": {"kind": "additive", "base": "Undrawn committed credit and liquidity facilities O.O.4 + O.O.5 (USD mn; a decline is a draw)", "metric": "undrawn"},
    "EWI-25": {"kind": "additive", "base": "Unrestricted reserve balances I.A.3 (USD mn)", "metric": "reserves"},
}

# wSTWF (weighted short-term wholesale funding) thresholds in USD millions used by
# EWI-14 to measure the distance to the next category threshold: $50bn (Category IV
# LCR applicability) and $75bn (Category II / III full requirement). They are
# WSTWF_CAT4_THRESHOLD_BN and WSTWF_DAILY_THRESHOLD_BN of config.py (Decision D-11,
# read from ``reference/regulatory_parameters.csv``) converted from billions to
# millions (x 1,000).
WSTWF_THRESHOLDS_MN = (WSTWF_CAT4_THRESHOLD_BN * 1000.0, WSTWF_DAILY_THRESHOLD_BN * 1000.0)  # 12 CFR 249.1(b)(1); 249.30(c)


# Reading tip: ``@dataclass`` is a decorator (a line starting with @ that adds
# behavior to what follows); it makes the class a dataclass (a simple named
# container for related fields). ``field(default_factory=list)`` gives each new
# object its own empty list.
@dataclass
class DateInputs:
    """Everything the indicators of one date are computed from (no I/O after construction).

    Fields: the date, the firm configuration for that date, the snapshot (one table
    per FR 2052a schedule), the LCR, NSFR and wSTWF results, optionally the ILST
    pre-action run, the BAU projection minimum and the contractual ladder detail,
    and a list of notes collected while computing. "No I/O" (input / output, here
    reading files) means every file has been read before this object exists.
    """

    date: str
    firm: FirmConfig
    snapshot: Mapping[str, pd.DataFrame]
    lcr: L.LcrResult
    nsfr: N.NsfrResult
    stwf: W.StwfResult
    ilst: Any = None  # ilst.run.IlstRunResult (PRE layer), optional
    projection: dict[str, float] | None = None  # BAU roll-forward minimum LCR / surplus / NSFR within 30 days
    ladder_detail: pd.DataFrame | None = None
    notes: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------------- input assembly
def project_min(snapshot: Mapping[str, pd.DataFrame], firm: FirmConfig, base_lcr: L.LcrResult, days: list[int], scenario: str = "BAU",
                settings: FA.Settings | None = None, as_of: str | None = None) -> dict[str, float] | None:
    """Minimum projected LCR, HQLA surplus and NSFR over ``days`` (and day 0 = actual) with the forecast roll-forward engine.

    Why: indicators EWI-01, EWI-03 and EWI-05 also test the projected value, so a
    breach that is coming within 30 days is flagged now (spec 04 B.1).
    Example: actual LCR 118%, projected 115% at day 10 and 112% at day 30 gives
    ``lcr_projected_min`` = 1.12. Output: a dict, or None when no days are given.
    """
    if not days:
        return None
    from ..forecast import projection as P

    settings = settings or FA.load_settings()
    table = FA.load_assumptions(settings)
    prep = P.prepare(snapshot, firm, table, scenario, settings, base_lcr)
    a0 = dt.date.fromisoformat(str(as_of or firm.as_of_date))
    rows = [P._project_one((prep, firm, int(d), a0, True)) for d in days]
    lcrs = [r[0]["lcr"] for r in rows if r[0]["lcr"] is not None] + ([base_lcr.ratio] if base_lcr.ratio is not None else [])
    surplus = [r[0]["hqla"] - r[0]["tnco"] for r in rows] + [base_lcr.hqla["hqla"] - base_lcr.tnco]
    tnco = [r[0]["tnco"] for r in rows] + [base_lcr.tnco]
    nsfrs = [r[1]["nsfr"] for r in rows if r[1] is not None and r[1]["nsfr"] is not None]
    i = int(np.argmin(surplus))
    return {"projection_scenario": scenario, "projection_days": ",".join(str(int(d)) for d in days),
            "lcr_projected_min": float(min(lcrs)) if lcrs else np.nan, "surplus_projected_min_usd": float(surplus[i]),
            "surplus_projected_min_pct": float(surplus[i] / tnco[i]) if tnco[i] else np.nan,
            "nsfr_projected_min": float(min(nsfrs)) if nsfrs else np.nan}


def build_inputs(data_dir: Path, firm: FirmConfig, date: str, ilst_cfg: Any = None, projection_days: list[int] | None = None,
                 projection_scenario: str = "BAU", with_ilst: bool = True, with_ladder: bool = True) -> DateInputs:
    """Read one date's snapshot and run every engine the indicators need; return a :class:`DateInputs`.

    Steps: evaluate the mapping rules, then compute LCR, NSFR and wSTWF; optionally
    run the ILST (pre-action layer only), the BAU projection and the 90-day
    contractual ladder. The ``with_*`` switches let history runs skip the slow parts
    (Decision D-105).
    """
    from .. import history

    snap = storage.read_snapshot(Path(data_dir), date)
    f = history.firm_for_date(firm, date)
    ev = rules.evaluate(snap, rules.RuleContext.from_config(f), supplementary=True)
    lr = L.compute_lcr(snap, f, ev, as_of=date)
    # The NSFR reads the date's front office for its two bank-internal flags (Decisions D-171, D-172), as in history.compute_date.
    nr = N.compute_nsfr(snap, f, ev, as_of=date, front_office=nsfr_flags.load(Path(data_dir), date))
    sr = W.compute_stwf(snap, f, ev, as_of=date)
    il = None
    if with_ilst:
        from ..ilst import schema as IS
        from ..ilst.engine import PRE
        from ..ilst.run import run_ilst

        cfg = ilst_cfg or IS.load_config()
        il = run_ilst(snap, f, cfg, layers=(PRE,), detail=False, as_of=date, data_dir=Path(data_dir))
    proj = project_min(snap, f, lr, list(projection_days or []), projection_scenario, as_of=date) if projection_days else None
    lad = LAD.build_ladder(snap, f, horizon=90)["ladder_detail"] if with_ladder else None
    return DateInputs(date, f, snap, lr, nr, sr, il, proj, lad)


# ----------------------------------------------------------------------------- helpers
def _frame(df: pd.DataFrame, side: str, value: np.ndarray | pd.Series, detail: object = NA, table: str | None = None) -> pd.DataFrame:
    """Component rows from a record frame (dimension columns taken from ``df`` when present)."""
    n = len(df)
    out = {"side": np.full(n, side, dtype=object)}
    for d in DIMS:
        if d == "detail":
            v = detail if isinstance(detail, (pd.Series, np.ndarray, list)) else np.full(n, detail, dtype=object)
        elif d == "table" and table is not None:
            v = np.full(n, table, dtype=object)
        else:
            v = df[d].to_numpy(dtype=object) if d in df.columns else np.full(n, NA, dtype=object)
        out[d] = pd.Series(np.asarray(v, dtype=object)).where(pd.notna(pd.Series(np.asarray(v, dtype=object))), NA).astype(str).to_numpy()
    out["value"] = np.asarray(value, dtype=float)
    return pd.DataFrame(out, columns=COMP_COLUMNS)


def _row(side: str, value: float, label: str, detail: str = NA) -> pd.DataFrame:
    """One non-record component row (e.g. caps, add-on), labeled in the ``table`` dimension."""
    r = {"side": side, **{d: NA for d in DIMS}, "value": float(value)}
    r["table"] = f"({label})"
    r["product"] = f"({label})"
    r["detail"] = detail
    return pd.DataFrame([r], columns=COMP_COLUMNS)


def _cat(parts: list[pd.DataFrame]) -> pd.DataFrame:
    """Stack component tables on top of each other, skipping empty ones (concatenate)."""
    parts = [p for p in parts if p is not None and len(p)]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=COMP_COLUMNS)


def _neg(c: pd.DataFrame, side: str | None = None) -> pd.DataFrame:
    """Return a copy with every value's sign flipped and optionally a new side label (used for "minus TNCO")."""
    out = c.copy()
    out["value"] = -out["value"]
    if side:
        out["side"] = side
    return out


def _as_side(c: pd.DataFrame, side: str) -> pd.DataFrame:
    """Return a copy with the side label changed (for example N to S), values unchanged."""
    out = c.copy()
    out["side"] = side
    return out


def _external(df: pd.DataFrame, firm: FirmConfig) -> pd.DataFrame:
    """Drop intragroup records between consolidated entities (D-42).

    Why: transactions between entities inside the consolidated group cancel out at
    group level, so they must not count as funding or assets (Decision D-42).
    """
    if df is None or df.empty or "internal" not in df.columns:
        return df if df is not None else pd.DataFrame()
    scope = consolidated_entities(firm)
    ic = df["internal_counterparty"] if "internal_counterparty" in df.columns else pd.Series(None, index=df.index)
    return df[~((df["internal"] == "Y") & ic.isin(scope))]


def _usd(df: pd.DataFrame, col: str) -> pd.DataFrame:
    """Add a ``usd`` column: the amount in ``col`` converted to USD at the fixed synthetic FX rates (Decisions D-29, D-41).

    Reading tip: ``.map(usd_rate)`` applies the function to every value of the
    column at once (vectorized, applied to the whole column instead of row by row).
    """
    out = df.copy()
    rate = out["currency"].map(usd_rate) if "currency" in out.columns else 1.0
    out["usd"] = pd.to_numeric(out[col], errors="coerce").fillna(0.0) * rate
    return out


def _tab(inp: DateInputs, t: str, col: str = "maturity_amount", external: bool = True) -> pd.DataFrame:
    """Return one FR 2052a table (for example "O.D") from the snapshot, intragroup removed and amounts in USD.

    ``col`` names the amount column (maturity_amount for flows, market_value for
    assets). An empty table with the expected columns is returned when the
    schedule is absent.
    """
    df = inp.snapshot.get(t)
    if df is None or df.empty:
        cols = ["record_id", "product", "counterparty", "currency", "maturity_bucket", "usd"]
        return pd.DataFrame(columns=cols)
    df = _external(df, inp.firm) if external else df
    df = _usd(df, col)
    df["table"] = t
    return df


def _ratio(n: float, d: float) -> float:
    """Return n / d, or NaN (not a number, the "missing" marker) when d is zero."""
    return float(n / d) if d else np.nan


def _sum(c: pd.DataFrame, side: str) -> float:
    """Total of the component values on one side (N, D or S)."""
    return float(c.loc[c["side"] == side, "value"].sum())


# ----------------------------------------------------------------------------- shared component blocks
def hqla_components(r: L.LcrResult, side: str = "N") -> pd.DataFrame:
    """HQLA amount: Level 1 / 2A / 2B after haircuts by record, plus caps / reserve requirement as one explicit row."""
    rec = r.records[r.records["component"].isin(["HQLA_L1", "HQLA_L2A", "HQLA_L2B"])]
    c = _frame(rec, side, rec["weighted_usd"], rec["component"].str.replace("HQLA_", "", regex=False).to_numpy())
    adj = r.hqla["hqla"] - float(rec["weighted_usd"].sum())
    return _cat([c, _row(side, adj, "Level 2 caps / reserve balance requirement", "caps")]) if abs(adj) > 1e-9 else c


def tnco_components(r: L.LcrResult, side: str = "D") -> pd.DataFrame:
    """Break TNCO (total net cash outflows) into pieces that add up to it exactly.

    Why: TNCO = OAP x (outflows - min(inflows, 75% of outflows) + add-on)
    (§249.30; OAP is the outflow adjustment percentage for the firm's category).
    Each outflow record contributes OAP x weighted amount; each inflow record
    subtracts OAP x weighted amount; the part of inflows above the 75% cap
    (§249.30(a)) and the maturity mismatch add-on (§249.30(b)) are explicit rows.
    Example: OAP 85%, outflows 100, inflows 90, add-on 0: records give 85 - 76.5 =
    8.5, the cap row adds 0.85 x (90 - 75) = 12.75, total 21.25 = 0.85 x (100 - 75).
    """
    rec = r.records
    out = rec[rec["component"] == "OUTFLOW"]
    inf = rec[rec["component"] == "INFLOW"]
    parts = [_frame(out, side, r.oap * out["weighted_usd"], out["paragraph"].to_numpy()),
             _frame(inf, side, -r.oap * inf["weighted_usd"], inf["paragraph"].to_numpy())]
    if r.inflow_cap_binding or abs(r.inflows - r.inflows_capped) > 1e-9:
        parts.append(_row(side, r.oap * (r.inflows - r.inflows_capped), "inflow cap 75% (249.30(a))"))
    if abs(r.addon) > 1e-12:
        parts.append(_row(side, r.oap * r.addon, "maturity mismatch add-on (249.30(b))"))
    c = _cat(parts)
    res = r.tnco - float(c["value"].sum())
    if abs(res) > 1e-6:
        c = _cat([c, _row(side, res, "TNCO rounding / unattributed")])
    return c


def _ilst_need_components(run: Any, side: str, sign: float = 1.0, day: int = 30) -> pd.DataFrame:
    """Net stressed need of an ILST PRE run on ``day`` split into contractual + each behavioral module (D = need >= 0).

    The need is never negative, so if flows are net positive a "need floored at
    zero" row brings the total back to 0. ``sign`` = -1 is used where the need is
    subtracted (EWI-20 buffer surplus = buffer - need). ``day`` is 30 for the
    day-30 measure and the peak day for the peak measure (Decision D-140), so the
    pieces add up to the need the buffer table reports.
    Example: peak need 50 on day 12 and need 30 on day 30: with ``day=12`` the
    pieces sum to 50.
    """
    parts = [_row(side, sign * -float(run.contractual[day]), "ILST contractual flows", "contractual")]
    for k, v in run.modules.items():
        parts.append(_row(side, sign * -float(v[day]), f"ILST module {k}", k))
    for k, v in run.actions_fixed.items():
        parts.append(_row(side, sign * -float(v[day]), f"ILST action {k}", k))
    c = _cat(parts)
    need = max(0.0, -float(run.stressed_cum[day]))
    floor = sign * need - float(c["value"].sum())
    if abs(floor) > 1e-9:
        c = _cat([c, _row(side, floor, "need floored at zero", "floor")])
    return c


def _buffer_components(inp: DateInputs, scenario: str, side: str) -> pd.DataFrame:
    """Reg YY liquidity buffer of one ILST scenario, one row per asset class (cash labeled I.A.3, other assets I.A)."""
    ba = inp.ilst.buffer["assets"]
    ba = ba[ba["scenario"] == scenario]
    rows = [_row(side, float(r.buffer_value), f"buffer {r.asset_class}", str(r.asset_class)) for r in ba.itertuples(index=False)]
    # When the 30-day monetizable amount governs (Decision D-141), one more row takes the
    # discounted values down to the governing buffer, so the rows still add up to it.
    bs = inp.ilst.buffer["by_scenario"].set_index("scenario")
    # A concentration excess left out of the buffer (Decisions D-159, D-139; approved limit or not) gets its own row.
    excl = float(bs.loc[scenario, "concentration_excluded"]) if "concentration_excluded" in bs.columns else 0.0
    if excl > 0:
        rows.append(_row(side, -excl, "concentration excess excluded from the buffer", "CONCENTRATION_EXCLUDED"))
    limit = float(bs.loc[scenario, "buffer"]) + excl - float(ba["buffer_value"].sum())
    if abs(limit) > 1e-9:
        rows.append(_row(side, limit, "buffer limited to the 30-day monetizable amount", "MONETIZATION_LIMIT"))
    c = _cat(rows)
    for i in range(len(c)):
        if c.loc[i, "detail"] != "MONETIZATION_LIMIT":
            c.loc[i, "table"] = "I.A" if c.loc[i, "detail"] != "CASH" else "I.A.3"
    return c


# ----------------------------------------------------------------------------- indicators
def compute_date_metrics(inp: DateInputs, cfg: Mapping[str, Any] | None = None) -> tuple[dict[tuple[str, str], float], dict[str, pd.DataFrame]]:
    """Level metrics and attribution components of all 25 catalog indicators for one date.

    Inputs: a :class:`DateInputs` and the ``settings`` section of
    config/thresholds.yaml. Output: ``M``, a dict keyed by (indicator id, metric
    name), for example ``M[("EWI-01", "lcr")] = 1.18``; and ``C``, one component
    table per indicator.

    Reading tip: ``tuple[dict[...], dict[...]]`` in the signature is a type hint
    saying the function returns two values (a pair); the caller writes
    ``M, C = compute_date_metrics(...)``.
    """
    cfg = dict(cfg or {})
    M: dict[tuple[str, str], float] = {}
    C: dict[str, pd.DataFrame] = {}
    r, nr, f = inp.lcr, inp.nsfr, inp.firm
    hq = r.hqla["hqla"]
    hq_c = hqla_components(r, "D")

    # EWI-01 / 02 LCR. Components: HQLA on the numerator (N), TNCO on the
    # denominator (D). EWI-02 uses the same base but its rules look at the change
    # (trend), see config/thresholds.yaml. ``lcr_subject`` = 1 when the LCR applies
    # to the firm, which decides BREACH versus RED (Decision D-99).
    lc = _cat([hqla_components(r, "N"), tnco_components(r, "D")])
    C["EWI-01"] = lc
    C["EWI-02"] = lc
    M[("EWI-01", "lcr")] = r.ratio if r.ratio is not None else np.nan
    M[("EWI-01", "lcr_regulatory")] = float(bool(r.regulatory))
    M[("EWI-01", "lcr_subject")] = float(bool(f.lcr_applicable))
    M[("EWI-02", "lcr")] = M[("EWI-01", "lcr")]
    if inp.projection:
        M[("EWI-01", "lcr_projected_min")] = inp.projection["lcr_projected_min"]
        M[("EWI-03", "nsfr_projected_min")] = inp.projection["nsfr_projected_min"]

    # EWI-03 / 04 NSFR = ASF / RSF (available / required stable funding). RSF
    # records are scaled by the firm's RSF adjustment (85% or 100% by category, from
    # config.py) and the §249.107 derivatives RSF is one explicit row. Any rounding
    # left over becomes an "NSFR unattributed" row so the pieces still add up.
    # Reading tip: ``lambda x: f"ASF {x:g}"`` is a small one-line function; the
    # f-string (text with values filled in between curly brackets) labels each row
    # with its factor, for example "ASF 0.9".
    rec = nr.records
    asf = rec[rec["component"] == "ASF"]
    rsf = rec[rec["component"] == "RSF"]
    nc = _cat([_frame(asf, "N", asf["weighted_usd"], asf["factor"].map(lambda x: f"ASF {x:g}").to_numpy()),
               _frame(rsf, "D", rsf["weighted_usd"] * nr.rsf_adjustment, rsf["factor"].map(lambda x: f"RSF {x:g}").to_numpy()),
               _row("D", nr.derivatives["derivatives_rsf"] * nr.rsf_adjustment, "derivatives RSF (249.107)")])
    for s, tot in (("N", nr.asf), ("D", nr.rsf)):
        res = tot - _sum(nc, s)
        if abs(res) > 1e-6:
            nc = _cat([nc, _row(s, res, "NSFR unattributed")])
    C["EWI-03"] = nc
    C["EWI-04"] = nc
    M[("EWI-03", "nsfr")] = nr.ratio if nr.ratio is not None else np.nan
    M[("EWI-03", "nsfr_subject")] = float(bool(f.nsfr_applicable))
    M[("EWI-04", "nsfr")] = M[("EWI-03", "nsfr")]

    # EWI-05 HQLA surplus = HQLA - TNCO, in USD and as a % of TNCO.
    # Example: HQLA 120, TNCO 100: surplus 20 (20%).
    sc = _cat([_as_side(hqla_components(r, "N"), "S"), _neg(tnco_components(r, "D"), "S")])
    C["EWI-05"] = sc
    M[("EWI-05", "surplus_usd")] = hq - r.tnco
    M[("EWI-05", "surplus_pct")] = _ratio(hq - r.tnco, r.tnco)
    if inp.projection:
        M[("EWI-05", "surplus_projected_min_usd")] = inp.projection["surplus_projected_min_usd"]
        M[("EWI-05", "surplus_projected_min_pct")] = inp.projection["surplus_projected_min_pct"]

    # EWI-06 HQLA composition and Level 2 caps (249.21 multipliers 0.6667 / 0.1765)
    # Cap use = Level 2 amount / maximum allowed. The 40% Level 2 cap means Level 2
    # may be at most 0.6667 x Level 1 (40/60); the 15% Level 2B cap means Level 2B
    # may be at most 0.1765 x (Level 1 + Level 2A) (15/85). Both are tested before
    # and after the unwind adjustment (adj_*), and the higher use counts.
    # Example: L1 60, L2A 30, L2B 5: L2 cap use = 35 / (0.6667 x 60) = 0.875.
    # The multipliers are L2_CAP_FACTOR and L2B_CAP_FACTOR of lcr.py, which reads
    # them from ``reference/regulatory_parameters.csv``.
    h = r.hqla
    hrec = r.records[r.records["component"].isin(["HQLA_L1", "HQLA_L2A", "HQLA_L2B"])]
    l1rows = hrec[hrec["component"] == "HQLA_L1"]
    C["EWI-06"] = _cat([_frame(l1rows, "N", l1rows["weighted_usd"], l1rows["collateral_class"].to_numpy()),
                        _row("N", h["L1"] - float(l1rows["weighted_usd"].sum()), "reserve balance requirement") if abs(h["L1"] - float(l1rows["weighted_usd"].sum())) > 1e-9 else None,
                        _frame(hrec, "D", hrec["weighted_usd"], hrec["collateral_class"].to_numpy()),
                        _row("D", h["L1"] - float(l1rows["weighted_usd"].sum()), "reserve balance requirement") if abs(h["L1"] - float(l1rows["weighted_usd"].sum())) > 1e-9 else None])
    pre = h["L1"] + h["L2A"] + h["L2B"]
    M[("EWI-06", "l1_share")] = _ratio(h["L1"], pre)
    M[("EWI-06", "l2_cap_use")] = np.nanmax([_ratio(h["L2A"] + h["L2B"], L.L2_CAP_FACTOR * h["L1"]), _ratio(h["adj_L2A"] + h["adj_L2B"], L.L2_CAP_FACTOR * h["adj_L1"])])
    M[("EWI-06", "l2b_cap_use")] = np.nanmax([_ratio(h["L2B"], L.L2B_CAP_FACTOR * (h["L1"] + h["L2A"])), _ratio(h["adj_L2B"], L.L2B_CAP_FACTOR * (h["adj_L1"] + h["adj_L2A"]))])
    non1 = hrec[hrec["component"] != "HQLA_L1"].groupby("collateral_class")["weighted_usd"].sum()
    M[("EWI-06", "max_non_l1_class_share")] = _ratio(float(non1.max()), pre) if len(non1) else 0.0
    M[("EWI-06", "cap_use_max")] = float(np.nanmax([M[("EWI-06", "l2_cap_use")], M[("EWI-06", "l2b_cap_use")]]))

    # EWI-07 / EWI-20 from the ILST (PRE actions; Decision D-98).
    # EWI-07 ULA (unencumbered liquid assets) coverage = buffer / 30-day net
    # stressed need of the binding scenario. With no need, coverage is shown as 99.0
    # (a display marker meaning "fully covered", not a parameter).
    # EWI-20 survival: days until cash runs out per scenario; ">365" counts as 366.
    # The attribution base is the surplus of the scenario with the shortest
    # survival, because survival days themselves cannot be split into pieces.
    if inp.ilst is not None:
        il = inp.ilst
        bs = il.buffer["by_scenario"].set_index("scenario")
        bind = il.buffer["binding_scenario"]
        run_b = il.runs[(bind, "PRE")]
        need = float(bs.loc[bind, "need"])
        buf = float(bs.loc[bind, "buffer"])
        # The need components are taken on the day the need is measured: day 30, or the
        # peak day under the peak measure (Decision D-140), so they add up to the need.
        need_day = 30 if bs.loc[bind, "need_measure"] == "day30" else int(bs.loc[bind, "peak_day"])
        cn = _cat([_buffer_components(inp, bind, "N"), _ilst_need_components(run_b, "D", 1.0, need_day)])
        C["EWI-07"] = cn
        M[("EWI-07", "ula_coverage")] = _ratio(buf, need) if need > 0 else 99.0
        # 1 when the ILST parameters are approved (no file marked illustrative): only then is a
        # buffer shortfall a regulatory-minimum BREACH rather than RED for assessment (Decision D-142).
        M[("EWI-07", "ilst_parameters_approved")] = float(il.cfg.parameters_approved())
        M[("EWI-07", "buffer_usd")] = buf
        M[("EWI-07", "need_usd")] = need
        M[("EWI-07", "buffer_surplus_usd")] = buf - need
        surv = {}
        for (sid, lay), run in il.runs.items():
            if lay == "PRE":
                surv[sid] = float(run.wall_day) if run.wall_day is not None else 366.0
                M[("EWI-20", f"survival_days_{sid}")] = surv[sid]
        worst = min(surv, key=lambda s: (surv[s], float(bs.loc[s, "surplus"])))
        M[("EWI-20", "min_survival_days")] = surv[worst]
        M[("EWI-20", "survival_scenario_surplus")] = float(bs.loc[worst, "surplus"])
        M[("EWI-20", "buffer_surplus_binding_usd")] = float(il.buffer["surplus"])
        worst_day = 30 if bs.loc[worst, "need_measure"] == "day30" else int(bs.loc[worst, "peak_day"])
        C["EWI-20"] = _cat([_as_side(_buffer_components(inp, worst, "S"), "S"), _ilst_need_components(il.runs[(worst, "PRE")], "S", -1.0, worst_day)])
        inp.notes.append(f"EWI-20 shortest-survival scenario {worst}; EWI-07 binding buffer scenario {bind}")

    # EWI-08 encumbrance = encumbered assets I.A.7 / (unencumbered I.A.1 +
    # encumbered I.A.7), at market value.
    ia = _tab(inp, "I.A", "market_value")
    a1, a7 = ia[ia["product"] == "I.A.1"], ia[ia["product"] == "I.A.7"]
    C["EWI-08"] = _cat([_frame(a7, "N", a7["usd"], a7["encumbrance_type"].to_numpy() if "encumbrance_type" in a7 else NA),
                        _frame(a1, "D", a1["usd"], "unencumbered"), _frame(a7, "D", a7["usd"], a7["encumbrance_type"].to_numpy() if "encumbrance_type" in a7 else NA)])
    M[("EWI-08", "enc_ratio")] = _ratio(float(a7["usd"].sum()), float(a1["usd"].sum() + a7["usd"].sum()))

    # Deposits (FR 2052a table O.D):
    #   EWI-09 retail and small business, products O.D.1-3 and O.D.15;
    #   EWI-10 uninsured deposits (balance and share of all deposits);
    #   EWI-11 wholesale operational and non-operational, O.D.4-7, non-retail;
    #   EWI-12 brokered, sweep and third-party, O.D.8-14;
    #   EWI-13 deposits with a trigger flag (Trigger = Y) as a share of HQLA.
    # Reading tip: ``od["product"].isin([...]) & od["counterparty"].isin(RETAIL)``
    # builds a boolean mask (True / False per row); ``&`` means "and", ``~`` "not".
    od = _tab(inp, "O.D")
    ins = od["insured"].fillna(NA).to_numpy() if "insured" in od else NA
    total_dep = float(od["usd"].sum())
    ret = od[od["product"].isin(["O.D.1", "O.D.2", "O.D.3", "O.D.15"]) & od["counterparty"].isin(RETAIL)]
    C["EWI-09"] = _frame(ret, "S", ret["usd"], ret["insured"].fillna(NA).to_numpy())
    M[("EWI-09", "balance")] = float(ret["usd"].sum())
    un = od[od["insured"] == "Uninsured"]
    C["EWI-10"] = _frame(un, "S", un["usd"], un["insured"].to_numpy())
    M[("EWI-10", "uninsured_balance")] = float(un["usd"].sum())
    M[("EWI-10", "uninsured_share")] = _ratio(float(un["usd"].sum()), total_dep)
    wh = od[od["product"].isin(["O.D.4", "O.D.5", "O.D.6", "O.D.7"]) & ~od["counterparty"].isin(RETAIL)]
    C["EWI-11"] = _frame(wh, "S", wh["usd"], wh["insured"].fillna(NA).to_numpy())
    M[("EWI-11", "balance")] = float(wh["usd"].sum())
    for cp, v in wh.groupby("counterparty")["usd"].sum().items():
        M[("EWI-11", f"cp_balance|{cp}")] = float(v)
    br = od[od["product"].isin([f"O.D.{i}" for i in range(8, 15)])]
    C["EWI-12"] = _frame(br, "S", br["usd"], br["insured"].fillna(NA).to_numpy())
    M[("EWI-12", "balance")] = float(br["usd"].sum())
    M[("EWI-12", "share")] = _ratio(float(br["usd"].sum()), total_dep)
    tr = od[od["trigger"] == "Y"] if "trigger" in od else od.iloc[0:0]
    C["EWI-13"] = _cat([_frame(tr, "N", tr["usd"], tr["insured"].fillna(NA).to_numpy()), hq_c])
    M[("EWI-13", "trigger_ratio")] = _ratio(float(tr["usd"].sum()), hq)
    del ins

    # EWI-14 wSTWF proxy: today's weighted short-term wholesale funding (FR Y-15
    # Schedule G weights, from stwf.py) divided by the next category threshold above
    # the firm's average wSTWF (WSTWF_THRESHOLDS_MN above).
    # Example: average $60bn, today $66bn: next threshold $75bn, ratio 0.88.
    sw = inp.stwf.frames()["stwf_records"]
    C["EWI-14"] = _frame(sw, "S", sw["weighted_usd"], sw["stwf_item"].to_numpy())
    wv = float(inp.stwf.summary()["wstwf"])
    M[("EWI-14", "wstwf")] = wv
    avg = f.avg_wstwf_bn * 1000.0
    above = [t for t in WSTWF_THRESHOLDS_MN if t > avg]
    thr = above[0] if above else WSTWF_THRESHOLDS_MN[-1]
    M[("EWI-14", "next_threshold_usd")] = thr
    M[("EWI-14", "proxy_ratio")] = _ratio(wv, thr)

    # EWI-15 funding concentration (O.W + O.S + non-retail O.D)
    # HHI (Herfindahl-Hirschman index) = sum of squared shares by counterparty
    # type. Example: shares 50%, 30%, 20% give 0.25 + 0.09 + 0.04 = 0.38. The
    # top-1 and top-10 single-name shares use counterparty_id internally; the id
    # never leaves this function (spec 04 B.3.3).
    fund = _cat_records([_tab(inp, "O.W"), _tab(inp, "O.S"), od[~od["counterparty"].isin(RETAIL)]])
    tot_f = float(fund["usd"].sum())
    by_cp = fund.groupby(fund["counterparty"].fillna(NA))["usd"].sum()
    shares = by_cp / tot_f if tot_f else by_cp * 0
    hh = pd.DataFrame({"counterparty": shares.index, "value": (shares ** 2).to_numpy()})
    C["EWI-15"] = _frame(hh, "S", hh["value"], "squared share", table="O.W+O.S+O.D")
    M[("EWI-15", "hhi")] = float((shares ** 2).sum())
    if "counterparty_id" in fund.columns and fund["counterparty_id"].notna().any() and tot_f:
        M[("EWI-15", "top1_share")] = float(fund.groupby("counterparty_id")["usd"].sum().max() / tot_f)
        M[("EWI-15", "top10_share")] = float(fund.groupby("counterparty_id")["usd"].sum().nlargest(10).sum() / tot_f)
    M[("EWI-15", "secured_share")] = _ratio(float(fund.loc[fund["table"] == "O.S", "usd"].sum()), tot_f)
    # Limit metrics for the 252.34(g)(2)(i) funding-concentration limits (counsel register
    # Q-064, Decision D-157): the largest counterparty-type share and the largest
    # instrument-type (FR 2052a product) share of the same funding base. Example: products
    # O.W.1 60, O.S.1 40 give a largest instrument-type share of 0.60.
    M[("EWI-15", "max_counterparty_type_share")] = float(shares.max()) if tot_f and len(shares) else np.nan
    by_pid = fund.groupby(fund["product"].fillna(NA))["usd"].sum()
    M[("EWI-15", "max_instrument_type_share")] = float(by_pid.max() / tot_f) if tot_f and len(by_pid) else np.nan

    # EWI-16 wholesale maturing within 30 days: share of O.W (unsecured) + O.S
    # (secured) funding in maturity buckets up to 30 days (buckets.is_le30), plus the
    # amount within 7 days (Open-maturity funding is included in it).
    ws = _cat_records([_tab(inp, "O.W"), _tab(inp, "O.S")])
    le30 = ws["maturity_bucket"].map(lambda b: isinstance(b, str) and buckets.is_le30(b))
    le7 = ws["maturity_bucket"].map(lambda b: isinstance(b, str) and (b == buckets.OPEN or ((buckets.bucket_range(b)[1] or 9999) <= 7 and b != buckets.PERPETUAL)))
    C["EWI-16"] = _cat([_frame(ws[le30], "N", ws.loc[le30, "usd"]), _frame(ws, "D", ws["usd"])])
    M[("EWI-16", "m30_share")] = _ratio(float(ws.loc[le30, "usd"].sum()), float(ws["usd"].sum()))
    M[("EWI-16", "m30_usd")] = float(ws.loc[le30, "usd"].sum())
    M[("EWI-16", "m7_usd")] = float(ws.loc[le7, "usd"].sum())

    # EWI-17 WAM of unsecured wholesale funding (O.W; Open = 0 days; Perpetual excluded)
    # WAM (weighted average maturity) = sum(balance x bucket midpoint days) /
    # sum(balance). Example: 100 at 15 days and 100 at 45 days give 30 days.
    ow = _tab(inp, "O.W")
    ow = ow[ow["maturity_bucket"] != buckets.PERPETUAL]
    mid = ow["maturity_bucket"].map(buckets.bucket_midpoint_days).astype(float)
    C["EWI-17"] = _cat([_frame(ow, "N", ow["usd"] * mid), _frame(ow, "D", ow["usd"])])
    M[("EWI-17", "wam_days")] = _ratio(float((ow["usd"] * mid).sum()), float(ow["usd"].sum()))

    # EWI-18 secured funding against non-HQLA collateral (O.S <= 30 days)
    # The collateral level (L1 / L2A / L2B / NON_HQLA) comes from the forecast
    # assumptions' collateral mapping (FA.collateral_level).
    os_ = _tab(inp, "O.S")
    os30 = os_[os_["maturity_bucket"].map(lambda b: isinstance(b, str) and buckets.is_le30(b))]
    lev = os30["collateral_class"].map(FA.collateral_level)
    nh = os30[lev == "NON_HQLA"]
    C["EWI-18"] = _cat([_frame(nh, "N", nh["usd"], nh["collateral_class"].to_numpy()), _frame(os30, "D", os30["usd"], os30["collateral_class"].fillna(NA).to_numpy())])
    M[("EWI-18", "nonhqla_share")] = _ratio(float(nh["usd"].sum()), float(os30["usd"].sum()))
    M[("EWI-18", "os30_balance")] = float(os30["usd"].sum())

    # EWI-19 contractual cumulative gap (excl. non-maturity deposits) vs ULA
    # Cumulative contractual net flow up to day 1, 7, 30 and 90 from the ladder;
    # a negative gap is divided by HQLA. Open-maturity deposits are excluded by the
    # setting ewi19_exclude_non_maturity_deposits in config/thresholds.yaml
    # (Decision D-101), otherwise every demand deposit would fall on day 1.
    if inp.ladder_detail is not None:
        dtl = inp.ladder_detail[inp.ladder_detail["component"] == LAD.CONTRACTUAL]
        if bool(cfg.get("ewi19_exclude_non_maturity_deposits", True)):
            dtl = dtl[~((dtl["table"] == "O.D") & (dtl["bucket"] == buckets.OPEN))]
        for name, hday in (("on", 1), ("7d", 7), ("30d", 30), ("90d", 90)):
            gap = float(dtl.loc[dtl["day"] <= hday, "signed_usd"].sum())
            M[("EWI-19", f"gap_{name}_usd")] = gap
            M[("EWI-19", f"gap_{name}_ratio")] = _ratio(max(0.0, -gap), hq)
        M[("EWI-19", "max_gap_ratio")] = float(np.nanmax([M[("EWI-19", f"gap_{n}_ratio")] for n in ("on", "7d", "30d", "90d")]))
        w30 = dtl[dtl["day"] <= 30].rename(columns={"bucket": "maturity_bucket"})
        C["EWI-19"] = _cat([_frame(w30, "N", -w30["signed_usd"], w30["direction"].to_numpy()), hq_c])
        M[("EWI-19", "gap30_ratio")] = _ratio(-M[("EWI-19", "gap_30d_usd")], hq)

    # EWI-21 peak-day cumulative outflow (add-on proxy)
    # Uses the LCR maturity mismatch add-on (§249.30(b)) divided by HQLA.
    C["EWI-21"] = _cat([_row("N", r.addon, "maturity mismatch add-on (249.30(b))"), hq_c])
    M[("EWI-21", "peak_ratio")] = _ratio(r.addon, hq)
    M[("EWI-21", "addon_usd")] = r.addon

    # EWI-22 FX coverage by significant currency (LCR-weighted, plus net S.FX settlements <= 30 days)
    M.update(_fx(inp, C, cfg))

    # EWI-23 derivatives collateral: net collateral called (O.O.2 out minus I.O.2
    # in) plus collateral due on a 3-notch downgrade (O.O.11 and O.O.15), as a share
    # of HQLA; also collateral disputes (S.DC.13) and net variation margin posted
    # (S.DC.8 + S.DC.9 - S.DC.10). These are FR 2052a product codes.
    oo, io, sdc = _tab(inp, "O.O"), _tab(inp, "I.O"), _tab(inp, "S.DC", "market_value")
    oo2, io2 = oo[oo["product"] == "O.O.2"], io[io["product"] == "I.O.2"]
    dg = oo[oo["product"].isin(["O.O.15", "O.O.11"])]
    netcall = float(oo2["usd"].sum() - io2["usd"].sum())
    down3 = float(dg["usd"].sum())
    C["EWI-23"] = _cat([_frame(oo2, "N", oo2["usd"], "collateral called"), _frame(io2, "N", -io2["usd"], "collateral called"),
                        _frame(dg, "N", dg["usd"], "3-notch downgrade"), hq_c])
    M[("EWI-23", "netcall_ratio")] = _ratio(max(0.0, netcall), hq)
    M[("EWI-23", "downgrade3_ratio")] = _ratio(down3, hq)
    M[("EWI-23", "contingent_collateral_ratio")] = _ratio(netcall + down3, hq)
    # In USD for the 252.34(g)(2)(iii) off-balance-sheet limit (Decision D-157).
    M[("EWI-23", "contingent_collateral_usd")] = netcall + down3
    M[("EWI-23", "disputes_usd")] = float(sdc.loc[sdc["product"] == "S.DC.13", "usd"].sum())
    M[("EWI-23", "disputes_ratio")] = _ratio(M[("EWI-23", "disputes_usd")], hq)
    M[("EWI-23", "vm_net_posted_usd")] = float(sdc.loc[sdc["product"].isin(["S.DC.8", "S.DC.9"]), "usd"].sum() - sdc.loc[sdc["product"] == "S.DC.10", "usd"].sum())

    # EWI-24 OBS (off-balance-sheet) commitments: undrawn committed credit and
    # liquidity facilities O.O.4 + O.O.5; a fall means the facilities are being
    # drawn. O.W.17 draws are recorded alongside.
    und = oo[oo["product"].isin(["O.O.4", "O.O.5"])]
    C["EWI-24"] = _frame(und, "S", und["usd"], "undrawn")
    M[("EWI-24", "undrawn")] = float(und["usd"].sum())
    for cp, v in und.groupby(und["counterparty"].fillna(NA))["usd"].sum().items():
        M[("EWI-24", f"cp_undrawn|{cp}")] = float(v)
    ow17 = ow[ow["product"] == "O.W.17"] if not ow.empty else ow
    M[("EWI-24", "ow17_draws_usd")] = float(ow17["usd"].sum()) if len(ow17) else 0.0

    # EWI-25 intraday proxy and trapped liquidity: reserve balances I.A.3, wires
    # paid S.I.4, and the trapped share S.L.1 / (S.L.1 + S.L.2) from the S.L
    # (subsidiary liquidity) schedule.
    ia3 = ia[ia["product"] == "I.A.3"]
    C["EWI-25"] = _frame(ia3, "S", ia3["usd"], "reserves")
    M[("EWI-25", "reserves")] = float(ia3["usd"].sum())
    si = _tab(inp, "S.I", "market_value", external=False)
    sl = _tab(inp, "S.L", "market_value", external=False)
    M[("EWI-25", "wires_paid_usd")] = float(si.loc[si["product"] == "S.I.4", "usd"].sum()) if len(si) else np.nan
    s1 = float(sl.loc[sl["product"] == "S.L.1", "usd"].sum()) if len(sl) else 0.0
    s2 = float(sl.loc[sl["product"] == "S.L.2", "usd"].sum()) if len(sl) else 0.0
    M[("EWI-25", "trapped_share")] = _ratio(s1, s1 + s2)
    return M, C


def _cat_records(parts: list[pd.DataFrame]) -> pd.DataFrame:
    """Stack record tables (not component tables) from several FR 2052a schedules, skipping empty ones."""
    parts = [p for p in parts if p is not None and len(p)]
    if not parts:
        return pd.DataFrame(columns=["table", "product", "counterparty", "currency", "maturity_bucket", "usd"])
    return pd.concat(parts, ignore_index=True)


def _fx(inp: DateInputs, C: dict[str, pd.DataFrame], cfg: Mapping[str, Any]) -> dict[tuple[str, str], float]:
    """EWI-22: per significant currency c, coverage_c = (HQLA_c + inflows_c + net FX settlements_c) / outflows_c.

    LCR-weighted (stressed) amounts by currency (a currency LCR without OAP / caps / add-on), with the
    contractual net S.FX settlements within 30 days (Currency 1 receivable, Currency 2 payable). A currency is
    significant when it is at least ``fx_significance`` (5%) of the outflow-table maturity amounts. The reporting
    currency is excluded by default (``fx_include_reporting_currency``): its coverage is the LCR itself (EWI-01) and is
    kept as an informational metric; with no significant foreign currency the indicator is GREEN by construction
    (no mismatch exposure to monitor), D-102.

    Example: EUR outflows 40, EUR HQLA 20, EUR inflows 10, net EUR FX receivable 5:
    coverage = (20 + 10 + 5) / 40 = 0.875. The indicator value is the lowest
    coverage among the significant foreign currencies.
    The 5% default repeats config/thresholds.yaml ``settings.fx_significance``,
    which is the value normally passed in ``cfg``.
    """
    out: dict[tuple[str, str], float] = {}
    r = inp.lcr
    rec = r.records
    liab = _cat_records([_tab(inp, t) for t in ("O.W", "O.S", "O.D", "O.O")])
    tot = float(liab["usd"].sum())
    share = liab.groupby("currency")["usd"].sum() / tot if tot else pd.Series(dtype=float)
    sig_all = sorted(c for c, s in share.items() if s >= float(cfg.get("fx_significance", 0.05)))
    rep = inp.firm.reporting_currency or "USD"
    sig = sig_all if bool(cfg.get("fx_include_reporting_currency", False)) else [c for c in sig_all if c != rep]
    info = [c for c in sig_all if c not in sig]
    fx = inp.snapshot.get("S.FX")
    best: tuple[float, str] | None = None
    comps: dict[str, pd.DataFrame] = {}
    for cur in sig + info:
        rc = rec[rec["currency"] == cur]
        hqc = rc[rc["component"].isin(["HQLA_L1", "HQLA_L2A", "HQLA_L2B"])]
        inc = rc[rc["component"] == "INFLOW"]
        ouc = rc[rc["component"] == "OUTFLOW"]
        parts = [_frame(hqc, "N", hqc["weighted_usd"], "HQLA"), _frame(inc, "N", inc["weighted_usd"], "inflow"), _frame(ouc, "D", ouc["weighted_usd"], "outflow")]
        if fx is not None and not fx.empty:
            f30 = _external(fx, inp.firm)
            f30 = f30[f30["maturity_bucket"].map(lambda b: isinstance(b, str) and buckets.is_le30(b))]
            rcv = f30[f30["currency1"] == cur]
            pay = f30[f30["currency2"] == cur]
            rate = usd_rate(cur)
            if len(rcv):
                parts.append(_frame(rcv.assign(currency=cur), "N", pd.to_numeric(rcv["maturity_amount_currency1"], errors="coerce").fillna(0) * rate, "FX receivable"))
            if len(pay):
                parts.append(_frame(pay.assign(currency=cur), "N", -pd.to_numeric(pay["maturity_amount_currency2"], errors="coerce").fillna(0) * rate, "FX payable"))
        c = _cat(parts)
        cov = _ratio(_sum(c, "N"), _sum(c, "D"))
        out[("EWI-22", f"fx_coverage|{cur}")] = cov
        if cur in info:  # reporting currency: informational only (its coverage is what the LCR measures, EWI-01)
            continue
        comps[cur] = c
        if best is None or (np.isfinite(cov) and cov < best[0]):
            best = (cov, cur)
    out[("EWI-22", "n_significant_currencies")] = float(len(sig))
    if best is not None:
        out[("EWI-22", "min_fx_coverage")] = best[0]
        C["EWI-22"] = comps[best[1]]
        inp.notes.append(f"EWI-22 weakest significant currency {best[1]} (significant: {', '.join(sig)})")
    return out


def check_components(M: Mapping[tuple[str, str], float], C: Mapping[str, pd.DataFrame], tol: float = 1e-6) -> list[str]:
    """Components must reproduce the base metric of each indicator exactly (used by tests and the run).

    Why: a control. If the pieces did not add up to the reported metric, the
    attribution shown to reviewers would be misleading (Decision D-100).
    Output: a list of problem messages; empty means every indicator reconciles
    within ``tol`` (relative, 1e-6). EWI-07 at the 99.0 marker is skipped.
    """
    probs = []
    for ind, c in C.items():
        b = BASES[ind]
        v = M.get((ind, b["metric"]))
        if v is None or not np.isfinite(v):
            continue
        calc = _ratio(_sum(c, "N"), _sum(c, "D")) if b["kind"] == "ratio" else _sum(c, "S")
        if ind == "EWI-07" and v == 99.0:
            continue
        if not np.isfinite(calc) or abs(calc - v) > tol * max(1.0, abs(v)):
            probs.append(f"{ind}: components give {calc} but metric {b['metric']} = {v}")
    return probs
