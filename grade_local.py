#!/usr/bin/env python3
"""Docker-free grader: official SWE-bench-Live logic (test spec, patch apply, report) with proot rootfs copies.

  /opt/grader/bin/python grade_local.py [filter] [--workers 2] [--runs-dir runs]

Grades every <runs-dir>/*/*/r*/preds.jsonl (optional substring filter on the path); skips instances that already
have a report.json. Writes the same files as grade.sh: grades/logs/run_evaluation/b1/<label>/<id>/ and grades/<label>.b1.json.
"""
import argparse, json, shutil, signal, subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from swebench.harness.grading import get_eval_report
from swebench.harness.run_evaluation import GIT_APPLY_CMDS
from swebench.harness.test_spec.test_spec import make_test_spec

import run

TIMEOUT = 1800


def load_instances():
    gold = {d["instance_id"]: d for d in map(json.loads, open(run.HERE / "gold.jsonl"))}
    return {t["instance_id"]: {**t, **gold[t["instance_id"]]} for t in map(json.loads, open(run.HERE / "tasks.jsonl"))}


def proot(root, env, script):
    """(exit code, output) of `bash -c script` in the rootfs; exit code None on timeout."""
    p = subprocess.Popen(run.proot_argv(root, env, script), text=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        out = p.communicate(timeout=TIMEOUT)[0]
        return p.returncode, out
    except subprocess.TimeoutExpired:
        p.send_signal(signal.SIGKILL)
        subprocess.run(["pkill", "-9", "-g", str(p.pid)], check=False)
        return None, p.communicate()[0]


def grade_one(spec, pred, log_dir):
    """Mirror of official run_instance. Writes report.json on success; returns nothing."""
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "patch.diff").write_text(pred["model_patch"])
    env = run.pristine(run.image_of(spec.instance_id))[1]
    name = f"grade-{pred['model_name_or_path']}-{spec.instance_id}"
    work = run.WORK / name
    run.box_start(name, run.image_of(spec.instance_id))
    try:
        shutil.copy(log_dir / "patch.diff", work / "tmp" / "patch.diff")
        for cmd in GIT_APPLY_CMDS:
            if proot(work, env, f"{cmd} /tmp/patch.diff")[0] == 0:
                break
        else:
            return
        (log_dir / "eval.sh").write_text(spec.eval_script)
        shutil.copy(log_dir / "eval.sh", work / "eval.sh")
        rc, output = proot(work, env, "/bin/bash /eval.sh")
        (log_dir / "test_output.txt").write_text(output)
        if rc is None:
            return
        report = get_eval_report(test_spec=spec, prediction=pred, test_log_path=log_dir / "test_output.txt",
                                 include_tests_status=True)
        (log_dir / "report.json").write_text(json.dumps(report, indent=4))
    finally:
        run.box_remove(name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("filter", nargs="?", default="")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--runs-dir", default=str(run.HERE / "runs"))
    a = ap.parse_args()
    run.BACKEND = "proot"
    runs, instances = Path(a.runs_dir), load_instances()
    for preds_file in sorted(runs.glob("*/*/r*/preds.jsonl")):
        if a.filter not in str(preds_file):
            continue
        preds = {p["instance_id"]: p for p in map(json.loads, open(preds_file))}
        label = next(iter(preds.values()))["model_name_or_path"]
        logs = runs / "grades" / "logs" / "run_evaluation" / "b1" / label.replace("/", "__")
        todo = [i for i, p in preds.items() if (p["model_patch"] or "") != "" and not (logs / i / "report.json").exists()]
        print(f"grading {label}: {len(todo)} to run", flush=True)
        specs = {i: make_test_spec(instances[i], namespace="starryzhang") for i in todo}
        with ThreadPoolExecutor(a.workers) as ex:
            list(ex.map(lambda i: grade_one(specs[i], preds[i], logs / i), todo))
        # Summary, same keys and rules as swebench.harness.reporting.make_run_report.
        s = {k: set() for k in ("completed", "resolved", "unresolved", "empty_patch", "error")}
        for i, p in preds.items():
            if (p["model_patch"] or "") == "":
                s["empty_patch"].add(i)
            elif (logs / i / "report.json").exists():
                s["completed"].add(i)
                s["resolved" if json.loads((logs / i / "report.json").read_text())[i]["resolved"] else "unresolved"].add(i)
            else:
                s["error"].add(i)
        report = {"total_instances": len(instances), "submitted_instances": len(preds),
                  **{f"{k}_instances": len(v) for k, v in s.items()},
                  **{f"{k}_ids": sorted(v) for k, v in s.items()},
                  "incomplete_ids": sorted(set(instances) - set(preds)), "submitted_ids": sorted(preds), "schema_version": 2}
        (runs / "grades").mkdir(exist_ok=True)
        (runs / "grades" / f"{label.replace('/', '__')}.b1.json").write_text(json.dumps(report, indent=4))
        print({k: len(v) for k, v in s.items()}, flush=True)


if __name__ == "__main__":
    main()
