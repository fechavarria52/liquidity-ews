"""Load, validate, version and hash the ILST configuration files (``config/ilst/*.yaml``).

Plain-English summary:
    Every ILST parameter (shock curves, haircuts, daily caps, management
    actions, horizons, survival target, buffer settings) lives in YAML files
    (YAML: a plain-text settings format of "key: value" lines and indented
    lists), never in code. This module checks those files against a schema
    (the agreed shape: which keys, which types, which ranges), refuses
    unknown keys, and records each file's version and SHA-256 hash (a short
    fingerprint of the file's contents; any change to the file changes it)
    so every run can say exactly which parameters it used.

    What goes in: the YAML files. What comes out: an ``IlstConfig`` of
    validated ``ConfigFile`` objects, or an ``IlstConfigError`` listing every
    problem.

Regulatory basis:
    12 CFR 252.35(a)(4) / 252.157(a)(4) planning horizons (overnight, 30
    days, 90 days, 1 year); 252.35(a)(5)(iii) (no drawdown of purchased
    lines within 30 days); 252.35(b)(3)(v) (diversification exemption).
    Decision D-80 (illustrative parameters, approval needed).

How it fits:
    Loaded by ilst/run.py; hashes go to the run record and the audit log
    (controls/audit.py).

Details:

Three kinds of file, each with ``kind`` and ``schema_version`` at the top:

* ``settings`` (``config/ilst/settings.yaml``) - horizons, survival target,
  scenario and action files, HQLA asset classes, buffer and reverse-stress settings;
* ``scenario`` (one per scenario, e.g. ``idiosyncratic.yaml``) - the parameters
  of every behavioural shock module and of HQLA monetisation;
* ``actions`` (``actions.yaml``) - the management-action set.

Validation is a small declarative schema (no new dependency): every key is
typed, ranged and either required or optional; **unknown keys are an error**
(a typo must not silently fall back to a default). Curves are mappings
``day -> cumulative share`` with days in 1..365 and non-decreasing shares in
[0, 1]. A file that fails validation raises :class:`IlstConfigError` listing
every problem with its path in the document.

Every loaded file carries its ``version`` (from the file) and the SHA-256 of
its bytes (``sha256``), which the run record and the audit log store.

All parameter values in the shipped files are ILLUSTRATIVE: they need
calibration and approval by the firm (spec 04 Part B; docs/decisions.md D-80).
"""

from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# Repository root (three folders up) and the default config folder.
ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DIR = ROOT / "config" / "ilst"
SCHEMA_VERSION = 1

CP_GROUPS = ("ANY", "RETAIL", "FSE", "NFWE", "CENTRAL_BANK", "NULL")
INSURED = ("ANY", "FDIC", "Uninsured", "Other")
COLLATERAL = ("ANY", "L1", "L2A", "L2B", "NON_HQLA", "NONE")
MODULE_NAMES = ("deposit_decay", "wholesale_rollover", "collateral_triggers", "facility_drawdown", "inflow_rollover")
ACTION_TYPES = ("repo_hqla", "secured_borrowing", "curtail_relending", "asset_sale")
SCENARIO_TYPES = ("IDIOSYNCRATIC", "MARKET_WIDE", "COMBINED", "OTHER")


class IlstConfigError(ValueError):
    """An ILST configuration file is invalid."""


# ----------------------------------------------------------------- spec helpers
# One-letter helpers that build schema entries: S string, N number, I integer,
# B true/false, L list, M mapping (a dictionary with named keys).
# Reading tip: ``**kw`` collects extra named arguments (``**kwargs`` style),
# e.g. ``S(enum=("A", "B"))`` gives {"type": "str", "enum": ("A", "B")}.
def S(**kw: Any) -> dict[str, Any]:
    """Schema entry for a text value."""
    return {"type": "str", **kw}


def N(lo: float | None = None, hi: float | None = None, **kw: Any) -> dict[str, Any]:
    """Schema entry for a number within [lo, hi]."""
    return {"type": "number", "min": lo, "max": hi, **kw}


def I(lo: int | None = None, hi: int | None = None, **kw: Any) -> dict[str, Any]:  # noqa: E743
    """Schema entry for a whole number within [lo, hi]."""
    return {"type": "int", "min": lo, "max": hi, **kw}


def B() -> dict[str, Any]:
    """Schema entry for true / false."""
    return {"type": "bool"}


def L(items: dict[str, Any], min_len: int = 0) -> dict[str, Any]:
    """Schema entry for a list whose items follow ``items``."""
    return {"type": "list", "items": items, "min_len": min_len}


def M(keys: dict[str, tuple[dict[str, Any], bool]], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Mapping with fixed keys ``{name: (spec, required)}``; ``extra`` = spec of free-named values (e.g. classes)."""
    return {"type": "map", "keys": keys, "extra": extra}


CURVE = {"type": "curve"}
SEG_KEYS = {
    "products": (L(S(), 1), False),
    "tables": (L(S(enum=("O.D", "O.W", "O.S", "I.U", "I.S", "I.O", "O.O")), 1), False),
    "counterparty_group": (S(enum=CP_GROUPS), False),
    "insured": (S(enum=INSURED), False),
    "collateral": (S(enum=COLLATERAL), False),
    "label": (S(), False),
}

# Header keys every file must carry: kind, schema version, version, owner, approval status, illustrative flag.
META = {
    "kind": (S(), True),
    "schema_version": (I(1, 1), True),
    "version": (S(), True),
    "owner": (S(), True),
    "approval_status": (S(), True),
    "illustrative": (B(), True),
    "notes": (S(), False),
}

SETTINGS_SPEC = M({
    **META,
    "horizons": (M({}, extra=I(1, 365)), True),
    "survival_target_days": (I(1, 365), True),
    "scenario_files": (L(S(), 1), True),
    "actions_file": (S(), True),
    "asset_classes": (M({}, extra=M({"collateral_classes": (L(S(), 1), True), "diversification_exempt": (B(), True),
                                     "level": (S(enum=("L1", "L2A", "L2B")), True)})), True),
    "buffer": (M({"need_measure": (S(enum=("day30", "peak")), True), "concentration_limit": (N(0, 1), True),
                  "include_pledged_undrawn_hqla": (B(), True),
                  "governing_value": (S(enum=("lower_of_discounted_and_monetisable_30d", "discounted_value")), True),
                  "exclude_payment_services_collateral": (B(), True), "payment_services_sub_products": (L(S(), 0), True)}), True),
    "reverse_stress": (M({"multiplier_max": (N(1, 1000), True), "tolerance": (N(1e-9, 0.1), True), "max_iter": (I(10, 1000), True)}), True),
    "hqla_sale_priority_post_action": (I(0, 1000), True),
})

SCENARIO_SPEC = M({
    **META,
    "scenario_id": (S(), True),
    "scenario_type": (S(enum=SCENARIO_TYPES), True),
    "name": (S(), True),
    "regulation_ref": (S(), True),
    "modules": (M({
        "deposit_decay": (M({"enabled": (B(), True), "segments": (L(M({**SEG_KEYS, "curve": (CURVE, True)}), 1), True)}), True),
        "wholesale_rollover": (M({"enabled": (B(), True), "segments": (L(M({**SEG_KEYS, "curve": (CURVE, True)}), 1), True)}), True),
        "collateral_triggers": (M({
            "enabled": (B(), True),
            "downgrade_notches": (I(0, 4), True),
            "downgrade_day": (I(0, 365), True),
            "posting_days": (I(1, 30), True),
            "loss_of_rehypothecation": (B(), True),
            "trigger_deposit_runoff": (N(0, 1), True),
            "mtm_collateral_share": (N(0, 1), True),
            "required_deliverables_share": (N(0, 1), True),
        }), True),
        "facility_drawdown": (M({"enabled": (B(), True), "segments": (L(M({**SEG_KEYS, "curve": (CURVE, True)}), 1), True),
                                 "purchased_lines_draw_after_30d": (N(0, 1), True)}), True),
        "inflow_rollover": (M({"enabled": (B(), True), "segments": (L(M({**SEG_KEYS, "relend_share": (N(0, 1), True)}), 1), True),
                               "open_assets_inflow": (N(0, 1), True)}), True),
    }), True),
    "hqla_monetisation": (M({"classes": (M({}, extra=M({"haircut": (N(0, 1), True), "daily_cap_mv": (N(0, None), True),
                                                        "settlement_lag_days": (I(0, 30), True)})), True)}), True),
})

ACTION_SPEC = M({
    "id": (S(), True),
    "type": (S(enum=ACTION_TYPES), True),
    "description": (S(), True),
    "enabled": (B(), True),
    "scenarios": (L(S(), 1), True),
    "start_day": (I(0, 365), True),
    "priority": (I(0, 1000), False),
    "classes": (L(S(), 1), False),
    "haircut": (N(0, 1), False),
    "daily_cap": (N(0, None), False),
    "settlement_lag_days": (I(0, 30), False),
    "source": (S(), False),
    "availability_share": (N(0, 1), False),
    "counterparty_groups": (L(S(enum=CP_GROUPS), 1), False),
    "tables": (L(S(enum=("I.U", "I.S", "I.O")), 1), False),
    "amount_cap": (N(0, None), False),
})
ACTIONS_SPEC = M({**META, "actions": (L(ACTION_SPEC), True)})

#: Keys each action type needs (beyond the common ones).
ACTION_REQUIRED = {
    "repo_hqla": ("classes", "haircut", "daily_cap", "priority"),
    "secured_borrowing": ("source", "availability_share", "daily_cap", "priority"),
    "curtail_relending": ("counterparty_groups", "tables"),
    "asset_sale": ("haircut", "daily_cap", "settlement_lag_days", "priority"),
}


# ----------------------------------------------------------------- validator
def _check(obj: Any, spec: dict[str, Any], path: str, probs: list[str]) -> None:
    """Check one value against its schema entry, appending problems (with their path, e.g. "scenario.modules.x") to ``probs``.

    Calls itself for lists and mappings (a recursive check) so the whole document is covered.
    """
    t = spec["type"]
    if t == "str":
        if not isinstance(obj, str):
            probs.append(f"{path}: expected a string, got {type(obj).__name__}")
        elif spec.get("enum") and obj not in spec["enum"]:
            probs.append(f"{path}: {obj!r} not in {list(spec['enum'])}")
    elif t == "bool":
        if not isinstance(obj, bool):
            probs.append(f"{path}: expected true/false, got {obj!r}")
    elif t in ("number", "int"):
        ok = isinstance(obj, int) if t == "int" else isinstance(obj, (int, float))
        if isinstance(obj, bool) or not ok:
            probs.append(f"{path}: expected {'an integer' if t == 'int' else 'a number'}, got {obj!r}")
            return
        if spec.get("min") is not None and obj < spec["min"]:
            probs.append(f"{path}: {obj} below minimum {spec['min']}")
        if spec.get("max") is not None and obj > spec["max"]:
            probs.append(f"{path}: {obj} above maximum {spec['max']}")
    elif t == "list":
        if not isinstance(obj, list):
            probs.append(f"{path}: expected a list")
            return
        if len(obj) < spec.get("min_len", 0):
            probs.append(f"{path}: needs at least {spec['min_len']} item(s)")
        for i, x in enumerate(obj):
            _check(x, spec["items"], f"{path}[{i}]", probs)
    elif t == "map":
        if not isinstance(obj, dict):
            probs.append(f"{path}: expected a mapping")
            return
        keys = spec["keys"]
        for k, (sub, req) in keys.items():
            if k not in obj:
                if req:
                    probs.append(f"{path}.{k}: required key missing")
                continue
            _check(obj[k], sub, f"{path}.{k}", probs)
        for k in obj:
            if k in keys:
                continue
            if spec.get("extra") is None:
                probs.append(f"{path}.{k}: unknown key")
            else:
                _check(obj[k], spec["extra"], f"{path}.{k}", probs)
    elif t == "curve":
        if not isinstance(obj, dict) or not obj:
            probs.append(f"{path}: a curve is a non-empty mapping day -> cumulative share")
            return
        prev_d, prev_v = 0, 0.0
        for d in sorted(obj, key=lambda x: (not isinstance(x, int), x if isinstance(x, int) else 0)):
            v = obj[d]
            if isinstance(d, bool) or not isinstance(d, int) or not 1 <= d <= 365:
                probs.append(f"{path}: curve day {d!r} must be an integer in 1..365")
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1:
                probs.append(f"{path}[{d}]: cumulative share {v!r} must be within [0, 1]")
                continue
            if v < prev_v:
                probs.append(f"{path}[{d}]: cumulative share {v} decreases (day {prev_d}: {prev_v})")
            prev_d, prev_v = d, v
    else:  # pragma: no cover
        raise AssertionError(t)


def validate_document(doc: Any, kind: str) -> list[str]:
    """Problems of one parsed YAML document of ``kind`` (empty = valid).

    After the shape check, rule-based checks: catch-all segments, no I.O.4
    drawdown segment (12 CFR 252.35(a)(5)(iii)), unique action ids, required
    action keys, a Level 1 asset class, the four planning horizons.
    """
    spec = {"settings": SETTINGS_SPEC, "scenario": SCENARIO_SPEC, "actions": ACTIONS_SPEC}[kind]
    probs: list[str] = []
    _check(doc, spec, kind, probs)
    if probs:
        return probs
    if doc["kind"] != kind:
        probs.append(f"{kind}.kind: file declares kind {doc['kind']!r}, expected {kind!r}")
    if kind == "scenario":
        mods = doc["modules"]
        for m in ("deposit_decay", "wholesale_rollover", "facility_drawdown", "inflow_rollover"):
            segs = mods[m]["segments"]
            if not any(len(set(s) - {"label", "curve", "relend_share"}) == 0 for s in segs):
                probs.append(f"scenario.modules.{m}.segments: needs a catch-all segment (no products/tables/filters) so every record is covered")
        for i, s in enumerate(mods["facility_drawdown"]["segments"]):
            if "I.O.4" in s.get("products", []):
                probs.append(f"scenario.modules.facility_drawdown.segments[{i}]: I.O.4 (committed lines purchased) cannot be a drawdown segment; "
                             "use purchased_lines_draw_after_30d (no value within 30 days, 12 CFR 252.35(a)(5)(iii))")
    if kind == "actions":
        ids = [a["id"] for a in doc["actions"]]
        if len(set(ids)) != len(ids):
            probs.append("actions: action ids must be unique")
        for i, a in enumerate(doc["actions"]):
            for k in ACTION_REQUIRED[a["type"]]:
                if k not in a:
                    probs.append(f"actions[{i}] ({a['id']}): type {a['type']} needs key {k!r}")
    if kind == "settings":
        lv = {c["level"] for c in doc["asset_classes"].values()}
        if "L1" not in lv:
            probs.append("settings.asset_classes: at least one level 1 class is required")
        for h in ("overnight", "30-day", "90-day", "1-year"):
            if h not in doc["horizons"]:
                probs.append(f"settings.horizons.{h}: required (12 CFR 252.35(a)(4) / 252.157(a)(4) planning horizons)")
    return probs


# ----------------------------------------------------------------- loaded files
# Reading tip: ``@dataclass(frozen=True)`` is a decorator (a line starting with @
# that adds behaviour) making the class a dataclass (a simple named container
# for related fields) that cannot be changed after creation.
@dataclass(frozen=True)
class ConfigFile:
    """One validated file: kind, path, version, SHA-256 hash of its bytes, and its parsed contents."""

    kind: str
    path: str
    version: str
    sha256: str
    data: dict[str, Any] = field(repr=False)

    def ref(self) -> dict[str, str]:
        """Short reference (kind, path, version, hash) for run records and the audit log."""
        return {"kind": self.kind, "path": self.path, "version": self.version, "sha256": self.sha256}


def sha256_bytes(b: bytes) -> str:
    """SHA-256 hash of some bytes, as 64 hexadecimal characters."""
    return hashlib.sha256(b).hexdigest()


def parse(text: str | bytes, kind: str, path: str = "<memory>") -> ConfigFile:
    """Parse and validate YAML text; raise ``IlstConfigError`` on any problem."""
    raw = text.encode() if isinstance(text, str) else text
    try:
        doc = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise IlstConfigError(f"{path}: not valid YAML: {exc}") from exc
    probs = validate_document(doc, kind)
    if probs:
        raise IlstConfigError(f"{path}: invalid {kind} config:\n  " + "\n  ".join(probs))
    return ConfigFile(kind, path, str(doc["version"]), sha256_bytes(raw), doc)


def load_file(path: str | Path, kind: str) -> ConfigFile:
    """Read one file from disk and :func:`parse` it."""
    p = Path(path)
    if not p.exists():
        raise IlstConfigError(f"ILST config file not found: {p}")
    return parse(p.read_bytes(), kind, str(p))


def _rel(base: Path, name: str) -> Path:
    """A file name relative to the settings folder, unless it is already absolute."""
    p = Path(name)
    return p if p.is_absolute() else base / p


@dataclass(frozen=True)
class IlstConfig:
    """Settings + scenarios + actions, all validated, with versions and hashes."""

    settings: ConfigFile
    scenarios: tuple[ConfigFile, ...]
    actions: ConfigFile

    def scenario(self, scenario_id: str) -> ConfigFile:
        """The scenario file with this id (e.g. "COMBINED")."""
        for s in self.scenarios:
            if s.data["scenario_id"] == scenario_id:
                return s
        raise IlstConfigError(f"unknown scenario {scenario_id!r}; configured: {self.scenario_ids()}")

    def scenario_ids(self) -> list[str]:
        """All scenario ids, in the order the settings list them."""
        return [s.data["scenario_id"] for s in self.scenarios]

    def parameters_approved(self) -> bool:
        """True only when no settings, scenario or actions file is marked ``illustrative``.

        Why: counsel's reading (register Q-061, Decision D-142) is that a Reg YY
        buffer shortfall is a regulatory-minimum BREACH and CFP trigger on the
        *approved* stress test; on DRAFT, illustrative parameters it is flagged
        for assessment instead.
        """
        return not any(bool(f.data.get("illustrative", True)) for f in (self.settings, *self.scenarios, self.actions))

    def refs(self) -> list[dict[str, str]]:
        """References of every file (settings, scenarios, actions)."""
        return [self.settings.ref(), *[s.ref() for s in self.scenarios], self.actions.ref()]

    def config_hash(self) -> str:
        """One hash over the hashes of every file (order: settings, scenarios, actions)."""
        return sha256_bytes("".join(f"{r['kind']}:{r['sha256']}\n" for r in self.refs()).encode())


def load_config(settings_path: str | Path | None = None) -> IlstConfig:
    """Load settings, scenarios and actions, validate each, then check them against each other.

    Cross-checks: unique scenario ids; asset classes marked diversification-exempt
    hold only U.S. Treasury / agency / GSE classes (12 CFR 252.35(b)(3)(v));
    each scenario prices every asset class; actions name known classes and scenarios.
    """
    sp = Path(settings_path) if settings_path else DEFAULT_DIR / "settings.yaml"
    st = load_file(sp, "settings")
    base = sp.parent
    scen = tuple(load_file(_rel(base, f), "scenario") for f in st.data["scenario_files"])
    ids = [s.data["scenario_id"] for s in scen]
    if len(set(ids)) != len(ids):
        raise IlstConfigError(f"duplicate scenario ids: {ids}")
    acts = load_file(_rel(base, st.data["actions_file"]), "actions")
    classes = set(st.data["asset_classes"])
    from .inputs import US_EXEMPT_COLLATERAL

    probs: list[str] = []
    for cname, spec in st.data["asset_classes"].items():
        bad = sorted(set(spec["collateral_classes"]) - US_EXEMPT_COLLATERAL)
        if spec["diversification_exempt"] and bad:
            probs.append(f"{st.path}: asset class {cname} is marked diversification_exempt but holds {bad}; only U.S. Treasury / agency / GSE classes "
                         f"{sorted(US_EXEMPT_COLLATERAL)} are exempt (12 CFR 252.35(b)(3)(v))")
    for s in scen:
        mc = set(s.data["hqla_monetisation"]["classes"])
        if mc != classes:
            probs.append(f"{s.path}: hqla_monetisation.classes {sorted(mc)} must equal settings.asset_classes {sorted(classes)}")
    for a in acts.data["actions"]:
        for c in a.get("classes", []):
            if c not in classes:
                probs.append(f"{acts.path}: action {a['id']} names unknown asset class {c!r}")
        for sc in a["scenarios"]:
            if sc != "ALL" and sc not in ids:
                probs.append(f"{acts.path}: action {a['id']} names unknown scenario {sc!r}")
    if probs:
        raise IlstConfigError("inconsistent ILST configuration:\n  " + "\n  ".join(probs))
    return IlstConfig(st, scen, acts)


def with_overrides(cfg: ConfigFile, mutate) -> ConfigFile:
    """A re-validated copy of a config file after ``mutate(data)`` (used by sensitivities / tests); hash recomputed.

    ``mutate`` is a function passed in that changes the copied data, e.g. raises a haircut.
    ``copy.deepcopy`` copies nested data fully, so the original is never changed.
    """
    d = copy.deepcopy(cfg.data)
    mutate(d)
    text = yaml.safe_dump(d, sort_keys=True)
    return parse(text, cfg.kind, cfg.path + " (modified)")
