"""Early-warning indicators (spec 04 B.1, B.3.2, B.3.6).

Plain-English summary:
    This package (a folder of related Python modules) computes the early-warning
    system (EWS): 25 indicators from FR 2052a data and the engines, plus 4 manual
    market indicators. Modules, in run order: :mod:`.metrics` (level metrics),
    :mod:`.manual` (manual inputs), :mod:`.trend` (changes and z-scores),
    :mod:`.thresholds` (the rule file), :mod:`.status` (statuses and overall
    state), :mod:`.attribution` (drivers of a change) and :mod:`.run` (ties them
    together and writes the outputs).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews ews --date 2026-12-10``
"""
