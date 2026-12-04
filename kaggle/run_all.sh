#!/usr/bin/env bash
# Usage: kaggle/run_all.sh <openrouter-model>  -> runs claude and mini in parallel (3 repeats), grades, analyzes, reports.
# Needs OPENROUTER_API_KEY_CLAUDE and OPENROUTER_API_KEY_MINI in the environment. Resumable: just run it again.
set -euo pipefail
cd "$(dirname "$0")/.."
MODEL=${1:?usage: run_all.sh <model>}
RUNS=${B1_RUNS:-/kaggle/working/runs}
mkdir -p "$RUNS"
pids=()
for h in claude mini; do
  # Stop starting agents after B1_RUN_HOURS so grading and the report still fit in Kaggle's 12-hour session;
  # an interrupted run is not recorded and is redone by the next version.
  timeout "${B1_RUN_HOURS:-9}h" python3 run.py $h --model "$MODEL" --backend proot --repeat 3 --workers ${B1_WORKERS:-2} --runs-dir "$RUNS" > "$RUNS/$h.stdout.txt" 2>&1 &
  pids+=($!)
done
for p in "${pids[@]}"; do wait "$p" || echo "a harness run exited with an error, see $RUNS/*.stdout.txt"; done
/opt/grader/bin/python grade_local.py --runs-dir "$RUNS" 2>&1 | tee "$RUNS/grade.stdout.txt"
export PATH=/opt/tools/bin:$PATH
python3 analyze.py --runs-dir "$RUNS"
uv run --script report.py --runs-dir "$RUNS"
