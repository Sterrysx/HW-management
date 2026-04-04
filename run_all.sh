#!/usr/bin/env bash
# run_all.sh — Run all HWM check tiers sequentially and report results.
#
# Usage:
#   ./run_all.sh           # daily + weekly only  (~45s + quick sanity)
#   ./run_all.sh --monthly # full suite including monthly (~25-30 min)

set -euo pipefail

PYTHON="${PYTHON:-python3}"
MODULE="python3 -m hwm"
MONTHLY=false

for arg in "$@"; do
    case $arg in
        --monthly) MONTHLY=true ;;
        *) echo "Unknown argument: $arg"; exit 1 ;;
    esac
done

PASS=0
FAIL=0
RESULTS=()

run_check() {
    local name="$1"
    echo ""
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo " Running: $name"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    if $MODULE "$name"; then
        RESULTS+=("  ✅ $name: passed")
        PASS=$((PASS + 1))
    else
        local code=$?
        if [ $code -eq 1 ]; then
            RESULTS+=("  ⚠️  $name: warnings (exit $code)")
            PASS=$((PASS + 1))
        else
            RESULTS+=("  ❌ $name: FAILED (exit $code)")
            FAIL=$((FAIL + 1))
        fi
    fi
}

echo "HWM run_all — $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
if $MONTHLY; then
    echo "Mode: full (daily + weekly + monthly) — expect ~25-30 min"
else
    echo "Mode: quick (daily + weekly) — pass --monthly to include full stress suite"
fi

run_check daily
run_check weekly
if $MONTHLY; then
    run_check monthly
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo " Processing logs..."
$MODULE process
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo " Results"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
for r in "${RESULTS[@]}"; do
    echo "$r"
done
echo ""
echo " Passed: $PASS | Failed: $FAIL"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

[ $FAIL -eq 0 ]
