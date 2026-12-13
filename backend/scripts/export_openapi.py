"""Export the OpenAPI document to a JSON file (used by CI and, later, TS type generation).

python -m scripts.export_openapi [output-path]     # default: openapi.json
python -m scripts.export_openapi --contract        # refresh docs/openapi-contract-{1,2,3}.json
python -m scripts.export_openapi --snapshot        # refresh docs/openapi.json (whole API)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.api.contract import FREEZES, contract_subset
from app.main import app

DOCS = Path(__file__).resolve().parent.parent / "docs"
CONTRACT_PATH = DOCS / "openapi-contract-1.json"  # Freeze 1


def contract_path(freeze: int) -> Path:
    return DOCS / f"openapi-contract-{freeze}.json"

SNAPSHOT_PATH = DOCS / "openapi.json"


def dump(document: object) -> str:
    # Stable key order so the file can be diffed between commits (contract checks, BE-10).
    return json.dumps(document, indent=2, sort_keys=True) + "\n"


def main(argv: list[str]) -> None:
    if "--contract" in argv:
        for freeze in FREEZES:
            contract_path(freeze).write_text(
                dump(contract_subset(app.openapi(), freeze)), encoding="utf-8"
            )
            print(f"Wrote {contract_path(freeze)}")
        return
    if "--snapshot" in argv:
        SNAPSHOT_PATH.write_text(dump(app.openapi()), encoding="utf-8")
        print(f"Wrote {SNAPSHOT_PATH}")
        return
    output = Path(argv[1]) if len(argv) > 1 else Path("openapi.json")
    output.write_text(dump(app.openapi()), encoding="utf-8")
    print(f"Wrote {output}")


if __name__ == "__main__":
    main(sys.argv)
