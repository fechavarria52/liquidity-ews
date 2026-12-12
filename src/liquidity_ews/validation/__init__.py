"""Independent challenge hooks (2LoD): sensitivities, benchmark / challenger checks, outcomes analysis,
stability checks and the Model Validation Summary Report.

Plain-English summary:
    This package (a folder of related Python modules) is the second line of defence
    (2LoD, the independent model validation function). Its modules:
    :mod:`.sensitivity` (shock one assumption, check the direction),
    :mod:`.checks` (benchmarks, backtest, stability), :mod:`.limitations` (pulled
    from docs/decisions.md) and :mod:`.report` (grades findings and writes the
    report). Run it with ``PYTHONPATH=src python -m liquidity_ews validate-model``.

Logically independent of the first-line run: it never reads first-line result files or edits
first-line configuration; it re-runs the public engine API with its own perturbations and uses
the separate Decimal re-aggregation path of :mod:`liquidity_ews.controls.reconciliation`.
"""

from .report import run_validation, to_markdown, write_report  # noqa: F401
