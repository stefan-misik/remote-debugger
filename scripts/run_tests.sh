#!/usr/bin/env bash
# Run every test file at the same time. Extra arguments go to unittest.
set -uo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." || exit
python=${PYTHON:-.venv/bin/python}
logs=$(mktemp -d)
trap 'rm -rf -- "$logs"' EXIT
declare -A jobs
for file in tests/test_*.py; do
    name=$(basename -- "$file" .py)
    PYGAME_HIDE_SUPPORT_PROMPT=1 "$python" -m unittest discover -s tests -p "$name.py" "$@" \
        >"$logs/$name" 2>&1 &
    jobs[$name]=$!
done
status=0
for name in "${!jobs[@]}"; do
    if wait "${jobs[$name]}"; then
        printf '%-20s %s\n' "$name" "$(grep '^Ran' "$logs/$name"), $(tail -n 1 "$logs/$name")"
    else
        status=1
        printf '%-20s FAILED\n' "$name"
        cat -- "$logs/$name"
    fi
done
exit "$status"
