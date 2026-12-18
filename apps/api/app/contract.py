"""The API contract shared by the web app and the native apps: the OpenAPI document, written to
packages/api-contract/openapi.json. Regenerate after changing a route:  python -m app.contract
tests/test_contract.py fails while the committed file differs from the running API."""
import json
from pathlib import Path

from .config import ROOT

PATH = ROOT / "packages" / "api-contract" / "openapi.json"


def document() -> dict:
    from .main import app
    return app.openapi()


def render() -> str:
    return json.dumps(document(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    PATH.write_text(render(), encoding="utf-8", newline="\n")
    print(f"wrote {PATH} ({len(document()['paths'])} paths)")
