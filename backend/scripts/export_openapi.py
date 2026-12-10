"""Export the OpenAPI document to a JSON file (used by CI and, later, TS type generation).

python -m scripts.export_openapi [output-path]     # default: openapi.json
python -m scripts.export_openapi --contract        # refresh docs/openapi-contract-1.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.api.contract import contract_subset
from app.main import app

CONTRACT_PATH = Path(__file__).resolve().parent.parent / "docs" / "openapi-contract-1.json"


def dump(document: object) -> str:
    # Stable key order so the file can be diffed between commits (contract checks, BE-10).
    return json.dumps(document, indent=2, sort_keys=True) + "\n"


def main(argv: list[str]) -> None:
    if "--contract" in argv:
        CONTRACT_PATH.write_text(dump(contract_subset(app.openapi())), encoding="utf-8")
        print(f"Wrote {CONTRACT_PATH}")
        return
    output = Path(argv[1]) if len(argv) > 1 else Path("openapi.json")
    output.write_text(dump(app.openapi()), encoding="utf-8")
    print(f"Wrote {output}")


if __name__ == "__main__":
    main(sys.argv)
