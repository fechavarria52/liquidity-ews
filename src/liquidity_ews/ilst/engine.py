"""Run one ILST scenario: the daily cash-flow waterfall, the survival horizon, and the PRE / POST management-action layers.

Plain-English summary:
    For a scenario (idiosyncratic, market-wide or combined) this module adds
    up, day by day for a year, the contractual flows, each behavioural shock
    and (POST only) management actions, then lets the funding step sell HQLA
    (and in POST, use repo, FHLB, asset sales) to cover any shortfall. The
    first day the position stays negative is the "wall"; the survival
    horizon is the number of days before it.

    What goes in: ILST inputs (inputs.py), the configuration (schema.py), the
    scenario id, the layer and an optional shock multiplier (used by the
    reverse stress). What comes out: a ``ScenarioRun`` with daily
    cumulative arrays and methods for the daily table, the waterfall at each
    horizon and a summary.

Regulatory basis:
    12 CFR 252.35(a) (BHC) / 252.157 (IHC) internal liquidity stress test,
    scenarios of 252.35(a)(3), horizons overnight / 30 days / 90 days / 1 year
    (``config/ilst/settings.yaml``). Decisions D-81 (record ownership), D-83
    (funding), D-87 (open deposits on day 0), D-88 (management actions as a
    separate layer, reported PRE and POST, never blended).

How it fits:
    Called by ilst/run.py, buffer.py and reverse.py.

Steps, for one scenario and one layer:

1. contractual flows of the baseline ladder (unchanged, :mod:`.inputs`);
2. each behavioural shock module's adjustment (:mod:`.modules`), in registry order;
3. POST layer only: non-funding management actions (e.g. curtailment of
   re-lending), each its own line;
4. counterbalancing capacity (:mod:`.funding`): PRE = HQLA monetisation only;
   POST = HQLA monetisation plus funding actions (repo, FHLB / discount window,
   asset sales), in priority order;
5. closing position = opening liquidity + cumulative of 1-4.

PRE and POST are separate :class:`ScenarioRun` objects; a POST run repeats the
PRE lines 1-2 unchanged and adds its own lines, so nothing is blended.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from .funding import Channel, FundingResult, fund
from .inputs import NDAYS, IlstInputs
from .modules import MODULES, ShockModule
from .schema import IlstConfig

# The two layers: PRE = before management actions (HQLA monetisation only), POST = with actions.
PRE, POST = "PRE", "POST"


# Reading tip: ``@dataclass`` is a decorator (a line starting with @ that adds
# behaviour) making the class a dataclass (a simple named container for related
# fields). ``np.ndarray`` is a numpy array: here one number per day 0..365.
@dataclass
class ScenarioRun:
    """One scenario in one layer: cumulative contractual, per-module and per-action arrays, funding result, horizons."""

    scenario_id: str
    layer: str
    multiplier: float
    cash0: float
    contractual: np.ndarray  # cumulative signed
    modules: dict[str, np.ndarray]  # cumulative signed per module
    actions_fixed: dict[str, np.ndarray]  # cumulative signed per non-funding action (POST only)
    funding: FundingResult
    horizons: dict[str, int]
    detail: pd.DataFrame | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def stressed_cum(self) -> np.ndarray:
        """Cumulative stressed net cash flow before monetisation (contractual + modules + non-funding actions)."""
        out = self.contractual.copy()
        for v in self.modules.values():
            out = out + v
        for v in self.actions_fixed.values():
            out = out + v
        return out

    # Reading tip: ``@property`` lets a method be read like a field (``run.wall_day``, no brackets).
    @property
    def wall_day(self) -> int | None:
        """First day the position stays negative after all funding, or None if it never does."""
        return self.funding.wall_day

    @property
    def survival(self) -> str:
        """Survival horizon as text, e.g. "36" or ">365"."""
        return self.funding.survival_label

    def daily(self) -> pd.DataFrame:
        """Daily cumulative waterfall, day 0..365 (all amounts USD mn, cumulative through the day except *_daily)."""
        d = pd.DataFrame({"day": np.arange(NDAYS)})
        d.insert(0, "layer", self.layer)
        d.insert(0, "scenario", self.scenario_id)
        d["opening_liquidity"] = self.cash0
        d["contractual_cum"] = self.contractual
        for k, v in self.modules.items():
            d[f"{k}_cum"] = v
        for k, v in self.actions_fixed.items():
            d[f"action_{k}_cum"] = v
        d["stressed_net_cum"] = self.stressed_cum
        d["stressed_net_daily"] = np.diff(np.concatenate([[0.0], self.stressed_cum]))
        for c in self.funding.proceeds.columns:
            d[f"{c}_cum"] = self.funding.proceeds[c].cumsum().to_numpy()
        d["monetisation_cum"] = self.funding.proceeds.sum(axis=1).cumsum().to_numpy()
        d["closing_position"] = self.funding.closing
        d["position_before_monetisation"] = self.cash0 + self.stressed_cum
        return d

    def waterfall(self) -> pd.DataFrame:
        """Waterfall at each planning horizon: opening -> contractual -> each shock -> [actions] -> monetisation -> closing."""
        rows = []
        dl = self.daily()
        usage = self.funding.usage.set_index("channel")
        for hname, h in self.horizons.items():
            r = dl.iloc[h]
            seq = [("opening_liquidity", "opening liquidity (unrestricted reserves)", "stock", self.cash0),
                   ("contractual", "contractual maturities (no behaviour)", "contractual", r["contractual_cum"])]
            seq += [(k, f"behavioural shock: {k}", "behavioural", r[f"{k}_cum"]) for k in self.modules]
            seq += [(f"action:{k}", f"management action: {k}", "management_action", r[f"action_{k}_cum"]) for k in self.actions_fixed]
            for c in self.funding.proceeds.columns:
                lay = usage.loc[c, "layer"]
                seq.append((f"{'monetisation' if lay == 'monetisation' else 'action'}:{c}", f"{'HQLA monetisation' if lay == 'monetisation' else 'management action'}: {c}",
                            "monetisation" if lay == "monetisation" else "management_action", r[f"{c}_cum"]))
            seq.append(("closing_position", "closing liquidity position", "result", r["closing_position"]))
            for i, (k, lab, typ, v) in enumerate(seq):
                rows.append({"scenario": self.scenario_id, "layer": self.layer, "horizon": hname, "through_day": h, "order": i, "line": k,
                             "description": lab, "line_type": typ, "amount_usd": float(v)})
        return pd.DataFrame(rows)

    def summary(self) -> dict[str, Any]:
        """Headline numbers: survival, wall day, and per horizon the net stressed outflow, closing position and amount monetised."""
        sc = self.stressed_cum
        out: dict[str, Any] = {"scenario": self.scenario_id, "layer": self.layer, "multiplier": self.multiplier, "opening_liquidity": self.cash0,
                               "survival_horizon": self.survival, "wall_day": self.wall_day}
        for hname, h in self.horizons.items():
            out[f"net_stressed_outflow_{hname}"] = float(-sc[h])
            out[f"closing_{hname}"] = float(self.funding.closing[h])
            out[f"monetised_{hname}"] = float(self.funding.proceeds.iloc[: h + 1].to_numpy().sum())
        out["peak_need_30d"] = float(max(0.0, -sc[:31].min()))
        return out


def _scenario_actions(cfg: IlstConfig, scenario_id: str) -> list[dict[str, Any]]:
    """Enabled management actions (``config/ilst/actions.yaml``) that apply to this scenario."""
    return [a for a in cfg.actions.data["actions"] if a["enabled"] and ("ALL" in a["scenarios"] or scenario_id in a["scenarios"])]


def build_modules(inputs: IlstInputs, scenario: dict[str, Any]) -> list[ShockModule]:
    """Create the behavioural shock modules the scenario configures, in registry order (modules.MODULES)."""
    return [MODULES[name](scenario["modules"][name], inputs, scenario) for name in MODULES if name in scenario["modules"]]


def channels(inputs: IlstInputs, cfg: IlstConfig, scenario: dict[str, Any], layer: str) -> tuple[list[Channel], dict[str, float]]:
    """Funding channels and the pools they draw on, for one scenario and layer.

    PRE: one sale channel per HQLA asset class, with the scenario's haircut,
    daily cap and settlement lag. POST: the same sales, ranked after the
    actions (``hqla_sale_priority_post_action``), plus repo, secured
    borrowing (FHLB / discount window capacity) and non-HQLA sales from
    ``config/ilst/actions.yaml``. All parameters are illustrative (Decision D-80).
    """
    st = cfg.settings.data
    classes = list(st["asset_classes"])
    mon = scenario["hqla_monetisation"]["classes"]
    pools = {f"HQLA:{c}": float(inputs.inventory.loc[inputs.inventory["asset_class"] == c, "mv_usd"].sum()) for c in classes}
    base = 0 if layer == PRE else int(st["hqla_sale_priority_post_action"])
    ch = [Channel(f"sell_{c}", "monetisation", f"HQLA:{c}", base + i / 100.0, float(mon[c]["haircut"]), float(mon[c]["daily_cap_mv"]),
                  0 + int(mon[c]["settlement_lag_days"])) for i, c in enumerate(classes)]
    if layer == POST:
        for a in _scenario_actions(cfg, scenario["scenario_id"]):
            lag = int(a.get("settlement_lag_days", 0))
            if a["type"] == "repo_hqla":
                for i, c in enumerate(a["classes"]):
                    ch.append(Channel(f"{a['id']}:{c}", "action", f"HQLA:{c}", a["priority"] + i / 100.0, float(a["haircut"]), float(a["daily_cap"]), int(a["start_day"]) + lag))
            elif a["type"] == "secured_borrowing":
                pid = f"CAP:{a['id']}"
                pools[pid] = float(a["availability_share"]) * inputs.capacity.get(a["source"], 0.0)
                if "amount_cap" in a:
                    pools[pid] = min(pools[pid], float(a["amount_cap"]))
                ch.append(Channel(a["id"], "action", pid, a["priority"], 0.0, float(a["daily_cap"]), int(a["start_day"]) + lag))
            elif a["type"] == "asset_sale":
                pid = f"NONHQLA:{a['id']}"
                pools[pid] = min(inputs.non_hqla_mv, float(a.get("amount_cap", np.inf)))
                ch.append(Channel(a["id"], "action", pid, a["priority"], float(a["haircut"]), float(a["daily_cap"]), int(a["start_day"]) + lag))
    return ch, pools


def run_scenario(inputs: IlstInputs, cfg: IlstConfig, scenario_id: str, layer: str = PRE, multiplier: float = 1.0,
                 detail: bool = False, scenario_data: dict[str, Any] | None = None) -> ScenarioRun:
    """Run one scenario in one layer (``PRE`` or ``POST`` management actions).

    ``multiplier`` scales the behavioural shocks (1.0 = as configured; used by
    the reverse stress). ``detail=True`` also returns per-record amounts at
    each horizon (for lineage).
    """
    if layer not in (PRE, POST):
        raise ValueError(f"layer must be PRE or POST, got {layer!r}")
    scen = scenario_data if scenario_data is not None else cfg.scenario(scenario_id).data
    hz = {k: int(v) for k, v in cfg.settings.data["horizons"].items()}
    hlist = tuple(sorted(set(hz.values())))
    # Step 1: contractual flows, cumulative by day (unchanged in every scenario).
    contractual = np.cumsum(inputs.contractual_daily())
    # Step 2: each behavioural shock module's adjustment, cumulative by day.
    mods: dict[str, np.ndarray] = {}
    details = []
    built = build_modules(inputs, scen)
    for m in built:
        out = m.run(multiplier, hlist if detail else ())
        mods[m.name] = out.cumulative
        if detail and out.detail is not None and not out.detail.empty:
            details.append(out.detail)
    # Step 3 (POST only): non-funding actions, e.g. curtailing re-lending, measured as POST minus PRE inflows.
    fixed: dict[str, np.ndarray] = {}
    if layer == POST:
        inflow = next((m for m in built if m.name == "inflow_rollover"), None)
        for a in _scenario_actions(cfg, scenario_id):
            if a["type"] == "curtail_relending" and inflow is not None:
                base = mods["inflow_rollover"]
                post = inflow.run(multiplier, (), {"curtail": [a]})
                fixed[a["id"]] = post.cumulative - base
    # Step 4: stressed path, then counterbalancing capacity (funding.fund) gives the closing position and the wall.
    stressed = contractual + sum(mods.values()) + (sum(fixed.values()) if fixed else 0.0)
    ch, pools = channels(inputs, cfg, scen, layer)
    fr = fund(inputs.cash0, stressed, ch, pools)
    # Step 5 (optional): per-record detail for lineage.
    det = None
    if detail:
        p = inputs.pieces
        cd = p.assign(module="contractual", segment=p["owner"])
        rows = cd[["module", "table", "record_id", "product", "segment"]].drop_duplicates(["table", "record_id"]).copy()
        for h in hlist:
            s = cd[cd["day"] <= h].groupby(["table", "record_id"])["signed_usd"].sum()
            rows[f"cum_{h}"] = [float(s.get((t, r), 0.0)) for t, r in zip(rows["table"], rows["record_id"])]
        det = pd.concat([rows, *details], ignore_index=True)
        det.insert(0, "layer", layer)
        det.insert(0, "scenario", scenario_id)
    return ScenarioRun(scenario_id, layer, multiplier, inputs.cash0, contractual, mods, fixed, fr, hz, det,
                       meta={"scenario_name": scen["name"], "regulation_ref": scen["regulation_ref"]})
