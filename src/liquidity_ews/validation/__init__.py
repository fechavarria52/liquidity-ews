"""Independent challenge hooks (2LoD): sensitivities, benchmark / challenger checks, outcomes analysis,
stability checks and the Model Validation Summary Report.

Logically independent of the first-line run: it never reads first-line result files or edits
first-line configuration; it re-runs the public engine API with its own perturbations and uses
the separate Decimal re-aggregation path of :mod:`liquidity_ews.controls.reconciliation`.
"""

from .report import run_validation, to_markdown, write_report  # noqa: F401
