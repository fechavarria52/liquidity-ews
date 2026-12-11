"""Short-term forecast layer (spec 04 Part B.2).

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

__all__ = ["AssumptionError", "load_assumptions", "load_settings", "build_ladder", "run_projection"]
