"""Shared fixtures. Generated data use a SHORT history so the suite stays fast."""

from __future__ import annotations

from pathlib import Path

import pytest

from liquidity_ews import config, storage, synth

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "firm.yaml"

#: Short test history: 40 business days, the last 15 stressed at severity 1.5.
TEST_DAYS, TEST_WINDOW, TEST_SEVERITY = 40, 15, 1.5


@pytest.fixture(scope="session")
def firm() -> config.FirmConfig:
    return config.load_firm_config(CONFIG)


@pytest.fixture(scope="session")
def synth_cfg() -> synth.SynthConfig:
    return synth.SynthConfig(
        seed=20261210, history_business_days=TEST_DAYS, stress_window_business_days=TEST_WINDOW, stress_severity=TEST_SEVERITY
    )


@pytest.fixture(scope="session")
def generated(tmp_path_factory: pytest.TempPathFactory, firm: config.FirmConfig, synth_cfg: synth.SynthConfig) -> tuple[Path, dict]:
    out = tmp_path_factory.mktemp("gen")
    manifest = storage.generate(firm, synth_cfg, out)
    return out, manifest


@pytest.fixture(scope="session")
def ews_history(tmp_path_factory: pytest.TempPathFactory, generated: tuple[Path, dict], firm: config.FirmConfig):
    """EWS over the whole short test history (written to a temp results dir); shared by the step-4 tests."""
    from liquidity_ews.ews import run as R

    data, _ = generated
    res = R.run_ews(data, firm, workers=4)
    out = tmp_path_factory.mktemp("ews")
    R.write(res, out)
    return res, out
