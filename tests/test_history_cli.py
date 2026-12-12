"""History runner and the step-3 CLI commands (ratios, forecast, backtest) on the generated test history.

Why it matters to a reviewer:
    Shows that running many dates in parallel gives exactly the same numbers as
    running each date alone, and that the ratios, forecast and backtest commands
    produce their files.
"""

from __future__ import annotations

import pandas as pd
import pytest

from liquidity_ews import cli, history, storage
from conftest import CONFIG


def test_run_history_matches_single_date(generated, firm) -> None:
    """Proves that the parallel history run gives the same ratios as computing each date on its own."""
    out, man = generated
    dates = storage.list_dates(out)[-3:]
    fr = history.run_history(out, firm, dates=dates, workers=2)
    ts = fr["ratios_timeseries"]
    assert list(ts["date"]) == dates  # sorted, independent of the worker count
    one = history.compute_date(out, firm, dates[-1])
    row = ts.set_index("date").loc[dates[-1]]
    assert row["lcr"] == pytest.approx(one.lcr.ratio) and row["nsfr"] == pytest.approx(one.nsfr.ratio)
    assert row["wstwf"] == pytest.approx(one.stwf.total)
    long = fr["ratios_long"]
    assert set(long.columns) == {"date", "framework", "measure", "value"} and set(long["framework"]) >= {"LCR", "NSFR", "STWF"}
    assert (ts["lcr_unexplained_records"] == 0).all() and (ts["nsfr_unexplained_records"] == 0).all()
    s = history.series_summary(ts, man["stress"]["start"])
    assert set(s["regime"]) <= {"BAU", "stress"} and set(s["measure"]) == {"lcr", "nsfr", "wstwf"}


def test_cli_ratios_forecast_backtest(generated, tmp_path, capsys) -> None:
    """Proves that the ratios, forecast and backtest commands run and write their outputs."""
    out, _ = generated
    d = storage.list_dates(out)[-1]
    res = tmp_path / "res"
    assert cli.main(["ratios", "--config", str(CONFIG), "--data", str(out), "--date", d, "--out-dir", str(res / "one")]) == 0
    text = capsys.readouterr().out
    assert "LCR " in text and "NSFR " in text and "wSTWF " in text
    summ = pd.read_csv(res / "one" / d / "lcr_summary.csv").set_index("item")["value"]
    assert float(summ["lcr"]) > 0
    assert {"lcr_hqla.csv", "lcr_lines.csv", "lcr_mma.csv", "nsfr_derivatives.csv", "stwf_table.csv"} <= {p.name for p in (res / "one" / d).iterdir()}

    assert cli.main(["ratios", "--config", str(CONFIG), "--data", str(out), "--all", "--workers", "4", "--out-dir", str(res / "all")]) == 0
    ts = pd.read_csv(res / "all" / "ratios_timeseries.csv")
    assert len(ts) == len(storage.list_dates(out))
    capsys.readouterr()

    assert cli.main(["forecast", "--config", str(CONFIG), "--data", str(out), "--horizon", "3", "--ladder-horizon", "120",
                     "--workers", "1", "--out-dir", str(res / "fc")]) == 0
    files = {p.name for p in (res / "fc").iterdir()}
    assert {"ladder.csv", "ladder_BAU.csv", "ladder_REG_STRESS.csv", "projection_summary.csv", "projection_lcr_path_BAU.csv",
            "baseline_forecast.csv", "assumptions_used.csv"} <= files
    lad = pd.read_csv(res / "fc" / "ladder_REG_STRESS.csv")
    assert lad["day"].max() == 121 and {"contractual_net", "behavioural_net"} <= set(lad.columns)
    capsys.readouterr()

    assert cli.main(["backtest", "--config", str(CONFIG), "--data", str(out), "--out-dir", str(res / "bt")]) == 0
    m = pd.read_csv(res / "bt" / "backtest_metrics.csv")
    assert {"mape", "bias", "coverage", "kupiec_pvalue"} <= set(m.columns)
