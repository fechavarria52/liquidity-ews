"""Liquidity early-warning engine on SYNTHETIC FR 2052a data (step 2: data foundation).

Plain-English summary:
    This is the top of the ``liquidity_ews`` package (a folder of related Python
    modules that is imported as one unit). It computes the LCR, NSFR and wSTWF
    from FR 2052a-shaped data, forecasts them, runs the internal liquidity stress
    test, raises early-warning flags, and reconciles everything independently. All
    data is synthetic (made up for a fictional bank). The list below covers the
    step-2 data foundation; later packages (forecast, ilst, controls, validation,
    ews, explain, review, workbook) each have their own description.
    docs/reading_the_code.md gives a guided tour.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews --help`` lists every command.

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

# The package version, shown in outputs and the audit log.
__version__ = "0.2.0"
