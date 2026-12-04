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
Runs of one harness use --workers parallel tasks; different harnesses can run in parallel. Cost is measured per invocation (runs/costs.csv).
"""
import argparse, concurrent.futures, csv, datetime, fcntl, json, os, random, shutil, socket, subprocess, sys, threading, time, urllib.parse, urllib.request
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

# proot backend (no docker daemon, e.g. Kaggle): task images are exported once to a rootfs cache, copied per run.
CACHE = Path(os.environ.get("B1_CACHE", "/tmp/b1-cache"))
WORK = Path(os.environ.get("B1_WORK", "/tmp/b1-work"))
MIN_FREE_GB = float(os.environ.get("B1_MIN_FREE_GB", 20))
LOCAL_PROXY = os.environ.get("B1_PROXY", "http://127.0.0.1:8888")
BACKEND = os.environ.get("B1_BACKEND", "docker")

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


def pristine(image):
    """(rootfs path, image env list) of the cached export of `image`; builds it once, safe across processes."""
    base = CACHE / image.rsplit("/", 1)[-1]
    base.mkdir(parents=True, exist_ok=True)
    with open(f"{base}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not (base / "rootfs").exists():
            # Make room: drop least recently used cached images (ponytail: not guarded against another process copying one).
            old = sorted((d for d in CACHE.glob("*/rootfs") if d.parent != base), key=lambda d: (d.parent / "used").stat().st_mtime
                         if (d.parent / "used").exists() else 0)
            while old and shutil.disk_usage(CACHE).free < MIN_FREE_GB * 2**30:
                shutil.rmtree(old.pop(0))
            tmp = base / "rootfs.tmp"
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir()
            subprocess.run(["bash", "-o", "pipefail", "-c", 'crane export --platform linux/amd64 "$0:latest" - | tar -x -C "$1"',
                            image, str(tmp)], check=True)
            cfg = json.loads(sh("crane", "config", "--platform", "linux/amd64", f"{image}:latest").stdout)
            (base / "env.json").write_text(json.dumps(cfg["config"].get("Env") or []))
            tmp.rename(base / "rootfs")
        (base / "used").touch()
        return base / "rootfs", json.loads((base / "env.json").read_text())


def proot_argv(root, env, script, extra=()):
    """argv that runs `bash -c script` in the rootfs `root` with the image env plus KEY=VALUE strings in `extra`."""
    return [*os.environ.get("B1_PROOT", "proot").split(), "-0", "-r", str(root), "-b", "/proc", "-b", "/dev", "-b", "/sys", "-b", "/opt/tools",
            "-b", "/etc/resolv.conf", "-b", "/etc/hosts", "-w", "/testbed",
            # proot binds the host's /tmp and $HOME by default; keep the rootfs's own so runs stay isolated.
            "-b", f"{root}/tmp:/tmp", "-b", f"{root}/root:/root",
            "env", "-i", *env, "HOME=/root", *extra, "bash", "-c", script]


# Container operations: `box` is the docker container name, or the name of the rootfs copy under WORK.
def box_start(name, image):
    if BACKEND == "docker":
        sh("docker", "rm", "-f", name, check=False)
        sh("docker", "run", "-d", "--name", name, "--platform", "linux/amd64", *NET_ARGS,
           "-v", "b1-tools:/opt/tools:ro", "-e", "OPENROUTER_API_KEY", image, "sleep", "infinity")
    else:
        root, _ = pristine(image)
        shutil.rmtree(WORK / name, ignore_errors=True)
        WORK.mkdir(parents=True, exist_ok=True)
        sh("cp", "-a", str(root), str(WORK / name))


def box_exec(name, image, script, agent=False, check=True, **kw):
    """Run `script` in /testbed; agent=True adds the API key and the proxy settings (proot only, docker has them)."""
    kw.setdefault("stdout", subprocess.PIPE)
    if BACKEND == "docker":
        argv = ["docker", "exec", "-w", "/testbed", name, "bash", "-c", script]
    else:
        proxy = [f"{k}={LOCAL_PROXY}" for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy")]
        extra = [f"OPENROUTER_API_KEY={os.environ['OPENROUTER_API_KEY']}", "LITELLM_LOCAL_MODEL_COST_MAP=True",
                 "NO_PROXY=localhost,127.0.0.1", "no_proxy=localhost,127.0.0.1", *proxy] if agent else []
        argv = proot_argv(WORK / name, pristine(image)[1], script, extra)
    return subprocess.run(argv, check=check, text=True, stderr=kw.pop("stderr", subprocess.PIPE), **kw)


def box_put(name, local, dest):
    if BACKEND == "docker":
        sh("docker", "cp", str(local), f"{name}:{dest}")
    else:
        shutil.copy(local, f"{WORK / name}{dest}")


def box_get(name, src, local):
    if BACKEND == "docker":
        sh("docker", "cp", f"{name}:{src}", str(local), check=False)
    elif Path(f"{WORK / name}{src}").exists():
        shutil.copy(f"{WORK / name}{src}", local)


def box_remove(name):
    if BACKEND == "docker":
        sh("docker", "rm", "-f", name, check=False)
    else:
        shutil.rmtree(WORK / name, ignore_errors=True)


def run_task(harness, model, k, order, task, runs, timeout):
    tid = task["instance_id"]
    label, out = paths(runs, harness, model, k)
    out.mkdir(parents=True, exist_ok=True)
    name = f"b1-{label}-{tid}".lower().replace("/", "_")
    cmd, env = harness_cmd(harness, model)
    image = image_of(tid)
    box_start(name, image)
    try:
        # Wipe git history so the agent cannot find the future fix with `git log --all`.
        box_exec(name, image, "rm -rf .git && git init -q && git add -A && git -c user.name=b1 -c user.email=b1@b1 commit -qm base")
        tmp = out / f".{tid}.prompt.md"
        tmp.write_text(PROMPT.format(issue=task["problem_statement"]))
        box_put(name, tmp, "/tmp/prompt.md")
        tmp.unlink()

        exports = " ".join(f'export {k}="{v}";' for k, v in env.items())
        script = f'export PATH="{TOOLS_PATH}:$PATH" HOME=/root; {exports} cd /testbed && timeout {timeout} {cmd}'
        t0 = time.time()
        with open(out / f"{tid}.log", "w") as log:
            rc = box_exec(name, image, script, agent=True, check=False, stdout=log, stderr=subprocess.STDOUT,
                          stdin=subprocess.DEVNULL).returncode
        minutes = (time.time() - t0) / 60
        if harness == "mini":  # keep mini's structured trajectory next to the log
            box_get(name, "/tmp/traj.json", out / f"{tid}.traj.json")

        # Patch = everything the agent changed, minus harness droppings.
        patch = box_exec(name, image, "git add -A && git diff --cached HEAD -- . ':!.aider*' ':!.claude' ':!.opencode' ':!**/__pycache__'").stdout
        (out / f"{tid}.patch").write_text(patch)
    finally:
        box_remove(name)
    return result_row(harness, model, k, order, task, out.relative_to(runs).as_posix(), exit_code=rc,
                      minutes=round(minutes, 2), cost_usd="", patch=patch)


def preflight(harness, model, image):
    """Start one box and check that the harness binary runs there, so a broken install never costs a whole run."""
    name, binary = f"b1-preflight-{harness}", harness_cmd(harness, model)[0].split()[0]
    if BACKEND == "docker":
        sh("docker", "pull", "-q", "--platform", "linux/amd64", image)
    box_start(name, image)
    try:
        r = box_exec(name, image, f'export PATH="{TOOLS_PATH}:$PATH"; command -v {binary} && {binary} --help >/dev/null',
                     check=False, stderr=subprocess.STDOUT)
    finally:
        box_remove(name)
    if r.returncode != 0:
        sys.exit(f"preflight failed: `{binary}` does not run in {image} (exit {r.returncode}); reinstall the tools.\n{r.stdout}")


def main():
    global BACKEND
    ap = argparse.ArgumentParser()
    ap.add_argument("harness", choices=HARNESSES)
    ap.add_argument("--model", default=DEFAULT_MODEL, help="OpenRouter model id (default: B1_MODEL)")
    ap.add_argument("--repeat", type=int, default=1, help="repeats 1..N, tasks shuffled per repeat")
    ap.add_argument("--tasks", nargs="*", help="instance ids (default: all in tasks.jsonl)")
    ap.add_argument("--timeout", type=int, default=1200, help="seconds per run (default 20 min)")
    ap.add_argument("--backend", choices=["docker", "proot"], default=BACKEND, help="default: B1_BACKEND, else docker")
    ap.add_argument("--workers", type=int, default=int(os.environ.get("B1_WORKERS", 3)), help="tasks run concurrently (default: B1_WORKERS, else 3)")
    ap.add_argument("--runs-dir", default=str(HERE / "runs"))
    a = ap.parse_args()
    BACKEND = a.backend
    load_key(a.harness)
    if BACKEND == "proot":
        u = urllib.parse.urlparse(LOCAL_PROXY)
        try:
            socket.create_connection((u.hostname, u.port), timeout=5).close()
        except OSError:
            sys.exit(f"egress proxy {LOCAL_PROXY} is not reachable: run kaggle/setup.sh first")
    elif sh("docker", "start", "b1-proxy", check=False).returncode != 0:  # no-op when it is already running
        sys.exit("egress proxy b1-proxy is missing: run ./setup_network.sh first")
    runs = Path(a.runs_dir)
    runs.mkdir(parents=True, exist_ok=True)
    tasks, done = load_tasks(a.tasks), done_keys(runs)

    if not tasks:
        sys.exit("no matching tasks")
    preflight(a.harness, a.model, image_of(tasks[0]["instance_id"]))

    jobs = [(k, order, t) for k in range(1, a.repeat + 1) for order, t in enumerate(order_for(tasks, a.harness, a.model, k), 1)
            if (a.harness, a.model, t["instance_id"], str(k)) not in done]
    if not jobs:
        return print("nothing to do, all runs are already in results.csv")
    lock, recorded = threading.Lock(), []

    def job(k, order, t):
        print(f"[{a.harness} {a.model} r{k}] {t['instance_id']} ...", flush=True)
        if BACKEND == "docker":
            sh("docker", "pull", "-q", "--platform", "linux/amd64", image_of(t["instance_id"]))
        row = run_task(a.harness, a.model, k, order, t, runs, a.timeout)
        with lock:
            record(runs, row, paths(runs, a.harness, a.model, k)[1], (runs / row["patch_path"]).read_text())
            recorded.append(row)
        print("   ", t["instance_id"], {c: row[c] for c in ("exit_code", "minutes", "patch_lines")}, flush=True)

    # ponytail: cost is per invocation, runs interrupted mid-task are billed but not recorded; another process using
    # the same key at the same time is counted too.
    before, started = key_usage(), datetime.datetime.now().isoformat(timespec="seconds")
    try:
        with concurrent.futures.ThreadPoolExecutor(max(1, a.workers)) as ex:
            for f in [ex.submit(job, *j) for j in jobs]:
                f.result()
    finally:
        time.sleep(60)  # OpenRouter usage updates with a delay; 10 s missed a whole run in a test
        usd = round(key_usage() - before, 4)
        if recorded or usd > 0:
            f = runs / "costs.csv"
            new = not f.exists()
            with open(f, "a", newline="") as fh:
                w = csv.writer(fh)
                if new:
                    w.writerow("harness model usd runs started finished".split())
                w.writerow([a.harness, a.model, usd, len(recorded), started, datetime.datetime.now().isoformat(timespec="seconds")])

if __name__ == "__main__":
    main()
