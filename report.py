#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["pandas", "scipy", "statsmodels"]
# ///
"""Build runs/report.md from behaviors.csv (+ failure_labels.csv, patch_review.csv).

  uv run --script report.py [--runs-dir DIR]

analyze.py is re-run first so behaviors.csv always reflects the latest logs and grades.
"""
import argparse, itertools, sys, warnings
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
KEY = ["harness", "model"]
ORDER = ["claude", "opencode", "aider", "mini"]
NA = "not available yet"


# ---------- formatting ----------
def md(df):
    if df is None or len(df) == 0:
        return NA + "\n"

    def f(v):
        if isinstance(v, (float, np.floating)):
            return "-" if np.isnan(v) else f"{v:.3f}"
        return str(v)
    lines = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    lines += ["| " + " | ".join(f(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines) + "\n"


def pfmt(p):
    return "-" if p is None or np.isnan(p) else (f"{p:.4f}" if p >= 1e-4 else "<0.0001")


def ci_str(m, lo, hi):
    return f"{m:.2f} [{lo:.2f}, {hi:.2f}]"


# ---------- core statistics ----------
def boot(tm, n=10000, seed=0):
    a = np.asarray(tm, dtype=float)
    idx = np.random.default_rng(seed).integers(0, len(a), (n, len(a)))
    lo, hi = np.percentile(a[idx].mean(1), [2.5, 97.5])
    return a.mean(), lo, hi


def kappa(a, b):
    pairs = [(x, y) for x, y in zip(a, b) if x and y]
    n = len(pairs)
    if n == 0:
        return np.nan, 0
    po = sum(x == y for x, y in pairs) / n
    pe = sum((sum(x == c for x, _ in pairs) / n) * (sum(y == c for _, y in pairs) / n)
             for c in {c for p in pairs for c in p})
    return ((po - pe) / (1 - pe) if pe < 1 else np.nan), n


def total_costs(runs, df):
    """USD per (harness, model): sum of costs.csv if present, else the per-run cost_usd column (older runs)."""
    if (runs / "costs.csv").exists():
        return pd.read_csv(runs / "costs.csv").groupby(KEY)["usd"].sum()
    return df.groupby(KEY)["cost_usd"].sum()


def summarize(graded, everything, costs=None):
    """One row per (harness, model). costs = total_costs() series; omit for no cost columns."""
    rows = []
    for (h, m), g in graded.groupby(KEY):
        tm = g.groupby("instance_id")["resolved"].mean()
        mean, lo, hi = boot(tm)
        res = int(g["resolved"].sum())
        r = {"harness": h, "model": m, "n_runs": len(g), "resolve_rate [95% CI]": ci_str(mean, lo, hi),
             "pass@3": float((tm > 0).mean()), "median_min": g["minutes"].median()}
        if costs is not None:
            c = costs.get((h, m), 0.0)
            r.update({"mean_cost": c / len(g), "total_cost": c, "cost_per_resolved": c / res if res else np.nan})
        r["empty_patch_rate"] = g["empty_patch"].mean()
        rows.append(r)
    out = pd.DataFrame(rows)
    if len(out):
        out["_o"] = out["harness"].map(lambda x: ORDER.index(x) if x in ORDER else 99)
        out = out.sort_values(["_o", "model"]).drop(columns="_o").reset_index(drop=True)
    return out


# ---------- sections ----------
def s_main(d):
    s = summarize(d["graded"], d["main"], d["costs"])
    return md(s) + ("\nGraded runs only; blind runs excluded. The CI resamples tasks (10,000 draws, seed 0).\n" if len(s) else "")


def s_glm(d):
    import statsmodels.api as sm
    import statsmodels.formula.api as smf
    from scipy.stats import chi2
    from statsmodels.tools import sm_exceptions as se
    g = d["graded"][["resolved", "harness", "model", "instance_id"]].copy()
    g["resolved"] = g["resolved"].astype(int)
    per_task = g.groupby("instance_id")["resolved"].mean()
    const = per_task[(per_task == 0) | (per_task == 1)].index
    g = g[~g["instance_id"].isin(const)]
    out = [f"Tasks solved by every run or by no run are dropped before fitting ({len(const)} dropped, {g['instance_id'].nunique()} kept); "
           "otherwise the task fixed effects cause perfect separation.\n"]
    hs, ms = g["harness"].nunique(), g["model"].nunique()
    terms = (["C(harness)"] if hs > 1 else []) + (["C(model)"] if ms > 1 else []) + ["C(instance_id)"]
    if len(g) == 0 or g["instance_id"].nunique() < 2 or len(terms) < 2:
        return out[0] + "\nNot estimable: not enough varying data.\n"

    def fit(terms_):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for w in ("PerfectSeparationWarning", "ConvergenceWarning", "HessianInversionWarning"):
                if hasattr(se, w):
                    warnings.simplefilter("error", getattr(se, w))
            res = smf.glm("resolved ~ " + " + ".join(terms_), g, family=sm.families.Binomial()).fit()
        if not np.isfinite(res.params).all() or res.params.abs().max() > 15:
            raise ValueError("separation or non-convergence")
        return res

    def lrt(label, full, reduced):
        try:
            a, b = fit(full), fit(reduced)
            dd, df = b.deviance - a.deviance, a.df_model - b.df_model
            return {"test": label, "deviance_diff": dd, "df": int(df), "p": pfmt(chi2.sf(dd, df) if df > 0 else np.nan)}
        except Exception as e:
            return {"test": label, "deviance_diff": np.nan, "df": "-", "p": f"not estimable ({e})"}
    rows = []
    if hs > 1:
        rows.append(lrt("drop harness", terms, [t for t in terms if t != "C(harness)"]))
    if ms > 1:
        rows.append(lrt("drop model", terms, [t for t in terms if t != "C(model)"]))
    if hs > 1 and ms > 1:
        rows.append(lrt("add harness:model interaction", terms + ["C(harness):C(model)"], terms))
    out.append("Model: `resolved ~ C(harness) + C(model) + C(instance_id)`, binomial GLM, likelihood-ratio tests.\n")
    out.append(md(pd.DataFrame(rows)))
    return "\n".join(out)


def s_blind(d):
    df, main = d["all"], d["main"]
    blind = df[(df.harness == "blind") & df.resolved.notna()]
    if blind.empty:
        return "No graded blind runs.\n"
    rate = blind.groupby("model")["resolved"].agg(["mean", "sum", "count"]).reset_index()
    rate.columns = ["model", "blind_resolve_rate", "resolved", "runs"]
    rate["resolved"] = rate["resolved"].astype(int)
    solved = sorted(blind[blind.resolved == 1]["instance_id"].unique())
    out = [md(rate), f"\nTasks solved blind in any repeat ({len(solved)}): " + (", ".join(f"`{x}`" for x in solved) or "none") + "\n",
           "\n### Main table restricted to tasks never solved blind\n"]
    keep = d["graded"][~d["graded"].instance_id.isin(solved)]
    s = summarize(keep, main[~main.instance_id.isin(solved)])
    out.append(md(s) if len(s) else NA + "\n")
    return "\n".join(out)


def s_behaviors(d):
    from scipy.stats import fisher_exact
    g = d["graded"]
    x = g[g["ran_tests_after_edit"].notna()]
    p, a = x[x["ran_tests_after_edit"] == 1]["resolved"], x[x["ran_tests_after_edit"] == 0]["resolved"]
    if len(p) == 0 or len(a) == 0:
        return NA + " (ran_tests_after_edit is present or absent in no graded run).\n"
    orr, pv = fisher_exact([[p.sum(), len(p) - p.sum()], [a.sum(), len(a) - a.sum()]])
    t = pd.DataFrame([{"behavior": "ran_tests_after_edit", "n_present": len(p), "rate_present": p.mean(), "n_absent": len(a),
                       "rate_absent": a.mean(), "odds_ratio": orr, "fisher_p": pfmt(pv)}])
    return md(t) + "\nThis comparison is correlational: harness, model, and task difficulty are not controlled, and runs are not independent.\n"


def s_failures(d):
    fl = d.get("failures")
    if fl is None or fl.empty:
        return None
    fl = fl.fillna("")
    out = ["### Labels per harness\n", md(pd.crosstab(fl["harness"], fl["llm_label"]).reset_index()),
           "\n### Labels per model\n", md(pd.crosstab(fl["model"], fl["llm_label"]).reset_index())]
    if (fl["rater1_label"] != "").any() or (fl["rater2_label"] != "").any():
        rows = []
        for a, b in (("rater1_label", "rater2_label"), ("rater1_label", "llm_label"), ("rater2_label", "llm_label")):
            k, n = kappa(fl[a], fl[b])
            rows.append({"pair": f"{a[:6]} vs {b[:6] if b != 'llm_label' else 'llm'}", "n_labeled_both": n, "cohen_kappa": k})
        out += ["\n### Agreement (Cohen's kappa)\n", md(pd.DataFrame(rows))]
    else:
        out.append("\nHuman rater labels not filled in yet, so no kappa.\n")
    return "\n".join(out)


def s_quality(d):
    pr, g = d.get("review"), d["graded"]
    if pr is None or pr.empty:
        return None
    rows = []
    for h, x in pr.groupby("harness"):
        n_graded = int((g.harness == h).sum())
        n_res = int(((g.harness == h) & (g.resolved == 1)).sum())
        vc = x["llm_label"].value_counts()
        row = {"harness": h, "resolved": n_res, "reviewed": len(x)}
        for lab in ("CORRECT", "OVERFIT", "PARTIAL"):
            row[f"share_{lab}"] = vc.get(lab, 0) / len(x)
        row["raw_resolve_rate"] = n_res / n_graded if n_graded else np.nan
        row["adjusted_rate (CORRECT only)"] = vc.get("CORRECT", 0) / n_graded if n_graded else np.nan
        rows.append(row)
    return md(pd.DataFrame(rows)) + "\nShares are among reviewed resolved runs. The adjusted rate divides CORRECT patches by all graded runs, so unreviewed resolved runs count as not correct.\n"


def started_failed(d):
    """Runs where the harness never started: exit 127 or the shell's 'timeout: failed to run command'."""
    def bad(r):
        if r.exit_code == 127:
            return True
        f = d["runs"] / str(r.log_path)
        return f.is_file() and f.read_text(errors="replace").startswith("timeout: failed to run command")
    m = d["main"]
    return m[m.apply(bad, axis=1)]


def s_audit(d):
    m = d["main"]
    out = []
    for col, title in (("web_lookup_suspect", "Suspected web lookups"), ("edited_tests", "Runs that edited test files")):
        x = m[m[col] == 1]
        out.append(f"{title}: {len(x)} run(s).\n")
        if len(x):
            out.append(md(x[["label", "instance_id", "resolved"]].reset_index(drop=True)))
    to = m[m.timed_out]
    out.append(f"Timed-out runs: {len(to)}, of which {int((to.resolved == 1).sum())} resolved.\n")
    bad = started_failed(d)
    if len(bad):
        n = bad.groupby(KEY).size().reset_index(name="runs")
        out.append(f"Runs where the harness failed to start (exit code 127 or `timeout: failed to run command`): {len(bad)}.\n")
        out.append(md(n))
    else:
        out.append("Runs where the harness failed to start (exit code 127 or `timeout: failed to run command`): 0.\n")
    return "\n".join(out)


def run_pairs(df):
    """Yield (kind, run_a, run_b) for rerun / harness_swap / model_swap; a run is (harness, model, repeat)."""
    keys = sorted(df[["harness", "model", "repeat"]].drop_duplicates().itertuples(index=False, name=None))
    for a, b in itertools.combinations(keys, 2):
        if a[:2] == b[:2]:
            yield "rerun", a, b
        elif a[1] == b[1] and a[2] == b[2]:
            yield "harness_swap", a, b
        elif a[0] == b[0] and a[2] == b[2]:
            yield "model_swap", a, b


KINDS = ["rerun", "harness_swap", "model_swap"]


def s_flip(d):
    g = d["graded"]
    runs = {k: x.set_index("instance_id")["resolved"] for k, x in g.groupby(["harness", "model", "repeat"])}
    rows = []
    for kind, a, b in run_pairs(g):
        common = runs[a].index.intersection(runs[b].index)
        if len(common):
            rows.append({"kind": kind, "model": a[1] if kind != "model_swap" else "-",
                         "flip": float((runs[a][common] != runs[b][common]).mean())})
    if not rows:
        return NA + " (no comparable graded run pairs).\n"
    df = pd.DataFrame(rows)

    def agg(x):
        return pd.Series({"n_pairs": len(x), "median_flip": x["flip"].median(), "mean_flip": x["flip"].mean(),
                          "min": x["flip"].min(), "max": x["flip"].max()})
    t = df.groupby("kind").apply(agg).reindex([k for k in KINDS if k in set(df.kind)]).reset_index()
    t["n_pairs"] = t["n_pairs"].astype(int)
    return ("flip rate = share of tasks (graded in both runs) whose resolved outcome differs between the two runs.\n\n" + md(t)
            + "\nIf harness_swap is about as high as rerun, then swapping the harness changes no more outcomes than rerunning the same harness.\n")


def s_paired(d):
    g = d["graded"]
    rows = []
    for model, gm in g.groupby("model"):
        tm = gm.groupby(["harness", "instance_id"])["resolved"].mean().unstack("harness")
        for a, b in itertools.combinations([h for h in ORDER if h in tm.columns] + sorted(set(tm.columns) - set(ORDER)), 2):
            x = tm[[a, b]].dropna()
            if len(x) < 2:
                continue
            diff = (x[a] - x[b]).values
            idx = np.random.default_rng(0).integers(0, len(diff), (10000, len(diff)))
            bm = diff[idx].mean(1)
            lo90, hi90 = np.percentile(bm, [5, 95])
            lo95, hi95 = np.percentile(bm, [2.5, 97.5])
            rows.append({"model": model, "pair": f"{a} - {b}", "n_tasks": len(x), "mean_diff": diff.mean(),
                         "CI90": f"[{lo90:.2f}, {hi90:.2f}]", "CI95": f"[{lo95:.2f}, {hi95:.2f}]",
                         "95% CI excludes 0": "yes" if lo95 > 0 or hi95 < 0 else "no"})
    return md(pd.DataFrame(rows)) + "\nDifference in per-task mean resolve rate (mean over repeats, then over tasks both harnesses have graded runs for); paired bootstrap over tasks, 10,000 draws, seed 0.\n"


def s_h123(d):
    return s_flip(d) + "\n### Paired harness differences\n\n" + s_paired(d)


SECTIONS = [("1. Main results", s_main), ("2. Harness vs rerun vs model (H1-H3, H5)", s_h123),
            ("3. Harness versus model effect (H4)", s_glm), ("4. Contamination check (H7)", s_blind),
            ("5. Testing behavior (H6)", s_behaviors), ("6. Protocol audit", s_audit),
            ("7. Failure taxonomy", s_failures), ("8. Patch quality", s_quality)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs-dir", default=str(HERE / "runs"))
    runs = Path(ap.parse_args().runs_dir)
    import analyze
    analyze.main(str(runs))
    if not (runs / "behaviors.csv").exists():
        print(f"report: no results in {runs} yet; nothing to report")
        return
    df = pd.read_csv(runs / "behaviors.csv", dtype={"harness": str, "model": str})
    for c in ("timed_out", "empty_patch"):
        df[c] = df[c].astype(str).eq("True")
    main_df = df[df.harness != "blind"]
    d = {"runs": runs, "all": df, "main": main_df, "graded": main_df[main_df.resolved.notna()],
         "costs": total_costs(runs, main_df)}
    for key, name in (("failures", "failure_labels.csv"), ("review", "patch_review.csv")):
        if (runs / name).exists():
            d[key] = pd.read_csv(runs / name, dtype=str, keep_default_na=False)
    md_out = [f"# B1 report\n\n{len(df)} runs ({len(main_df)} non-blind), {len(d['graded'])} graded non-blind.\n"]
    for title, fn in SECTIONS:
        try:
            body = fn(d) if len(d["graded"]) or fn in (s_failures, s_quality, s_audit) else NA + " (no graded runs).\n"
        except Exception as e:
            body = f"{NA} ({type(e).__name__}: {e})\n"
        if body is not None:
            md_out.append(f"## {title}\n\n{body}")
        if fn is s_main:
            print(body)
    (runs / "report.md").write_text("\n".join(md_out))
    print(f"wrote {runs / 'report.md'}")


if __name__ == "__main__":
    main()
