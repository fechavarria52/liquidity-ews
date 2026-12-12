"""Reference data package: the FR 2052a value lists and the LCR/NSFR/STWF mapping CSVs.

Plain-English summary:
    This folder holds the reference CSV files (plain-text tables): the FR 2052a
    value lists (Appendices I to V), the Appendix VI LCR, VII wSTWF and VIII NSFR
    mapping tables with their rates and factors, the project's supplementary rules
    and the indicator catalogue. They are where supervisory parameters live; the
    code reads them through reference_data.py instead of writing numbers in code.

The CSV files are package data and are read through :mod:`importlib.resources`
by :mod:`liquidity_ews.reference_data`. They are copies of the design-spec files
(``docs/spec``); see ``docs/decisions.md`` for how the code treats them.
"""
