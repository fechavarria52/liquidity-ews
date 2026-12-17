"""Test the Reg YY buffer for concentrations by issuer group, sector, region and currency (12 CFR 252.35(b)(3)(v)).

Plain-English summary:
    The liquidity buffer must not hold significant concentrations "by issuer,
    business sector, region, or other factor", except cash and securities
    issued or guaranteed by the U.S., a U.S. agency or a U.S. GSE. FR 2052a has
    no issuer field, so the issuer, sector, region and currency of each buffer
    holding come from the firm's securities master, joined to the buffer
    holdings (FR 2052a I.A records). By default (Decision D-160) that is the
    front-office securities master of the as-of date
    (``source_codes.front_office_frame``): each I.A record is traced to the
    source rows it was added up from, each source row to its collateral item
    and each collateral item to a security. The issuer data there are
    SYNTHETIC (Decision D-130). Two optional files in ``config/limits.yaml``
    (a security attribute table and a holding link table) override the master.

    For each scenario and each dimension, the test adds up the discounted value
    (market value after the scenario's haircut) of the NON-EXEMPT holdings in
    each group and divides it by the whole discounted buffer. Connected issuers
    are grouped through the ``issuer_group`` column (only a grouping key: no
    single-counterparty credit limit rule is applied).

    Worked example: buffer 1,000 in total; non-exempt holdings of issuer group
    G1 worth 300; limit 25%. Share 30%, BREACH; excess 300 - 0.25 x 1,000 = 50.
    With the treatment ``exclude_excess`` the buffer becomes 950; with
    ``flag_only`` it stays 1,000 and the breach is reported.

    Each result row says one of:

    * ``NOT TESTED: no issuer data`` when no attribute data can be had for the
      date (a visible finding, never a pass), or for the part of the buffer that
      cannot be linked to a security; that part is shown as its own row with
      its amount, never spread over the linked groups;
    * ``PLACEHOLDER: not approved`` when the limit value is blank (the shares are
      still shown);
    * ``WITHIN LIMIT`` or ``BREACH`` when a value is present.

Regulatory basis:
    12 CFR 252.35(b)(3)(v) and the per-class exemption, as recorded in counsel
    register Q-058 (owner option 3, Decision D-159). CB-1-Q is treated as
    non-exempt pending counsel's confirmation (option 3). The limits live in
    ``config/limits.yaml`` (section ``buffer_concentration``); their values are
    the owner's choices of 2026-12-16 (D-165). Attribute source: Decision D-160.
    Region and currency each carry two limits (Decision D-170): one for the
    home group (``home_region`` / ``home_currency`` in the same section) and
    one that tests every other region or currency on its own. The values are
    the owner's judgment; no rule or standard sets them.

How it fits:
    Called by :func:`liquidity_ews.ilst.buffer.buffer_requirement` for every
    scenario, so the ILST, the early-warning indicators EWI-07 / EWI-20, the
    validation and the reverse stress all see the same buffer. Output table:
    ``ilst_buffer_concentration``. The securities master needs the source rows
    of the date, which ``sources.py`` explains: the deterministic generator is
    re-run (it never writes to ``data/``) and the rebuilt I.A table must have
    the same file hash as the stored one. The ILST passes the data folder in
    ``IlstInputs.data_dir``; a snapshot built in memory without a data folder
    has no master, so its result reads NOT TESTED.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

from .. import limits as LIM

ROOT = Path(__file__).resolve().parents[3]
DIMENSIONS = ("issuer_group", "sector", "region", "currency")
ATTRIBUTE_COLUMNS = ("security_id", "issuer", "issuer_group", "sector", "region", "currency")
LINK_COLUMNS = ("record_id", "security_id")
TREATMENTS = ("exclude_excess", "flag_only")
#: Scope of a region or currency limit (Decision D-170): ``all`` tests every group against the limit,
#: ``home`` only the home region or home currency, ``outside_home`` each other region or currency on its own.
SCOPES = ("all", "home", "outside_home")
#: The dimensions a scope may be set on, and the key of ``buffer_concentration`` that names the home group.
HOME_KEYS = {"region": "home_region", "currency": "home_currency"}
NOT_TESTED = "NOT TESTED: no issuer data"
NO_DATA_GROUP = "(no attribute data)"
#: Group label of the part of the buffer the securities master cannot link to a security (Decision D-160).
NOT_LINKED_GROUP = "(not linked to the securities master)"
COLUMNS = ["scenario", "limit_id", "dimension", "group", "non_exempt_value", "buffer_total", "share_of_buffer", "limit_value", "utilization",
           "excess", "excluded", "status", "approval_state", "treatment", "escalation", "citation", "attribute_source"]


def check_section(sec: Mapping[str, Any], where: str = "limits.yaml buffer_concentration") -> None:
    """Check the ``buffer_concentration`` section: known treatment and dimensions, share units, numeric values, ISO dates.

    Why: control. A typo must stop the run, not silently skip a test.
    """
    if not sec:
        return
    if sec.get("treatment", "exclude_excess") not in TREATMENTS:
        raise LIM.LimitError(f"{where}: treatment {sec.get('treatment')!r} not in {TREATMENTS}")
    # Step 1: each limit names a known dimension and scope. A region or currency may carry two limits,
    # one for the home group and one for every other group (Decision D-170); otherwise one limit per dimension.
    seen: dict[str, list[str]] = {}
    for e in sec.get("limits") or []:
        w = f"{where} {e.get('id')}"
        dim, scope = e.get("dimension"), scope_of(e)
        if dim not in DIMENSIONS:
            raise LIM.LimitError(f"{w}: dimension {dim!r} not in {DIMENSIONS}")
        if scope not in SCOPES:
            raise LIM.LimitError(f"{w}: scope {e.get('scope')!r} not in {SCOPES}")
        if scope != "all" and dim not in HOME_KEYS:
            raise LIM.LimitError(f"{w}: scope {scope} is only allowed on {sorted(HOME_KEYS)}")
        if scope != "all" and LIM.is_blank(sec.get(HOME_KEYS[dim])):
            raise LIM.LimitError(f"{w}: scope {scope} needs {HOME_KEYS[dim]} in the section")
        prev = seen.setdefault(dim, [])
        if scope in prev or (prev and "all" in prev + [scope]):
            raise LIM.LimitError(f"{w}: two limits on dimension {dim} with overlapping scope ({prev + [scope]})")
        prev.append(scope)
        LIM.check_entry({**e, "metric_definition": "share of buffer", "direction": "max"}, w, units=("share",))


def scope_of(e: Mapping[str, Any]) -> str:
    """The scope of one limit entry; a blank or missing ``scope`` means ``all`` (the D-159 behavior)."""
    v = e.get("scope")
    return "all" if LIM.is_blank(v) else str(v)


def home_groups(st: Mapping[str, Any]) -> dict[str, str]:
    """The home region and home currency of the settings, by dimension (Decision D-170).

    Why: the home market is configuration (``buffer_concentration.home_region`` and
    ``home_currency`` in ``config/limits.yaml``), never code. Settings built by
    hand that leave the keys out take them from the shipped file.
    Example: {"region": "North America", "currency": "USD"}.
    """
    out = {}
    for dim, key in HOME_KEYS.items():
        v = st.get(key) if key in st else default_settings().get(key)
        if not LIM.is_blank(v):
            out[dim] = str(v)
    return out


def settings(ls: LIM.LimitSet | None = None) -> dict[str, Any]:
    """The ``buffer_concentration`` section of the limit file (default config/limits.yaml), checked, with defaults."""
    ls = ls or LIM.load()
    sec = ls.section("buffer_concentration")
    check_section(sec)
    return {"treatment": sec.get("treatment", "exclude_excess"), "security_attributes_file": sec.get("security_attributes_file") or "",
            "holding_link_file": sec.get("holding_link_file") or "", "home_region": sec.get("home_region") or "",
            "home_currency": sec.get("home_currency") or "", "limits": list(sec.get("limits") or []), "limits_sha256": ls.sha256}


@lru_cache(maxsize=1)
def _default_settings(mtime: float) -> dict[str, Any]:
    """The shipped settings, read once per change of config/limits.yaml (``mtime`` is its modification time)."""
    return settings()


def default_settings() -> dict[str, Any]:
    """The shipped settings (config/limits.yaml), cached until the file changes.

    Reading tip: ``@lru_cache`` remembers a function's answer for the same
    arguments; passing the file's modification time makes a change reload it.
    """
    return _default_settings(LIM.DEFAULT_LIMITS.stat().st_mtime)


def _path(p: str) -> Path:
    """A path from the settings, relative to the repository root unless absolute."""
    q = Path(p)
    return q if q.is_absolute() else ROOT / q


def load_attributes(st: Mapping[str, Any], as_of: str | None = None) -> pd.DataFrame | None:
    """The attributes of each linked buffer holding (record_id, weight and the attribute columns), or None when a file is missing.

    Why: the interface to the securities master (Decision D-159). Both files
    must exist; a missing column is an error, not a silent skip. One FR 2052a
    record can stand for several securities (the snapshot sums source rows):
    the link then needs a ``market_value`` column and the record's value is
    split in proportion to it (``weight``). Without that column a record linked
    to two securities is refused, because picking one would be a guess.
    Example: link (I.A-000001, SM-1, 60) and (I.A-000001, SM-2, 40) give
    weights 0.6 and 0.4 for record I.A-000001.
    """
    a, k = st.get("security_attributes_file") or "", st.get("holding_link_file") or ""
    if not a or not k or not _path(a).exists() or not _path(k).exists():
        return None
    attrs = pd.read_csv(_path(a), dtype=str)
    link = pd.read_csv(_path(k), dtype={"record_id": str, "security_id": str, "as_of_date": str})
    for df, cols, name in ((attrs, ATTRIBUTE_COLUMNS, a), (link, LINK_COLUMNS, k)):
        miss = [c for c in cols if c not in df.columns]
        if miss:
            raise ValueError(f"{name}: missing columns {miss}")
    if "as_of_date" in link.columns and as_of is not None:
        link = link[link["as_of_date"].isna() | (link["as_of_date"] == str(as_of))]
    if attrs["security_id"].duplicated().any():
        raise ValueError(f"{a}: duplicate security_id")
    # Reading tip: ``groupby(...).transform("sum")`` gives each row the total of its group, so
    # dividing by it turns amounts into shares that add up to 1 within each record.
    if "market_value" in link.columns:
        mv = pd.to_numeric(link["market_value"], errors="raise")
        tot = mv.groupby(link["record_id"]).transform("sum")
        link = link.assign(weight=(mv / tot).where(tot > 0, 1.0 / link.groupby("record_id")["record_id"].transform("size")))
    else:
        dup = link["record_id"][link["record_id"].duplicated()]
        if not dup.empty:
            raise ValueError(f"{k}: record {dup.iloc[0]} links to several securities; add a market_value column to split it")
        link = link.assign(weight=1.0)
    return link[["record_id", "security_id", "weight"]].merge(attrs[list(ATTRIBUTE_COLUMNS)], on="security_id", how="left")


# ============================================================================ the securities master (Decision D-160)
# Reading tip: a module-level dict such as ``_CURSORS`` lives as long as the Python
# process, so it works as a cache shared by every call in the same run.
_CURSORS: dict[tuple, dict[str, Any]] = {}
_LINKS: dict[tuple[str, str], pd.DataFrame] = {}


def _rebuilt_sources(as_of: str, data_dir: Path) -> pd.DataFrame:
    """The source rows of ``as_of``, rebuilt by re-running the generator, after checking the I.A table against the manifest.

    Why: control (Decisions D-116, D-160). The link from a buffer holding to a
    security is only evidence if the rebuilt I.A records are the stored ones,
    so the SHA-256 hash (a fingerprint of the file contents) of the rebuilt I.A
    table must equal the manifest's hash for that date. The generator settings
    come from the manifest, as in ``sources.rebuild_source_rows``.
    Speed: ``sources.rebuild_source_rows`` re-runs the history from the start
    for each date (about 45 seconds for the last of 250 dates). Here one run of
    the generator is kept open per data folder and moved forward, so a run over
    many dates in date order costs one pass. Asking for an earlier date than
    the last one starts a new pass. Nothing is written to ``data/``.
    Raises ``sources.SourceRowsError`` when the date is not in the manifest or
    the hash differs.
    """
    from .. import schema, storage, synth
    from ..config import load_firm_config
    from ..sources import SourceRowsError

    man = storage.load_manifest(data_dir)
    entry = next((e for e in man["snapshots"] if e["date"] == as_of), None)
    if entry is None:
        raise SourceRowsError(f"{as_of} is not in the manifest of {data_dir}")
    st = man.get("stress", {})
    settings = (int(man["seed"]), int(man["history_business_days"]), bool(st.get("enabled", True)), float(st.get("severity", 1.0)),
                int(st.get("window_business_days") or synth.SynthConfig.stress_window_business_days))
    key = (str(Path(data_dir).resolve()), settings, str(man.get("generator_version")))
    cur = _CURSORS.get(key)
    # Step 1: start a new pass when none is open or the open one is already past the date.
    if cur is None or (cur["last"] is not None and cur["last"] >= as_of):
        seed, days, enabled, severity, window = settings
        bank = synth.SyntheticBank(load_firm_config(ROOT / "config" / "firm.yaml"),
                                   synth.SynthConfig(seed=seed, history_business_days=days, stress_enabled=enabled, stress_severity=severity,
                                                     stress_window_business_days=window))
        cur = {"bank": bank, "it": bank.run(), "last": None}
        _CURSORS[key] = cur
    # Step 2: move the generator forward to the date (each day depends on the days before it).
    tables = None
    for d, t in cur["it"]:
        cur["last"] = d.isoformat()
        if cur["last"] >= as_of:
            tables = t
            break
    if tables is None or cur["last"] != as_of:
        _CURSORS.pop(key, None)
        raise SourceRowsError(f"the generator's history does not reach {as_of}")
    # Step 3: control. Hash the rebuilt I.A table exactly as storage.write_snapshot writes it.
    text = tables["I.A"].reindex(columns=list(schema.table_columns("I.A"))).to_csv(index=False, lineterminator="\n")
    got = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if got != entry["files"].get("I.A"):
        raise SourceRowsError(f"{as_of}: rebuilt I.A hash {got[:12]} differs from the manifest's {str(entry['files'].get('I.A'))[:12]}; "
                              "the stored data come from a different seed or generator version")
    return cur["bank"].last_sources


#: The front office of the last few (data folder, snapshot) pairs; kept small because one date's tables are large.
_FRONT_OFFICE: dict[tuple[str, str], Any] = {}
_FRONT_OFFICE_KEEP = 2


def rebuilt_front_office(as_of: str, data_dir: str | Path) -> Any:
    """The front-office view (``source_codes.FrontOffice``) of ``as_of``, rebuilt and checked as in :func:`_rebuilt_sources`.

    Why: one shared route to the front office for every engine that needs a
    bank-internal attribute the FR 2052a data do not carry (Decision D-160 for
    the securities master, Decision D-171 for the NSFR flags), so the I.A hash
    control runs once and the slow rebuild is not repeated for the same date.
    Output: the FrontOffice (source rows, products, desks, customers,
    securities, collateral). Raises ``sources.SourceRowsError`` or
    ``storage.StorageError`` when the date cannot be rebuilt.
    """
    from .. import source_codes as SC, storage

    data = Path(data_dir)
    entry = next((e for e in storage.load_manifest(data)["snapshots"] if e["date"] == as_of), {})
    ck = (str(data.resolve()), str(entry.get("snapshot_sha256")) + as_of)
    if ck not in _FRONT_OFFICE:
        fo = SC.front_office_frame(_rebuilt_sources(as_of, data), as_of)
        while len(_FRONT_OFFICE) >= _FRONT_OFFICE_KEEP:
            _FRONT_OFFICE.pop(next(iter(_FRONT_OFFICE)))
        _FRONT_OFFICE[ck] = fo
    return _FRONT_OFFICE[ck]


def master_links(as_of: str, data_dir: str | Path) -> pd.DataFrame:
    """Link each FR 2052a I.A record of ``as_of`` to its securities in the front-office securities master, with weights and attributes.

    Why: the default attribute source of the 252.35(b)(3)(v) tests (Decision
    D-160). The path is record -> source rows -> collateral item -> security,
    the same links the workbook shows (Decision D-124). One record can stand
    for several securities, because the snapshot adds up source rows (FR 2052a
    Appendix I aggregation); the record's value is then split by the market
    value of its source rows. A source row with no security (for example cash
    or a loan) keeps a row with a blank ``security_id``, so its part shows as
    not linked instead of being guessed.
    Inputs: the as-of date and the data folder. Output: a DataFrame (a table
    of rows and columns, from the pandas library) with record_id, security_id,
    weight and the attribute columns, the same shape as
    :func:`load_attributes`. Cached per data folder and snapshot.
    Example: record I.A-000010 with source rows 60 in security SM-00021 and 40
    in SM-00022 gives weights 0.6 and 0.4.
    """
    from .. import storage

    data = Path(data_dir)
    entry = next((e for e in storage.load_manifest(data)["snapshots"] if e["date"] == as_of), {})
    ck = (str(data.resolve()), str(entry.get("snapshot_sha256")) + as_of)
    if ck in _LINKS:
        return _LINKS[ck].copy()
    fo = rebuilt_front_office(as_of, data)
    # Step 1: the I.A source rows and the security each one holds (through its collateral item).
    rows = fo.rows[fo.rows["record_id"].astype(str).str.startswith("I.A-")]
    sec_of = fo.collateral.set_index("collateral_id")["security_id"]
    link = pd.DataFrame({"record_id": rows["record_id"].astype(str).to_numpy(),
                         "security_id": rows["collateral_id"].map(sec_of).to_numpy(),
                         "market_value": pd.to_numeric(rows["market_value"], errors="coerce").fillna(0.0).to_numpy()})
    # Step 2: add up per record and security; a blank security stays as its own (not linked) row.
    link["security_id"] = link["security_id"].where(link["security_id"].notna(), "")
    link = link.groupby(["record_id", "security_id"], as_index=False)["market_value"].sum()
    # Step 3: weights within each record (equal split if the record has no positive market value).
    tot = link.groupby("record_id")["market_value"].transform("sum")
    n = link.groupby("record_id")["record_id"].transform("size")
    link["weight"] = (link["market_value"] / tot).where(tot > 0, 1.0 / n)
    link["security_id"] = link["security_id"].replace("", None)
    out = link[["record_id", "security_id", "weight"]].merge(fo.securities[list(ATTRIBUTE_COLUMNS)], on="security_id", how="left")
    _LINKS[ck] = out
    return out.copy()


def attribute_data(st: Mapping[str, Any], inputs: Any) -> tuple[pd.DataFrame | None, str]:
    """The attribute table for one ILST run and a plain description of where it came from (None = no issuer data).

    Why: Decision D-160. The override files in ``config/limits.yaml`` win when
    either is set (a missing file then gives NOT TESTED, never a silent fall
    back to the master); otherwise the securities master of the as-of date is
    used when the run has a data folder.
    Output: (table or None, source text), for example
    (table, "securities master 2026-12-10 (synthetic, D-130)").
    """
    from .. import storage
    from ..sources import SourceRowsError

    a, k = st.get("security_attributes_file") or "", st.get("holding_link_file") or ""
    if a or k:
        at = load_attributes(st, inputs.as_of)
        return at, (f"override files {a}; {k}" if at is not None else f"none: override file not found ({a or '(blank)'}; {k or '(blank)'})")
    data_dir = getattr(inputs, "data_dir", None)
    if data_dir is None:
        return None, "none: snapshot without a data folder, so no securities master"
    try:
        return master_links(str(inputs.as_of), data_dir), f"securities master {inputs.as_of} (synthetic, D-130)"
    except (SourceRowsError, storage.StorageError) as e:
        return None, f"none: securities master not available ({e})"


def holdings(inventory: pd.DataFrame, cash: float, haircuts: Mapping[str, float]) -> tuple[pd.DataFrame, float]:
    """Discounted value of each buffer holding under one scenario, and the whole discounted buffer (cash included).

    Example: a 100 holding of class L2A with a 15% haircut is worth 85.
    """
    h = inventory.copy()
    h["haircut"] = h["asset_class"].map(lambda c: float(haircuts[c]))
    h["buffer_value"] = h["mv_usd"] * (1.0 - h["haircut"])
    return h, float(cash) + float(h["buffer_value"].sum())


def _tests(st: Mapping[str, Any]) -> list[tuple[str, dict[str, Any], str]]:
    """The tests to run, in dimension order: (dimension, limit entry, scope); a dimension with no limit gets one untested-value entry.

    Example: BCL-03 (region, home) and BCL-05 (region, outside_home) give two
    region tests; a sector with no limit gives ("sector", {}, "all").
    """
    out = []
    for dim in DIMENSIONS:
        es = [e for e in st["limits"] if e.get("dimension") == dim]
        out += [(dim, e, scope_of(e)) for e in es] or [(dim, {}, "all")]
    return out


def assess(h: pd.DataFrame, total: float, attrs: pd.DataFrame | None, st: Mapping[str, Any], scenario: str = "",
           source: str = "", unlinked_group: str = NO_DATA_GROUP) -> dict[str, Any]:
    """Run the concentration tests on one scenario's holdings.

    Inputs: the holdings with ``record_id``, ``diversification_exempt`` and
    ``buffer_value`` (see :func:`holdings`), the whole discounted buffer, the
    attribute table of :func:`load_attributes` (None = no issuer data) and the
    settings; ``source`` says where the attributes came from and
    ``unlinked_group`` names the row for the value they do not cover. Output:
    a dict with the result rows, the amount excluded in total, whether the
    test ran, the share of the non-exempt value the attribute data cover and
    that uncovered value (``unlinked_value``).
    Why the exclusion takes the largest amount per holding across dimensions:
    one holding can be in an over-limit issuer group and an over-limit region;
    it is left out once, not twice. The same holds across the home and
    outside-home limits of one dimension (Decision D-170).
    Worked example (D-170): buffer 1,000; a EUR holding in Europe worth 150;
    home region North America at 25%, other regions at 10%. Europe is tested
    against 10%: share 15%, excess 150 - 0.10 x 1,000 = 50, BREACH. North
    America holds nothing non-exempt, so its row shows 0 and WITHIN LIMIT.
    """
    ne = h[~h["diversification_exempt"].astype(bool)][["record_id", "buffer_value"]].copy()
    rows: list[dict[str, Any]] = []
    tests = _tests(st)
    # Step 1: no issuer data: one visible NOT TESTED row per limit (per dimension when it has none).
    if attrs is None:
        for dim, e, _scope in tests:
            rows.append(_row(scenario, e, dim, NO_DATA_GROUP, float(ne["buffer_value"].sum()), total, NOT_TESTED, st, source=source))
        return {"rows": pd.DataFrame(rows, columns=COLUMNS), "excluded_total": 0.0, "tested": False, "coverage": 0.0,
                "unlinked_value": float(ne["buffer_value"].sum())}
    # Step 2: one row per holding and security; a record split over several securities is weighted.
    ne = ne.merge(attrs, on="record_id", how="left").reset_index(drop=True)
    ne["buffer_value"] = ne["buffer_value"] * ne["weight"].fillna(1.0)
    ig = ne["issuer_group"]
    ne["issuer_group"] = ig.where(ig.notna() & (ig.astype(str).str.strip() != ""), ne["issuer"])
    covered = ne["security_id"].notna()
    ne_total = float(ne["buffer_value"].sum())
    coverage = float(ne.loc[covered, "buffer_value"].sum() / ne_total) if ne_total > 0 else 1.0
    apply = st["treatment"] == "exclude_excess"
    excl = pd.Series(0.0, index=ne.index)
    home = home_groups(st) if any(sc != "all" for _d, _e, sc in tests) else {}
    for dim, e, scope in tests:
        lim = e.get("value")
        key = ne[dim].fillna("(blank)").astype(str)
        # Step 3: the holdings this limit covers. A home limit sees only the home group; an
        # outside-home limit sees every other group, each tested on its own (Decision D-170).
        inscope = covered.copy()
        if scope == "home":
            inscope &= key == home[dim]
        elif scope == "outside_home":
            inscope &= key != home[dim]
        g = ne[inscope].groupby(key[inscope])["buffer_value"].sum()
        # A scoped limit with nothing held is still shown, at 0, so the test is visibly run.
        if g.empty and scope != "all":
            g = pd.Series({home[dim] if scope == "home" else f"(none outside {home[dim]})": 0.0})
        for grp, v in g.sort_values(ascending=False).items():
            if LIM.is_blank(lim):
                rows.append(_row(scenario, e, dim, grp, float(v), total, LIM.PLACEHOLDER, st, source=source))
                continue
            # Step 4: test against the limit; the excess is the value above limit x buffer.
            L = float(lim)
            excess = max(0.0, float(v) - L * total)
            status = LIM.BREACH if excess > 0 else LIM.WITHIN
            if excess > 0 and apply:
                members = inscope & (key == grp)
                alloc = excess * ne.loc[members, "buffer_value"] / float(v)
                excl.loc[members] = np.maximum(excl.loc[members], alloc)
            rows.append(_row(scenario, e, dim, grp, float(v), total, status, st, L, excess, excess if apply else 0.0, source=source))
        # Step 5: holdings the attribute data do not cover are reported as NOT TESTED, never passed.
        if (~covered).any():
            rows.append(_row(scenario, e, dim, unlinked_group, float(ne.loc[~covered, "buffer_value"].sum()), total, NOT_TESTED, st, source=source))
    return {"rows": pd.DataFrame(rows, columns=COLUMNS), "excluded_total": float(excl.sum()), "tested": True, "coverage": coverage,
            "unlinked_value": float(ne.loc[~covered, "buffer_value"].sum())}


def _row(scenario: str, e: Mapping[str, Any], dim: str, grp: str, v: float, total: float, status: str, st: Mapping[str, Any],
         lim: float | None = None, excess: float = 0.0, excluded: float = 0.0, source: str = "") -> dict[str, Any]:
    """One result row (see :data:`COLUMNS`)."""
    share = v / total if total > 0 else np.nan
    return {"scenario": scenario, "limit_id": e.get("id", ""), "dimension": dim, "group": grp, "non_exempt_value": v, "buffer_total": total,
            "share_of_buffer": share, "limit_value": np.nan if lim is None else lim, "utilization": share / lim if lim else np.nan,
            "excess": excess, "excluded": excluded, "status": status, "approval_state": LIM.approval_state(e) if e else LIM.NOT_APPROVED,
            "treatment": st["treatment"], "escalation": LIM.ESCALATION_NOT_SET if LIM.is_blank(e.get("escalation")) else str(e["escalation"]),
            "citation": e.get("citation", "12 CFR 252.35(b)(3)(v)"), "attribute_source": source}


def for_scenario(inputs: Any, scenario: Mapping[str, Any], st: Mapping[str, Any] | None = None, scenario_id: str = "") -> dict[str, Any]:
    """Run the concentration tests for one ILST scenario of one as-of date.

    Inputs: the :class:`~liquidity_ews.ilst.inputs.IlstInputs`, the scenario's
    YAML content (for its haircuts) and the settings (None = the shipped
    config/limits.yaml). Output: the dict of :func:`assess` plus the whole
    discounted buffer and ``attribute_source`` (see :func:`attribute_data`).
    Used by the buffer requirement and the reverse stress, so both see the
    same buffer.
    """
    st = st if st is not None else default_settings()
    haircuts = {c: float(v["haircut"]) for c, v in scenario["hqla_monetization"]["classes"].items()}
    h, total = holdings(inputs.inventory, inputs.cash0, haircuts)
    attrs, source = attribute_data(st, inputs)
    group = NOT_LINKED_GROUP if source.startswith("securities master") else NO_DATA_GROUP
    res = assess(h, total, attrs, st, scenario_id, source, group)
    res["buffer_total"] = total
    res["attribute_source"] = source
    return res
