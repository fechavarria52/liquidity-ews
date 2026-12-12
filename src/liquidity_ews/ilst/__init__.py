"""Internal liquidity stress test (ILST) per Regulation YY: 12 CFR 252.35 (BHC) / 252.157 (U.S. IHC).

Plain-English summary:
    This package (a folder of related modules) answers "how long would the
    firm survive under stress, and is its liquidity buffer big enough?".
    Suggested reading order: run.py (the whole flow), inputs.py, engine.py,
    modules.py, funding.py, buffer.py, reverse.py, schema.py.

Modules: :mod:`.schema` (YAML configs, validation, hashes), :mod:`.inputs` (baseline FR 2052a ladder and
liquidity resources), :mod:`.modules` (pluggable behavioural shock modules), :mod:`.funding` (HQLA
monetisation with haircuts and daily caps, funding actions), :mod:`.engine` (waterfall, survival horizon,
PRE / POST management actions), :mod:`.buffer` (Reg YY buffer requirement), :mod:`.reverse` (reverse-stress
solver), :mod:`.run` (orchestration, outputs and audit logging).

All shock parameters, haircuts, caps, action capacities and thresholds in ``config/ilst/`` are ILLUSTRATIVE
and need calibration and approval by the firm.
"""
