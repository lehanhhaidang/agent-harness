"""Write the API's OpenAPI schema to `api/openapi.json`.

The web client is generated from this file, and CI fails when it is stale.
Run from `api/`: `uv run python -m scripts.export_openapi`. No database or
Redis is needed: building the app does not connect to either.
"""

import json
from pathlib import Path

from pydantic import SecretStr

from app import create_app
from configs import HarnessSettings

OUTPUT = Path(__file__).resolve().parents[1] / "openapi.json"
PLACEHOLDER_SECRET = "openapi-export-placeholder-key-not-a-secret"


def render_schema() -> str:
    settings = HarnessSettings(HARNESS_SECRET_KEY=SecretStr(PLACEHOLDER_SECRET), _env_file=None)
    schema = create_app(settings).openapi()
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> None:
    OUTPUT.write_text(render_schema(), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
