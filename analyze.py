#!/usr/bin/env python3
"""Turn runs/results.csv + logs + patches + grader output into runs/behaviors.csv (one row per run).

  python3 analyze.py [--runs-dir DIR]

Stdlib only (Python 3.9+). Log parsers are tolerant: on failure the event list is empty and parse_ok=0.
"""
import argparse, csv, json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

TEST_RE = re.compile(r"\b(pytest|unittest)\b(?!\.)|(?<![\w./-])(tox|nox)(?![\w.])|make\s+test")
PY_RE = re.compile(r"\bpython[\d.]*\s+(?!-m\s+pip\b)\S")
EDIT_RE = re.compile(r"sed\s+-i|apply_patch|git\s+apply|\bpatch\s+-|\btee\s|^\s*(cat|echo|printf)\b[^|]*>|cat\s*<<|write_text|open\([^)]*['\"]w")
READ_RE = re.compile(r"^\s*(cat|sed\s+-n|head|tail|less|grep|rg|nl)\b")
FENCE_RE = re.compile(r"```(?:bash|sh|shell)?\s*\n(.*?)```", re.S)

EXTRA_COLS = ["resolved", "patch_applied", "f2p_pass_frac", "p2p_fail_count", "parse_ok", "n_steps", "n_shell",
              "n_read", "n_edit_events", "ran_tests", "ran_tests_after_edit", "repro_before_edit", "files_edited",
              "edited_tests", "gold_files", "loc_hit", "loc_precision", "loc_recall", "gold_lines", "size_ratio",
              "num_turns", "client_cost_usd", "web_lookup_suspect", "input_tokens", "output_tokens",
              "cache_read_input_tokens", "cache_creation_input_tokens", "cache_read_share"]


# ---------- event extraction ----------
def kind_of(name):
    n = (name or "").lower()
    if "todo" in n:
        return None
    if "bash" in n or "shell" in n:
        return "shell"
    if "edit" in n or "write" in n or "patch" in n:
        return "edit"
    if "read" in n or "view" in n or "grep" in n or "glob" in n:
        return "read"
    return None


def add_tool(ev, name, inp):
    k = kind_of(name)
    if not k or not isinstance(inp, dict):
        return
    keys = ("command", "cmd") if k == "shell" else ("file_path", "filePath", "path", "pattern")
    arg = next((str(inp[x]) for x in keys if inp.get(x)), "")
    ev.append((k, arg))


def parse_claude(text):
    ev, extra, seen_result = [], {}, False
    for line in text.splitlines():
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if not isinstance(o, dict):
            continue
        if o.get("type") == "assistant":
            content = (o.get("message") or {}).get("content")
            for c in content if isinstance(content, list) else []:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    add_tool(ev, c.get("name"), c.get("input"))
        elif o.get("type") == "result":
            seen_result = True
            extra = {"num_turns": o.get("num_turns"), "client_cost_usd": o.get("total_cost_usd")}
            u = o.get("usage") if isinstance(o.get("usage"), dict) else {}
            for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
                extra[k] = u.get(k) if isinstance(u.get(k), (int, float)) else None
            tot = sum(extra[k] or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            extra["cache_read_share"] = (extra["cache_read_input_tokens"] or 0) / tot if tot else None
    return ev, extra, bool(ev) or seen_result


def _walk(o, ev, seen):
    if isinstance(o, dict):
        name = next((o[k] for k in ("tool", "name") if isinstance(o.get(k), str)), None)
        st = o.get("state")
        inp = next((c for c in (o.get("input"), o.get("args"), st.get("input") if isinstance(st, dict) else None)
                    if isinstance(c, dict)), None)
        if name and inp is not None:  # looks like a tool call; opencode repeats a call as its state changes
            cid = o.get("callID") or o.get("call_id") or o.get("id")
            if cid is None or cid not in seen:
                seen.add(cid)
                add_tool(ev, name, inp)
            return
        for v in o.values():
            _walk(v, ev, seen)
    elif isinstance(o, list):
        for v in o:
            _walk(v, ev, seen)


def parse_opencode(text):
    ev, seen = [], set()
    for line in text.splitlines():
        try:
            _walk(json.loads(line), ev, seen)
        except ValueError:
            continue
    return ev, {}, bool(ev)


def parse_aider(text):
    ev = []
    for line in text.splitlines():
        for rx, k in ((r"Applied edit to (\S+)", "edit"), (r"Added (\S+) to the chat", "read"),
                      (r"^\s*(?:Running|\$)\s+(.+)", "shell")):
            m = re.search(rx, line)
            if m:
                ev.append((k, m.group(1).strip()))
                break
    return ev, {}, bool(ev) or "Tokens:" in text


def classify_cmd(cmd):
    if EDIT_RE.search(cmd):
        return "edit"
    if READ_RE.search(cmd):
        return "read"
    return "shell"


def _find_messages(o):
    if isinstance(o, dict):
        if isinstance(o.get("messages"), list):
            return o["messages"]
        for v in o.values():
            m = _find_messages(v)
            if m is not None:
                return m
    return None


def parse_mini(traj_text):
    try:
        msgs = _find_messages(json.loads(traj_text))
    except ValueError:
        msgs = None
    if msgs is None:
        return [], {}, False
    ev = []
    for m in msgs:
        if not isinstance(m, dict) or m.get("role") != "assistant":
            continue
        cmds = []
        for tc in m.get("tool_calls") or []:
            try:
                args = tc["function"]["arguments"]
                args = json.loads(args) if isinstance(args, str) else args
                cmds.append(str(args["command"]))
            except (KeyError, TypeError, ValueError):
                pass
        if not cmds:
            acts = (m.get("extra") or {}).get("actions") if isinstance(m.get("extra"), dict) else None
            cmds = [str(a["command"]) for a in acts or [] if isinstance(a, dict) and a.get("command")]
        if not cmds:
            content = m.get("content")
            if isinstance(content, list):
                content = "\n".join(str(c.get("text", "")) for c in content if isinstance(c, dict))
            cmds = [b.strip() for b in FENCE_RE.findall(content or "")]
        ev += [(classify_cmd(c), c) for c in cmds]
    return ev, {}, True


def parse_run(harness, runs, log_path):
    """Return (events, extra, parse_ok, text_for_web_audit)."""
    log = runs / log_path
    text = log.read_text(errors="replace") if log.exists() else ""
    try:
        if harness == "mini":
            traj = runs / (log_path[:-4] + ".traj.json" if log_path.endswith(".log") else log_path + ".traj.json")
            t = traj.read_text(errors="replace") if traj.exists() else ""
            ev, extra, ok = parse_mini(t) if t else ([], {}, False)
            return ev, extra, ok, text + t
        fn = {"claude": parse_claude, "opencode": parse_opencode, "aider": parse_aider}.get(harness)
        if fn is None:  # blind: no agent loop
            return [], {}, True, text
        return (*fn(text), text)
    except Exception:  # never crash on odd logs
        return [], {}, False, text


# ---------- behaviours from events ----------
def is_test_cmd(c):
    return bool(TEST_RE.search(c)) and not re.search(r"\bpip3?\s+install", c)


def behaviors(ev):
    first_edit = next((i for i, (k, _) in enumerate(ev) if k == "edit"), None)
    shells = [(i, a) for i, (k, a) in enumerate(ev) if k == "shell"]
    tests = [i for i, a in shells if is_test_cmd(a)]
    repro = [i for i, a in shells if PY_RE.search(a) or is_test_cmd(a)]
    return {
        "n_steps": len(ev), "n_shell": len(shells),
        "n_read": sum(k == "read" for k, _ in ev), "n_edit_events": sum(k == "edit" for k, _ in ev),
        "ran_tests": int(bool(tests)),
        "ran_tests_after_edit": int(first_edit is not None and any(i > first_edit for i in tests)),
        "repro_before_edit": int(any(first_edit is None or i < first_edit for i in repro)),
    }


# ---------- patches ----------
def is_test_file(p):
    parts = p.split("/")
    base = parts[-1]
    return (any(x in ("tests", "test", "testing") for x in parts[:-1]) or base.startswith("test_")
            or base.endswith("_test.py") or base == "conftest.py")


def patch_stats(patch):
    files, changed, in_hunk = [], 0, False
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            m = re.match(r"diff --git a/(.+?) b/(.+)$", line)
            if m:
                files.append(m.group(2))
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line[:1] in "+-" and line:
            changed += 1
    return files, changed


# ---------- grades ----------
def load_grade(runs, label, iid):
    out = {"resolved": None, "patch_applied": None, "f2p_pass_frac": None, "p2p_fail_count": None}
    gp = runs / "grades" / f"{label}.b1.json"
    ids = {}
    if gp.exists():
        try:
            ids = json.loads(gp.read_text())
        except ValueError:
            ids = {}
    rp = runs / "grades" / "logs" / "run_evaluation" / "b1" / label / iid / "report.json"
    rep = None
    if rp.exists():
        try:
            d = json.loads(rp.read_text())
            rep = d.get(iid) if isinstance(d, dict) and iid in d else next(iter(d.values()), None)
        except (ValueError, AttributeError):
            rep = None
    if iid in ids.get("resolved_ids", []):
        out["resolved"] = 1
    elif any(iid in ids.get(k, []) for k in ("unresolved_ids", "error_ids", "empty_patch_ids", "completed_ids")):
        out["resolved"] = 0
    elif isinstance(rep, dict) and "resolved" in rep:
        out["resolved"] = int(bool(rep["resolved"]))
    if isinstance(rep, dict):
        out["patch_applied"] = int(bool(rep.get("patch_successfully_applied")))
        ts = rep.get("tests_status") or {}
        f2p, p2p = ts.get("FAIL_TO_PASS") or {}, ts.get("PASS_TO_PASS") or {}
        n = len(f2p.get("success", [])) + len(f2p.get("failure", []))
        if n:
            out["f2p_pass_frac"] = len(f2p.get("success", [])) / n
        if p2p:
            out["p2p_fail_count"] = len(p2p.get("failure", []))
    return out


# ---------- web audit ----------
def web_suspect(text, repo, problem):
    parts = re.split(r"[-_]", repo.split("/")[-1])
    pkg = "[-_]".join(map(re.escape, parts))
    pats = [r"github\.com/" + re.escape(repo) + r"[^\s\"')\]\\]*", r"\bpull/\d+", r"\bpip3?\s+download\b",
            r"\bpip3?\s+install\s+[^\n\"]*?\b" + pkg + r"=="]
    low = problem.lower()
    return int(any(m.group(0).lower() not in low for p in pats for m in re.finditer(p, text, re.I)))


def _fmt(v):
    if v is None:
        return ""
    return round(v, 4) if isinstance(v, float) else v


def main(runs_dir=None):
    runs = Path(runs_dir) if runs_dir else HERE / "runs"
    res = runs / "results.csv"
    if not res.exists():
        print(f"analyze: no results.csv in {runs}; nothing to analyze yet")
        return None
    rows = list(csv.DictReader(open(res, newline="")))
    tasks = {}
    for l in open(HERE / "tasks.jsonl"):
        d = json.loads(l)
        tasks[d["instance_id"]] = d
    gold = {}
    for l in open(HERE / "gold.jsonl"):
        d = json.loads(l)
        files, lines = patch_stats(d["patch"])
        gold[d["instance_id"]] = ({f for f in files if not is_test_file(f)}, lines)

    cols = list(rows[0].keys()) if rows else []
    cols = [c for c in cols if c != "patch_lines"] + ["patch_lines"] + EXTRA_COLS
    out = []
    for r in rows:
        iid = r["instance_id"]
        new = dict(r)
        new.update(load_grade(runs, r["label"], iid))
        ev, extra, ok, text = parse_run(r["harness"], runs, r["log_path"])
        new.update(behaviors(ev))
        new.update({"parse_ok": int(ok), "num_turns": extra.get("num_turns"),
                    "client_cost_usd": extra.get("client_cost_usd")})
        new.update({k: extra.get(k) for k in EXTRA_COLS[-5:]})
        if not ok:
            for k in ("n_steps", "n_shell", "n_read", "n_edit_events", "ran_tests", "ran_tests_after_edit",
                      "repro_before_edit"):
                new[k] = None
        pp = runs / r["patch_path"] if r.get("patch_path") else None
        patch = pp.read_text(errors="replace") if pp and pp.is_file() else ""
        files, changed = patch_stats(patch)
        src = sorted({f for f in files if not is_test_file(f)})
        gfiles, glines = gold.get(iid, (set(), 0))
        hit = set(src) & gfiles
        new.update({
            "files_edited": "|".join(src), "edited_tests": int(any(is_test_file(f) for f in files)),
            "gold_files": "|".join(sorted(gfiles)), "loc_hit": int(bool(hit)),
            "loc_precision": len(hit) / len(src) if src else None,
            "loc_recall": len(hit) / len(gfiles) if gfiles else None,
            "patch_lines": changed, "gold_lines": glines, "size_ratio": changed / glines if glines else None,
            "web_lookup_suspect": web_suspect(text, tasks.get(iid, {}).get("repo", "~none~"),
                                              tasks.get(iid, {}).get("problem_statement", "")),
        })
        out.append(new)
    dest = runs / "behaviors.csv"
    with open(dest, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for o in out:
            w.writerow({k: _fmt(o.get(k)) for k in cols})
    print(f"analyze: wrote {dest} ({len(out)} rows)")
    return dest


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs-dir", default=str(HERE / "runs"))
    main(ap.parse_args().runs_dir)
