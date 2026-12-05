#!/usr/bin/env bash
# Run the steps of README.md and save their output in out/, under the names that tools/compare_expected.py reads.
#   bash tools/run.sh quick | drone-search | drone-scan | satellite-search | satellite-holdout | satellite-holdout-eye
#   bash tools/run.sh shared | long | all | compare
# quick: steps 1 and 2 and the paste check of step 3 (a few minutes; step 2 needs network access to web.archive.org).
# shared: the two videos against each other, docs/SHARED.md (about 35 minutes with 6 worker processes).
# long: the searches and scans of steps 3 and 4 and shared, one after the other (about 2 hours on one laptop).
# all: quick, long, then compare. The GitHub workflow runs the same steps.
set -euo pipefail
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$SELF")/.."
mkdir -p out
export PYTHONDONTWRITEBYTECODE=1
PY=${PYTHON:-python3}

step() {
    local name=$1
    shift
    echo "== $name: $*"
    "$@" 2>&1 | tee "out/$name.txt"
}

case "${1:-}" in
    quick)
        step step1_selftest "$PY" tools/addgrain_noise.py --selftest
        step step1_crosscheck "$PY" tools/crosscheck_c.py
        step step1_render "$PY" tools/check_render.py
        step step2_provenance "$PY" tools/check_provenance.py --out out/provenance.json
        step step2_stereo "$PY" tools/stereo_check.py --out out/stereo.csv
        step step3_paste "$PY" tools/paste_check.py --out out/paste_check.csv --png out/paste_check.png
        ;;
    drone-search)
        step drone-search "$PY" tools/drone_test.py --out out/drone_search.csv search --frame 994 --offsets 0:2048 ;;
    drone-scan)
        step drone-scan "$PY" tools/drone_test.py --out out/drone_scan.csv scan --offset 36 --step 7 ;;
    satellite-search)
        step satellite-search "$PY" tools/satellite_test.py --out out/sat_search.csv search --pictures 13:29:2 --stripe -3 ;;
    satellite-holdout)
        step satellite-holdout "$PY" tools/satellite_test.py holdout --key 29 --sv 2.05 --offset 2074 ;;
    satellite-holdout-eye)
        step satellite-holdout-eye "$PY" tools/satellite_test.py --view eye holdout --key 29 --sv 2.05 --offset 2074 ;;
    shared)
        step shared "$PY" tools/shared_noise.py --out out all ;;
    long)
        for s in drone-search drone-scan satellite-search satellite-holdout satellite-holdout-eye shared; do bash "$SELF" "$s"; done ;;
    all)
        bash "$SELF" quick
        bash "$SELF" long
        bash "$SELF" compare
        ;;
    compare)
        "$PY" tools/compare_expected.py out ;;
    *)
        sed -n '2,6p' "$SELF"
        exit 2
        ;;
esac
