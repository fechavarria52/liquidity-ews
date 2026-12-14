"""Hand-built ILST configurations and snapshots (all numbers chosen so expected results follow by arithmetic).

Plain-English summary:
    Builds tiny ILST scenario files, management actions and snapshots for the
    tests, with round numbers so the expected survival day or buffer can be worked
    out by hand.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from helpers import frame

META = {"schema_version": 1, "version": "test-v1", "owner": "test", "approval_status": "test", "illustrative": True}

SETTINGS: dict[str, Any] = {
    "kind": "settings", **META,
    "horizons": {"overnight": 1, "30-day": 30, "90-day": 90, "1-year": 365},
    "survival_target_days": 30,
    "scenario_files": ["s1.yaml"],
    "actions_file": "actions.yaml",
    "asset_classes": {
        "L1_UST": {"level": "L1", "diversification_exempt": True, "collateral_classes": ["A-1-Q"]},
        "L2A": {"level": "L2A", "diversification_exempt": True, "collateral_classes": ["G-1-Q"]},
        "L2B": {"level": "L2B", "diversification_exempt": False, "collateral_classes": ["IG-1-Q"]},
    },
    "buffer": {"need_measure": "day30", "concentration_limit": 0.25, "include_pledged_undrawn_hqla": True,
               "governing_value": "lower_of_discounted_and_monetisable_30d", "exclude_payment_services_collateral": False,
               "payment_services_sub_products": ["Federal Reserve Bank"]},
    "reverse_stress": {"multiplier_max": 20.0, "tolerance": 1e-6, "max_iter": 200},
    "hqla_sale_priority_post_action": 50,
}

ZERO = {30: 0.0}


def scenario(sid: str = "S1", deposit_curve: dict | None = None, wholesale_curve: dict | None = None, notches: int = 0,
             facility_curve: dict | None = None, relend: float = 0.0, haircut: float = 0.0, cap: float = 1e9, lag: int = 0,
             stype: str = "IDIOSYNCRATIC", **ct: Any) -> dict[str, Any]:
    """A minimal ILST scenario dict with chosen deposit and wholesale run-off curves and downgrade notches."""
    trig = {"enabled": True, "downgrade_notches": notches, "downgrade_day": 1, "posting_days": 1, "loss_of_rehypothecation": True,
            "trigger_deposit_runoff": 1.0, "mtm_collateral_share": 0.0, "required_deliverables_share": 0.0}
    trig.update(ct)
    return {
        "kind": "scenario", **META, "scenario_id": sid, "scenario_type": stype, "name": sid, "regulation_ref": "test",
        "modules": {
            "deposit_decay": {"enabled": True, "segments": [{"label": "all", "curve": deposit_curve or ZERO}]},
            "wholesale_rollover": {"enabled": True, "segments": [{"label": "all", "curve": wholesale_curve or ZERO}]},
            "collateral_triggers": trig,
            "facility_drawdown": {"enabled": True, "purchased_lines_draw_after_30d": 0.0, "segments": [{"label": "all", "curve": facility_curve or ZERO}]},
            "inflow_rollover": {"enabled": True, "open_assets_inflow": 0.0, "segments": [{"label": "all", "relend_share": relend}]},
        },
        "hqla_monetisation": {"classes": {c: {"haircut": haircut, "daily_cap_mv": cap, "settlement_lag_days": lag} for c in ("L1_UST", "L2A", "L2B")}},
    }


def actions(*acts: dict[str, Any]) -> dict[str, Any]:
    """A management-actions document holding the given actions."""
    return {"kind": "actions", **META, "actions": list(acts)}


def write_config(tmp: Path, scenarios: list[dict[str, Any]], acts: dict[str, Any] | None = None, **settings: Any) -> Path:
    """Write settings, scenarios and actions as YAML files in ``tmp`` and return the folder."""
    tmp.mkdir(parents=True, exist_ok=True)
    st = copy.deepcopy(SETTINGS)
    st.update(settings)
    st["scenario_files"] = [f"{s['scenario_id']}.yaml" for s in scenarios]
    for s in scenarios:
        (tmp / f"{s['scenario_id']}.yaml").write_text(yaml.safe_dump(s))
    (tmp / "actions.yaml").write_text(yaml.safe_dump(acts or actions()))
    (tmp / "settings.yaml").write_text(yaml.safe_dump(st))
    return tmp / "settings.yaml"


def snapshot(cash: float = 100.0, l1: float = 200.0, deposits: list[dict] | None = None, wholesale: list[dict] | None = None,
             inflows: list[dict] | None = None, oo: list[dict] | None = None, fhlb_capacity: float = 0.0) -> dict[str, pd.DataFrame]:
    """A small snapshot: cash, Level 1 securities, deposits, wholesale funding, inflows and other items as given."""
    ia = [{"product": "I.A.3", "sub_product": "Federal Reserve Bank", "market_value": cash, "lendable_value": cash, "maturity_bucket": "Open",
           "collateral_class": "A-0-Q", "currency": "USD"}]
    if l1:
        ia.append({"product": "I.A.1", "market_value": l1, "lendable_value": l1, "maturity_bucket": ">5 Yr", "collateral_class": "A-1-Q",
                   "treasury_control": "Y", "accounting_designation": "Available-for-Sale", "currency": "USD"})
    if fhlb_capacity:
        ia.append({"product": "I.A.2", "sub_product": "Federal Home Loan Bank", "market_value": fhlb_capacity * 1.5, "lendable_value": fhlb_capacity,
                   "maturity_bucket": ">5 Yr", "collateral_class": "L-1", "currency": "USD"})
    snap = {"I.A": frame("I.A", ia)}
    od = [{"product": "O.D.1", "counterparty": "Retail", "insured": "FDIC", "trigger": "N", "internal": "N", "currency": "USD", **d} for d in (deposits or [])]
    ow = [{"product": "O.W.8", "counterparty": "Investment Company or Advisor", "internal": "N", "currency": "USD", **d} for d in (wholesale or [])]
    iu = [{"product": "I.U.6", "counterparty": "Non-Financial Corporate", "internal": "N", "currency": "USD", **d} for d in (inflows or [])]
    oo_ = [{"internal": "N", "currency": "USD", **d} for d in (oo or [])]
    for t, rows in (("O.D", od), ("O.W", ow), ("I.U", iu), ("O.O", oo_)):
        if rows:
            snap[t] = frame(t, rows)
    return snap
