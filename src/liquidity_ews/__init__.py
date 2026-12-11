"""Liquidity early-warning engine on SYNTHETIC FR 2052a data (step 2: data foundation).

Modules:

* :mod:`liquidity_ews.reference_data` - the ten reference CSVs (package data).
* :mod:`liquidity_ews.vocab` - canonical spellings of every enumerated value.
* :mod:`liquidity_ews.buckets` - maturity-bucket helpers (day ranges, <=30-day test, ordering).
* :mod:`liquidity_ews.schema` - FR 2052a table schema and ``validate``.
* :mod:`liquidity_ews.config` - ``FirmConfig`` and its derived regulatory parameters.
* :mod:`liquidity_ews.synth` / :mod:`liquidity_ews.storage` - the deterministic generator and snapshot store.
* :mod:`liquidity_ews.rules` - the LCR / NSFR / STWF mapping-rule evaluator, coverage and overlap reports.
* :mod:`liquidity_ews.diagnostics` - rough (uncapped) ratios for calibration only.
"""

__version__ = "0.2.0"
