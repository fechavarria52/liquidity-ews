"""History runner: LCR / NSFR / wSTWF for one or many snapshot dates -> tidy time series.

Plain-English summary:
    Runs the three regulatory engines (LCR, NSFR, wSTWF) for every requested date
    and stacks the results into time series tables. Optionally it also runs the
    independent reconciliation for each date. It adds no calculation of its own
    except the rolling average of wSTWF (weighted short-term wholesale funding)
    taken from stwf.py.

How it fits:
    Used by the ``ratios --all`` CLI command, the EWS stability checks, the
    validation and the workbook. :func:`firm_for_date` is used everywhere a firm
    configuration must be dated.

Details:

One rule evaluation per date is shared by the three engines. Dates are
independent, so the runner fans out over processes (``workers``); results are
sorted by date, so output does not depend on the worker count.

Outputs (under ``data/results/`` by default):

* ``ratios_timeseries.csv`` - one row per date: headline LCR / NSFR / wSTWF
  numbers (wide, one column per measure);
* ``ratios_long.csv`` - tidy long form (date, framework, measure, value);
* ``lcr_categories.csv`` - outflows / inflows by §249.32 / §249.33 paragraph per date;
* ``findings.csv`` - every engine finding per date (severity, code, cite, amount).
"""

from __future__ import annotations

import datetime as dt
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import pandas as pd

from . import lcr, nsfr, nsfr_flags, rules, storage, stwf
from .config import FirmConfig


# Reading tip: ``@dataclass`` is a decorator (a line starting with @ that adds
# behavior to what follows); it makes a dataclass (a simple named container for
# related fields).
@dataclass
class DateResult:
    """The three engine results for one date."""
    date: str
    lcr: lcr.LcrResult
    nsfr: nsfr.NsfrResult
    stwf: stwf.StwfResult


def firm_for_date(firm: FirmConfig, date: str | dt.date) -> FirmConfig:
    """The firm configuration with ``as_of_date`` set to ``date`` (everything else unchanged)."""
    import dataclasses

    d = date if isinstance(date, dt.date) else dt.date.fromisoformat(str(date))
    return dataclasses.replace(firm, as_of_date=d)


def compute_date(data_dir: Path, firm: FirmConfig, date: str, lcr_options: lcr.LcrOptions = lcr.LcrOptions(), nsfr_options: nsfr.NsfrOptions = nsfr.NsfrOptions()) -> DateResult:
    """Read one snapshot, evaluate the mapping rules once, and run LCR, NSFR and wSTWF on the shared result.

    The NSFR also gets the date's front office (:func:`liquidity_ews.nsfr_flags.load`),
    for the two bank-internal flags of Decisions D-171 and D-172; the LCR and
    wSTWF do not use it.
    """
    snap = storage.read_snapshot(Path(data_dir), date)
    f = firm_for_date(firm, date)
    ev = rules.evaluate(snap, rules.RuleContext.from_config(f), supplementary=True)
    fo = nsfr_flags.load(Path(data_dir), date)
    return DateResult(date, lcr.compute_lcr(snap, f, ev, lcr_options, as_of=date), nsfr.compute_nsfr(snap, f, ev, nsfr_options, as_of=date, front_office=fo),
                      stwf.compute_stwf(snap, f, ev, as_of=date))


def _summarize(data_dir: str, firm: FirmConfig, date: str, reconcile: bool = False) -> tuple:
    """Worker for one date: the headline row, the LCR by-paragraph table and all findings (plus reconciliation if asked).

    Reading tip: ``{... for k, v in ... if ...}`` is a dict comprehension, a compact
    loop that builds a dict; here it prefixes each LCR measure with "lcr_".
    """
    r = compute_date(Path(data_dir), firm, date)
    row: dict[str, object] = {"date": date}
    row.update({f"lcr_{k}" if not k.startswith("lcr") else k: v for k, v in r.lcr.summary().items() if k != "as_of"})
    row.update({f"nsfr_{k}" if not k.startswith("nsfr") else k: v for k, v in r.nsfr.summary().items() if k != "as_of"})
    row.update({k: v for k, v in r.stwf.summary().items() if k != "as_of"})
    cat = r.lcr.by_category().assign(date=date)
    fnd = pd.concat([
        pd.DataFrame([f.to_dict() for f in r.lcr.findings]).assign(framework="LCR"),
        pd.DataFrame([f.to_dict() for f in r.nsfr.findings]).assign(framework="NSFR"),
        pd.DataFrame([f.to_dict() for f in r.stwf.findings]).assign(framework="STWF"),
    ], ignore_index=True).assign(date=date)
    if not reconcile:
        return row, cat, fnd
    from .controls import reconciliation

    rc = reconciliation.reconcile_date(Path(data_dir), firm, date, r)
    fails = rc.checks[rc.checks["status"] == "FAIL"] if not rc.checks.empty else rc.checks
    return row, cat, fnd, rc.summary(), fails


def run_history(data_dir: Path, firm: FirmConfig, dates: Sequence[str] | None = None, workers: int | None = None,
                reconcile: bool = False) -> dict[str, pd.DataFrame]:
    """Compute all ``dates`` (default: every snapshot). Returns the output frames (not yet written).

    With ``reconcile=True`` every date is also reconciled (:mod:`liquidity_ews.controls.reconciliation`) in the
    same worker: extra frames ``reconciliation_summary`` (one row per date) and ``reconciliation_failures``.

    Results are sorted by date, so the output is the same whatever the number of
    parallel workers.
    """
    # Step 1: decide the dates and run them, in parallel processes when allowed.
    dates = list(dates) if dates is not None else storage.list_dates(Path(data_dir))
    if not dates:
        raise ValueError(f"no snapshots under {data_dir}")
    workers = workers if workers is not None else min(len(dates), os.cpu_count() or 1)
    if workers <= 1 or len(dates) == 1:
        out = [_summarize(str(data_dir), firm, d, reconcile) for d in dates]
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            out = list(ex.map(_summarize, [str(data_dir)] * len(dates), [firm] * len(dates), dates, [reconcile] * len(dates),
                              chunksize=max(1, len(dates) // (workers * 4))))
    # Step 2: build the wide time series and add the rolling average wSTWF
    # (stwf.rolling_average), which drives the firm category tests.
    ts = pd.DataFrame([o[0] for o in out]).sort_values("date").reset_index(drop=True)
    avg = stwf.rolling_average(ts.set_index("date")["wstwf"])
    ts["avg_wstwf_estimate"] = avg["avg_wstwf_estimate"].to_numpy()
    ts["avg_wstwf_quarters"] = avg["quarters_used"].to_numpy()
    # Step 3: the long form (date, framework, measure, value) and the other tables.
    num = [c for c in ts.columns if c != "date" and pd.api.types.is_numeric_dtype(ts[c])]
    long = ts.melt(id_vars="date", value_vars=num, var_name="measure", value_name="value")
    long["framework"] = long["measure"].map(lambda m: "LCR" if m.startswith("lcr") else "NSFR" if m.startswith("nsfr") else "STWF" if "stwf" in m else "")
    cats = pd.concat([o[1] for o in out], ignore_index=True)
    fnd = pd.concat([o[2] for o in out], ignore_index=True)
    res = {"ratios_timeseries": ts, "ratios_long": long[["date", "framework", "measure", "value"]], "lcr_categories": cats, "findings": fnd}
    if reconcile:
        summ = pd.DataFrame([{k: v for k, v in o[3].items() if k != "by_level"} | {"by_level": "; ".join(f"{k}: {v}" for k, v in o[3]["by_level"].items())} for o in out])
        res["reconciliation_summary"] = summ.sort_values("date").reset_index(drop=True)
        fl = [o[4] for o in out if not o[4].empty]
        res["reconciliation_failures"] = pd.concat(fl, ignore_index=True) if fl else pd.DataFrame(columns=["date", "framework", "level", "key", "measure", "unit", "engine_value", "independent_value", "variance_usd", "status"])
    return res


def write_history(frames: dict[str, pd.DataFrame], out_dir: Path) -> list[Path]:
    """Write each output table as ``<name>.csv`` in ``out_dir``; return the file paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, df in frames.items():
        p = out_dir / f"{name}.csv"
        df.to_csv(p, index=False)
        paths.append(p)
    return paths


def series_summary(ts: pd.DataFrame, stress_start: str | None = None) -> pd.DataFrame:
    """min / mean / max of LCR and NSFR, split BAU vs stress window (dates >= ``stress_start``).

    BAU means business as usual (the period before the synthetic stress). wSTWF is
    summarized too.
    """
    rows = []
    d = ts.copy()
    d["regime"] = "BAU" if stress_start is None else d["date"].map(lambda x: "stress" if x >= stress_start else "BAU")
    for reg, g in d.groupby("regime"):
        for col in ("lcr", "nsfr", "wstwf"):
            rows.append({"regime": reg, "measure": col, "min": g[col].min(), "mean": g[col].mean(), "max": g[col].max(),
                         "date_of_min": g.loc[g[col].idxmin(), "date"], "n": len(g)})
    return pd.DataFrame(rows)
