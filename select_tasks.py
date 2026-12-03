#!/usr/bin/env python3
"""Reproducible task selection: stratified random sample of SWE-bench-Live `verified`, one task per repo.

  python3 select_tasks.py            # writes tasks.jsonl (what agents may see) and gold.jsonl (analysis only)

Filters: issue created in 2025, gold patch touches <= 3 files and <= 80 lines, tests run with pytest,
and the repo is not one whose environment is slow to build or run. Strata by gold-patch size.
`category` (bug/feature) is a human annotation kept in categories.json, applied after sampling.
"""
import json, random, sys, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 20261201
QUOTA = {"kho": 3, "vua": 7, "de": 5}  # hard, medium, easy; filled in this order (scarcest first)
HEAVY = {"keras-team/keras", "matplotlib/matplotlib", "pydata/xarray", "instructlab/instructlab",
         "deepset-ai/haystack", "sphinx-doc/sphinx", "reflex-dev/reflex", "aws-cloudformation/cfn-lint",
         "Aider-AI/aider"}  # a tested harness: it would run inside its own source tree and read its own config
GOLD_KEYS = ("instance_id", "repo", "base_commit", "patch", "test_patch", "FAIL_TO_PASS", "PASS_TO_PASS",
             "test_cmds", "log_parser", "rebuild_cmds")
URL = ("https://datasets-server.huggingface.co/rows?dataset=SWE-bench-Live/SWE-bench-Live"
       "&config=default&split=verified&offset={}&length=100")


def level(lines):
    return "de" if lines <= 8 else "vua" if lines <= 30 else "kho"


def load_dataset():
    cache = HERE / ".cache" / "verified.jsonl"
    if not cache.exists():
        cache.parent.mkdir(exist_ok=True)
        rows = []
        for off in range(0, 500, 100):
            with urllib.request.urlopen(URL.format(off), timeout=300) as r:
                rows += [x["row"] for x in json.load(r)["rows"]]
        cache.write_text("".join(json.dumps(r) + "\n" for r in rows))
    rows = {}
    for line in open(cache):
        r = json.loads(line)
        rows.setdefault(r["instance_id"], r)  # the split contains a few duplicate rows
    return list(rows.values())


def main():
    pool = [r for r in load_dataset()
            if r["created_at"] >= "2025" and r["repo"] not in HEAVY and "pytest" in str(r["test_cmds"])
            and r["difficulty"]["files"] <= 3 and r["difficulty"]["lines"] <= 80]
    pool.sort(key=lambda r: r["instance_id"])  # deterministic before shuffling
    random.Random(SEED).shuffle(pool)
    picked, repos = [], set()
    for lv, n in QUOTA.items():
        for r in pool:
            if sum(p[1] == lv for p in picked) == n:
                break
            if level(r["difficulty"]["lines"]) == lv and r["repo"] not in repos:
                picked.append((r, lv))
                repos.add(r["repo"])
    for lv, n in QUOTA.items():
        got = sum(p[1] == lv for p in picked)
        if got < n:
            sys.exit(f"only {got}/{n} tasks for stratum {lv}")

    cats = json.loads((HERE / "categories.json").read_text()) if (HERE / "categories.json").exists() else {}
    picked.sort(key=lambda p: (list(QUOTA)[::-1].index(p[1]), p[0]["difficulty"]["lines"], p[0]["instance_id"]))
    with open(HERE / "tasks.jsonl", "w") as t, open(HERE / "gold.jsonl", "w") as g:
        for r, lv in picked:
            t.write(json.dumps(dict(
                instance_id=r["instance_id"], repo=r["repo"], base_commit=r["base_commit"], created_at=r["created_at"],
                level=lv, category=cats.get(r["instance_id"], ""), lines_changed=r["difficulty"]["lines"],
                files_changed=r["difficulty"]["files"], problem_statement=r["problem_statement"]),
                ensure_ascii=False) + "\n")
            # gold.jsonl also carries what the Docker-free grader (grade_local.py) needs to build the official eval script.
            g.write(json.dumps({k: r.get(k) for k in GOLD_KEYS}) + "\n")
    print(f"pool {len(pool)} candidates; picked {len(picked)} from {len(repos)} repos")
    for r, lv in picked:
        print(f"{lv:4} {r['difficulty']['lines']:3} {cats.get(r['instance_id'], '?'):8} {r['instance_id']}")


if __name__ == "__main__":
    main()
