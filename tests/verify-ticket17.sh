#!/usr/bin/env bash
set -euo pipefail
plugin=$(cd "$(dirname "$0")/.." && pwd)
: "${DSH_ROOT:?Set an existing DSH checkout}"
: "${AIDB_TEST_ROOT:?Set the external AIDB source}"
: "${AIDB_TEST_PYTHON:?Set the scientific Python interpreter}"
: "${AIDB_TASK_FIXTURES:?Set the external task fixtures}"
: "${AIDB_TEST_OVERLAY:?Set the DSH test overlay}"
: "${DSH_HOME:?Set an isolated DSH home}"
: "${AIDB_TEST_CHECKPOINT:?Set the external checkpoint}"
repo="$DSH_ROOT"
export PYTHONPATH="$plugin/python"
evidence="${AIDB_VERIFICATION_DIR:-$(mktemp -d)}"
mkdir -p "$evidence"
cd "$repo"
"$AIDB_TEST_PYTHON" -B -m unittest discover -s "$plugin/tests" -p test_task_archive.py -v 2>&1 | tee "$evidence/unit.log"
"$AIDB_TEST_PYTHON" -B -m unittest discover -s "$plugin/tests" -p test_finetune_prepare.py -v 2>&1 | tee "$evidence/finetune-unit.log"
node "$repo/node_modules/typescript/bin/tsc" -p "$plugin/tsconfig.json" 2>&1 | tee "$evidence/typecheck.log"
node --import tsx/esm "$plugin/scripts/build.mjs" "$repo" 2>&1 | tee "$evidence/build.log"
node "$repo/node_modules/typescript/bin/tsc" -p "$plugin/tsconfig.json" 2>&1 | tee "$evidence/build-check.log"
node --import tsx/esm "$plugin/tests/finetune-dsh-smoke.ts" 2>&1 | tee "$evidence/dispatch.log"
raw=$(mktemp)
trap 'rm -f "$raw"' EXIT
set +e
timeout --signal=TERM --kill-after=5 25 pnpm dsh web --patch "$AIDB_TEST_OVERLAY" --no-open --port 0 >"$raw" 2>&1
mount_status=$?
set -e
"$AIDB_TEST_PYTHON" -B "$plugin/tests/verify_finetune_mount.py" "$raw" "$evidence/mount.log" | tee "$evidence/mount.json"

[ "$mount_status" = 124 ]
