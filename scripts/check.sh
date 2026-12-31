#!/usr/bin/env bash
# Regenerate translations/en.json, then lint and test the fork inside a Home
# Assistant core checkout. This replaces the checkout's own LiteLLM integration,
# so use a checkout you can throw away.
#
# Usage: scripts/check.sh CORE_DIR   (with core's virtualenv active)
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
core=$(cd "$1" && pwd)
fork=$repo/custom_components/litellm
component=$core/homeassistant/components/litellm

rsync -a --delete --exclude __pycache__ --exclude translations "$fork/" "$component/"
cp "$repo/tests/test_ai_task_data.py" "$core/tests/components/litellm/"

cd "$core"
python -m script.translations develop --integration litellm
mkdir -p "$fork/translations"
cp "$component/translations/en.json" "$fork/translations/en.json"
if grep -F '[%key:' "$fork/translations/en.json"; then
  echo "Unresolved translation references" >&2
  exit 1
fi

ruff check "$component" tests/components/litellm
ruff format --check "$component" tests/components/litellm
pids=()
python -m script.hassfest --action validate --integration-path "$fork" & pids+=($!)
for test in tests/components/litellm/test_*.py; do
  python -m pytest "$test" -q -p no:cacheprovider --tb=short --show-capture=no --disable-warnings &
  pids+=($!)
done
status=0
for pid in "${pids[@]}"; do wait "$pid" || status=1; done
exit $status
