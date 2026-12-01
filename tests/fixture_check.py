#!/usr/bin/env python3
"""End-to-end check on a synthetic runs dir: python3 tests/fixture_check.py  (needs uv for report.py)."""
import csv, hashlib, json, os, random, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import analyze  # noqa: E402

HARNESSES = ["claude", "opencode", "aider", "mini", "blind"]
MODELS = ["anthropic/claude-haiku-5.5", "deepseek/deepseek-v4.1-flash-1017"]
TASKS = [json.loads(l) for l in open(ROOT / "tasks.jsonl")]
TASKS = [TASKS[i] for i in (0, 5, 7, 12)]  # de/bug, vua/bug, vua/feature, kho/feature
GOLD = {}
for line in open(ROOT / "gold.jsonl"):
    d = json.loads(line)
    GOLD[d["instance_id"]] = sorted(f for f in analyze.patch_stats(d["patch"])[0] if not analyze.is_test_file(f))
BASE_P = {"claude": .75, "opencode": .6, "aider": .4, "mini": .5, "blind": .1}
TASK_ADJ = [.2, .05, -.15, -.4]
UNGRADED_LABEL = "mini__deepseek_deepseek-v4.1-flash-1017__r3"
UNGRADED_ROW = ("claude__anthropic_claude-haiku-5.5__r3", TASKS[3]["instance_id"])


def hunk(f):
    return f"diff --git a/{f} b/{f}\n--- a/{f}\n+++ b/{f}\n@@ -1,2 +1,2 @@\n context\n-old line\n+new line\n"


def make_patch(kind, gold_files):
    if kind in ("right", "resolved", "notapplied"):
        return "".join(hunk(f) for f in gold_files)
    if kind == "wrong":
        return hunk("src/unrelated.py")
    if kind == "test":
        return "".join(hunk(f) for f in gold_files) + hunk("tests/test_new.py")
    return ""


def make_events(rng, patch_files, force):
    repro = force.get("repro", rng.random() < .6)
    tb = force.get("tests_before", rng.random() < .3)
    ta = force.get("tests_after", rng.random() < .5)
    ev = [("read", patch_files[0] if patch_files else "src/x.py"), ("shell", "ls -la")]
    if repro:
        ev.append(("shell", "python repro.py"))
    if tb:
        ev.append(("shell", "pytest tests/test_a.py -x"))
    if force.get("web"):
        ev.append(("shell", "curl -s https://github.com/%s/pull/123" % force["web"]))
    for f in patch_files:
        ev.append(("edit", f))
    if ta:
        ev.append(("shell", "python -m pytest tests -q"))
    has_edit = bool(patch_files)
    exp = {"n_steps": len(ev), "n_shell": sum(k == "shell" for k, _ in ev), "n_read": 1, "n_edit_events": len(patch_files),
           "ran_tests_after_edit": int(ta and has_edit),
           "repro_before_edit": int(repro or tb or (not has_edit and ta))}
    return ev, exp


def render(h, ev, tid, variant):
    if h == "claude":
        lines = ['{"type":"system","subtype":"init"}', "not json noise"]
        for i, (k, a) in enumerate(ev):
            tool, inp = {"shell": ("Bash", {"command": a}), "read": ("Read", {"file_path": a}),
                         "edit": ("Edit", {"file_path": a, "old_string": "old", "new_string": "new"})}[k]
            lines.append(json.dumps({"type": "assistant", "message": {"content": [
                {"type": "text", "text": "ok"}, {"type": "tool_use", "id": f"t{i}", "name": tool, "input": inp}]}}))
            lines.append(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": "done"}]}}))
        lines.append(json.dumps({"type": "result", "num_turns": len(ev) + 1, "total_cost_usd": 0.05, "usage": {"input_tokens": 100, "output_tokens": 200, "cache_read_input_tokens": 700, "cache_creation_input_tokens": 200}}))
        return "\n".join(lines) + "\n"
    if h == "opencode":
        lines = ["opencode starting", json.dumps({"type": "text", "part": {"text": "thinking"}})]
        for i, (k, a) in enumerate(ev):
            tool, inp = {"shell": ("bash", {"command": a}), "read": ("read", {"filePath": a}),
                         "edit": ("edit", {"filePath": a, "oldString": "o", "newString": "n"})}[k]
            for status in ("running", "completed"):  # the same call is reported twice
                lines.append(json.dumps({"type": "tool_use", "part": {"id": f"prt{i}{status}", "callID": f"call{i}", "tool": tool,
                                                                     "state": {"status": status, "input": inp}}}))
        return "\n".join(lines) + "\n"
    if h == "aider":
        out = ["Aider v0.86.1", "Tokens: 1.2k sent, 200 received."]
        for k, a in ev:
            out.append({"read": "Added %s to the chat." % a, "edit": "Applied edit to %s" % a, "shell": "Running %s" % a}[k])
        return "\n".join(out) + "\n"
    if h == "mini":
        msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
        for i, (k, a) in enumerate(ev):
            cmd = {"shell": a, "read": "cat " + a, "edit": "sed -i 's/old/new/' " + a}[k]
            if i % 2:
                msgs.append({"role": "assistant", "content": "THOUGHT", "tool_calls": [
                    {"function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}]})
            else:
                msgs.append({"role": "assistant", "content": "THOUGHT: go\n```bash\n%s\n```" % cmd})
            msgs.append({"role": "user", "content": "<output>ok</output>"})
        return json.dumps({"trajectory": {"messages": msgs}} if variant else {"messages": msgs, "info": {}})
    return ""


def build(runs):
    rows, expected, grade, reports = [], {}, {}, {}
    order = 0
    for h in HARNESSES:
        for m in MODELS:
            for r in (1, 2, 3):
                label = f"{h}__{m.replace('/', '_')}__r{r}"
                for ti, t in enumerate(TASKS):
                    iid = t["instance_id"]
                    rng = random.Random(f"{label}{iid}")
                    p = BASE_P[h] + (.1 if m == MODELS[0] else -.1) + TASK_ADJ[ti]
                    kind = "resolved" if rng.random() < p else rng.choice(["right", "wrong", "test", "empty", "notapplied"])
                    force = {}
                    if label == "claude__anthropic_claude-haiku-5.5__r1" and ti == 0:
                        kind, force = "resolved", {"repro": True, "tests_before": False, "tests_after": True}
                    if label == "claude__anthropic_claude-haiku-5.5__r2" and ti == 0:
                        kind, force = "right", {"repro": False, "tests_before": True, "tests_after": False}
                    if label == "claude__anthropic_claude-haiku-5.5__r1" and ti == 1:
                        force = {"web": t["repo"]}
                    if label == "aider__deepseek_deepseek-v4.1-flash-1017__r1" and ti == 1:
                        kind = "test"
                    timeout = label == "opencode__deepseek_deepseek-v4.1-flash-1017__r1" and ti == 2
                    if timeout:
                        kind = "empty"
                    gold_files = GOLD[iid]
                    patch = make_patch(kind, gold_files)
                    pfiles = [f for f in analyze.patch_stats(patch)[0] if not analyze.is_test_file(f)]
                    base = runs / h / m.replace("/", "_") / f"r{r}"
                    base.mkdir(parents=True, exist_ok=True)
                    (base / f"{iid}.patch").write_text(patch)
                    ev, exp = ([], {"n_steps": 0, "n_shell": 0, "n_read": 0, "n_edit_events": 0, "ran_tests_after_edit": 0,
                                    "repro_before_edit": 0}) if h == "blind" else make_events(rng, pfiles, force)
                    (base / f"{iid}.log").write_text(patch if h == "blind" else render(h, ev, iid, r % 2) if h != "mini" else "mini log\n")
                    if h == "mini":
                        (base / f"{iid}.traj.json").write_text(render(h, ev, iid, r % 2))
                    order += 1
                    rel = f"{h}/{m.replace('/', '_')}/r{r}/{iid}"
                    rows.append({"harness": h, "model": m, "repeat": r, "order": order, "instance_id": iid, "level": t["level"],
                                 "category": t["category"], "exit_code": 124 if timeout else 0, "timed_out": timeout,
                                 "minutes": round(rng.uniform(1, 15), 2), "cost_usd": round(rng.uniform(.01, .5), 4),
                                 "patch_lines": patch.count("\n"), "empty_patch": not patch.strip(), "label": label,
                                 "log_path": rel + ".log", "patch_path": rel + ".patch"})
                    gset = set(gold_files)
                    exp.update({"loc_hit": int(bool(set(pfiles) & gset)), "edited_tests": int(kind == "test"),
                                "web_lookup_suspect": int(bool(force.get("web"))), "parse_ok": 1, "_files": set(pfiles),
                                "resolved": "" if (label == UNGRADED_LABEL or (label, iid) == UNGRADED_ROW)
                                else str(int(kind == "resolved"))})
                    expected[(label, iid)] = exp
                    if exp["resolved"] == "" and label == UNGRADED_LABEL:
                        continue
                    g = grade.setdefault(label, {k: [] for k in ("resolved_ids", "unresolved_ids", "error_ids", "empty_patch_ids", "completed_ids")})
                    if (label, iid) == UNGRADED_ROW:
                        continue
                    if kind == "resolved":
                        g["resolved_ids"].append(iid); g["completed_ids"].append(iid)
                    elif kind == "empty":
                        g["empty_patch_ids"].append(iid)
                    elif kind == "notapplied":
                        g["error_ids"].append(iid)
                    else:
                        g["unresolved_ids"].append(iid); g["completed_ids"].append(iid)
                    if kind != "empty":
                        ok = kind == "resolved"
                        reports[(label, iid)] = {iid: {"patch_is_None": False, "patch_exists": True,
                                                        "patch_successfully_applied": kind != "notapplied", "resolved": ok,
                                                        "tests_status": {
                                                            "FAIL_TO_PASS": {"success": ["a", "b"] if ok else ["a"], "failure": [] if ok else ["b"]},
                                                            "PASS_TO_PASS": {"success": ["p"], "failure": [] if rng.random() < .6 else ["q"]}}}}
    cols = list(rows[0])
    with open(runs / "results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    (runs / "grades").mkdir()
    for label, g in grade.items():
        (runs / "grades" / f"{label}.b1.json").write_text(json.dumps(g))
    for (label, iid), rep in reports.items():
        d = runs / "grades/logs/run_evaluation/b1" / label / iid
        d.mkdir(parents=True)
        (d / "report.json").write_text(json.dumps(rep))
    # pre-filled human/LLM label files
    rng = random.Random(7)
    fl, pr = [], []
    for r in rows:
        key = (r["label"], r["instance_id"])
        if r["harness"] == "blind" or expected[key]["resolved"] == "":
            continue
        base = [r["label"], r["instance_id"], r["harness"], r["model"], r["repeat"]]
        if expected[key]["resolved"] == "0" and key in reports and len(fl) < 12:
            lab = rng.choice(["WRONG_LOCATION", "INCOMPLETE_FIX", "RIGHT_LOCATION_WRONG_FIX"])
            fl.append(base + [lab, "because", lab, rng.choice([lab, "INCOMPLETE_FIX"])])
        if expected[key]["resolved"] == "1" and len(pr) < 12:
            lab = rng.choice(["CORRECT", "CORRECT", "OVERFIT", "PARTIAL"])
            pr.append(base + [lab, "because", "", ""])
    hdr = ["label", "instance_id", "harness", "model", "repeat", "llm_label", "llm_rationale", "rater1_label", "rater2_label"]
    for name, data in (("failure_labels.csv", fl), ("patch_review.csv", pr)):
        with open(runs / name, "w", newline="") as f:
            csv.writer(f).writerows([hdr] + data)
    return expected


def run(*cmd, **kw):
    p = subprocess.run(list(cmd), capture_output=True, text=True, cwd=str(ROOT), **kw)
    assert p.returncode == 0, f"{cmd} failed:\n{p.stdout}\n{p.stderr}"
    return p.stdout + p.stderr


def check():
    uv = shutil.which("uv") or str(Path.home() / ".local/bin/uv")
    tmp = Path(tempfile.mkdtemp(prefix="b1fixture_"))
    try:
        runs = tmp / "runs"
        runs.mkdir()
        expected = build(runs)
        run(sys.executable, "analyze.py", "--runs-dir", str(runs))
        beh = list(csv.DictReader(open(runs / "behaviors.csv")))
        res = list(csv.DictReader(open(runs / "results.csv")))
        assert len(beh) == len(res) == 120, (len(beh), len(res))
        for c in ("resolved", "patch_applied", "f2p_pass_frac", "p2p_fail_count", "parse_ok", "n_steps", "ran_tests",
                  "ran_tests_after_edit", "repro_before_edit", "files_edited", "edited_tests", "gold_files", "loc_hit",
                  "loc_precision", "loc_recall", "patch_lines", "gold_lines", "size_ratio", "num_turns", "client_cost_usd",
                  "web_lookup_suspect") + tuple(res[0]):
            assert c in beh[0], c
        by = {(r["label"], r["instance_id"]): r for r in beh}
        for key, exp in expected.items():
            for col, val in exp.items():
                if col == "_files":
                    continue
                assert by[key][col] == str(val), (key, col, by[key][col], val)
        t0, t1 = TASKS[0]["instance_id"], TASKS[1]["instance_id"]
        a = by[("claude__anthropic_claude-haiku-5.5__r1", t0)]
        assert (a["loc_hit"], a["ran_tests_after_edit"], a["repro_before_edit"], a["resolved"], a["num_turns"]) == ("1", "1", "1", "1", str(int(a["n_steps"]) + 1)), a
        assert float(a["client_cost_usd"]) == 0.05 and float(a["loc_precision"]) == 1 and float(a["f2p_pass_frac"]) == 1
        b = by[("claude__anthropic_claude-haiku-5.5__r2", t0)]
        assert (b["ran_tests_after_edit"], b["repro_before_edit"], b["resolved"]) == ("0", "1", "0"), b
        assert by[("aider__deepseek_deepseek-v4.1-flash-1017__r1", t1)]["edited_tests"] == "1"
        assert by[("claude__anthropic_claude-haiku-5.5__r1", t1)]["web_lookup_suspect"] == "1"
        for r in beh:
            c = r["harness"] == "claude"
            assert (r["cache_read_share"] == "0.7") == c and (r["input_tokens"] == "100") == c and (r["cache_read_input_tokens"] != "") == c, r
            assert (r["output_tokens"], r["cache_creation_input_tokens"]) == (("200", "200") if c else ("", ""))
        assert sum(r["resolved"] == "" for r in beh) == 5
        assert sum(r["resolved"] == "" and r["harness"] == "mini" for r in beh) == 4

        before = {n: hashlib.md5((runs / n).read_bytes()).hexdigest() for n in ("failure_labels.csv", "patch_review.csv")}
        out = run(sys.executable, "judge.py", "failures", "--dry-run", "--runs-dir", str(runs))
        assert "would" in out or "no model call" in out
        out = run(sys.executable, "judge.py", "resolved", "--dry-run", "--limit", "3", "--runs-dir", str(runs))
        assert "would send" in out
        assert before == {n: hashlib.md5((runs / n).read_bytes()).hexdigest() for n in before}, "dry run modified files"

        out = run(uv, "run", "--script", "report.py", "--runs-dir", str(runs))
        md = (runs / "report.md").read_text()
        for h in ("1. Main results", "2. Breakdown", "3. Run-to-run", "4. Hypothesis", "5. Harness versus model", "6. Contamination",
                  "7. Behaviors", "8. Failure taxonomy", "9. Patch quality", "10. Protocol audit", "11. Cost"):
            assert f"## {h}" in md, h
        for f in ("cost_vs_rate.png", "resolve_rate.png"):
            assert (runs / "figures" / f).stat().st_size > 1000, f
        assert "Cochran's Q =" in md and "p_holm" in md and "cohen_kappa" in md, "stats sections did not run"
        glm = md.split("## 5.")[1].split("## 6.")[0]
        assert "drop harness" in glm and "drop model" in glm and "interaction" in glm, glm
        assert glm.count("not estimable") < 3, glm
        for h in ("12. Outcome flip rates by comparison type", "13. Edited-file overlap", "14. Paired harness differences",
                  "15. Timeouts with a passing patch", "16. Cache use (Claude Code only)"):
            assert f"## {h}" in md, h
        # brute-force flip rate and Jaccard per comparison kind straight from the fixture's expected values
        labels = sorted({l for l, _ in expected})
        parse = lambda l: (l.split("__")[0], l.split("__")[1], l.split("__")[2])
        flips, jacs = {}, {}
        for i, la in enumerate(labels):
            for lb in labels[i + 1:]:
                (ha, ma, ra), (hb, mb, rb) = parse(la), parse(lb)
                if "blind" in (ha, hb):
                    continue
                kind = ("rerun" if (ha, ma) == (hb, mb) else "harness_swap" if ma == mb and ra == rb else
                        "model_swap" if ha == hb and ra == rb else None)
                if not kind:
                    continue
                fl, js = [], []
                for t in TASKS:
                    ea, eb = expected[(la, t["instance_id"])], expected[(lb, t["instance_id"])]
                    if ea["resolved"] != "" and eb["resolved"] != "":
                        fl.append(ea["resolved"] != eb["resolved"])
                    if ea["_files"] or eb["_files"]:
                        js.append(len(ea["_files"] & eb["_files"]) / len(ea["_files"] | eb["_files"]))
                if fl:
                    flips.setdefault(kind, []).append(sum(fl) / len(fl))
                if js:
                    jacs.setdefault(kind, []).append(sum(js) / len(js))
        sec12 = md.split("## 12.")[1].split("## 13.")[0]
        sec13 = md.split("## 13.")[1].split("## 14.")[0]
        for kind, v in flips.items():
            row = [l for l in sec12.splitlines() if l.startswith(f"| {kind} |")][0]
            assert f"| {len(v)} |" in row and f"{sum(v) / len(v):.3f}" in row, (kind, row, sum(v) / len(v))
        for kind, v in jacs.items():
            row = [l for l in sec13.splitlines() if l.startswith(f"| {kind} |")][0]
            assert f"| {len(v)} |" in row and f"{sum(v) / len(v):.3f}" in row, (kind, row, sum(v) / len(v))
        assert "0.700" in md.split("## 16.")[1]
        assert "95% CI excludes 0" in md.split("## 14.")[1] and "timed_out_and_resolved" in md
        assert "adjusted_rate" in md and "Tasks solved blind" in md
        assert "not available yet" not in md.split("## 8.")[1].split("## 9.")[0]
        print(out[:1500])
        print("PASS")
        if os.environ.get("KEEP"):
            print(runs)
            return
    finally:
        if not os.environ.get("KEEP"):
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    check()
