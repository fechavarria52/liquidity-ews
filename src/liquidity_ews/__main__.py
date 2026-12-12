"""``python -m liquidity_ews`` entry point.

Plain-English summary:
    When you type ``python -m liquidity_ews <command>``, Python runs this file. It
    hands over to the command-line interface (CLI, the set of typed commands) in
    cli.py and exits with its return code (0 means success).

Run it:
    ``PYTHONPATH=src python -m liquidity_ews --help``
"""

from .cli import main

raise SystemExit(main())
