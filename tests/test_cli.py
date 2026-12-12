"""CLI smoke test: generate -> validate -> coverage on a tiny history.

Why it matters to a reviewer:
    A quick end-to-end check that the basic commands run and that errors are
    reported with exit code 2 rather than a crash.
"""

from __future__ import annotations

from liquidity_ews import cli
from conftest import CONFIG


def test_cli_roundtrip(tmp_path, capsys) -> None:
    """Proves that generate, validate and coverage run end to end on a 4-day history."""
    out = tmp_path / "data"
    assert cli.main(["generate", "--config", str(CONFIG), "--days", "4", "--stress-days", "2", "--out", str(out), "--quiet"]) == 0
    assert "generated 4 snapshots" in capsys.readouterr().out
    assert cli.main(["validate", "--config", str(CONFIG), "--data", str(out), "--all"]) == 0
    assert "0 errors" in capsys.readouterr().out
    assert cli.main(["coverage", "--config", str(CONFIG), "--data", str(out), "--out-dir", str(tmp_path / "rep")]) == 0
    text = capsys.readouterr().out
    assert "LCR:" in text and "NSFR:" in text and "STWF:" in text and "Rough ratios" in text
    assert (tmp_path / "rep" / "coverage.csv").exists()


def test_cli_errors(tmp_path, capsys) -> None:
    """Proves that pointing a command at a missing data folder gives exit code 2 and an error message."""
    assert cli.main(["validate", "--config", str(CONFIG), "--data", str(tmp_path / "nothing")]) == 2
    assert "error:" in capsys.readouterr().err
