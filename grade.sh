#!/usr/bin/env bash
# Usage: ./grade.sh [filter]  -> runs the official SWE-bench-Live grader on every runs/*/*/r*/preds.jsonl
# that has no runs/grades/<label>.b1.json yet (optional filter: substring of the preds path), then report.py.
set -euo pipefail
cd "$(dirname "$0")"
[ -d .grader ] || { uv venv -q --python 3.12 .grader && uv pip install -q -p .grader "git+https://github.com/microsoft/SWE-bench-Live@python-only"; }
mkdir -p runs/grades
for preds in runs/*/*/r*/preds.jsonl; do
  [ -f "$preds" ] || continue
  case "$preds" in *"${1:-}"*) ;; *) continue ;; esac
  label=$(python3 -I -c 'import json,sys;print(json.loads(open(sys.argv[1]).readline())["model_name_or_path"])' "$preds")
  # Regrade when runs were appended after the last grading; the grader reuses per-instance reports it already has.
  [ "runs/grades/$label.b1.json" -nt "$preds" ] && continue
  ids=$(python3 -I -c 'import json,sys;print(" ".join(json.loads(l)["instance_id"] for l in open(sys.argv[1])))' "$preds")
  echo "grading $label ($preds)"
  [ -n "${B1_DRY:-}" ] && continue
  # Task images exist only for x86_64; on Apple Silicon the grader would look for arm64 images, so force x86_64.
  (cd runs/grades && ../../.grader/bin/python -c "import platform,runpy; platform.machine=lambda:'x86_64'; runpy.run_module('swebench.harness.run_evaluation',run_name='__main__')" \
    --dataset_name SWE-bench-Live/SWE-bench-Live --split verified --namespace starryzhang \
    --predictions_path "../../$preds" --instance_ids $ids --max_workers "${B1_GRADE_WORKERS:-4}" --run_id b1)
done
if [ -f report.py ]; then uv run --script report.py; fi
