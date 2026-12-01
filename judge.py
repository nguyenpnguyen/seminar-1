#!/usr/bin/env python3
"""LLM judge for failure labelling and patch review (OpenRouter, stdlib only).

  python3 judge.py failures [--limit N] [--dry-run]   -> runs/failure_labels.csv
  python3 judge.py resolved [--limit N] [--dry-run]   -> runs/patch_review.csv + runs/patch_review.md

Key: OPENROUTER_API_KEY_JUDGE (fallback OPENROUTER_API_KEY); model: B1_JUDGE_MODEL (default openai/gpt-5.4-mini).
Blind-baseline runs are skipped. Existing rows (and human rater columns) are kept on re-runs.
"""
import argparse, csv, json, os, re, sys, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
if (HERE / ".env").exists():  # real environment variables win over .env
    for line in (HERE / ".env").read_text().splitlines():
        k, sep, v = line.partition("=")
        if sep and not k.strip().startswith("#"):
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))

FAIL_LABELS = ["NO_PATCH", "HARNESS_ERROR", "TIMEOUT", "WRONG_LOCATION", "RIGHT_LOCATION_WRONG_FIX",
               "INCOMPLETE_FIX", "BROKE_EXISTING_TESTS", "PATCH_NOT_APPLIED"]
LLM_FAIL_LABELS = ["WRONG_LOCATION", "RIGHT_LOCATION_WRONG_FIX", "INCOMPLETE_FIX", "BROKE_EXISTING_TESTS"]
REVIEW_LABELS = ["CORRECT", "OVERFIT", "PARTIAL"]
FAIL_HELP = """WRONG_LOCATION: the agent edited files unrelated to the gold fix.
RIGHT_LOCATION_WRONG_FIX: the agent edited the right place but the change is wrong.
INCOMPLETE_FIX: some FAIL_TO_PASS tests pass but not all (partial fix).
BROKE_EXISTING_TESTS: the fix breaks PASS_TO_PASS tests."""
REVIEW_HELP = """CORRECT: semantically equivalent to the gold fix.
OVERFIT: passes the tests but special-cases the tested inputs or is wrong in general.
PARTIAL: fixes the tested case but misses other cases the issue describes."""
COLS = ["label", "instance_id", "harness", "model", "repeat", "llm_label", "llm_rationale", "rater1_label",
        "rater2_label"]


def clip(s, n=12000):
    return s if len(s) <= n else s[:n] + "\n...[truncated]"


def call_llm(system, user, labels, cost):
    key = os.environ.get("OPENROUTER_API_KEY_JUDGE") or os.environ.get("OPENROUTER_API_KEY")
    if not key:
        sys.exit("set OPENROUTER_API_KEY_JUDGE (or OPENROUTER_API_KEY) first")
    model = os.environ.get("B1_JUDGE_MODEL", "openai/gpt-5.4-mini")
    body = json.dumps({"model": model, "temperature": 0, "usage": {"include": True},
                       "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}).encode()
    last = "no response"
    for _ in range(2):  # one retry
        try:
            req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=body, headers={
                "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=180) as r:
                d = json.load(r)
            cost[0] += float((d.get("usage") or {}).get("cost") or 0)
            txt = d["choices"][0]["message"]["content"]
            m = re.search(r"\{.*\}", txt, re.S)
            j = json.loads(m.group(0))
            if j.get("label") in labels:
                return j["label"], str(j.get("rationale", "")).replace("\n", " ")
            last = f"invalid label {j.get('label')!r}"
        except Exception as e:  # network, HTTP, JSON: retry once then give up
            last = f"{type(e).__name__}: {e}"
    return "UNPARSEABLE", last


def load_inputs(runs):
    beh = runs / "behaviors.csv"
    if not beh.exists():
        sys.path.insert(0, str(HERE))
        import analyze
        analyze.main(str(runs))
    if not beh.exists():
        print(f"no behaviors.csv in {runs} yet; run the experiment first")
        sys.exit(0)
    rows = [r for r in csv.DictReader(open(beh, newline="")) if r["harness"] != "blind"]
    gold = {}
    for l in open(HERE / "gold.jsonl"):
        d = json.loads(l)
        gold[d["instance_id"]] = d
    tasks = {}
    for l in open(HERE / "tasks.jsonl"):
        d = json.loads(l)
        tasks[d["instance_id"]] = d
    return rows, gold, tasks


def read(runs, rel):
    p = runs / rel if rel else None
    return p.read_text(errors="replace") if p and p.is_file() else ""


def test_summary(runs, r):
    rp = runs / "grades/logs/run_evaluation/b1" / r["label"] / r["instance_id"] / "report.json"
    try:
        d = json.loads(rp.read_text())
        ts = (d.get(r["instance_id"]) or next(iter(d.values()))).get("tests_status") or {}
    except Exception:
        return "test status unavailable"
    out = []
    for k in ("FAIL_TO_PASS", "PASS_TO_PASS"):
        s, f = ts.get(k, {}).get("success", []), ts.get(k, {}).get("failure", [])
        out.append(f"{k}: {len(s)} passed, {len(f)} failed" + ("; failing: " + ", ".join(f[:20]) if f else ""))
    return "\n".join(out)


def build_prompt(runs, r, gold, tasks, with_log=True):
    parts = [f"ISSUE:\n{clip(tasks[r['instance_id']]['problem_statement'])}",
             f"GOLD PATCH:\n{clip(gold[r['instance_id']]['patch'])}",
             f"AGENT PATCH:\n{clip(read(runs, r['patch_path']))}",
             f"TEST STATUS:\n{test_summary(runs, r)}"]
    if with_log:
        parts.append(f"END OF AGENT LOG:\n{read(runs, r['log_path'])[-4000:]}")
    return "\n\n".join(parts) + '\n\nAnswer with JSON only: {"label": "...", "rationale": "<one sentence>"}'


def deterministic(r):
    def num(x):
        try:
            return float(x)
        except ValueError:
            return None
    if r["empty_patch"] == "True":
        return "NO_PATCH", "deterministic: patch is empty"
    if r["timed_out"] == "True":
        return "TIMEOUT", "deterministic: run hit the time limit"
    if r["patch_applied"] == "0":
        return "PATCH_NOT_APPLIED", "deterministic: grader could not apply the patch"
    if num(r["exit_code"]) not in (0, None) and num(r["n_steps"]) == 0:
        return "HARNESS_ERROR", "deterministic: non-zero exit and no agent steps"
    return None


def load_existing(path):
    if not path.exists():
        return {}
    return {(r["label"], r["instance_id"]): r for r in csv.DictReader(open(path, newline=""))}


def save(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows.values())


def new_row(r, lab, why, old):
    return {"label": r["label"], "instance_id": r["instance_id"], "harness": r["harness"], "model": r["model"],
            "repeat": r["repeat"], "llm_label": lab, "llm_rationale": why,
            "rater1_label": old.get("rater1_label", ""), "rater2_label": old.get("rater2_label", "")}


def write_md(path, rows, runs, gold, tasks, byk):
    out = ["# Patch review (resolved runs)\n"]
    for k, row in rows.items():
        r = byk.get(k)
        if not r:
            continue
        title = tasks[r["instance_id"]]["problem_statement"].strip().split("\n")[0]
        out += [f"## {row['label']} / {row['instance_id']}", f"Issue: {title}", f"Judge: {row['llm_label']} - "
                f"{row['llm_rationale']}", "", "Gold patch:", "```diff", gold[r["instance_id"]]["patch"].rstrip(),
                "```", "", "Agent patch:", "```diff", read(runs, r["patch_path"]).rstrip(), "```", ""]
    path.write_text("\n".join(out))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["failures", "resolved"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--dry-run", action="store_true", help="print what would be sent; no API call, no writes")
    ap.add_argument("--runs-dir", default=str(HERE / "runs"))
    a = ap.parse_args()
    runs = Path(a.runs_dir)
    rows, gold, tasks = load_inputs(runs)
    fail = a.mode == "failures"
    todo = [r for r in rows if r["resolved"] == ("0" if fail else "1")]
    out_path = runs / ("failure_labels.csv" if fail else "patch_review.csv")
    existing = load_existing(out_path)
    result, byk, cost, n_calls = dict(existing), {}, [0.0], 0
    system = ("You are a careful reviewer of automated bug-fix patches. Assign exactly one label from this list.\n"
              + (FAIL_HELP if fail else REVIEW_HELP))
    labels = LLM_FAIL_LABELS if fail else REVIEW_LABELS
    try:
        for r in todo:
            k = (r["label"], r["instance_id"])
            byk[k] = r
            if existing.get(k, {}).get("llm_label"):
                continue
            det = deterministic(r) if fail else None
            if det:
                result[k] = new_row(r, *det, existing.get(k, {}))
                print(f"{r['label']} {r['instance_id']}: {det[0]} (no model call)")
                continue
            if a.limit is not None and n_calls >= a.limit:
                continue
            prompt = build_prompt(runs, r, gold, tasks, with_log=fail)
            if a.dry_run:
                print(f"{r['label']} {r['instance_id']}: would send {len(prompt)} chars to the judge")
                n_calls += 1
                continue
            lab, why = call_llm(system, prompt, labels, cost)
            n_calls += 1
            result[k] = new_row(r, lab, why, existing.get(k, {}))
            print(f"{r['label']} {r['instance_id']}: {lab}")
    finally:
        if not a.dry_run:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            save(out_path, result)
            if not fail:
                write_md(runs / "patch_review.md", {k: v for k, v in result.items() if k in byk}, runs, gold,
                         tasks, byk)
    if a.dry_run:
        print(f"dry run: {n_calls} model call(s) would be made; {len(todo)} candidate run(s)")
    else:
        print(f"wrote {out_path}; judge cost this session: ${cost[0]:.4f}")


if __name__ == "__main__":
    main()
