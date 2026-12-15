"""Run from the extracted repository, without installing anything."""
import sys
from pathlib import Path

if __name__ == "__main__":
    if sys.version_info < (3, 11):
        sys.exit("MCP Config Preflight requires Python 3.11 or newer.")
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
    from mcp_config_preflight.cli import main

    raise SystemExit(main())
