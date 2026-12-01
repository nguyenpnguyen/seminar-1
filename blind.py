#!/usr/bin/env python3
"""Contamination baseline: ask the model for a patch from the issue text alone, with no repository.

  python3 blind.py [--model M] [--repeat N] [--tasks ID ...]

If the model can pass a task this way, the task is probably memorized. Same output layout as run.py,
with harness name "blind". Needs OPENROUTER_API_KEY_BLIND (or OPENROUTER_API_KEY).
"""
import argparse, json, os, re, time, urllib.error, urllib.request
from pathlib import Path

from run import DEFAULT_MODEL, done_keys, load_key, load_tasks, order_for, paths, record, result_row

PROMPT = """You are fixing a bug in the GitHub repository {repo}. You cannot see the repository.
Resolve the issue below from your knowledge of the project.

Output exactly one ```diff fenced block containing a unified diff in `git diff` format, with paths
relative to the repository root (a/... and b/...), that fixes the issue. No explanation.

<issue>
{issue}
</issue>
"""


def post(body):
    """POST to OpenRouter chat completions; retry 429/5xx up to 3 times. Returns the parsed JSON."""
    for attempt in range(4):
        req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", json.dumps(body).encode(),
                                     {"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
                                      "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if (e.code != 429 and e.code < 500) or attempt == 3:
                raise
            time.sleep(2 * 3 ** attempt)


def extract_patch(text):
    """Last ```diff block, else last ``` block, else empty."""
    blocks = re.findall(r"```diff[^\n]*\n(.*?)```", text, re.S) or re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    patch = blocks[-1] if blocks else ""
    return patch + "\n" if patch and not patch.endswith("\n") else patch


def run_task(model, k, order, task, runs):
    tid = task["instance_id"]
    _, out = paths(runs, "blind", model, k)
    out.mkdir(parents=True, exist_ok=True)
    body = {"model": model, "usage": {"include": True}, "messages": [
        {"role": "user", "content": PROMPT.format(repo=task["repo"], issue=task["problem_statement"])}]}
    t0, rc, cost, patch = time.time(), 0, 0.0, ""
    try:
        resp = post(body)
        patch = extract_patch(resp["choices"][0]["message"]["content"] or "")
        cost = float((resp.get("usage") or {}).get("cost") or 0)
        log = json.dumps(resp, indent=2)
    except Exception as e:  # HTTP error, bad JSON or unexpected response shape
        rc, log = 1, f"ERROR {type(e).__name__}: {e}\n" + (e.read().decode(errors="replace")
                                                          if isinstance(e, urllib.error.HTTPError) else "")
    (out / f"{tid}.log").write_text(log)
    (out / f"{tid}.patch").write_text(patch)
    return result_row("blind", model, k, order, task, out.relative_to(runs).as_posix(), exit_code=rc,
                      minutes=round((time.time() - t0) / 60, 2), cost_usd=round(cost, 4), patch=patch)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--tasks", nargs="*")
    ap.add_argument("--runs-dir", default=str(Path(__file__).resolve().parent / "runs"))
    a = ap.parse_args()
    load_key("blind")
    runs = Path(a.runs_dir)
    runs.mkdir(parents=True, exist_ok=True)
    tasks, done = load_tasks(a.tasks), done_keys(runs)
    for k in range(1, a.repeat + 1):
        for order, t in enumerate(order_for(tasks, "blind", a.model, k), 1):
            if ("blind", a.model, t["instance_id"], str(k)) in done:
                print("skip (already in results.csv)", t["instance_id"], f"r{k}")
                continue
            print(f"[blind {a.model} r{k}] {t['instance_id']} ...", flush=True)
            row = run_task(a.model, k, order, t, runs)
            print("   ", {c: row[c] for c in ("exit_code", "minutes", "cost_usd", "patch_lines")}, flush=True)
            record(runs, row, paths(runs, "blind", a.model, k)[1], (runs / row["patch_path"]).read_text())


if __name__ == "__main__":
    main()
