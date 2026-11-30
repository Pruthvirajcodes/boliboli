#!/usr/bin/env bash
# Regenerates web/src/lib/api.gen.ts from the API's Pydantic models.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
(cd "$root/api" && uv run python -c "import json; from boliboli.main import app; print(json.dumps(app.openapi(), indent=1))") \
  > "$root/web/src/lib/openapi.json"
(cd "$root/tools/codegen" && bun install --silent && ./node_modules/.bin/openapi-typescript \
  "$root/web/src/lib/openapi.json" -o "$root/web/src/lib/api.gen.ts")
