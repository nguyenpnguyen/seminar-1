#!/usr/bin/env bash
# Usage: ./run_local.sh [model]  -> docker backend: runs B1_HARNESSES (default: claude mini opencode) in parallel (B1_REPEAT repeats), grades, reports.
# Needs ./setup_tools.sh once and OPENROUTER_API_KEY_<HARNESS> for each harness in .env. Resumable: just run it again.
set -euo pipefail
cd "$(dirname "$0")"
ENV_MODEL=$(sed -n "s/^B1_MODEL=//p" .env 2>/dev/null | tr -d "\"'" | tail -1)
MODEL=${1:-${B1_MODEL:-${ENV_MODEL:-anthropic/claude-haiku-5.5}}}
docker info >/dev/null 2>&1 || { echo "docker is not running"; exit 1; }
docker volume inspect b1-tools >/dev/null 2>&1 && docker container inspect b1-proxy >/dev/null 2>&1 ||
  { echo "b1-tools volume or b1-proxy container missing: run ./setup_tools.sh first"; exit 1; }
mkdir -p runs
pids=()
for h in ${B1_HARNESSES:-claude mini opencode}; do
  python3 run.py $h --model "$MODEL" --repeat "${B1_REPEAT:-3}" --workers "${B1_WORKERS:-3}" --backend docker > "runs/$h.stdout.txt" 2>&1 &
  pids+=($!)
done
for p in "${pids[@]}"; do wait "$p" || echo "a harness run exited with an error, see runs/*.stdout.txt"; done
./grade.sh
