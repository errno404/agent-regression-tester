#!/bin/sh
# Held-out experiment: 32 cases x 3 trials x 2 prompt versions = 192 real-model executions.
# Needs ART_MODEL, ART_MODEL_ID and ART_MODEL_BASE_URL (or OPENAI_API_KEY).
set -eu
cd "$(dirname "$0")/.."
test ! -e data/heldout.db || { echo "data/heldout.db exists; refusing to mix runs" >&2; exit 1; }
shasum -a 256 -c experiments/FROZEN_CASES.sha256 >/dev/null
shasum -a 256 -c experiments/FROZEN_VERSIONS.sha256
export ART_DB=data/heldout.db
uv run art run --agent incident-v1 --dataset incident-heldout --trials 3
uv run art run --agent incident-v2 --dataset incident-heldout --trials 3
uv run python experiments/analyze.py
