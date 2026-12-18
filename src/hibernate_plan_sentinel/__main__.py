"""Module execution entrypoint for `python3 -m hibernate_plan_sentinel`.

Exists so the CLI can run directly from a source checkout via PYTHONPATH=src
without requiring a wheel install.
"""

import sys

from hibernate_plan_sentinel.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
