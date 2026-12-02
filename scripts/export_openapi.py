"""Write the API's OpenAPI schema to apps/web/openapi.json (input for generated TypeScript types).

Run from apps/api:  .venv/Scripts/python ../../scripts/export_openapi.py
CI regenerates this file and fails if it differs from the committed copy.
"""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


def main() -> None:
    settings = Settings(
        environment="test",
        database_url="sqlite+aiosqlite:///:memory:",
        encryption_keys="v1:" + base64.b64encode(bytes(32)).decode(),  # type: ignore[arg-type]
        log_json=False,
    )
    schema = create_app(settings, start_worker=False).openapi()
    out = ROOT / "apps" / "web" / "openapi.json"
    out.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)} ({len(schema['paths'])} paths)")


if __name__ == "__main__":
    main()
