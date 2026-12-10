"""Export the OpenAPI document to a JSON file (used by CI and, later, TS type generation).

    python -m scripts.export_openapi [output-path]     # default: openapi.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.main import app


def main(argv: list[str]) -> None:
    output = Path(argv[1]) if len(argv) > 1 else Path("openapi.json")
    # Stable key order so the file can be diffed between commits (contract checks, BE-10).
    output.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {output}")


if __name__ == "__main__":
    main(sys.argv)
