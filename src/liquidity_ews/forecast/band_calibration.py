"""Choose and document the deposit-baseline band widening: before / after comparison and the inflation multiplier (step 4).

Plain-English summary:
    The deposit forecast bands were found too narrow, so they are widened by
    a multiplier m (``baseline.band_inflation`` in ``config/forecast.yaml``,
    currently 1.25). This module finds the smallest m that meets the coverage
    target, produces the before / after comparison, and writes the audit
    record of the change. What goes in: the deposit panel and the settings.
    What comes out: the chosen m with the grid tried, a comparison table, and
    an ASSUMPTION_CHANGE audit record. It does not change the YAML file
    itself: a person does that, and this module records it.

Regulatory basis:
    Interim compensating control IC-01, issue ISS-04, model inventory MI-06,
    Decision D-104 (``docs/findings_and_limitations.md``, ``docs/model_inventory.md``).

How it fits:
    Used by ``backtest --compare-bands`` and the governance records.

Background:

The Model Validation Summary Report (step 3) found the 5-95% bands too narrow before the stress
window (coverage 84-88% against the 90% target; the Kupiec lower-tail test rejects). The interim
compensating control is an explicit, configurable **conservative parameterization**: the empirical
residual quantiles are kept and both band offsets are multiplied away from the point forecast by
``baseline.band_inflation`` (m >= 1, :mod:`liquidity_ews.forecast.baseline`).

:func:`choose_inflation` returns the smallest m on a grid (default step 0.05) for which the
pre-stress coverage meets the target at **every** backtest horizon. The choice is made in-sample on the
synthetic history, which is why it is a conservative parameterization *pending empirical backtesting
against actual deposit outflow data*, not a calibration (issues log ISS-04, inventory MI-06).
"""

from __future__ import annotations

from typing import Iterable

import numpy as np
import pandas as pd

from . import assumptions as A
from . import backtest, baseline

#: Label used verbatim in the model inventory, the issues log, the reviewer sign-off data and the audit log.
#: Wording chosen by Felix on 2026-12-16 (Decision D-169), replacing "interim compensating control /
#: conservative parameterization pending empirical backtesting against actual deposit outflow data".
INTERIM_CONTROL_LABEL = "Interim control: deposit forecast ranges widened until we can test them on real deposit data"


def with_baseline(settings: A.Settings, **changes: object) -> A.Settings:
    """A copy of the settings with some ``baseline:`` values replaced (the original is untouched).

    Reading tip: ``**changes`` collects any named arguments into a dictionary
    (``**kwargs`` style), e.g. ``with_baseline(s, band_inflation=1.25)``.
    """
    raw = {k: (dict(v) if isinstance(v, dict) else v) for k, v in settings.raw.items()}
    raw["baseline"] = {**raw["baseline"], **changes}
    return A.Settings(raw)


def backtest_metrics(panel: pd.DataFrame, settings: A.Settings, stress_start: str | None) -> pd.DataFrame:
    """All-segment backtest metrics by horizon and sample (all / pre-stress / stress window)."""
    bt = settings.section("backtest")
    b = baseline.run_baseline(panel, horizons=bt["horizons"], settings=settings)
    v = backtest.attach_realized(b["baseline_forecasts"], panel)
    kw = dict(lower_q=float(settings.section("baseline")["lower_q"]), coverage_target=float(bt["coverage_target"]),
              escalate_below=float(bt["coverage_escalate_below"]), escalate_above=float(bt["coverage_escalate_above"]))
    parts = [backtest.metrics(v, **kw).assign(sample="all")]
    if stress_start:
        parts.append(backtest.metrics(v[v["target_date"] < stress_start], **kw).assign(sample="pre-stress"))
        parts.append(backtest.metrics(v[v["target_date"] >= stress_start], **kw).assign(sample="stress window"))
    m = pd.concat(parts, ignore_index=True)
    return m[m["segment"] == "ALL"].reset_index(drop=True)


def band_width(panel: pd.DataFrame, settings: A.Settings, stress_start: str | None) -> pd.DataFrame:
    """Median relative band width (upper - lower) / point by horizon, pre-stress origins."""
    bt = settings.section("backtest")
    f = baseline.run_baseline(panel, horizons=bt["horizons"], settings=settings)["baseline_forecasts"]
    f = f[f["band"] & (f["origin_date"] < stress_start if stress_start else True)]
    f = f.assign(rel_width=(f["upper"] - f["lower"]) / f["point"])
    return f.groupby("horizon", as_index=False)["rel_width"].median()


def choose_inflation(panel: pd.DataFrame, settings: A.Settings, stress_start: str | None, grid: Iterable[float] | None = None,
                     target: float | None = None) -> tuple[float, pd.DataFrame]:
    """Smallest multiplier whose pre-stress coverage >= target at every horizon; returns (m, grid results).

    Example: grid 1.00, 1.05, ... If pre-stress coverage at the worst horizon
    is 86% at 1.00, 89% at 1.20 and 90.4% at 1.25, the answer is 1.25 and the
    search stops there. The default target is ``backtest.coverage_target`` (90%).
    """
    tgt = float(target if target is not None else settings.section("backtest")["coverage_target"])
    grid = list(grid) if grid is not None else [round(x, 2) for x in np.arange(1.0, 2.51, 0.05)]
    rows = []
    chosen = None
    for m in grid:
        res = backtest_metrics(panel, with_baseline(settings, band_inflation=m), stress_start)
        pre = res[res["sample"] == "pre-stress"] if stress_start else res[res["sample"] == "all"]
        ok = bool((pre["coverage"] >= tgt).all())
        rows.append({"band_inflation": m, "min_pre_stress_coverage": float(pre["coverage"].min()), "max_pre_stress_coverage": float(pre["coverage"].max()),
                     "meets_target_all_horizons": ok})
        if ok:
            chosen = m
            break
    if chosen is None:
        raise ValueError(f"no multiplier in the grid reaches pre-stress coverage {tgt:.0%} at every horizon")
    return chosen, pd.DataFrame(rows)


def comparison(panel: pd.DataFrame, settings: A.Settings, stress_start: str | None) -> pd.DataFrame:
    """Before (m = 1, the step-3 parameterization) / after (configured m) backtest results side by side."""
    m_after = float(settings.section("baseline").get("band_inflation", 1.0))
    before = backtest_metrics(panel, with_baseline(settings, band_inflation=1.0), stress_start).assign(parameterization="before (m=1.00)", band_inflation=1.0)
    after = backtest_metrics(panel, settings, stress_start).assign(parameterization=f"after (m={m_after:.2f})", band_inflation=m_after)
    wb = band_width(panel, with_baseline(settings, band_inflation=1.0), stress_start).assign(band_inflation=1.0)
    wa = band_width(panel, settings, stress_start).assign(band_inflation=m_after)
    out = pd.concat([before, after], ignore_index=True).merge(pd.concat([wb, wa]), on=["horizon", "band_inflation"], how="left")
    out = out.rename(columns={"rel_width": "median_rel_band_width_pre_stress"})
    cols = ["parameterization", "band_inflation", "sample", "horizon", "n_banded", "coverage", "coverage_target", "exceed_below_lower", "exceed_rate",
            "kupiec_lr", "kupiec_pvalue", "kupiec_reject_5pct", "mape", "bias", "median_rel_band_width_pre_stress"]
    return out[cols]


def record_band_change(audit, forecast_yaml, previous_content: bytes, comparison_table: pd.DataFrame | None = None,
                       actor: str | None = None, actor_role: str | None = None) -> dict:
    """Write the ASSUMPTION_CHANGE audit record of the band widening (interim compensating control IC-01).

    ``previous_content`` is the step-3 ``forecast.yaml`` (band_inflation 1.0 implicit). The record carries the
    unified diff, both hashes and blobs (so later :meth:`AuditLog.register_file` calls see the new content as
    registered), the label :data:`INTERIM_CONTROL_LABEL`, and the before / after pre-stress coverage.

    Vocabulary: a hash is a short fingerprint of a file's contents (any change
    to the file changes it); a blob is a stored copy of the file's bytes; a
    unified diff lists the lines removed (-) and added (+).
    """
    # Imported here (only needed in this function) to keep the module's import light.
    import difflib
    from pathlib import Path

    from ..controls.audit import sha256_text

    p = Path(forecast_yaml)
    new = p.read_bytes()
    b = A.load_settings(p).section("baseline")
    diff = "\n".join(difflib.unified_diff(previous_content.decode().splitlines(), new.decode().splitlines(),
                                          fromfile="forecast.yaml@step3", tofile="forecast.yaml@step4", lineterm=""))
    cov = None
    if comparison_table is not None and not comparison_table.empty:
        pre = comparison_table[comparison_table["sample"] == "pre-stress"]
        cov = [{"parameterization": r.parameterization, "horizon": int(r.horizon), "coverage": round(float(r.coverage), 4),
                "kupiec_pvalue": round(float(r.kupiec_pvalue), 4), "exceed_rate": round(float(r.exceed_rate), 4)} for r in pre.itertuples()]
    version = b.get("band_parameterization_version", "BL-2026.12-v2-conservative")
    return audit.append(
        "ASSUMPTION_CHANGE", f"deposit_baseline band widening: band_inflation 1.00 -> {b.get('band_inflation')} ({version}) - {INTERIM_CONTROL_LABEL}"[:500],
        assumptions_version=version, actor=actor, actor_role=actor_role,
        justification=f"{INTERIM_CONTROL_LABEL}. Step-3 validation: pre-stress 5-95% band coverage 84-88% vs 90% target, Kupiec rejects (ISS-04).",
        details={"path": str(p.resolve()), "kind": "forecast_settings", "sha256": sha256_text(new), "previous_sha256": sha256_text(previous_content),
                 "blob": audit.put_blob(new), "previous_blob": audit.put_blob(previous_content), "version": version, "previous_version": "step-3 (band_inflation 1.0)",
                 "diff": diff, "reason": INTERIM_CONTROL_LABEL, "control_id": "IC-01", "issue_id": "ISS-04", "inventory_id": "MI-06", "decision_id": "D-104",
                 "parameters": {"band_inflation": b.get("band_inflation"), "extreme_q": b.get("extreme_q"), "lower_q": b.get("lower_q"), "upper_q": b.get("upper_q")},
                 "coverage_before_after_pre_stress": cov, "pending": "empirical backtesting against actual deposit outflow data"})


def record_owner_change(audit, forecast_yaml, owner: str, owner_role: str = "1LoD") -> dict | None:
    """Write, once, the owner's own ASSUMPTION_CHANGE record for the IC-01 band widening (first line only).

    Why: the owner chose (Decision D-177) to log the band widening in his own name as
    the first-line owner, and to leave the second-line sign-off open until an
    independent reviewer is named (finding FND-01). The record is not marked
    synthetic, but it says the data are synthetic and the identity is self-declared
    (issue ISS-06: there is no sign-in or entitlement system in this prototype).
    Inputs: the audit log, the path of config/forecast.yaml (its hash is recorded),
    the owner's name and role. Output: the record written, or None when an IC-01
    change record is already in the log, so a second run writes nothing.
    Example: ``record_owner_change(audit, "config/forecast.yaml", "Felix Echavarria")``.
    """
    from pathlib import Path

    from ..controls.audit import sha256_text

    if any(r["event_type"] == "ASSUMPTION_CHANGE" and (r.get("details") or {}).get("control_id") == "IC-01" for r in audit.records()):
        return None
    p = Path(forecast_yaml)
    content = p.read_bytes()
    b = A.load_settings(p).section("baseline")
    version = b.get("band_parameterization_version", "BL-2026.12-v2-conservative")
    # No "path" key: this record must not stand in for the file registration that register_file keeps.
    return audit.append(
        "ASSUMPTION_CHANGE", f"deposit_baseline band widening approved by the owner (first line): band_inflation 1.00 -> {b.get('band_inflation')} ({version}) - "
                             f"{INTERIM_CONTROL_LABEL}"[:500],
        assumptions_version=version, actor=owner, actor_role=owner_role,
        justification=f"{INTERIM_CONTROL_LABEL}. Approved by the owner on synthetic data; second-line sign-off pending until an independent reviewer is named (FND-01).",
        details={"kind": "forecast_settings", "sha256": sha256_text(content), "version": version, "reason": INTERIM_CONTROL_LABEL,
                 "control_id": "IC-01", "issue_id": "ISS-04", "inventory_id": "MI-06", "decision_id": "D-177",
                 "parameters": {"band_inflation": b.get("band_inflation")}, "approved_by_owner": True, "second_line_sign_off": "pending (FND-01)",
                 "synthetic": False, "data_note": "the data are synthetic; the identity is self-declared (ISS-06)"})
