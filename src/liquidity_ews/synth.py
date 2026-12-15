"""Deterministic synthetic FR 2052a data for a fictional ~$300bn Category III bank.

Plain-English summary:
    Makes up a realistic but entirely fictional bank and produces its daily FR
    2052a report for about a year of business days, ending in a stress episode.
    "Deterministic" means the same seed (a starting number for the random number
    generator) always produces byte-identical files, so results can be
    reproduced. Output: one dict of tables per date (written by storage.py).

    All numbers in this file (balances, drifts, volatilities, run-off and
    non-roll rates, reserve target, pool sizes, FX rates) are synthetic-data
    settings chosen to make the test bank behave plausibly. They are not
    supervisory parameters and do not feed any regulatory factor: the engines take
    factors only from the reference CSVs and config files.

How it fits:
    storage.generate() runs :class:`SyntheticBank` and writes the snapshots; the
    seed and stress settings come from the ``synthetic:`` section of
    config/firm.yaml (:func:`load_synth_config`).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews generate --overwrite``

Details:

Everything here is SYNTHETIC. The firm, its counterparties and all balances are
invented; no real institution is represented.

Design (``docs/decisions.md`` D-20 .. D-29):

* A **position book** is simulated day by day over ``history_business_days``
  business days ending at the as-of date. Positions persist and evolve:
  term items roll down the maturity ladder and are rolled (re-issued /
  re-lent) at maturity with a fresh tenor; open-maturity deposits follow a
  random walk with drift, weekday and month-end seasonality and idiosyncratic
  noise; supplemental items follow persistent (AR-type) processes.
* **Cash is explicit.** Every cash event (deposit in/outflow, funding not
  rolled, loan origination, commitment draw, cash VM posted) moves the Federal
  Reserve balance (I.A.3). A treasury rule keeps reserves in a band by buying
  or selling Treasuries in business as usual, and in stress by borrowing
  (FHLB advances, discount window = O.S.6, repo of agency MBS).
* **Encumbrance is derived** from the claims on owned securities (own-asset
  repos, derivative VM/IM, securities lending, collateral swaps): encumbered
  amounts are reported in I.A.7 with the encumbrance type and effective
  maturity, and the I.A.1 holdings are reported net of them. Loans securing
  FHLB / discount-window borrowings carry Encumbrance Type and Effective
  Maturity Bucket on their I.S/I.U rows, and I.A.2 capacity is net of draws.
* A **stress episode** occupies the last ``window_business_days`` business days
  (severity parameter; 0 = none): uninsured and wholesale deposit run-off,
  lower rollover and shorter tenor of wholesale funding, commitment draws,
  higher derivative collateral calls and VM posted, downgrade-trigger amounts,
  and the borrowing/encumbrance response.
* A synthetic ``counterparty_id`` (NOT an FR 2052a field) is carried on
  non-retail records so single-name concentration can be measured (EWI-15).

Amounts are millions of the native currency (USD unless stated).
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import pandas as pd

from . import bizdays, buckets, schema, vocab
from .config import ConfigError, FirmConfig

# Version of the generator, recorded in the manifest so data can be traced to the code that made it.
GENERATOR_VERSION = "2.0.0"

#: Fixed synthetic FX rates (USD per unit) used for the rough ratio checks only.
# Note: Decision D-41 records that these same fixed rates are also used by every
# engine, the ladder and the projection (one dictionary, so a production run would
# change one line), so the comment above is narrower than current use.
FX_RATES_USD: dict[str, float] = {"USD": 1.0, "EUR": 1.08, "GBP": 1.27, "CHF": 1.12, "JPY": 0.0067, "AUD": 0.66, "CAD": 0.73}

#: Products intentionally not generated, with the reason (reported in the manifest and README).
NOT_GENERATED: dict[str, str] = {
    "O.W.5": "Covered Bonds - U.S. BHCs have no covered-bond framework; a ~$300bn U.S. regional would not issue them",
    "O.W.13": "Government Supported Debt - no explicitly government-guaranteed debt (TLGP expired) is outstanding",
    "S.L.6": "Liquidity Coverage Ratio - a reported result; the step-3 LCR engine populates it (no circular input)",
    "S.L.10": "Net Stable Funding Ratio - a reported result; the step-3 NSFR engine populates it",
    "S.I.6": "Subsidiary Liquidity Not Transferrable - Category IV firms only; the default firm is Category III",
}
#: Products generated only in the stress window (absent in business as usual).
STRESS_ONLY: dict[str, str] = {
    "O.S.6": "Exceptional Central Bank Operations - discount-window borrowing appears only in the stress window",
}


class SynthError(RuntimeError):
    """Raised when the generator's internal consistency checks fail."""


# Reading tip: ``@dataclass(frozen=True)`` makes a dataclass (a simple named
# container for related fields) that cannot be changed after creation.
@dataclass(frozen=True)
class SynthConfig:
    """Generator parameters (``synthetic:`` section of the YAML)."""

    seed: int = 20261210
    history_business_days: int = 250
    stress_enabled: bool = True
    stress_severity: float = 1.0
    stress_window_business_days: int = 25
    output_dir: Path = Path("data")

    def __post_init__(self) -> None:
        """Check the settings as soon as the object is created (history >= 2 days, severity 0 to 3, window shorter than history)."""
        if self.history_business_days < 2:
            raise ConfigError("history_business_days must be >= 2")
        if self.stress_severity < 0 or self.stress_severity > 3:
            raise ConfigError("stress severity must be in [0, 3]")
        if self.stress_window_business_days < 1:
            raise ConfigError("stress window must be >= 1 business day")
        if self.stress_enabled and self.stress_window_business_days >= self.history_business_days:
            raise ConfigError("stress window must be shorter than the history")

    @property
    def effective_severity(self) -> float:
        """The stress severity in use: 0 when stress is switched off."""
        return self.stress_severity if self.stress_enabled else 0.0

    # Reading tip: ``@classmethod`` marks a method that builds a new object of the
    # class (here from the YAML section); it is called as ``SynthConfig.from_dict(...)``.
    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> "SynthConfig":
        """Build the settings from the ``synthetic:`` YAML section; unknown keys are refused, not ignored."""
        d = dict(d or {})
        stress = dict(d.pop("stress", {}) or {})
        unknown = set(d) - {"seed", "history_business_days", "output_dir"}
        unknown |= {f"stress.{k}" for k in set(stress) - {"enabled", "severity", "window_business_days"}}
        if unknown:
            raise ConfigError(f"unknown synthetic config keys: {sorted(unknown)}")
        return cls(
            seed=int(d.get("seed", 20261210)),
            history_business_days=int(d.get("history_business_days", 250)),
            stress_enabled=bool(stress.get("enabled", True)),
            stress_severity=float(stress.get("severity", 1.0)),
            stress_window_business_days=int(stress.get("window_business_days", 25)),
            output_dir=Path(d.get("output_dir", "data")),
        )


# ===================================================================== positions
@dataclass
class Pos:
    """One synthetic position. ``amount`` is the primary amount of its table."""

    pid: str
    attrs: dict[str, Any]
    amount: float
    seg: str
    mode: str  # term | open | perpetual | rel
    mat: dt.date | None = None
    rel_days: int = 0
    side: str | None = None  # "A" asset (cash out when it grows), "L" liability (cash in), None: no cash effect
    cv_ratio: float | None = None
    lv_ratio: float | None = None
    ccy2_ratio: float | None = None
    base: float = 0.0
    level: float = 0.0
    tenor: tuple[int, int] = (1, 1)
    cpid: str | None = None
    eff: str | None = None  # effective maturity bucket label (static) or None
    fs_rel: int | None = None  # forward start: residual days of the opening leg
    pledge: str | None = None  # "FHLB" / "DW" pledge-eligible loan pool
    pos_id: int = 0
    trend0: float = 0.0  # amount at origination: anchor of the mean-reverting trend
    k0: int = 0  # business-day index at origination
    smult: float = 1.0  # cumulative stress multiplier (run-off / non-roll), persists after the shock

    # Reading tip: ``@property`` lets ``pos.table`` be read like a field although it
    # is computed (here from the product id, for example "O.D.6" is in table "O.D").
    @property
    def table(self) -> str:
        """The FR 2052a table of this position's product."""
        return vocab.table_of_pid()[self.pid]


@dataclass(frozen=True)
class Seg:
    """Behaviour of a segment of positions."""

    kind: str  # deposit | term | level | commitment | security
    drift: float = 0.0  # daily log drift (deposit) or roll growth (term)
    vol: float = 0.0  # common daily vol
    ivol: float = 0.0  # idiosyncratic daily vol
    season: str = "none"  # retail | corporate | none
    runoff: float = 0.0  # cumulative stress run-off over the window at severity 1 (deposit)
    nonroll: float = 0.0  # stress share not rolled at maturity at severity 1 (term)
    shorten: float = 0.0  # stress tenor shortening at severity 1 (term)
    stress_mult: float = 0.0  # level multiplier slope: level x (1 + stress_mult x intensity)
    draw: float = 0.0  # commitment daily draw rate at full stress intensity


# Behaviour of each synthetic segment. Example: "dep_retail_unins" drifts up
# 0.006% a day in normal times and loses 8% cumulatively over the stress window at
# severity 1. These describe the made-up bank only; the LCR run-off rates applied
# to the same deposits come from reference/lcr_mapping.csv (Appendix VI).
SEGMENTS: dict[str, Seg] = {
    # deposits (O.D) - open balances
    "dep_retail_ins": Seg("deposit", drift=0.00008, vol=0.0012, ivol=0.0006, season="retail", runoff=0.01),
    "dep_retail_unins": Seg("deposit", drift=0.00006, vol=0.0018, ivol=0.0010, season="retail", runoff=0.08),
    "dep_sb": Seg("deposit", drift=0.00005, vol=0.0020, ivol=0.0012, season="retail", runoff=0.06),
    "dep_oper": Seg("deposit", drift=0.00004, vol=0.0030, ivol=0.0060, season="corporate", runoff=0.06),
    "dep_nfc": Seg("deposit", drift=0.00004, vol=0.0040, ivol=0.0080, season="corporate", runoff=0.16),
    "dep_fse": Seg("deposit", drift=0.00002, vol=0.0060, ivol=0.0120, season="corporate", runoff=0.25),
    "dep_public": Seg("deposit", drift=0.00003, vol=0.0030, ivol=0.0040, season="corporate", runoff=0.05),
    "dep_brokered": Seg("deposit", drift=0.00005, vol=0.0020, ivol=0.0010, season="none", runoff=0.06),
    "dep_sweep": Seg("deposit", drift=0.00004, vol=0.0025, ivol=0.0015, season="retail", runoff=0.10),
    "free_credits": Seg("deposit", drift=0.00003, vol=0.0040, ivol=0.0040, season="none", runoff=0.25),
    # term deposits and funding
    "cd_retail": Seg("term", drift=0.00002, vol=0.010, nonroll=0.12, shorten=0.3),
    "cd_brokered": Seg("term", drift=0.00002, vol=0.010, nonroll=0.20, shorten=0.4),
    "wf_cp": Seg("term", vol=0.03, nonroll=0.60, shorten=0.75),
    "wf_interbank": Seg("term", vol=0.05, nonroll=0.50, shorten=0.80),
    "wf_notes": Seg("term", vol=0.03, nonroll=0.50, shorten=0.70),
    "wf_cds": Seg("term", vol=0.03, nonroll=0.50, shorten=0.70),
    "wf_ltd": Seg("term", vol=0.0, nonroll=0.0, shorten=0.0),
    "wf_abs": Seg("term", vol=0.02, nonroll=0.30, shorten=0.50),
    "sec_repo_fse": Seg("term", vol=0.03, nonroll=0.10, shorten=0.60),
    "fhlb": Seg("term", vol=0.0, nonroll=0.0, shorten=0.0),
    "dw": Seg("term", vol=0.0, nonroll=0.0, shorten=0.0),
    # assets
    "loan": Seg("term", drift=0.00004, vol=0.05),
    "loan_short": Seg("term", drift=0.00002, vol=0.05),
    "placement": Seg("term", vol=0.05),
    "rev_repo": Seg("term", vol=0.04),
    "rev_repo_mb": Seg("term", vol=0.04),
    "security": Seg("security", vol=0.0004),
    "reserves": Seg("level"),
    # level-type items (no cash effect unless side is set)
    "lvl": Seg("level", vol=0.01, ivol=0.01),
    "lvl_static": Seg("level", vol=0.002),
    "drv_calls_out": Seg("level", vol=0.08, ivol=0.05, stress_mult=4.0),
    "drv_calls_in": Seg("level", vol=0.08, ivol=0.05, stress_mult=-0.3),
    "drv_payables": Seg("level", vol=0.05, ivol=0.03, stress_mult=2.0),
    "drv_recv": Seg("level", vol=0.05, ivol=0.03, stress_mult=-0.3),
    "drv_values": Seg("level", vol=0.02, ivol=0.02, stress_mult=0.3),
    "vm_posted": Seg("level", vol=0.02, ivol=0.01, stress_mult=0.6),
    "vm_recv": Seg("level", vol=0.02, ivol=0.01, stress_mult=-0.2),
    "downgrade": Seg("level", vol=0.01, stress_mult=1.5),
    "disputes": Seg("level", vol=0.10, ivol=0.05, stress_mult=5.0),
    "wires": Seg("level", vol=0.10, ivol=0.05, stress_mult=0.5),
    "commit_nfc": Seg("commitment", vol=0.002, ivol=0.004, draw=0.004),
    "commit_retail": Seg("commitment", vol=0.001, ivol=0.001, draw=0.002),
    "commit_fin": Seg("commitment", vol=0.003, ivol=0.004, draw=0.012),
    "commit_liq": Seg("commitment", vol=0.003, ivol=0.004, draw=0.015),
}

#: Daily mean-reversion speed of balances towards their (drifting) trend (half-life ~35 business days).
MEAN_REVERSION = 0.02

#: Counterparty-id pools: (prefix, pool size).
CP_POOLS: dict[str, tuple[str, int]] = {
    "Non-Financial Corporate": ("NFC", 600), "Sovereign": ("SOV", 6), "Central Bank": ("CBK", 3), "GSE": ("GSE", 3),
    "PSE": ("PSE", 60), "MDB": ("MDB", 4), "Other Supranational": ("SUP", 3), "Pension Fund": ("PEN", 30), "Bank": ("BNK", 50),
    "Broker-Dealer": ("BRD", 30), "Investment Company or Advisor": ("INV", 80), "Financial Market Utility": ("FMU", 6),
    "Other Supervised Non-Bank Financial Entity": ("OSF", 40), "Debt Issuing SPE": ("SPE", 12), "Non-Regulated Fund": ("NRF", 60),
    "Other": ("OTH", 20), "Municipalities for VRDN Structures": ("MUN", 40),
}
RETAIL_TYPES = ("Retail", "Small Business")


def _business_line(pid: str, attrs: dict[str, Any]) -> str:
    """Business line label of a synthetic record (Treasury, Markets, Consumer Banking or Commercial Banking), chosen by product and counterparty."""
    t = pid.split(".")[0] + "." + pid.split(".")[1]
    cp = attrs.get("counterparty")
    if t in ("I.A",) or pid in ("I.U.1", "I.U.2", "I.U.3", "I.U.4", "I.U.8", "O.W.9", "O.W.10", "O.S.5", "O.S.6", "O.W.11", "O.W.12", "O.W.14", "O.W.8", "O.W.16"):
        return "Treasury"
    if t in ("S.DC", "S.FX", "S.I") or pid in ("I.S.1", "I.S.2", "I.S.3", "I.S.4", "I.S.5", "I.S.9", "I.S.10", "O.S.1", "O.S.2", "O.S.3", "O.S.4", "O.S.7", "O.S.8", "O.S.9", "O.S.10", "O.W.18", "I.O.1", "I.O.2", "I.O.3", "I.O.5", "I.O.7", "O.O.1", "O.O.2", "O.O.3", "O.O.8", "O.O.17", "O.O.18", "O.O.20"):
        return "Markets"
    if cp in RETAIL_TYPES:
        return "Consumer Banking"
    return "Commercial Banking"


class SyntheticBank:
    """The fictional bank's position book and its daily evolution."""

    def __init__(self, firm: FirmConfig, synth: SynthConfig) -> None:
        """Set up the dates, the stress window and the random number generator, then build the opening balance sheet.

        The reserve target and pledge pool sizes below are synthetic settings
        (USD millions) for the made-up bank.
        """
        self.firm = firm
        self.cfg = synth
        self.rng = np.random.default_rng(synth.seed)
        self.dates = bizdays.business_days_ending(firm.as_of_date, synth.history_business_days)
        w = synth.stress_window_business_days if synth.effective_severity > 0 else 0
        self.stress_dates = self.dates[-w:] if w else []
        self.positions: list[Pos] = []
        self._next_id = 1
        self.day: dt.date = self.dates[0]
        self.cash = 0.0
        self.price = 1.0
        self.reserve_target = 15500.0
        self.fhlb_pool = 90000.0  # L-1 pledged to FHLB (market value)
        self.dw_pool = 18000.0  # L-10 pledged to the Federal Reserve discount window
        self.events: list[dict[str, Any]] = []
        self.k = 0  # business-day index of self.day
        self._build()

    # ------------------------------------------------------------------ utils
    def _cp_ids(self, cp: str | None, n: int) -> list[str | None]:
        """Draw ``n`` synthetic counterparty ids for a counterparty type, a few names being much more frequent than others (so concentration is realistic). None for retail."""
        if cp is None or cp in RETAIL_TYPES or cp not in CP_POOLS:
            return [None] * n
        prefix, size = CP_POOLS[cp]
        ranks = np.arange(1, size + 1)
        p = 1.0 / ranks**1.1
        p /= p.sum()
        draws = self.rng.choice(size, size=n, p=p)
        return [f"{prefix}-{int(i) + 1:04d}" for i in draws]

    def _weights(self, n: int, sigma: float = 0.6) -> np.ndarray:
        """Random positive weights summing to 1, used to split a total balance into ``n`` positions of uneven size."""
        w = self.rng.lognormal(0.0, sigma, size=n)
        return w / w.sum()

    def _mat(self, days: int) -> dt.date:
        """Maturity date ``days`` calendar days from today, rolled to the next business day."""
        return bizdays.next_business_day(self.day + dt.timedelta(days=max(1, int(days))))

    def _draw_tenor(self, lo: int, hi: int, shorten: float = 0.0) -> int:
        """Draw a tenor (original term in days) between ``lo`` and ``hi``; in stress, ``shorten`` cuts it (0.5 halves it)."""
        if hi <= lo:
            t = lo
        elif hi / max(lo, 1) > 8:
            t = int(round(math.exp(self.rng.uniform(math.log(max(lo, 1)), math.log(hi)))))
        else:
            t = int(self.rng.integers(lo, hi + 1))
        if shorten > 0:
            t = max(1, int(round(t * (1.0 - shorten))))
        return max(1, t)

    def _stationary_residual(self, lo: int, hi: int) -> int:
        """Residual maturity of a position in a steady-state roll ladder.

        A position observed at a random time belongs to a tenor drawn with
        probability proportional to its length (size-biased); its residual is
        uniform over that tenor. For the log-uniform tenors of :meth:`_draw_tenor`
        the size-biased law is uniform on [lo, hi]; for uniform tenors it has
        density proportional to t.
        """
        if hi <= 1:
            return 1
        lo = max(lo, 1)
        if hi <= lo:
            t = float(hi)
        elif hi / lo > 8:
            t = self.rng.uniform(lo, hi)
        else:
            t = math.sqrt(lo * lo + self.rng.uniform() * (hi * hi - lo * lo))
        return max(1, int(math.ceil(self.rng.uniform() * t)))

    def add(self, pid: str, total: float, n: int, attrs: dict[str, Any], seg: str, maturity: Any, side: str | None,
            cv_ratio: float | None = None, lv_ratio: float | None = None, ccy2_ratio: float | None = None,
            eff: str | None = None, fs_rel: int | None = None, pledge: str | None = None, sigma: float = 0.6) -> list[Pos]:
        """Add a line of ``n`` positions summing to ``total``.

        ``maturity``: "open", "perpetual", ("rel", days) or (lo_days, hi_days) tenor range;
        term positions start with residual maturities spread over the tenor range
        (a steady-state ladder).
        """
        if pid not in vocab.products_by_pid():
            raise SynthError(f"unknown product {pid}")
        if pid in NOT_GENERATED:
            raise SynthError(f"{pid} is listed as not generated")
        ws = self._weights(n, sigma) if n > 1 else np.array([1.0])
        cps = self._cp_ids(attrs.get("counterparty"), n)
        out = []
        for k in range(n):
            a = dict(attrs)
            amt = float(total * ws[k])
            if isinstance(maturity, str):
                mode, mat, rel, tenor = maturity, None, 0, (1, 1)
            elif maturity[0] == "rel":
                mode, mat, rel, tenor = "rel", None, int(maturity[1]), (1, 1)
            else:
                lo, hi = maturity
                mode, tenor = "term", (int(lo), int(hi))
                resid = self._stationary_residual(int(lo), int(hi))
                mat, rel = self._mat(resid), 0
            p = Pos(pid=pid, attrs=a, amount=amt, seg=seg, mode=mode, mat=mat, rel_days=rel, side=side, cv_ratio=cv_ratio,
                    lv_ratio=lv_ratio, ccy2_ratio=ccy2_ratio, base=amt, level=amt, tenor=tenor, cpid=cps[k], eff=eff,
                    fs_rel=fs_rel, pledge=pledge, pos_id=self._next_id, trend0=amt, k0=self.k)
            self._next_id += 1
            self.positions.append(p)
            out.append(p)
        return out

    # ------------------------------------------------------------------ book
    def _build(self) -> None:  # noqa: C901 - a declarative balance sheet
        """Create the fictional bank's opening balance sheet, table by table (all amounts synthetic)."""
        A, L = "A", "L"
        Y, N = "Y", "N"
        D = dict
        sec = D(treasury_control=Y, accounting_designation="Available-for-Sale")
        htm = D(treasury_control=Y, accounting_designation="Held-to-Maturity")
        add = self.add
        # ---------------- I.A: reserves, cash, securities, capacity
        self.reserve_pos = add("I.A.3", self.reserve_target, 1, D(sub_product="Federal Reserve Bank", collateral_class="A-0-Q", treasury_control=Y, accounting_designation="Not Applicable"), "reserves", "open", None, lv_ratio=1.0)[0]
        add("I.A.3", 400, 1, D(sub_product="European Central Bank", collateral_class="A-0-Q", treasury_control=Y, accounting_designation="Not Applicable", currency="EUR"), "lvl_static", "open", None, lv_ratio=1.0)
        add("I.A.4", 1800, 1, D(sub_product="Currency and Coin", collateral_class="A-0-Q", treasury_control=Y, accounting_designation="Not Applicable"), "lvl", "open", None, lv_ratio=1.0)
        add("I.A.4", 300, 1, D(sub_product="Federal Reserve Bank", collateral_class="A-0-Q", treasury_control=N, accounting_designation="Not Applicable"), "lvl_static", "open", None, lv_ratio=1.0)
        self.ust = add("I.A.1", 25000, 22, D(collateral_class="A-1-Q", **sec), "security", (60, 3650), None, lv_ratio=0.98)
        self.ust += add("I.A.1", 9000, 8, D(collateral_class="A-1-Q", **htm), "security", (365, 3650), None, lv_ratio=0.98)
        add("I.A.1", 4000, 8, D(collateral_class="A-3-Q", **sec), "security", (1900, 10950), None, lv_ratio=0.97)
        self.mbs = add("I.A.1", 17000, 16, D(collateral_class="G-2-Q", **sec), "security", (1900, 10950), None, lv_ratio=0.95)
        add("I.A.1", 2000, 4, D(collateral_class="G-1-Q", **sec), "security", (180, 1825), None, lv_ratio=0.96)
        add("I.A.1", 800, 2, D(collateral_class="S-1-Q", currency="EUR", **sec), "security", (365, 3650), None, lv_ratio=0.97)
        add("I.A.1", 400, 1, D(collateral_class="S-1-Q", currency="GBP", **sec), "security", (365, 3650), None, lv_ratio=0.97)
        add("I.A.1", 2600, 8, D(collateral_class="IG-1-Q", **sec), "security", (365, 3650), None, lv_ratio=0.90)
        add("I.A.1", 2000, 6, D(collateral_class="IG-2-Q", **sec), "security", (365, 7300), None, lv_ratio=0.90)
        self.eq = add("I.A.1", 1200, 3, D(collateral_class="E-1-Q", treasury_control=Y, accounting_designation="Trading Asset"), "security", "perpetual", None, lv_ratio=0.80)
        add("I.A.1", 1500, 6, D(collateral_class="IG-3", **sec), "security", (90, 1825), None, lv_ratio=0.85)
        add("I.A.1", 800, 4, D(collateral_class="IG-5", **sec), "security", (365, 3650), None, lv_ratio=0.80)
        add("I.A.1", 300, 2, D(collateral_class="N-8", treasury_control=N, accounting_designation="Trading Asset"), "security", (365, 1825), None, lv_ratio=0.60)
        add("I.A.1", 200, 1, D(collateral_class="E-3", treasury_control=N, accounting_designation="Trading Asset"), "security", "perpetual", None, lv_ratio=0.60)
        self.cap_fhlb = add("I.A.2", self.fhlb_pool, 1, D(sub_product="Federal Home Loan Bank", collateral_class="L-1", treasury_control=Y, accounting_designation="Not Applicable"), "lvl_static", (1825, 1825), None, lv_ratio=0.70)[0]
        self.cap_dw = add("I.A.2", self.dw_pool, 1, D(sub_product="Federal Reserve Bank", collateral_class="L-10", treasury_control=Y, accounting_designation="Not Applicable"), "lvl_static", (720, 720), None, lv_ratio=0.65)[0]
        add("I.A.2", 2000, 2, D(sub_product="Federal Reserve Bank", collateral_class="G-2-Q", treasury_control=Y, accounting_designation="Available-for-Sale"), "lvl_static", (1900, 10950), None, lv_ratio=0.93)
        add("I.A.5", 150, 2, D(collateral_class="A-1-Q", treasury_control=Y, accounting_designation="Available-for-Sale"), "lvl", (730, 1460), None, fs_rel=1)
        add("I.A.6", 80, 1, D(collateral_class="G-2-Q", treasury_control=Y, accounting_designation="Available-for-Sale"), "lvl", (10950, 10950), None, fs_rel=20)

        # ---------------- I.U: unsecured loans and placements (Risk Weight decimal)
        def loan(pid: str, total: float, n: int, cp: str, rw: float, tenor: tuple[int, int], seg: str = "loan", **kw: Any) -> list[Pos]:
            """Add ``n`` loan positions totalling ``total`` (an asset; growth costs cash)."""
            return add(pid, total, n, D(counterparty=cp, risk_weight=rw, **kw), seg, tenor, A)

        self.cards = loan("I.U.5", 12000, 1, "Retail", 1.0, (1, 1))
        self.cards[0].mode = "open"
        loan("I.U.6", 8000, 50, "Retail", 1.0, (180, 1825))
        self.cni = loan("I.U.6", 68000, 360, "Non-Financial Corporate", 1.0, (30, 2555), pledge=None)
        for p in self.cni:
            p.pledge = "DW"
        self.revolver = loan("I.U.5", 10000, 100, "Non-Financial Corporate", 1.0, (365, 1825))
        loan("I.U.6", 4000, 40, "Small Business", 1.0, (90, 1825))
        loan("I.U.6", 5000, 40, "Investment Company or Advisor", 1.0, (90, 1095))
        loan("I.U.6", 1500, 15, "Non-Regulated Fund", 1.0, (90, 1095))
        loan("I.U.6", 3000, 30, "PSE", 0.2, (365, 3650))
        loan("I.U.1", 1500, 6, "Bank", 0.2, (1, 3), seg="placement")
        loan("I.U.2", 1000, 5, "Bank", 0.2, (1, 30), seg="placement")
        add("I.U.3", 800, 4, D(counterparty="Bank", risk_weight=0.2), "lvl", "open", None)
        add("I.U.4", 1200, 6, D(counterparty="Bank", risk_weight=0.2), "lvl", "open", None)
        add("I.U.7", 900, 3, D(counterparty="Bank", risk_weight=0.2), "lvl", "open", None)
        loan("I.U.8", 1000, 6, "Bank", 0.2, (7, 180), seg="placement")
        # stress draws on facilities land here (asset, cash out)
        self.draw_nfc = add("I.U.5", 0.0, 1, D(counterparty="Non-Financial Corporate", risk_weight=1.0), "lvl_static", (365, 1095), A)[0]
        self.draw_fin = add("I.U.5", 0.0, 1, D(counterparty="Investment Company or Advisor", risk_weight=1.0), "lvl_static", (365, 1095), A)[0]

        # ---------------- I.S: secured lending
        def sl(pid: str, total: float, n: int, cp: str, cc: str, tenor: Any, seg: str, cv: float, side: str | None = A, **kw: Any) -> list[Pos]:
            """Add secured financing positions (repo, reverse repo, securities lending) with their collateral class and collateral-value ratio."""
            eff = kw.pop("eff", None)
            a = D(counterparty=cp, collateral_class=cc, treasury_control=kw.pop("tc", Y), unencumbered=kw.pop("unenc", Y), settlement=kw.pop("settlement", "Bilateral"), **kw)
            return add(pid, total, n, a, seg, tenor, side, cv_ratio=cv, eff=eff)

        self.mortgages = sl("I.S.8", 40000, 150, "Retail", "P-1", (365, 10950), "loan", 1.35, risk_weight=0.5)
        self.mortgages += sl("I.S.8", 12000, 50, "Retail", "P-1", (365, 10950), "loan", 1.25, risk_weight=1.0)
        self.mortgages += sl("I.S.8", 30000, 150, "Non-Financial Corporate", "P-2", (365, 3650), "loan", 1.4, risk_weight=1.0)
        self.mortgages += sl("I.S.8", 15000, 60, "Retail", "P-2", (180, 2190), "loan", 1.1, risk_weight=1.0)
        for p in self.mortgages:
            p.pledge = "FHLB"
        sl("I.S.7", 6000, 50, "Non-Financial Corporate", "Z-1", (180, 1825), "loan", 1.5, risk_weight=1.0)
        sl("I.S.5", 1500, 1, "Retail", "E-3", "open", "lvl", 2.0, side=None, risk_weight=1.0)
        sl("I.S.6", 300, 3, "Other Supervised Non-Bank Financial Entity", "IG-1-Q", (30, 365), "loan_short", 1.1, risk_weight=1.0)
        # reverse repo: not re-used (counts as HQLA if L1/L2A/L2B, unencumbered) and matched book (re-used into O.S.1)
        sl("I.S.1", 4000, 16, "Broker-Dealer", "A-1-Q", (1, 30), "rev_repo", 1.02, settlement="FICC", risk_weight=0.0)
        sl("I.S.1", 1000, 6, "Bank", "G-2-Q", (1, 60), "rev_repo", 1.03, settlement="Triparty", risk_weight=0.2)
        self.matched_book = sl("I.S.1", 6000, 24, "Broker-Dealer", "A-1-Q", (1, 45), "rev_repo_mb", 1.02, side=None, unenc=N, settlement="FICC", risk_weight=0.0)
        sl("I.S.2", 500, 3, "Broker-Dealer", "A-1-Q", (1, 30), "rev_repo", 1.02, settlement="Bilateral", risk_weight=0.0)
        self.sec_borrow_short = sl("I.S.2", 400, 2, "Broker-Dealer", "E-1-Q", "open", "lvl_static", 1.05, side=None, unenc=N, eff=buckets.OPEN, risk_weight=1.0)
        sl("I.S.3", 300, 2, "Broker-Dealer", "G-2-Q", (20, 45), "rev_repo", 1.02, settlement="Other", risk_weight=0.2)
        # collateral swaps (borrowing legs); the pledged assets are encumbered via claims
        sl("I.S.4", 510, 1, "Bank", "G-2-Q", (14, 90), "lvl_static", 500 / 510, side=None, sub_product="Level 1 Pledged", risk_weight=0.2)
        sl("I.S.4", 440, 1, "Broker-Dealer", "A-1-Q", (14, 90), "lvl_static", 400 / 440, side=None, sub_product="Non-HQLA Pledged", risk_weight=0.0)
        sl("I.S.4", 300, 1, "Bank", "A-1-Q", (14, 120), "lvl_static", 1.0, side=None, sub_product="Level 2a Pledged", risk_weight=0.2)
        sl("I.S.4", 100, 1, "Broker-Dealer", None, (7, 30), "lvl_static", None, side=None, sub_product="No Collateral Pledged", risk_weight=0.0)
        sl("I.S.9", 200, 2, "Non-Regulated Fund", "E-1-Q", (30, 365), "lvl_static", 1.0, side=None, sub_product="Physical Long Position", risk_weight=1.0)
        sl("I.S.10", 150, 1, "Broker-Dealer", "E-1-Q", (30, 365), "lvl_static", 1.0, side=None, sub_product="Synthetic Firm Financing", risk_weight=1.0)
        # I.S.4 Collateral Class is the asset received; for "No Collateral Pledged" (an unsecured
        # borrowing of a non-cash asset) that is the borrowed security, valued at par.
        for p in self.positions:
            if p.pid == "I.S.4" and p.attrs.get("sub_product") == "No Collateral Pledged":
                p.attrs["collateral_class"] = "E-1-Q"
                p.cv_ratio = 1.0

        # ---------------- I.O: other inflows
        add("I.O.1", 250, 10, D(treasury_control=N), "drv_recv", (1, 30), None)
        add("I.O.2", 100, 1, D(collateral_class="A-0-Q", treasury_control=N), "drv_calls_in", "open", None, cv_ratio=1.0)
        add("I.O.3", 250, 2, D(collateral_class="G-2-Q", treasury_control=N), "lvl", ("rel", 15), None, cv_ratio=1.0)
        add("I.O.4", 1000, 1, D(treasury_control=N, counterparty="Bank"), "lvl_static", "open", None)
        add("I.O.5", 80, 1, D(treasury_control=N), "lvl", ("rel", 7), None)
        add("I.O.6", 450, 15, D(collateral_class="L-10", treasury_control=N, counterparty="Non-Financial Corporate"), "lvl", (1, 90), None, cv_ratio=None)
        add("I.O.6", 200, 6, D(collateral_class="L-1", treasury_control=N, counterparty="Retail"), "lvl", (1, 30), None)
        add("I.O.6", 120, 6, D(collateral_class="A-1-Q", treasury_control=Y), "lvl", (1, 180), None)
        add("I.O.6", 60, 3, D(collateral_class="IG-3", treasury_control=Y), "lvl", (1, 90), None)
        add("I.O.7", 200, 8, D(treasury_control=N), "drv_recv", (1, 30), None)
        add("I.O.8", 300, 4, D(collateral_class="G-2-Q", treasury_control=Y), "lvl", (1, 60), None)
        add("I.O.9", 40, 1, D(treasury_control=N), "lvl", ("rel", 10), None)

        # ---------------- O.D: deposits
        def dep(pid: str, total: float, n: int, cp: str, insured: str, seg: str, mat: Any = "open", side: str = L, **kw: Any) -> list[Pos]:
            """Add ``n`` deposit positions (O.D) totalling ``total`` (a liability; growth brings cash)."""
            sigma = kw.pop("sigma", 0.6)
            return add(pid, total, n, D(counterparty=cp, insured=insured, trigger=kw.pop("trigger", N), **kw), seg, mat, side, sigma=sigma)

        dep("O.D.1", 16000, 1, "Retail", "FDIC", "dep_retail_ins")
        dep("O.D.1", 5000, 1, "Retail", "Uninsured", "dep_retail_unins")
        dep("O.D.1", 5000, 1, "Small Business", "FDIC", "dep_retail_ins")
        dep("O.D.1", 3000, 1, "Small Business", "Uninsured", "dep_sb")
        dep("O.D.2", 12000, 1, "Retail", "FDIC", "dep_retail_ins")
        dep("O.D.2", 4000, 1, "Retail", "Uninsured", "dep_retail_unins")
        dep("O.D.2", 8000, 60, "Retail", "FDIC", "cd_retail", mat=(90, 730), sigma=0.3)
        dep("O.D.3", 5000, 1, "Retail", "FDIC", "dep_retail_ins")
        dep("O.D.3", 3000, 1, "Retail", "Uninsured", "dep_retail_unins")
        dep("O.D.3", 4000, 40, "Retail", "Uninsured", "cd_retail", mat=(90, 545), sigma=0.3)
        dep("O.D.4", 30000, 160, "Non-Financial Corporate", "Uninsured", "dep_oper", sigma=1.0)
        dep("O.D.4", 1000, 1, "Non-Financial Corporate", "FDIC", "dep_retail_ins")
        dep("O.D.4", 1500, 8, "Bank", "Uninsured", "dep_oper")
        dep("O.D.4", 1500, 8, "Investment Company or Advisor", "Uninsured", "dep_oper")
        dep("O.D.5", 5000, 60, "Non-Financial Corporate", "Uninsured", "dep_nfc", sigma=1.0)
        dep("O.D.6", 32000, 220, "Non-Financial Corporate", "Uninsured", "dep_nfc", sigma=1.1)
        dep("O.D.6", 1500, 10, "Non-Financial Corporate", "Uninsured", "dep_nfc", trigger=Y)
        dep("O.D.6", 8000, 40, "Investment Company or Advisor", "Uninsured", "dep_fse", sigma=1.0)
        dep("O.D.6", 6000, 30, "Non-Regulated Fund", "Uninsured", "dep_fse", sigma=1.0)
        dep("O.D.6", 4000, 20, "Other Supervised Non-Bank Financial Entity", "Uninsured", "dep_fse")
        dep("O.D.6", 2000, 10, "Pension Fund", "Uninsured", "dep_fse")
        dep("O.D.6", 2000, 10, "Bank", "Uninsured", "dep_fse")
        dep("O.D.6", 300, 2, "Sovereign", "Uninsured", "dep_public")
        public = dep("O.D.6", 3000, 30, "PSE", "Uninsured", "dep_public", collateral_class="G-2-Q", rehypothecated=N)
        for p in public:
            p.cv_ratio = 1.05
        dep("O.D.7", 2500, 20, "Non-Financial Corporate", "Uninsured", "dep_oper")
        dep("O.D.8", 6000, 60, "Retail", "FDIC", "cd_brokered", mat=(90, 1095), sigma=0.3)
        dep("O.D.8", 24000, 160, "Retail", "FDIC", "cd_brokered", mat=(60, 365), sigma=0.3)
        dep("O.D.9", 2500, 1, "Retail", "FDIC", "dep_sweep")
        dep("O.D.10", 1500, 1, "Retail", "FDIC", "dep_sweep")
        dep("O.D.11", 1500, 1, "Retail", "FDIC", "dep_sweep")
        dep("O.D.11", 300, 1, "Retail", "Uninsured", "dep_sweep")
        dep("O.D.12", 400, 1, "Retail", "Uninsured", "dep_sweep")
        dep("O.D.13", 1500, 1, "Retail", "FDIC", "dep_brokered")
        dep("O.D.13", 800, 8, "Non-Financial Corporate", "FDIC", "dep_brokered")
        dep("O.D.14", 800, 1, "Retail", "FDIC", "dep_sweep")
        dep("O.D.15", 600, 1, "Retail", "Uninsured", "dep_sweep")
        dep("O.D.15", 400, 4, "Non-Financial Corporate", "Uninsured", "dep_nfc")

        # ---------------- O.W: wholesale funding
        def wf(pid: str, total: float, n: int, cp: str | None, seg: str, tenor: Any, side: str | None = L, **kw: Any) -> list[Pos]:
            """Add ``n`` unsecured wholesale funding positions (O.W)."""
            a = D(**kw)
            if cp is not None:
                a["counterparty"] = cp
            return add(pid, total, n, a, seg, tenor, side)

        wf("O.W.8", 1500, 12, "Investment Company or Advisor", "wf_cp", (7, 270))
        wf("O.W.8", 1000, 8, None, "wf_cp", (7, 180))
        wf("O.W.9", 2000, 8, "Bank", "wf_interbank", (1, 7))
        wf("O.W.9", 500, 2, "GSE", "wf_interbank", (1, 14))
        wf("O.W.10", 800, 4, "Bank", "wf_interbank", (1, 30))
        wf("O.W.11", 5000, 10, None, "wf_ltd", (730, 3650))
        wf("O.W.11", 2500, 5, None, "wf_ltd", (1825, 3650), loss_absorbency="Capital")
        wf("O.W.12", 400, 4, None, "wf_ltd", (365, 1825))
        wf("O.W.14", 1000, 8, None, "wf_notes", (90, 330))
        wf("O.W.15", 150, 2, None, "wf_notes", (90, 330))
        wf("O.W.16", 2000, 16, "Investment Company or Advisor", "wf_cds", (30, 365))
        wf("O.W.16", 1500, 12, "Non-Financial Corporate", "wf_cds", (30, 365))
        wf("O.W.17", 300, 1, "Bank", "wf_interbank", (30, 90))
        wf("O.W.18", 1200, 1, "Retail", "free_credits", "open")
        wf("O.W.18", 300, 3, "Non-Regulated Fund", "free_credits", "open")
        wf("O.W.19", 100, 1, "Other", "lvl", (5, 30))
        abcp = []
        abcp += wf("O.W.1", 800, 6, None, "wf_abs", (30, 180), collateral_class="L-10")
        abcp += wf("O.W.2", 400, 3, None, "wf_abs", (30, 180), collateral_class="L-8")
        abcp += wf("O.W.3", 300, 3, None, "wf_abs", (30, 120), collateral_class="IG-1-Q")
        abcp += wf("O.W.4", 4000, 8, None, "wf_ltd", (365, 1825), collateral_class="L-6")
        abcp += wf("O.W.6", 200, 2, None, "wf_abs", (7, 30), collateral_class="IG-2-Q")
        abcp += wf("O.W.7", 300, 3, None, "wf_abs", (90, 730), collateral_class="L-7")
        for p in abcp:
            p.cv_ratio = 1.15

        # ---------------- O.S: secured funding
        def sf(pid: str, total: float, n: int, cp: str | None, cc: str, seg: str, tenor: Any, cv: float, side: str | None = L, **kw: Any) -> list[Pos]:
            """Add ``n`` secured funding positions (O.S) with collateral class ``cc`` and collateral value ratio ``cv``."""
            a = D(collateral_class=cc, treasury_control=kw.pop("tc", Y), settlement=kw.pop("settlement", "Bilateral"), rehypothecated=kw.pop("rehyp", N), **kw)
            if cp is not None:
                a["counterparty"] = cp
            return add(pid, total, n, a, seg, tenor, side, cv_ratio=cv)

        self.own_repo = sf("O.S.1", 3000, 12, "Broker-Dealer", "A-1-Q", "sec_repo_fse", (1, 30), 1.02, settlement="Triparty")
        self.own_repo += sf("O.S.1", 2500, 10, "Bank", "G-2-Q", "sec_repo_fse", (7, 60), 1.04, settlement="Triparty")
        self.own_repo += sf("O.S.1", 300, 3, "Investment Company or Advisor", "IG-3", "sec_repo_fse", (7, 30), 1.10, tc=N, settlement="Triparty")
        self.sec_lent = sf("O.S.2", 600, 3, "Broker-Dealer", "E-1-Q", "sec_repo_fse", (1, 30), 1.05)
        sf("O.S.3", 300, 2, "Broker-Dealer", "G-2-Q", "rev_repo", (20, 45), 1.02, side=None)
        sf("O.S.4", 500, 1, "Bank", "A-1-Q", "lvl_static", (14, 90), 510 / 500, side=None, sub_product="Level 2a Received")
        sf("O.S.4", 400, 1, "Broker-Dealer", "IG-3", "lvl_static", (14, 90), 440 / 400, side=None, sub_product="Level 1 Received")
        sf("O.S.4", 300, 1, "Bank", "G-2-Q", "lvl_static", (14, 120), 315 / 300, side=None, sub_product="Level 1 Received")
        self.fhlb = sf("O.S.5", 9000, 18, "GSE", "L-1", "fhlb", (30, 1825), 1.40)
        self.fhlb += sf("O.S.5", 36000, 72, "GSE", "L-1", "fhlb", (60, 365), 1.40)
        sf("O.S.7", 150, 2, "Non-Regulated Fund", "E-3", "lvl_static", "open", 1.0, side=None, sub_product="Customer Longs", tc=N)
        self.firm_short = sf("O.S.8", 380, 1, "Broker-Dealer", "E-1-Q", "lvl_static", "open", 1.0, side=None, sub_product="External Non-Cash Transactions", tc=N)
        sf("O.S.9", 150, 1, "Non-Regulated Fund", "E-1-Q", "lvl_static", (30, 365), 1.0, side=None, sub_product="Synthetic Customer Long", tc=N)
        sf("O.S.10", 150, 1, "Broker-Dealer", "E-1-Q", "lvl_static", (30, 365), 1.0, side=None, sub_product="Futures", tc=N)
        sf("O.S.11", 200, 2, "Pension Fund", "IG-1-Q", "sec_repo_fse", (30, 180), 1.05, tc=N)

        # ---------------- O.O: other outflows (commitments, collateral, interest)
        def oo(pid: str, total: float, n: int, cp: str | None, seg: str, mat: Any, **kw: Any) -> list[Pos]:
            """Add ``n`` other outflow positions (O.O, for example commitments and collateral)."""
            a = D(**kw)
            if cp is not None:
                a["counterparty"] = cp
            cv = a.pop("_cv", None)
            return add(pid, total, n, a, seg, mat, None, cv_ratio=cv)

        self.commit = []
        self.commit += oo("O.O.4", 55000, 300, "Non-Financial Corporate", "commit_nfc", "open")
        self.commit += oo("O.O.4", 25000, 1, "Retail", "commit_retail", "open")
        self.commit += oo("O.O.4", 1500, 6, "Bank", "commit_fin", "open")
        self.commit += oo("O.O.4", 3000, 20, "Investment Company or Advisor", "commit_fin", "open")
        self.commit += oo("O.O.4", 500, 4, "Debt Issuing SPE", "commit_fin", "open")
        self.commit += oo("O.O.4", 1000, 10, "PSE", "commit_nfc", "open")
        self.commit += oo("O.O.5", 3000, 20, "Non-Financial Corporate", "commit_liq", "open")
        self.commit += oo("O.O.5", 1500, 15, "Municipalities for VRDN Structures", "commit_liq", "open")
        self.commit += oo("O.O.5", 500, 4, "Non-Regulated Fund", "commit_liq", "open")
        self.commit += oo("O.O.5", 300, 3, "Debt Issuing SPE", "commit_liq", "open")
        oo("O.O.1", 300, 10, None, "drv_payables", (1, 30))
        oo("O.O.2", 120, 1, None, "drv_calls_out", "open", collateral_class="A-0-Q", _cv=1.0)
        oo("O.O.3", 300, 2, None, "lvl", ("rel", 25), collateral_class="G-2-Q", _cv=1.0)
        oo("O.O.6", 2000, 8, None, "lvl", (1, 60))
        oo("O.O.7", 800, 8, None, "lvl", (10, 120))
        oo("O.O.8", 400, 1, None, "downgrade", "open")
        for k, v in zip((9, 10, 11, 12), (40, 70, 100, 150)):
            oo(f"O.O.{k}", v, 1, None, "downgrade", "open", collateral_class="A-1-Q", _cv=1.0)
        for k, v in zip((13, 14, 15, 16), (200, 450, 700, 1000)):
            oo(f"O.O.{k}", v, 1, None, "downgrade", "open", collateral_class="A-0-Q", _cv=1.0)
        oo("O.O.17", 150, 1, "Non-Regulated Fund", "lvl", "open")
        oo("O.O.18", 100, 2, "Non-Regulated Fund", "lvl", ("rel", 90))
        oo("O.O.19", 500, 12, "Non-Financial Corporate", "lvl", (1, 180))
        oo("O.O.19", 250, 8, "Retail", "lvl", (1, 90))
        oo("O.O.19", 200, 8, "Investment Company or Advisor", "lvl", (1, 180))
        oo("O.O.20", 1500, 8, None, "drv_payables", (1, 30))
        oo("O.O.21", 50, 1, None, "lvl", ("rel", 20))
        oo("O.O.22", 100, 1, "Other", "lvl", ("rel", 5))

        # ---------------- S.DC: derivatives and collateral stocks
        def dc(pid: str, total: float, n: int, seg: str, **kw: Any) -> list[Pos]:
            """Add ``n`` derivatives and collateral positions (S.DC); no cash effect."""
            return add(pid, total, n, D(**kw), seg, "open", None)

        otc, cleared = "OTC - Bilateral", "OTC - Centralized (Principal)"
        dc("S.DC.1", 1800, 20, "drv_values", sub_product2=otc, counterparty="Bank", collateral_level="Fully Collateralized")
        dc("S.DC.1", 700, 8, "drv_values", sub_product2=cleared, counterparty="Financial Market Utility", collateral_level="Fully Collateralized")
        dc("S.DC.2", 1600, 18, "drv_values", sub_product2=otc, counterparty="Bank", collateral_level="Fully Collateralized")
        dc("S.DC.2", 700, 8, "drv_values", sub_product2=cleared, counterparty="Financial Market Utility", collateral_level="Undercollateralized")
        dc("S.DC.3", 150, 1, "lvl", sub_product="Non-Segregated Cash", sub_product2=cleared, collateral_class="A-0-Q")
        dc("S.DC.4", 140, 1, "lvl", sub_product="Non-Segregated Cash", sub_product2=cleared, collateral_class="A-0-Q")
        self.im_posted = dc("S.DC.5", 600, 3, "lvl_static", sub_product="Rehypothecateable Collateral Unencumbered", sub_product2=cleared, counterparty="Financial Market Utility", collateral_class="A-1-Q")
        dc("S.DC.6", 200, 2, "lvl", sub_product="Segregated Cash", sub_product2="OTC - Centralized (Agent)", counterparty="Financial Market Utility", collateral_class="A-0-Q")
        dc("S.DC.7", 200, 4, "lvl", sub_product="Non-Rehypothecateable Collateral", sub_product2=otc, counterparty="Bank", collateral_class="A-1-Q")
        self.vm_cash = dc("S.DC.8", 500, 10, "vm_posted", sub_product="Non-Segregated Cash", sub_product2=otc, counterparty="Bank", collateral_class="A-0-Q", collateral_level="Fully Collateralized", netting_eligible="Y")
        self.vm_sec = dc("S.DC.8", 700, 10, "vm_posted", sub_product="Rehypothecateable Collateral Encumbered", sub_product2=otc, counterparty="Bank", collateral_class="A-1-Q", collateral_level="Fully Collateralized", netting_eligible="N")
        dc("S.DC.9", 100, 2, "vm_posted", sub_product="Segregated Cash", sub_product2="OTC - Centralized (Agent)", counterparty="Financial Market Utility", collateral_class="A-0-Q", collateral_level="Fully Collateralized")
        dc("S.DC.10", 400, 8, "vm_recv", sub_product="Non-Segregated Cash", sub_product2=otc, counterparty="Bank", collateral_class="A-0-Q", collateral_level="Fully Collateralized", netting_eligible="Y")
        dc("S.DC.10", 300, 6, "vm_recv", sub_product="Rehypothecateable Collateral Unencumbered", sub_product2=otc, counterparty="Bank", collateral_class="A-1-Q", collateral_level="Fully Collateralized", netting_eligible="Y", treasury_control="Y")
        dc("S.DC.11", 150, 2, "lvl_static", collateral_class="A-0-Q")
        dc("S.DC.12", 50, 1, "lvl_static", collateral_class="A-1-Q")
        dc("S.DC.13", 20, 1, "disputes")
        dc("S.DC.14", 15, 1, "disputes")
        dc("S.DC.15", 60, 1, "lvl", collateral_class="A-1-Q", treasury_control="Y")
        dc("S.DC.15", 30, 1, "lvl", collateral_class="IG-1-Q", treasury_control="N")
        dc("S.DC.16", 40, 1, "drv_calls_out", collateral_class="A-0-Q")
        dc("S.DC.17", 30, 1, "lvl", collateral_class="A-0-Q")
        dc("S.DC.18", 25, 1, "lvl")
        dc("S.DC.19", 10, 1, "lvl")
        dc("S.DC.20", 25, 1, "lvl")
        dc("S.DC.21", 15, 1, "lvl")

        # ---------------- S.L / S.I / S.B / S.FX
        bank_na = "LAKESHORE EXAMPLE BANK NA"
        ent_names = {e.name for e in self.firm.legal_entities}
        if self.firm.legal_entities and bank_na not in ent_names:
            bank_na = next((e.name for e in self.firm.legal_entities if e.entity_type == "DEPOSITORY_INSTITUTION"), self.firm.reporting_entity)
        self.bank_na = bank_na
        sl_ = lambda pid, v, seg="lvl_static", **kw: add(pid, v, 1, D(**kw), seg, "open", None)  # noqa: E731
        sl_("S.L.1", 1200, collateral_class="A-1-Q", internal_counterparty=bank_na)
        sl_("S.L.2", 3000, collateral_class="A-1-Q", internal_counterparty=bank_na)
        sl_("S.L.3", 40, collateral_class="A-1-Q")
        sl_("S.L.4", 80)
        sl_("S.L.5", 20)
        sl_("S.L.7", 800, internal_counterparty=bank_na)
        sl_("S.L.8", 1500, internal_counterparty=bank_na)
        sl_("S.L.9", 60, collateral_class="A-1-Q")
        sl_("S.I.1", 3000, "lvl", collateral_class="E-3")
        sl_("S.I.2", 800, "lvl", collateral_class="E-3")
        sl_("S.I.3", 400, "wires", collateral_class="A-0-Q")
        sl_("S.I.4", 420, "wires", collateral_class="A-0-Q")
        sl_("S.I.5", 5000, internal_counterparty=bank_na)
        add("S.B.1", 26000, 1, D(), "lvl_static", "perpetual", None)
        add("S.B.2", 2500, 5, D(counterparty="Non-Financial Corporate"), "lvl", (1, 150), None)
        add("S.B.2", 1500, 3, D(counterparty="Non-Financial Corporate"), "lvl", (180, 360), None)
        add("S.B.2", 2000, 4, D(counterparty="Non-Financial Corporate"), "lvl_static", (400, 3650), None)
        add("S.B.3", 1600, 6, D(collateral_class="L-10"), "lvl_static", (1, 1825), None)
        self.other_assets = add("S.B.4", 1.0, 1, D(), "lvl_static", "perpetual", None)[0]
        for side_t, ref_pid in (("I.S", "I.S.1"), ("O.S", "O.S.1")):
            add("S.B.5", -800, 1, D(collection_reference=side_t, product_reference=ref_pid, counterparty="Broker-Dealer", collateral_class="A-1-Q"), "lvl_static", ("rel", 7), None)
        add("S.B.6", 150, 1, D(collection_reference="I.U", product_reference="I.U.6", counterparty="Non-Financial Corporate", risk_weight=1.0), "lvl_static", (1900, 1900), None)
        # FX: currency1 receivable, currency2 payable; ccy2 = ccy1 x rate
        fx = lambda pid, v, n, c1, c2, rate, mat, fs=None, cp="Bank": add(pid, v, n, D(counterparty=cp, currency1=c1, currency2=c2, settlement="CLS"), "lvl", mat, None, ccy2_ratio=rate, fs_rel=fs)  # noqa: E731
        fx("S.FX.1", 400, 4, "EUR", "USD", 1.08, ("rel", 2))
        fx("S.FX.1", 300, 3, "USD", "GBP", 1 / 1.27, ("rel", 2), cp="Broker-Dealer")
        fx("S.FX.2", 900, 10, "EUR", "USD", 1.09, (30, 180))
        fx("S.FX.2", 500, 6, "USD", "JPY", 149.0, (30, 365))
        fx("S.FX.3", 1200, 8, "USD", "EUR", 1 / 1.08, (30, 90), fs=2)
        fx("S.FX.3", 600, 4, "GBP", "USD", 1.27, (30, 180))

        self._plug_other_assets()

    def _plug_other_assets(self) -> None:
        """Set S.B.4 Other Assets so that total assets equal liabilities plus capital at t0 (USD)."""
        assets = liabs = 0.0
        for p in self.positions:
            usd = self._usd(p) * p.amount
            if p.pid.startswith("I.A.") and p.pid not in ("I.A.2", "I.A.5", "I.A.6"):
                assets += usd
            elif p.pid.startswith(("I.U.", "I.S.")) and p.pid != "I.S.4" and p.side is not None:
                assets += usd
            elif p.pid in ("I.S.5",) or p in self.matched_book or p.pid == "S.B.3" or p.pid == "S.DC.1":
                assets += usd
            elif p.pid.startswith(("O.D.", "O.W.")) and p.pid != "O.D.12":
                liabs += usd
            elif p.pid.startswith("O.S.") and p.pid not in ("O.S.4", "O.S.7", "O.S.9", "O.S.10"):
                liabs += usd
            elif p.pid in ("S.B.1", "S.B.2", "S.DC.2"):
                liabs += usd
        liabs += sum(p.amount for p in self.matched_book) * 0.98  # matched-book repo legs (derived O.S.1)
        plug = liabs - assets
        if plug < 2000:
            raise SynthError(f"balance-sheet plug for S.B.4 is {plug:.0f}; synthetic balance sheet is inconsistent")
        self.other_assets.amount = self.other_assets.base = self.other_assets.level = plug
        self.total_assets_t0 = liabs

    @staticmethod
    def _usd(p: Pos) -> float:
        """USD rate of the position's currency (fixed synthetic rate)."""
        return FX_RATES_USD[p.attrs.get("currency", "USD")]

    # ------------------------------------------------------------------ dynamics
    def intensity(self, d: dt.date) -> float:
        """Stress intensity on date d: 0 outside the window; ramps over 5 days to the severity."""
        if d not in self.stress_dates:
            return 0.0
        k = self.stress_dates.index(d) + 1
        return self.cfg.effective_severity * min(1.0, k / 5.0)

    def _season(self, kind: str, d: dt.date) -> float:
        """Day-of-week and month-end seasonal factor for retail or corporate balances (1.0 = no effect)."""
        if kind == "none":
            return 1.0
        wd = d.weekday()
        month_end = bizdays.is_month_end_business_day(d)
        if kind == "retail":
            f = (1.000, 0.997, 0.995, 0.998, 1.006)[wd]
            if month_end:
                f *= 1.006
            if d.day in (1, 2, 3, 15, 16):
                f *= 1.004
            return f
        f = (1.010, 1.003, 0.998, 0.995, 0.990)[wd]
        if month_end:
            f *= 1.025
        return f

    def step(self, d: dt.date) -> None:
        """Advance the book from the previous business day to ``d``."""
        self.day = d
        s = self.intensity(d)
        rng = self.rng
        W = max(1, self.cfg.stress_window_business_days - 2)
        common = {k: rng.normal() for k in SEGMENTS}
        self.price *= math.exp(rng.normal(0.0, 0.0004) - 0.0015 * s / max(self.cfg.effective_severity, 1e-9) * (1 if s > 0 else 0))
        n = len(self.positions)
        eps = rng.normal(size=n)
        for i, p in enumerate(list(self.positions)):
            sg = SEGMENTS[p.seg]
            old = p.amount
            if sg.kind == "deposit":
                runoff = 0.0
                if s > 0 and sg.runoff > 0:
                    R = min(0.95, sg.runoff * self.cfg.effective_severity)
                    runoff = -math.log(1.0 - R) / W * (s / self.cfg.effective_severity)
                p.smult *= math.exp(-runoff)
                trend = p.trend0 * math.exp(sg.drift * (self.k - p.k0)) * p.smult
                lb = math.log(p.base) + sg.vol * common[p.seg] + sg.ivol * eps[i] - runoff
                p.base = math.exp(lb - MEAN_REVERSION * (lb - math.log(trend)))
                p.amount = p.base * self._season(sg.season, d)
            elif sg.kind == "commitment":
                draw = 0.0
                if s > 0:
                    draw = p.level * sg.draw * s
                    p.level -= draw
                    target = self.draw_fin if p.attrs.get("counterparty") not in ("Non-Financial Corporate", "Retail", "PSE", "Municipalities for VRDN Structures") else (self.cards[0] if p.attrs.get("counterparty") == "Retail" else self.draw_nfc)
                    target.amount += draw
                    target.base = target.level = target.amount
                    self.cash -= draw * self._usd(target)
                p.amount = p.level * math.exp(sg.vol * common[p.seg] + sg.ivol * eps[i])
            elif sg.kind == "level":
                if p.seg == "reserves":
                    continue
                if p.level > 0 and p.trend0 > 0 and sg.vol > 0:
                    ll = math.log(p.level) + sg.vol * 0.1 * common[p.seg]
                    p.level = math.exp(ll - MEAN_REVERSION * (ll - math.log(p.trend0)))
                mult = max(0.05, 1.0 + sg.stress_mult * s)
                p.amount = p.level * math.exp(sg.vol * common[p.seg] * 0.5 + sg.ivol * eps[i]) * mult if (sg.vol or sg.ivol or sg.stress_mult) else p.level
                if p.side is not None:
                    self.cash += (p.amount - old) * (1 if p.side == "L" else -1) * self._usd(p)
                if p.pid == "S.DC.8" and p.attrs.get("collateral_class") == "A-0-Q":
                    self.cash -= (p.amount - old) * self._usd(p)  # cash VM posted leaves reserves
            elif sg.kind == "security":
                p.amount = p.base * self.price
            if p.mode == "term" and p.mat is not None and p.mat <= d:
                self._roll(p, s)
        self.positions = [p for p in self.positions if p.amount > 0.0049 or p.pid in ("I.U.5", "S.B.4", "I.A.3")]
        self._treasury(s)
        self.reserve_pos.amount = self.reserve_pos.level = self.reserve_pos.base = self.reserve_pos.amount + self.cash
        self.cash = 0.0
        if self.reserve_pos.amount < 500:
            raise SynthError(f"{d}: reserve balance fell to {self.reserve_pos.amount:.0f}; the treasury rule failed")

    def _roll(self, p: Pos, s: float) -> None:
        """Roll a matured term position: re-issue / re-lend around its trend with a fresh tenor.

        In stress, a share ``nonroll x intensity`` is not rolled (it persists through
        ``smult``) and new tenors are shortened by ``shorten`` (wholesale funding).
        """
        sg = SEGMENTS[p.seg]
        sev = self.cfg.effective_severity
        shorten = sg.shorten * min(1.0, s / sev) * min(1.0, sev) if s > 0 else 0.0
        p.mat = self._mat(self._draw_tenor(p.tenor[0], p.tenor[1], shorten))
        if sg.kind in ("level", "security"):
            # supplemental flows re-originate around their persistent level; a maturing
            # bond is replaced by a bond of the same class (the book keeps its duration)
            return
        old = p.amount
        if p.seg == "dw" and s == 0:
            new_amt = 0.0  # discount-window borrowing is repaid once the stress has passed
        else:
            if s > 0 and sg.nonroll > 0:
                p.smult *= max(0.0, 1.0 - sg.nonroll * s)
            trend = p.trend0 * math.exp(sg.drift * (self.k - p.k0)) * p.smult
            new_amt = trend * math.exp(sg.vol * self.rng.normal() - 0.5 * sg.vol**2) if sg.vol else trend
        p.amount = p.base = p.level = new_amt
        if p.side == "L":
            self.cash += (new_amt - old) * self._usd(p)
        elif p.side == "A":
            self.cash -= (new_amt - old) * self._usd(p)

    def _treasury(self, s: float) -> None:
        """Keep reserves in band: buy/sell Treasuries (BAU) or borrow (stress)."""
        res = self.reserve_pos.amount + self.cash
        target = self.reserve_target
        if s == 0:
            if res > 1.20 * target:
                amt = res - target
                p = self.add("I.A.1", amt, 1, dict(collateral_class="A-1-Q", treasury_control="Y", accounting_designation="Available-for-Sale"), "security", (730, 2555), None, lv_ratio=0.98)[0]
                p.mat = self._mat(self._draw_tenor(730, 2555))
                p.base = amt / self.price
                self.ust.append(p)
                self.cash -= amt
            elif res < 0.85 * target:
                need = target - res
                for p in sorted([q for q in self.ust if q.amount > 1 and q.attrs.get("accounting_designation") == "Available-for-Sale"], key=lambda q: (q.mat or dt.date.max, q.pos_id)):
                    take = min(need, p.amount - 1.0)
                    p.base -= take / self.price
                    p.amount = p.base * self.price
                    self.cash += take
                    need -= take
                    if need <= 0:
                        break
                if need > 0:
                    raise SynthError(f"{self.day}: Treasury portfolio exhausted in business as usual (need {need:.0f})")
            return
        # Stress: reserves are allowed to fall towards a lower floor; the shortfall is met
        # mostly by selling AFS HQLA securities (HQLA drawdown) and partly by short-dated
        # borrowing (FHLB, discount window = O.S.6, repo of agency MBS -> encumbrance).
        floor = target * (1.0 - 0.45 * min(1.0, s))
        if res >= floor:
            return
        need = floor - res
        borrow = 0.20 * need
        sell = need - borrow
        sold = self._sell_hqla(sell)
        borrow += sell - sold  # anything that could not be sold must be borrowed
        fhlb_amt, dw_amt, repo_amt = 0.40 * borrow, 0.30 * borrow, 0.30 * borrow
        fhlb_cap = self.cap_fhlb.amount * (self.cap_fhlb.lv_ratio or 0.0)
        fhlb_ok = min(fhlb_amt, max(0.0, fhlb_cap - 500))
        dw_amt += fhlb_amt - fhlb_ok
        avail_mbs = sum(q.amount for q in self.mbs) - self._claims_by_class().get("G-2-Q", 0.0)
        repo_ok = min(repo_amt, max(0.0, 0.8 * avail_mbs / 1.05))
        dw_amt += repo_amt - repo_ok
        dw_cap = self.cap_dw.amount * (self.cap_dw.lv_ratio or 0.0)
        if dw_amt > dw_cap - 200:
            raise SynthError(f"{self.day}: stress funding need exceeds discount-window capacity ({dw_amt:.0f} > {dw_cap:.0f}); lower the severity")
        if fhlb_ok > 1:
            p = self.add("O.S.5", fhlb_ok, 1, dict(counterparty="GSE", collateral_class="L-1", treasury_control="Y", settlement="Bilateral", rehypothecated="N"), "fhlb", (14, 60), "L", cv_ratio=1.40)[0]
            p.mat = self._mat(self._draw_tenor(14, 60))
            self.fhlb.append(p)
            self.cash += fhlb_ok
        if dw_amt > 1:
            p = self.add("O.S.6", dw_amt, 1, dict(sub_product="Federal Reserve Bank", counterparty="Central Bank", collateral_class="L-10", treasury_control="Y", settlement="Other", rehypothecated="N"), "dw", (1, 28), "L", cv_ratio=1.50)[0]
            p.mat = self._mat(self._draw_tenor(1, 28))
            self.cash += dw_amt
        if repo_ok > 1:
            p = self.add("O.S.1", repo_ok, 1, dict(counterparty="Bank", collateral_class="G-2-Q", treasury_control="Y", settlement="Triparty", rehypothecated="N"), "sec_repo_fse", (7, 30), "L", cv_ratio=1.05)[0]
            p.mat = self._mat(self._draw_tenor(7, 30))
            self.own_repo.append(p)
            self.cash += repo_ok
        self.events.append({"date": self.day.isoformat(), "sold_hqla": round(sold, 2), "fhlb": round(fhlb_ok, 2), "discount_window": round(dw_amt, 2), "repo": round(repo_ok, 2)})

    def _sell_hqla(self, amount: float) -> float:
        """Sell AFS Treasuries, then agency MBS, keeping a margin over encumbrance claims; returns the amount sold."""
        if amount <= 0:
            return 0.0
        claims = self._claims_by_class()
        left = amount
        for pool, cc in ((self.ust, "A-1-Q"), (self.mbs, "G-2-Q")):
            total = sum(q.amount for q in pool)
            free = total - 1.25 * claims.get(cc, 0.0) - 0.25 * total
            for p in sorted([q for q in pool if q.amount > 1 and q.attrs.get("accounting_designation") == "Available-for-Sale"], key=lambda q: (q.mat or dt.date.max, q.pos_id)):
                if left <= 0 or free <= 0:
                    break
                take = min(left, p.amount - 1.0, free)
                p.base -= take / self.price
                p.amount = p.base * self.price
                self.cash += take
                left -= take
                free -= take
        return amount - left

    # ------------------------------------------------------------------ encumbrance
    def _claims(self) -> list[tuple[str, float, str, str | None]]:
        """Claims on owned securities: (collateral class, market value, encumbrance type, effective bucket)."""
        out: list[tuple[str, float, str, str | None]] = []
        for p in self.positions:
            if p.amount <= 0:
                continue
            if (p in self.own_repo or p.pid == "O.S.2" or p.pid == "O.S.11") and p.mat is not None:
                out.append((p.attrs["collateral_class"], p.amount * (p.cv_ratio or 1.0), "Securities Financing Transaction", self._bucket(p.mat)))
            elif p.pid == "O.S.4":
                out.append((p.attrs["collateral_class"], p.amount * (p.cv_ratio or 1.0), "Securities Financing Transaction", self._bucket(p.mat) if p.mat else None))
            elif p.pid == "S.DC.8" and p.attrs.get("collateral_class") == "A-1-Q":
                out.append(("A-1-Q", p.amount, "Derivative VM", None))
            elif p.pid in ("S.DC.5", "S.DC.12") and p.attrs.get("collateral_class") == "A-1-Q":
                out.append(("A-1-Q", p.amount, "Derivative IM and DFC" if p.pid == "S.DC.5" else "Other IM and DFC", None))
        return out

    def _claims_by_class(self) -> dict[str, float]:
        """Total claims on owned securities (encumbrance) by collateral class."""
        agg: dict[str, float] = {}
        for cc, v, _, _ in self._claims():
            agg[cc] = agg.get(cc, 0.0) + v
        return agg

    def _bucket(self, mat: dt.date) -> str:
        """FR 2052a maturity bucket label of a maturity date, counted from today."""
        days = (mat - self.day).days
        return buckets.bucket_for_days(days) if days >= 1 else buckets.DAY_BUCKETS[0]

    # ------------------------------------------------------------------ snapshot
    def snapshot(self) -> dict[str, pd.DataFrame]:  # noqa: C901
        """Build the 13 FR 2052a tables (plus Comments) for the current day."""
        d = self.day
        ent = self.firm.reporting_entity
        rows: dict[str, list[dict[str, Any]]] = {t: [] for t in vocab.tables()}
        # Source rows (Decision D-116): beside every row we keep where it came from
        # (the position id and how the row was made), so the workbook can rebuild
        # each FR 2052a record's amounts from the rows behind it. ``srcs[t][i]``
        # describes ``rows[t][i]``; nothing here changes the records themselves.
        srcs: dict[str, list[dict[str, Any]]] = {t: [] for t in vocab.tables()}

        def mat_src(q: Pos) -> dict[str, Any]:
            """The position's maturity as a source system holds it: a type (TERM, OPEN or PERPETUAL) and dates (Decision D-122)."""
            if q.mode == "open":
                out = {"maturity_type": "OPEN", "maturity_date": None}
            elif q.mode == "perpetual":
                out = {"maturity_type": "PERPETUAL", "maturity_date": None}
            elif q.mode == "rel":
                out = {"maturity_type": "TERM", "maturity_date": d + dt.timedelta(days=q.rel_days)}
            else:
                out = {"maturity_type": "TERM", "maturity_date": q.mat}
            out["forward_start_date"] = d + dt.timedelta(days=q.fs_rel) if q.fs_rel is not None else None
            return out

        claims = self._claims()
        claims_cc: dict[str, float] = {}
        for cc, v, _, _ in claims:
            claims_cc[cc] = claims_cc.get(cc, 0.0) + v
        holdings_cc: dict[str, float] = {}
        largest: dict[str, Pos] = {}
        for p in self.positions:
            if p.pid == "I.A.1" and p.amount > 0:
                cc = p.attrs["collateral_class"]
                holdings_cc[cc] = holdings_cc.get(cc, 0.0) + p.amount
                if cc not in largest or p.amount > largest[cc].amount:
                    largest[cc] = p
        net_factor: dict[str, float] = {}
        for cc, v in claims_cc.items():
            h = holdings_cc.get(cc, 0.0)
            if v > 0.97 * h:
                raise SynthError(f"{d}: encumbrance claims on {cc} ({v:.0f}) exceed holdings ({h:.0f})")
            net_factor[cc] = 1.0 - v / h
        # loan pledges for FHLB / discount window
        fhlb_out = sum(p.amount for p in self.positions if p.pid == "O.S.5")
        dw_out = sum(p.amount for p in self.positions if p.pid == "O.S.6")
        fhlb_eff = self._longest_bucket("O.S.5")
        dw_eff = self._longest_bucket("O.S.6")
        pledged: dict[int, tuple[str, str]] = {}
        for pool, need, eff in (("FHLB", fhlb_out * 1.40, fhlb_eff), ("DW", dw_out * 1.50, dw_eff)):
            if need <= 0 or eff is None:
                continue
            acc = 0.0
            for p in sorted((q for q in self.positions if q.pledge == pool and q.amount > 0), key=lambda q: q.pos_id):
                if acc >= need:
                    break
                pledged[p.pos_id] = ("Securities Financing Transaction", eff)
                acc += p.amount
            if acc < need:
                raise SynthError(f"{d}: {pool} pledge pool too small ({acc:.0f} < {need:.0f})")
        self.cap_fhlb.amount = max(0.0, self.fhlb_pool - fhlb_out * 1.40)
        self.cap_dw.amount = max(0.0, self.dw_pool - dw_out * 1.50)

        def base_row(p: Pos) -> dict[str, Any]:
            """The common fields of one output record (entity, product, attributes)."""
            r: dict[str, Any] = {"reporting_entity": ent, "product": p.pid}
            r.update({k: v for k, v in p.attrs.items() if v is not None})
            t = p.table
            cols = set(schema.table_columns(t))
            if "currency" in cols:
                r.setdefault("currency", "USD")
            if "converted" in cols:
                r["converted"] = "False"
            if "internal" in cols:
                r["internal"] = "N"
            if "business_line" in cols:
                r["business_line"] = _business_line(p.pid, p.attrs)
            if "counterparty_id" in cols and p.cpid is not None:
                r["counterparty_id"] = p.cpid
            if "maturity_bucket" in cols:
                r["maturity_bucket"] = self._mat_label(p)
            if p.fs_rel is not None:
                fsb = buckets.bucket_for_days(p.fs_rel)
                r["forward_start_bucket"] = fsb
            if p.eff is not None and "effective_maturity_bucket" in cols:
                r["effective_maturity_bucket"] = p.eff
            return r

        mb_by_id = {p.pos_id: p for p in self.matched_book}
        for p in self.positions:
            if p.amount <= 0 and p.pid not in ("S.B.5",):
                continue
            t = p.table
            r = base_row(p)
            amt = p.amount
            if t == "I.A":
                if p.pid == "I.A.1":
                    amt = p.amount * net_factor.get(p.attrs["collateral_class"], 1.0)
                r["market_value"] = amt
                r["lendable_value"] = amt * (p.lv_ratio if p.lv_ratio is not None else 1.0)
                if p.fs_rel is not None:
                    r["forward_start_amount"] = amt
            elif t in ("S.DC", "S.L", "S.I"):
                r["market_value"] = amt
            elif t == "S.FX":
                r["maturity_amount_currency1"] = amt
                r["maturity_amount_currency2"] = amt * (p.ccy2_ratio or 1.0)
                if p.fs_rel is not None:
                    r["forward_start_amount_currency1"] = amt * (p.ccy2_ratio or 1.0)
                    r["forward_start_amount_currency2"] = amt
                r.pop("currency", None)
            else:
                r["maturity_amount"] = amt
                if p.cv_ratio is not None and "collateral_value" in schema.table_columns(t):
                    r["collateral_value"] = amt * p.cv_ratio
                if p.pos_id in pledged and t in ("I.U", "I.S"):
                    r["encumbrance_type"], r["effective_maturity_bucket"] = pledged[p.pos_id]
                if p.pos_id in mb_by_id:
                    r["effective_maturity_bucket"] = r["maturity_bucket"]
                if p in self.sec_borrow_short:
                    r["effective_maturity_bucket"] = buckets.OPEN
            rows[t].append(r)
            srcs[t].append({"source_id": f"POS-{p.pos_id:06d}", "source_kind": "position", "segment": p.seg, **mat_src(p)})
            if p.pos_id in mb_by_id:  # matched-book repo leg (collateral received is re-used)
                rows["O.S"].append(
                    {
                        "reporting_entity": ent, "product": "O.S.1", "maturity_amount": amt * 0.98, "maturity_bucket": r["maturity_bucket"],
                        "collateral_class": p.attrs["collateral_class"], "collateral_value": amt * (p.cv_ratio or 1.0), "treasury_control": "N",
                        "internal": "N", "business_line": "Markets", "settlement": "FICC", "rehypothecated": "Y", "counterparty": "Financial Market Utility",
                        "counterparty_id": f"FMU-{(p.pos_id % 3) + 1:04d}", "currency": "USD", "converted": "False",
                    }
                )
                srcs["O.S"].append({"source_id": f"POS-{p.pos_id:06d}", "source_kind": "matched-book re-use leg of the position", "segment": p.seg,
                                    **mat_src(p), "forward_start_date": None})
        # I.A.7 encumbered owned securities
        for cc, v, etype, eff in claims:
            src = largest.get(cc)
            if src is None:
                raise SynthError(f"{d}: claim on {cc} without holdings")
            rows["I.A"].append(
                {
                    "reporting_entity": ent, "product": "I.A.7", "market_value": v, "lendable_value": 0.0,
                    "maturity_bucket": self._mat_label(src), "collateral_class": cc, "treasury_control": "N",
                    "accounting_designation": src.attrs.get("accounting_designation", "Available-for-Sale"), "encumbrance_type": etype,
                    "effective_maturity_bucket": eff, "business_line": "Treasury", "currency": src.attrs.get("currency", "USD"), "converted": "False",
                }
            )
            srcs["I.A"].append({"source_id": f"CLAIM-{cc}-{etype}", "source_kind": f"encumbrance claim on {cc} holdings ({etype})", "segment": src.seg,
                                **mat_src(src), "forward_start_date": None})
        out: dict[str, pd.DataFrame] = {}
        source_frames: list[pd.DataFrame] = []
        for t in vocab.tables():
            key_map: dict[tuple[str, ...], str] = {}
            out[t] = _finalize(t, rows[t], key_map)
            source_frames.append(_source_frame(t, rows[t], srcs[t], key_map))
        #: The source rows of the latest snapshot (one row per pre-aggregation row; see :func:`_source_frame`).
        self.last_sources = pd.concat(source_frames, ignore_index=True)
        out[schema.COMMENTS_TABLE] = _comments(ent)
        return out

    def _longest_bucket(self, pid: str) -> str | None:
        """Maturity bucket of the longest-dated live position of a product."""
        mats = [p.mat for p in self.positions if p.pid == pid and p.amount > 0 and p.mat is not None]
        return self._bucket(max(mats)) if mats else None

    def _mat_label(self, p: Pos) -> str:
        """Maturity bucket label of a position (Open, Perpetual or the bucket of its maturity date)."""
        if p.mode == "open":
            return buckets.OPEN
        if p.mode == "perpetual":
            return buckets.PERPETUAL
        if p.mode == "rel":
            return buckets.bucket_for_days(p.rel_days)
        assert p.mat is not None
        days = (p.mat - self.day).days
        if days < 1:
            raise SynthError(f"{self.day}: position {p.pos_id} ({p.pid}) has matured but was not rolled")
        return buckets.bucket_for_days(days)

    # ------------------------------------------------------------------ run
    def run(self) -> Iterator[tuple[dt.date, dict[str, pd.DataFrame]]]:
        """Yield (date, snapshot) for every business day of the history, oldest first.

        Reading tip: ``yield`` makes this a generator (it hands back one date's
        snapshot at a time as the caller loops, instead of building all of them in
        memory first).
        """
        for k, d in enumerate(self.dates):
            if k > 0:
                self.k = k
                self.step(d)
            else:
                self.day = d
            yield d, self.snapshot()


def _comments(ent: str) -> pd.DataFrame:
    """Comments table: descriptions the instructions require for "Other" products (spec 01 §7 item 13)."""
    items = [
        ("I.O", "I.O.9", None, "Synthetic: other contractual inflows are fee receivables from custody clients."),
        ("I.S", "I.S.6", None, "Synthetic: other secured loans (rehypothecatable) are term loans to an insurer secured by IG corporate bonds."),
        ("I.S", "I.S.8", None, "Synthetic: residential mortgages, CRE and auto loans secured by the financed property."),
        ("I.U", "I.U.6", None, "Synthetic: C&I term loans, consumer instalment loans, fund finance and municipal loans."),
        ("O.W", "O.W.19", None, "Synthetic: other unsecured financing is a deferred purchase price payable."),
        ("O.D", "O.D.14", None, "Synthetic: third-party deposits placed by a fintech partner on behalf of retail customers."),
        ("O.D", "O.D.15", None, "Synthetic: official checks, money orders and merchant credits."),
        ("O.S", "O.S.11", None, "Synthetic: secured financing from a pension fund against IG corporate bonds with rehypothecation rights."),
        ("O.O", "O.O.22", None, "Synthetic: other cash outflow is an expected legal settlement payment."),
    ]
    df = pd.DataFrame(
        [{"record_id": f"Comments-{i + 1:06d}", "reporting_entity": ent, "collection": c, "product": p, "sub_product": sp, "comments": txt} for i, (c, p, sp, txt) in enumerate(items)],
        columns=["record_id", "reporting_entity", "collection", "product", "sub_product", "comments"],
    )
    return df


def _row_key(r: dict[str, Any], keys: list[str]) -> tuple[str, ...]:
    """The aggregation key of one row: its non-numeric values as text (Risk Weight to 6 significant digits)."""
    return tuple("" if r.get(c) is None else (f"{r[c]:.6g}" if isinstance(r.get(c), float) else str(r[c])) for c in keys)


def _finalize(table: str, rows: list[dict[str, Any]], key_map: dict[tuple[str, ...], str] | None = None) -> pd.DataFrame:
    """Aggregate rows with identical non-numeric values (Appendix I), round, drop sub-floor rows, assign record ids.

    ``key_map``, when given, is filled with aggregation key -> record id, so the
    source rows can be tied to the record they were added into (Decision D-116).
    """
    cols = [c for c in schema.table_columns(table) if c != "record_id"]
    num = set(schema.numeric_columns(table))
    if not rows:
        return schema.empty_frame(table)
    unknown = {k for r in rows for k in r} - set(cols)
    if unknown:
        raise SynthError(f"{table}: generator produced unknown columns {sorted(unknown)}")
    keys = [c for c in cols if c not in num or c == "risk_weight"]
    sum_cols = [c for c in cols if c in num and c != "risk_weight"]
    agg: dict[tuple[str, ...], list[float]] = {}
    first: dict[tuple[str, ...], dict[str, Any]] = {}
    for r in rows:
        k = _row_key(r, keys)
        vals = agg.setdefault(k, [math.nan] * len(sum_cols))
        if k not in first:
            first[k] = {c: r.get(c) for c in keys}
        for j, c in enumerate(sum_cols):
            v = r.get(c)
            if v is not None and not (isinstance(v, float) and math.isnan(v)):
                vals[j] = float(v) if math.isnan(vals[j]) else vals[j] + float(v)
    recs = []
    for k, vals in agg.items():
        rec = dict(first[k])
        for j, c in enumerate(sum_cols):
            rec[c] = None if math.isnan(vals[j]) else round(vals[j], 2)
        recs.append(rec)
    amount_cols = [c for c in ("market_value", "maturity_amount", "collateral_value", "maturity_amount_currency1") if c in sum_cols]
    if amount_cols:
        recs = [r for r in recs if max(abs(r[c]) if r[c] is not None else 0.0 for c in amount_cols) >= 0.01]

    def sort_key(r: dict[str, Any]) -> tuple[Any, ...]:
        """Sort order of records: product number, then maturity bucket, then the key fields (fixed order gives identical files)."""
        b = r.get("maturity_bucket")
        return (
            int(r["product"].split(".")[2]),
            buckets.bucket_order(b) if b else -1,
            tuple("" if r.get(c) is None else str(r.get(c)) for c in keys),
        )

    recs.sort(key=sort_key)
    g = pd.DataFrame(recs, columns=cols)
    for c in cols:
        if c in num:
            g[c] = pd.to_numeric(g[c], errors="coerce").astype("float64")
        else:
            g[c] = g[c].astype("object").where(g[c].notna(), None)
    g.insert(0, "record_id", [f"{table}-{i + 1:06d}" for i in range(len(g))])
    if key_map is not None:
        for rec, rid in zip(recs, g["record_id"]):
            key_map[_row_key(rec, keys)] = rid
    return g.reset_index(drop=True)


#: Record id given to a source row whose record was dropped below the 0.01 reporting floor.
BELOW_FLOOR = "(below 0.01 floor, not reported)"


def _source_frame(table: str, rows: list[dict[str, Any]], srcs: list[dict[str, Any]], key_map: dict[tuple[str, ...], str]) -> pd.DataFrame:
    """One table's source rows: where each row came from, the record it was added into, and its unrounded amounts.

    Why: traceability (Decision D-116). A reviewer must be able to rebuild every
    FR 2052a amount from the rows behind it; the workbook's Source tab sums these
    rows by record id with live formulas.
    Inputs: the table code, the generator's rows before aggregation, the source
    description of each row (same order) and the key -> record id map filled by
    :func:`_finalize`. Output: a DataFrame (a table of rows and columns, from the
    pandas library) with columns table, record_id, source_id, source_kind,
    segment, the maturity as a source system holds it (maturity_type,
    maturity_date, forward_start_date), the table's numeric amount columns (Risk
    Weight excluded: it is part of the key, not an amount) and the row's key
    fields as ``key:<field>`` columns.
    Example: two retail deposit positions of 10.004 and 5.003 with the same
    fields give two source rows that both point at record O.D-000001 = 15.01.
    """
    num = set(schema.numeric_columns(table))
    cols = [c for c in schema.table_columns(table) if c != "record_id"]
    keys = [c for c in cols if c not in num or c == "risk_weight"]
    sum_cols = [c for c in cols if c in num and c != "risk_weight"]
    out = []
    for r, s in zip(rows, srcs, strict=True):
        d = {"table": table, "record_id": key_map.get(_row_key(r, keys), BELOW_FLOOR), **s}
        for c in sum_cols:
            v = r.get(c)
            d[c] = None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)
        # The row's descriptive (key) fields as the generator set them (Decision D-122); the workbook turns
        # product, sub-product, counterparty and collateral class into source codes and maps them back.
        for c in keys:
            v = r.get(c)
            d[f"key:{c}"] = None if v is None or (isinstance(v, float) and math.isnan(v)) else v
        out.append(d)
    meta = ["table", "record_id", "source_id", "source_kind", "segment", "maturity_type", "maturity_date", "forward_start_date"]
    return pd.DataFrame(out, columns=meta + sum_cols + [f"key:{c}" for c in keys])


def products_generated(snapshots: list[dict[str, pd.DataFrame]]) -> list[str]:
    """FR 2052a products that appear in any of the snapshots, in product-id order."""
    seen: set[str] = set()
    for snap in snapshots:
        for t, df in snap.items():
            if t in vocab.tables() and not df.empty:
                seen.update(df["product"].unique())
    order = list(vocab.products_by_pid())
    return [p for p in order if p in seen]


def load_synth_config(path: str | Path) -> SynthConfig:
    """Load the ``synthetic:`` section of the YAML configuration (defaults when absent)."""
    from .config import load_yaml

    return SynthConfig.from_dict(load_yaml(path).get("synthetic"))
