"""Short-term forecast layer (spec 04 Part B.2): ladder, behavioural assumptions, projection, deposit baseline, backtest.

Plain-English summary:
    This package (a folder of related modules) looks forward from today's
    snapshot. ``__init__.py`` is the file Python runs when the package is
    imported; here it only re-exports the main functions so callers can write
    ``from liquidity_ews.forecast import build_ladder``.

Modules:

* :mod:`.ladder` - contractual cash-flow ladder day 0-90 (B.2.1);
* :mod:`.assumptions` - versioned behavioural assumptions table and settings (B.2.2);
* :mod:`.projection` - roll-forward projected LCR (daily) and NSFR (weekly) re-using the ratio engines (B.2.3);
* :mod:`.baseline` - statistical deposit baseline with empirical bands and the 2-day flag (B.2.4);
* :mod:`.backtest` - forecast vintages, MAPE / bias / coverage / Kupiec test (B.2.5).

Every method is simple enough to be re-performed with Excel formulas (B.2.6);
each module returns the intermediate tables the step-4 workbook needs.
"""

from .assumptions import AssumptionError, load_assumptions, load_settings
from .ladder import build_ladder
from .projection import run_projection

# ``__all__`` lists the names offered by ``from liquidity_ews.forecast import *``.
__all__ = ["AssumptionError", "load_assumptions", "load_settings", "build_ladder", "run_projection"]
