"""Load the firm configuration (``config/firm.yaml``) and derive the category-driven regulatory settings.

Plain-English summary:
    The firm's facts (name, Category I-IV, BHC or IHC, average wSTWF, reserve
    balance requirement, as-of date, legal entities) are kept in a YAML file
    (YAML: a plain-text settings format of "key: value" lines and indented
    lists). This module reads that file into a ``FirmConfig`` object, checks
    it, and derives from it everything the rules make depend on the
    category: whether the LCR / NSFR apply, the outflow adjustment percentage
    (OAP), the RSF adjustment percentage, the LCR calculation frequency, the
    FR 2052a reporting frequency and the Appendix IV-b bucket tailoring group.

    What goes in: ``config/firm.yaml``. What comes out: a frozen
    ``FirmConfig`` the engines read. It does not compute any ratio.

Regulatory basis:
    Derived quantities and their sources:

* LCR outflow adjustment percentage - 12 CFR 249.30(c) Table 1 (spec 02 §1);
* NSFR RSF adjustment percentage - 12 CFR 249.105(b) Table 1 (spec 03 §1.2);
* LCR/NSFR applicability - 12 CFR 249.1(b)(1)(i)(A)-(E);
* FR 2052a reporting frequency and timing - FR 2052a General Instructions,
  Submission Summary (spec 01 §1.3);
* maturity-bucket tailoring group - FR 2052a Appendix IV-b (spec 01 §5.2).

Threshold edges (``docs/decisions.md`` D-11): average wSTWF is compared in USD
billions; "$75bn" tests are ``>= 75`` and "$50bn" tests are ``>= 50``, following
the rule text ("$75 billion or more", "$50 billion or more"). Exactly $50bn
therefore makes a Category IV firm subject to the LCR/NSFR at 70% and places it
in Appendix IV-b group (2), which IV-b itself leaves unassigned (">" vs "<").

    Decisions D-11 (threshold edges), D-12 (consolidated subsidiary of a
    Category III firm), D-13 (reporting frequency), D-45 and D-53 (OAP, not
    subject).

How it fits:
    Every command loads the firm configuration first; lcr.py reads
    ``lcr_outflow_adjustment_pct`` and ``reserve_balance_requirement_mn``,
    nsfr.py reads ``nsfr_rsf_adjustment_pct``, rules.py reads the legal-entity
    master, schema.py reads the tailoring group and field reliefs.

Note on parameters: the category thresholds ($50bn, $75bn) and the Table 1
percentages (100% / 85% / 70%) are written in this module, with their cites,
rather than in a reference file. The firm-specific inputs (category, average
wSTWF, reserve balance requirement) come from ``config/firm.yaml``.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import bizdays, vocab

CATEGORIES = ("I", "II", "III", "IV")
ENTITY_TYPES = ("BHC", "IHC")
# Average wSTWF thresholds in USD billions (Decision D-11): "$75 billion or more"
# (12 CFR 249.30(c), 249.105(b); FR 2052a daily reporting for Category III) and
# "$50 billion or more" (12 CFR 249.1(b)(1), Category IV applicability).
WSTWF_DAILY_THRESHOLD_BN = 75.0
WSTWF_CAT4_THRESHOLD_BN = 50.0


class ConfigError(ValueError):
    """Raised for an invalid or inconsistent firm configuration."""


# Reading tip: ``@dataclass(frozen=True)`` is a decorator (a line starting with @
# that adds behaviour to the definition below) making the class a dataclass (a
# simple named container for related fields) that cannot be changed once built.
@dataclass(frozen=True)
class LegalEntity:
    """A legal entity in the firm's legal-entity master.

    Used to resolve the Appendix VI config tokens ``{AFFIL_US_DI_SUBJECT_TO_LCR}``
    and ``{AFFIL_BANK_NOT_US_OR_NOT_SUBJECT_TO_LCR}`` (spec 02 §14) and the
    ``reporting_entity_type`` filter of App VI table 21.
    """

    name: str
    entity_type: str  # e.g. BHC, IHC, DEPOSITORY_INSTITUTION, BROKER_DEALER, OTHER
    us_depository_institution: bool = False
    subject_to_lcr: bool = False
    in_consolidation_scope: bool = True


@dataclass(frozen=True)
class ReportingFrequency:
    """FR 2052a submission frequency and timing (spec 01 §1.3)."""

    frequency: str  # "daily" or "monthly"
    due_days: int  # T+n
    due_basis: str  # "business" (T+2) or "calendar" (T+10)

    def __str__(self) -> str:
        """Short text form, e.g. "monthly T+2" (``__str__`` is what ``str(x)`` and printing use)."""
        return f"{self.frequency} T+{self.due_days}"


@dataclass(frozen=True)
class FirmConfig:
    """Firm-level configuration. Amounts in the data are USD millions; wSTWF here is USD billions.

    The fields are read from ``config/firm.yaml``; the ``@property`` methods
    below derive the regulatory settings from them. Reading tip: a
    ``@property`` is a method read like a field, without brackets:
    ``firm.lcr_outflow_adjustment_pct``, not ``firm.lcr_outflow_adjustment_pct()``.
    """

    name: str
    category: str
    entity_type: str
    avg_wstwf_bn: float
    reserve_balance_requirement_mn: float
    as_of_date: dt.date
    reporting_currency: str
    reporting_entity: str
    reporting_entity_type: str = "BHC"
    is_consolidated_sub_of_cat3_ge75: bool = False
    aggregate_long_buckets: bool = False
    legal_entities: tuple[LegalEntity, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        """Check the configuration as soon as it is created; any inconsistency raises ``ConfigError``."""
        # Step 1: the category and entity type must be values the rules know.
        # Categories I to IV come from the tailoring rule (12 CFR 252.5); BHC = bank
        # holding company, IHC = intermediate holding company of a foreign bank.
        if self.category not in CATEGORIES:
            raise ConfigError(f"category must be one of {CATEGORIES}, got {self.category!r}")
        if self.entity_type not in ENTITY_TYPES:
            raise ConfigError(f"entity_type must be one of {ENTITY_TYPES}, got {self.entity_type!r}")
        # Step 2: Category I means a U.S. G-SIB, which is always a BHC, never an IHC.
        if self.category == "I" and self.entity_type != "BHC":
            raise ConfigError("Category I (U.S. G-SIB, 12 CFR 252.5(b)) applies only to U.S. BHCs, not IHCs")
        # Step 3: amounts that cannot be negative. Average wSTWF (weighted short-term
        # wholesale funding, FR Y-15) drives the $50bn / $75bn tests below.
        if self.avg_wstwf_bn < 0:
            raise ConfigError("avg_wstwf_bn must be >= 0")
        if self.reserve_balance_requirement_mn < 0:
            raise ConfigError("reserve_balance_requirement_mn must be >= 0")
        # Step 4: the reporting currency must be an FR 2052a currency value.
        if self.reporting_currency not in vocab.CURRENCIES:
            raise ConfigError(f"reporting_currency must be one of {vocab.CURRENCIES}")
        # Step 5: FR 2052a has no positions for weekends or U.S. bank holidays
        # (General Instructions, Submission Summary footnote), so the as-of date must be a business day.
        if not bizdays.is_business_day(self.as_of_date):
            raise ConfigError(f"as_of_date {self.as_of_date} is not a business day (FR 2052a is not reported for weekends/holidays)")
        # Step 6: the "consolidated subsidiary of a Category III firm with $75bn or more"
        # flag only means something for a Category III firm (Decision D-12).
        if self.is_consolidated_sub_of_cat3_ge75 and self.category != "III":
            raise ConfigError("is_consolidated_sub_of_cat3_ge75 only applies to Category III firms")
        # Step 7: each legal entity name appears once, so lookups by name are unambiguous.
        # Reading tip: ``set(names)`` drops duplicates; if it is shorter than the list, a name repeats.
        names = [e.name for e in self.legal_entities]
        if len(set(names)) != len(names):
            raise ConfigError("legal entity names must be unique")

    # ------------------------------------------------------------ applicability
    @property
    def lcr_applicable(self) -> bool:
        """12 CFR 249.1(b)(1)(i): Cat I-III always; Cat IV only with avg wSTWF >= $50bn."""
        return self.category != "IV" or self.avg_wstwf_bn >= WSTWF_CAT4_THRESHOLD_BN

    @property
    def nsfr_applicable(self) -> bool:
        """12 CFR 249.1(b)(1)(i): same scope as the LCR for Board-regulated institutions."""
        return self.lcr_applicable

    def _adjustment_pct(self) -> float | None:
        """Table 1 percentage shared by the OAP (§249.30(c)) and the RSF adjustment (§249.105(b)).

        Why: both tables tailor the requirement by category in the same way
        (spec 02 §1, spec 03 §1.2; Decisions D-12, D-53).
        Example: Category III with average wSTWF of $60bn -> 0.85; the same
        firm at $75bn -> 1.00; Category IV at $40bn -> None (not subject).
        The percentages 1.00 / 0.85 / 0.70 are the Table 1 values, written here.
        """
        # Row 1 of Table 1: Category I and II firms apply the full requirement.
        if self.category in ("I", "II"):
            return 1.00
        if self.category == "III":
            # Row 2: Category III with average wSTWF of $75bn or more (or a consolidated
            # subsidiary of such a firm) is also at 100%; otherwise row 3, 85%.
            if self.avg_wstwf_bn >= WSTWF_DAILY_THRESHOLD_BN or self.is_consolidated_sub_of_cat3_ge75:
                return 1.00
            return 0.85
        # Row 4: Category IV with average wSTWF of $50bn or more applies 70%.
        if self.avg_wstwf_bn >= WSTWF_CAT4_THRESHOLD_BN:
            return 0.70
        # Category IV below $50bn is not subject to the LCR or NSFR (§249.1(b)(1)(i)(E)).
        return None

    @property
    def lcr_outflow_adjustment_pct(self) -> float | None:
        """Outflow adjustment percentage, 12 CFR 249.30(c) Table 1; None = not subject (249.1(b)(1)(i)(E))."""
        return self._adjustment_pct()

    @property
    def nsfr_rsf_adjustment_pct(self) -> float | None:
        """RSF adjustment percentage, 12 CFR 249.105(b) Table 1; None = not subject."""
        return self._adjustment_pct()

    @property
    def lcr_calculation_frequency(self) -> str | None:
        """12 CFR 249.10(a): Cat I-III each business day; Cat IV last business day of the month."""
        if not self.lcr_applicable:
            return None
        return "month_end" if self.category == "IV" else "daily"

    # ------------------------------------------------------------ FR 2052a
    @property
    def reporting_frequency(self) -> ReportingFrequency:
        """FR 2052a Submission Summary (spec 01 §1.3).

        Daily T+2: U.S. Cat I, Cat II, Cat III with wSTWF >= $75bn (and FBO Cat
        II / Cat III >= $75bn). Monthly T+2: Cat III with wSTWF < $75bn.
        Monthly T+10 (calendar days): Cat IV.
        """
        # Daily reporters first: Category I and II always report every business day.
        if self.category in ("I", "II"):
            return ReportingFrequency("daily", 2, "business")
        # Category III splits at $75bn of average wSTWF: daily at or above, monthly below.
        if self.category == "III":
            if self.avg_wstwf_bn >= WSTWF_DAILY_THRESHOLD_BN:
                return ReportingFrequency("daily", 2, "business")
            return ReportingFrequency("monthly", 2, "business")
        # Category IV: monthly, due 10 calendar days after the as-of date.
        return ReportingFrequency("monthly", 10, "calendar")

    @property
    def bucket_tailoring_group(self) -> int:
        """Appendix IV-b group: 1 = Cat I/II (all buckets); 2 = Cat III and Cat IV >= $50bn; 3 = Cat IV < $50bn."""
        if self.category in ("I", "II"):
            return 1
        if self.category == "III" or self.avg_wstwf_bn >= WSTWF_CAT4_THRESHOLD_BN:
            return 2
        return 3

    @property
    def gsib_business_line_required(self) -> bool:
        """Business Line and G-SIB fields are stated as required for U.S. Category I firms (spec 01 §1.4)."""
        return self.category == "I"

    @property
    def risk_weight_required(self) -> bool:
        """Risk Weight / Loss Absorbency relief for Cat IV with wSTWF < $50bn (spec 01 §1.4)."""
        return not (self.category == "IV" and self.avg_wstwf_bn < WSTWF_CAT4_THRESHOLD_BN)

    @property
    def sfx_required(self) -> bool:
        """S.FX is not required for Cat III with wSTWF < $75bn and Cat IV (spec 01 §1.4)."""
        return self.category in ("I", "II") or (self.category == "III" and self.avg_wstwf_bn >= WSTWF_DAILY_THRESHOLD_BN)

    # ------------------------------------------------------------ legal entities
    def entity(self, name: str) -> LegalEntity:
        """Look up one legal entity by name; raises ``ConfigError`` if it is not in the master."""
        for e in self.legal_entities:
            if e.name == name:
                return e
        raise ConfigError(f"legal entity {name!r} is not in the legal-entity master")

    def affiliates_us_di_subject_to_lcr(self) -> frozenset[str]:
        """Names resolving ``{AFFIL_US_DI_SUBJECT_TO_LCR}`` (App VI table 21, §249.32(e)(1)(i))."""
        return frozenset(e.name for e in self.legal_entities if e.us_depository_institution and e.subject_to_lcr)

    def affiliates_bank_not_us_or_not_lcr(self) -> frozenset[str]:
        """Names resolving ``{AFFIL_BANK_NOT_US_OR_NOT_SUBJECT_TO_LCR}`` (App VI tables 25-26)."""
        return frozenset(
            e.name
            for e in self.legal_entities
            if e.entity_type in ("DEPOSITORY_INSTITUTION", "FOREIGN_BANK") and not (e.us_depository_institution and e.subject_to_lcr)
        )

    def summary(self) -> dict[str, Any]:
        """Configuration plus derived values, for manifests and run logs."""
        return {
            "name": self.name,
            "category": self.category,
            "entity_type": self.entity_type,
            "avg_wstwf_bn": self.avg_wstwf_bn,
            "reserve_balance_requirement_mn": self.reserve_balance_requirement_mn,
            "as_of_date": self.as_of_date.isoformat(),
            "reporting_currency": self.reporting_currency,
            "reporting_entity": self.reporting_entity,
            "lcr_outflow_adjustment_pct": self.lcr_outflow_adjustment_pct,
            "nsfr_rsf_adjustment_pct": self.nsfr_rsf_adjustment_pct,
            "reporting_frequency": str(self.reporting_frequency),
            "bucket_tailoring_group": self.bucket_tailoring_group,
            "aggregate_long_buckets": self.aggregate_long_buckets,
        }


def _parse_date(v: Any) -> dt.date:
    """Accept a date written in the YAML as a date or as "YYYY-MM-DD" text."""
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        return dt.date.fromisoformat(v)
    raise ConfigError(f"as_of_date must be an ISO date, got {v!r}")


# The only keys allowed under ``firm:``; a misspelt key is an error, not silently ignored.
_FIRM_KEYS = {
    "name", "category", "entity_type", "avg_wstwf_bn", "reserve_balance_requirement_mn", "as_of_date",
    "reporting_currency", "reporting_entity", "reporting_entity_type", "is_consolidated_sub_of_cat3_ge75",
    "aggregate_long_buckets", "legal_entities",
}


def firm_from_dict(d: dict[str, Any]) -> FirmConfig:
    """Build a :class:`FirmConfig` from the ``firm:`` mapping of the YAML file (unknown keys are an error)."""
    # Step 1: reject misspelt or unknown keys, so a typo cannot silently fall back to a default.
    # Reading tip: ``set(d) - _FIRM_KEYS`` is set difference: the keys in the file that are not allowed.
    unknown = set(d) - _FIRM_KEYS
    if unknown:
        raise ConfigError(f"unknown firm config keys: {sorted(unknown)}")
    # Step 2: the keys that have no sensible default must be present.
    missing = {"name", "category", "entity_type", "avg_wstwf_bn", "as_of_date", "reporting_currency", "reporting_entity"} - set(d)
    if missing:
        raise ConfigError(f"missing firm config keys: {sorted(missing)}")
    # Step 3: build the legal-entity master, one LegalEntity per entry of the list.
    entities = []
    for e in d.get("legal_entities", []) or []:
        try:
            # Reading tip: ``LegalEntity(**e)`` passes each key of the dictionary
            # ``e`` as a named argument (``**kwargs`` style): name=..., entity_type=...
            entities.append(LegalEntity(**e))
        except TypeError as exc:
            raise ConfigError(f"invalid legal entity {e!r}: {exc}") from exc
    # Step 4: build the FirmConfig. Each value is converted to its expected type
    # (text, number, yes/no); optional keys take the default shown with .get(...).
    # FirmConfig.__post_init__ then runs the consistency checks above.
    return FirmConfig(
        name=str(d["name"]),
        category=str(d["category"]),
        entity_type=str(d["entity_type"]),
        avg_wstwf_bn=float(d["avg_wstwf_bn"]),
        reserve_balance_requirement_mn=float(d.get("reserve_balance_requirement_mn", 0.0)),
        as_of_date=_parse_date(d["as_of_date"]),
        reporting_currency=str(d["reporting_currency"]),
        reporting_entity=str(d["reporting_entity"]),
        reporting_entity_type=str(d.get("reporting_entity_type", d["entity_type"])),
        is_consolidated_sub_of_cat3_ge75=bool(d.get("is_consolidated_sub_of_cat3_ge75", False)),
        aggregate_long_buckets=bool(d.get("aggregate_long_buckets", False)),
        legal_entities=tuple(entities),
    )


def load_yaml(path: str | Path) -> dict[str, Any]:
    """Read a YAML file into a dictionary; the top level must be a mapping (key: value pairs).

    Reading tip: ``with open(...) as fh:`` opens the file and closes it again
    automatically when the indented block ends (a context manager).
    ``yaml.safe_load`` reads YAML without running any code embedded in it.
    """
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: top level must be a mapping")
    return data


def load_firm_config(path: str | Path) -> FirmConfig:
    """Load the ``firm:`` section of a YAML configuration file."""
    data = load_yaml(path)
    if "firm" not in data:
        raise ConfigError(f"{path}: missing 'firm' section")
    return firm_from_dict(data["firm"])


# Default location, relative to the folder the command is run from (the repository root).
DEFAULT_CONFIG_PATH = Path("config/firm.yaml")
