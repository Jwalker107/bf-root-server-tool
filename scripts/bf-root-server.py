#!/usr/bin/env python3
"""Launcher: run the tool straight from a checkout, with no install step.

    python scripts/bf-root-server.py whoami

It only puts this directory on sys.path so `bf_root_server` imports, then
hands over to the CLI. Installing the package (`pip install -e .`) gives the
same thing as a `bf-root-server` command; this file exists so a plugin's
slash commands can call the tool through ${CLAUDE_PLUGIN_ROOT} whether or not
anyone installed it.

The BigFix side still has to be installed: this wrapper cannot conjure
`bigfix_root_mcp`, and the error you get without it says so plainly.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from bf_root_server.cli import main
except ImportError as err:  # pragma: no cover - the install-missing path
    if "bigfix_root_mcp" in str(err):
        sys.exit(
            "bf-root-server: bigfix_root_mcp is not installed in this Python.\n"
            "  pip install -e <repo>/mcp/bigfix-root-mcp\n"
            f"Python in use: {sys.executable}\n"
            f"Import error: {err}"
        )
    raise

if __name__ == "__main__":
    sys.exit(main())
