#!/usr/bin/env python3
"""Run one harness on the B1 tasks, each inside its own SWE-bench-Live docker container.

  ./setup_tools.sh                     # once: harnesses into the b1-tools volume, then the egress proxy
  cp .env.example .env                 # fill in one OpenRouter key per harness, so costs never mix
  python3 run.py claude                # all 15 tasks, default model (B1_MODEL), resumes where it stopped
  python3 run.py aider --model deepseek/deepseek-v4.1-flash-1017 --repeat 3
  python3 run.py aider --tasks python-attrs__attrs-1417 --timeout 600
  python3 blind.py --model M --repeat 3  # contamination baseline: issue text only, no repository
  ./grade.sh                           # grade every runs/*/*/r*/preds.jsonl not graded yet, then report.py

Outputs in runs/<harness>/<model with / as _>/r<k>/:  <id>.log, <id>.patch, <id>.traj.json (mini),
preds.jsonl (SWE-bench format).  One row per run in runs/results.csv.
Runs of the same harness share one key, so run them one at a time; different harnesses can run in parallel.
"""
import argparse, csv, json, os, random, subprocess, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
if (HERE / ".env").exists():  # real environment variables win over .env
    for line in (HERE / ".env").read_text().splitlines():
        k, sep, v = line.partition("=")
        if sep and not k.strip().startswith("#"):
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))
TOOLS_PATH = "/opt/tools/node/bin:/opt/tools/npm/bin:/opt/tools/bin"
# Containers join an internet-less network; the only exit is the allowlist proxy (see setup_network.sh).
PROXY = "http://b1-proxy:8888"
NET_ARGS = ["--network", "b1-internal"] + [a for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy")
                                         for a in ("-e", f"{k}={PROXY}")] + [
    "-e", "NO_PROXY=localhost,127.0.0.1", "-e", "no_proxy=localhost,127.0.0.1",
    "-e", "LITELLM_LOCAL_MODEL_COST_MAP=True"]  # litellm would otherwise try GitHub for its price table

PROMPT = """You are working in a Python repository at /testbed (the current directory).
Resolve the GitHub issue below by editing the source code of the repository.

Rules:
- Make the smallest change that fixes the issue. Do not modify or delete existing tests.
- You may run code and tests. The project's dependencies are already installed.
- There is no internet access apart from the model API, so you cannot download packages or look anything up.
- Stop when you are done. Nobody will answer questions.

<issue>
{issue}
</issue>
"""

# Each harness: model -> (shell command run inside the container, extra env). The prompt is in /tmp/prompt.md.
HARNESSES = {
    "claude": lambda m: (
        'claude -p "$(cat /tmp/prompt.md)" --permission-mode dontAsk '
        '--allowedTools "Bash,Read,Edit,Write,Glob,Grep" --output-format stream-json --verbose',
        {"ANTHROPIC_BASE_URL": "https://openrouter.ai/api", "ANTHROPIC_AUTH_TOKEN": "$OPENROUTER_API_KEY",
         "ANTHROPIC_API_KEY": "", "ANTHROPIC_MODEL": m, "ANTHROPIC_DEFAULT_HAIKU_MODEL": m,
         "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"},
    ),
    "opencode": lambda m: (
        f'opencode run --standalone --auto --format json --model openrouter/{m} "$(cat /tmp/prompt.md)"', {}),
    "aider": lambda m: (
        f"aider --model openrouter/{m} --message-file /tmp/prompt.md --yes-always --no-auto-commits "
        "--no-check-update --no-show-model-warnings --analytics-disable --no-pretty --no-stream", {}),
    "mini": lambda m: (
        f'mini -t "$(cat /tmp/prompt.md)" -y --exit-immediately -m openrouter/{m} -l 0 -o /tmp/traj.json',
        {"MSWEA_CONFIGURED": "true", "MSWEA_COST_TRACKING": "ignore_errors"}),
}
DEFAULT_MODEL = os.environ.get("B1_MODEL", "anthropic/claude-haiku-5.5")
COLUMNS = "harness model repeat order instance_id level category exit_code timed_out minutes cost_usd " \
          "patch_lines empty_patch label log_path patch_path".split()


def harness_cmd(harness, model):
    return HARNESSES[harness](model)


def load_key(harness):
    """Per-harness key, else the shared one. Exposed under the name the container and key_usage read."""
    key = os.environ.get(f"OPENROUTER_API_KEY_{harness.upper()}") or os.environ.get("OPENROUTER_API_KEY")
    if not key:
        sys.exit(f"set OPENROUTER_API_KEY_{harness.upper()} (or OPENROUTER_API_KEY) in .env first")
    os.environ["OPENROUTER_API_KEY"] = key


def paths(runs, harness, model, k):
    """(label, run dir) of one repeat."""
    slug = model.replace("/", "_")
    return f"{harness}__{slug}__r{k}", Path(runs) / harness / slug / f"r{k}"


def load_tasks(names):
    tasks = [json.loads(l) for l in open(HERE / "tasks.jsonl")]
    return [t for t in tasks if not names or t["instance_id"] in names]


def done_keys(runs):
    f = Path(runs) / "results.csv"
    if not f.exists():
        return set()
    return {(r["harness"], r["model"], r["instance_id"], r["repeat"]) for r in csv.DictReader(open(f))}


def order_for(tasks, harness, model, k):
    tasks = list(tasks)
    random.Random(f"{harness}|{model}|{k}").shuffle(tasks)
    return tasks


def record(runs, row, out, patch):
    """Append the results.csv row and the preds.jsonl line of one finished run."""
    f = Path(runs) / "results.csv"
    new = not f.exists()
    with open(f, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        if new:
            w.writeheader()
        w.writerow(row)
    with open(out / "preds.jsonl", "a") as fh:
        fh.write(json.dumps({"instance_id": row["instance_id"], "model_name_or_path": row["label"],
                             "model_patch": patch}) + "\n")


def result_row(harness, model, k, order, task, out_rel, **kw):
    """results.csv row; kw: exit_code, minutes, cost_usd, patch (text)."""
    label, tid, patch = f"{harness}__{model.replace('/', '_')}__r{k}", task["instance_id"], kw.pop("patch")
    return dict(harness=harness, model=model, repeat=k, order=order, instance_id=tid, level=task["level"],
                category=task["category"], timed_out=kw["exit_code"] == 124, patch_lines=patch.count("\n"),
                empty_patch=not patch.strip(), label=label, log_path=f"{out_rel}/{tid}.log",
                patch_path=f"{out_rel}/{tid}.patch", **kw)


def sh(*cmd, check=True, **kw):
    return subprocess.run(cmd, check=check, text=True, capture_output=True, **kw)


def key_usage():
    """Total USD spent so far by the current OpenRouter key."""
    req = urllib.request.Request("https://openrouter.ai/api/v1/key",
                                 headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return float(json.load(r)["data"]["usage"])


def image_of(task_id):
    return "starryzhang/sweb.eval.x86_64." + task_id.replace("__", "_1776_").lower()


def run_task(harness, model, k, order, task, runs, timeout):
    tid = task["instance_id"]
    label, out = paths(runs, harness, model, k)
    out.mkdir(parents=True, exist_ok=True)
    name = f"b1-{label}-{tid}".lower().replace("/", "_")
    cmd, env = harness_cmd(harness, model)
    sh("docker", "rm", "-f", name, check=False)
    sh("docker", "run", "-d", "--name", name, "--platform", "linux/amd64", *NET_ARGS,
       "-v", "b1-tools:/opt/tools:ro", "-e", "OPENROUTER_API_KEY", image_of(tid), "sleep", "infinity")
    try:
        # Wipe git history so the agent cannot find the future fix with `git log --all`.
        sh("docker", "exec", "-w", "/testbed", name, "bash", "-c",
           "rm -rf .git && git init -q && git add -A && git -c user.name=b1 -c user.email=b1@b1 commit -qm base")
        tmp = out / f".{tid}.prompt.md"
        tmp.write_text(PROMPT.format(issue=task["problem_statement"]))
        sh("docker", "cp", str(tmp), f"{name}:/tmp/prompt.md")
        tmp.unlink()

        exports = " ".join(f'export {k}="{v}";' for k, v in env.items())
        script = f'export PATH="{TOOLS_PATH}:$PATH" HOME=/root; {exports} cd /testbed && timeout {timeout} {cmd}'
        before, t0 = key_usage(), time.time()
        with open(out / f"{tid}.log", "w") as log:
            rc = subprocess.run(["docker", "exec", "-w", "/testbed", name, "bash", "-c", script],
                                stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL).returncode
        minutes = (time.time() - t0) / 60
        if harness == "mini":  # keep mini's structured trajectory next to the log
            sh("docker", "cp", f"{name}:/tmp/traj.json", str(out / f"{tid}.traj.json"), check=False)

        # Patch = everything the agent changed, minus harness droppings.
        patch = sh("docker", "exec", "-w", "/testbed", name, "bash", "-c",
                   "git add -A && git diff --cached HEAD -- . ':!.aider*' ':!.claude' ':!.opencode' ':!**/__pycache__'").stdout
        (out / f"{tid}.patch").write_text(patch)
        time.sleep(10)  # OpenRouter usage updates with a short delay
        cost = key_usage() - before
    finally:
        sh("docker", "rm", "-f", name, check=False)
    return result_row(harness, model, k, order, task, out.relative_to(runs).as_posix(), exit_code=rc,
                      minutes=round(minutes, 2), cost_usd=round(cost, 4), patch=patch)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("harness", choices=HARNESSES)
    ap.add_argument("--model", default=DEFAULT_MODEL, help="OpenRouter model id (default: B1_MODEL)")
    ap.add_argument("--repeat", type=int, default=1, help="repeats 1..N, tasks shuffled per repeat")
    ap.add_argument("--tasks", nargs="*", help="instance ids (default: all in tasks.jsonl)")
    ap.add_argument("--timeout", type=int, default=1200, help="seconds per run (default 20 min)")
    ap.add_argument("--runs-dir", default=str(HERE / "runs"))
    a = ap.parse_args()
    load_key(a.harness)
    if sh("docker", "start", "b1-proxy", check=False).returncode != 0:  # no-op when it is already running
        sys.exit("egress proxy b1-proxy is missing: run ./setup_network.sh first")
    runs = Path(a.runs_dir)
    runs.mkdir(parents=True, exist_ok=True)
    tasks, done = load_tasks(a.tasks), done_keys(runs)

    for k in range(1, a.repeat + 1):
        for order, t in enumerate(order_for(tasks, a.harness, a.model, k), 1):
            if (a.harness, a.model, t["instance_id"], str(k)) in done:
                print("skip (already in results.csv)", t["instance_id"], f"r{k}")
                continue
            print(f"[{a.harness} {a.model} r{k}] {t['instance_id']} ...", flush=True)
            sh("docker", "pull", "-q", "--platform", "linux/amd64", image_of(t["instance_id"]))
            row = run_task(a.harness, a.model, k, order, t, runs, a.timeout)
            print("   ", {c: row[c] for c in ("exit_code", "minutes", "cost_usd", "patch_lines")}, flush=True)
            record(runs, row, paths(runs, a.harness, a.model, k)[1], (runs / row["patch_path"]).read_text())


if __name__ == "__main__":
    main()
