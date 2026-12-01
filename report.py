#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["pandas", "scipy", "statsmodels", "matplotlib"]
# ///
"""Build runs/report.md and runs/figures/*.png from behaviors.csv (+ failure_labels.csv, patch_review.csv).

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
BINARY = ["ran_tests", "ran_tests_after_edit", "repro_before_edit", "loc_hit", "edited_tests"]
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


def ordered(gb):
    """Iterate a (harness, model) groupby in the canonical harness order."""
    return sorted(gb, key=lambda kv: (ORDER.index(kv[0][0]) if kv[0][0] in ORDER else 99, kv[0][1]))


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


def summarize(graded, everything):
    """One row per (harness, model). graded = graded runs; everything = all runs (to count ungraded)."""
    rows = []
    for (h, m), g in graded.groupby(KEY):
        tm = g.groupby("instance_id")["resolved"].mean()
        mean, lo, hi = boot(tm)
        res = int(g["resolved"].sum())
        cost = g["cost_usd"].sum()
        ungr = int(((everything.harness == h) & (everything.model == m)).sum()) - len(g)
        rows.append({"harness": h, "model": m, "n_runs": len(g), "ungraded": ungr, "rate": mean, "lo": lo, "hi": hi,
                     "resolve_rate [95% CI]": ci_str(mean, lo, hi),
                     "pass@3": float((tm > 0).mean()), "pass^3": float((tm == 1).mean()),
                     "median_min": g["minutes"].median(), "total_cost": cost,
                     "cost_per_resolved": cost / res if res else np.nan, "mean_cost": g["cost_usd"].mean(),
                     "timeout_rate": g["timed_out"].mean(), "empty_patch_rate": g["empty_patch"].mean(),
                     "loc_hit_rate": g["loc_hit"].mean()})
    out = pd.DataFrame(rows)
    if len(out):
        out["_o"] = out["harness"].map(lambda x: ORDER.index(x) if x in ORDER else 99)
        out = out.sort_values(["_o", "model"]).drop(columns="_o").reset_index(drop=True)
    return out


MAIN_COLS = ["harness", "model", "n_runs", "ungraded", "resolve_rate [95% CI]", "pass@3", "pass^3", "median_min",
             "total_cost", "cost_per_resolved", "timeout_rate", "empty_patch_rate", "loc_hit_rate"]


def kappa(a, b):
    pairs = [(x, y) for x, y in zip(a, b) if x and y]
    n = len(pairs)
    if n == 0:
        return np.nan, 0
    po = sum(x == y for x, y in pairs) / n
    pe = sum((sum(x == c for x, _ in pairs) / n) * (sum(y == c for _, y in pairs) / n)
             for c in {c for p in pairs for c in p})
    return ((po - pe) / (1 - pe) if pe < 1 else np.nan), n


# ---------- sections ----------
def s_main(d):
    s = summarize(d["graded"], d["main"])
    d["summary"] = s
    return md(s[MAIN_COLS]) + ("\nGraded runs only; blind runs excluded. The CI resamples tasks (10,000 draws, seed 0).\n"
                               if len(s) else "")


def breakdown(d, col):
    g = d["graded"]
    t = g.groupby(KEY + [col])["resolved"].agg(["mean", "count"]).reset_index()
    levels = sorted(t[col].unique())
    rows = []
    for (h, m), x in ordered(t.groupby(KEY)):
        r = {"harness": h, "model": m}
        for lv in levels:
            y = x[x[col] == lv]
            r[lv] = f"{y['mean'].iloc[0]:.2f} (n={int(y['count'].iloc[0])})" if len(y) else "-"
        rows.append(r)
    return md(pd.DataFrame(rows))


def s_breakdown(d):
    return "### By level (de=easy, vua=medium, kho=hard)\n\n" + breakdown(d, "level") + \
        "\n### By category\n\n" + breakdown(d, "category")


def s_variability(d):
    rows = []
    for (h, m), g in ordered(d["graded"].groupby(KEY)):
        per = g.groupby("repeat")["resolved"].mean()
        multi = g.groupby("instance_id")["resolved"].agg(["nunique", "count"])
        multi = multi[multi["count"] >= 2]
        rows.append({"harness": h, "model": m, "repeats": len(per), "sd_of_repeat_rate": per.std(ddof=1) if len(per) > 1 else np.nan,
                     "flip_rate": float((multi["nunique"] > 1).mean()) if len(multi) else np.nan})
    return md(pd.DataFrame(rows)) + "\nflip_rate = share of tasks whose outcome differs across repeats.\n"


def majority(g):
    g = g.sort_values("repeat")
    return int(g["resolved"].sum() >= 2) if len(g) >= 3 else int(g["resolved"].iloc[0])


def s_tests(d):
    from statsmodels.stats.contingency_tables import cochrans_q, mcnemar
    from statsmodels.stats.multitest import multipletests
    out = []
    for model, gm in d["graded"].groupby("model"):
        out.append(f"### {model}\n")
        t = gm.groupby(["instance_id", "harness"]).apply(majority).unstack("harness").dropna().astype(int)
        hs = list(t.columns)
        if len(hs) < 2 or len(t) < 2:
            out.append("Skipped: fewer than 2 harnesses or tasks with graded runs.\n")
            continue
        out.append(f"Per-task majority outcome (solved in at least 2 of 3 repeats; repeat 1 if fewer repeats), {len(t)} tasks.\n")
        out.append(md(pd.DataFrame({"harness": hs, "solved_tasks": [int(t[h].sum()) for h in hs],
                                    "proportion": [t[h].mean() for h in hs]})))
        rs = t.sum(1)
        if ((rs == 0) | (rs == len(hs))).all():
            out.append("\nCochran's Q: not estimable (every task has the same outcome in all harnesses).\n")
        else:
            try:
                q = cochrans_q(t.values)
                out.append(f"\nCochran's Q = {q.statistic:.3f}, df = {q.df}, p = {pfmt(q.pvalue)}\n")
            except Exception as e:
                out.append(f"\nCochran's Q: not estimable ({e}).\n")
        pairs = []
        for a, b in itertools.combinations(hs, 2):
            n10, n01 = int(((t[a] == 1) & (t[b] == 0)).sum()), int(((t[a] == 0) & (t[b] == 1)).sum())
            tab = [[int(((t[a] == 1) & (t[b] == 1)).sum()), n10], [n01, int(((t[a] == 0) & (t[b] == 0)).sum())]]
            p = 1.0 if n10 + n01 == 0 else float(mcnemar(tab, exact=True).pvalue)
            pairs.append({"pair": f"{a} vs {b}", "only_first": n10, "only_second": n01, "diff_in_proportion": t[a].mean() - t[b].mean(), "p_exact": p})
        pdf = pd.DataFrame(pairs)
        pdf["p_holm"] = multipletests(pdf["p_exact"], method="holm")[1]
        out.append("\nPairwise exact McNemar tests, Holm-corrected:\n\n" + md(pdf))
    return "\n".join(out) if out else NA + "\n"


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
        return NA + " (no graded blind runs).\n"
    rate = blind.groupby("model")["resolved"].agg(["mean", "sum", "count"]).reset_index()
    rate.columns = ["model", "blind_resolve_rate", "resolved", "runs"]
    rate["resolved"] = rate["resolved"].astype(int)
    solved = sorted(blind[blind.resolved == 1]["instance_id"].unique())
    out = [md(rate), f"\nTasks solved blind in any repeat ({len(solved)}): " + (", ".join(f"`{x}`" for x in solved) or "none") + "\n",
           "\n### Main table restricted to tasks never solved blind\n"]
    keep = d["graded"][~d["graded"].instance_id.isin(solved)]
    s = summarize(keep, main[~main.instance_id.isin(solved)])
    out.append(md(s[MAIN_COLS]) if len(s) else NA + "\n")
    return "\n".join(out)


def s_behaviors(d):
    m, g = d["main"], d["graded"]
    cols = ["n_steps"] + BINARY
    means = m.groupby(KEY)[cols].mean().reset_index()
    out = [md(means), "\n### Resolve rate when the behavior is present versus absent (pooled over harnesses and models, graded runs)\n"]
    from scipy.stats import fisher_exact
    rows = []
    for b in BINARY:
        x = g[g[b].notna()]
        p, a = x[x[b] == 1]["resolved"], x[x[b] == 0]["resolved"]
        if len(p) == 0 or len(a) == 0:
            rows.append({"behavior": b, "n_present": len(p), "rate_present": np.nan, "n_absent": len(a), "rate_absent": np.nan, "odds_ratio": np.nan, "fisher_p": np.nan})
            continue
        orr, pv = fisher_exact([[p.sum(), len(p) - p.sum()], [a.sum(), len(a) - a.sum()]])
        rows.append({"behavior": b, "n_present": len(p), "rate_present": p.mean(), "n_absent": len(a), "rate_absent": a.mean(), "odds_ratio": orr, "fisher_p": pv})
    tab = pd.DataFrame(rows)
    tab["fisher_p"] = tab["fisher_p"].map(pfmt)
    out.append(md(tab))
    out.append("\nThese comparisons are correlational: harness, model, and task difficulty are not controlled, and runs are not independent.\n")
    return "\n".join(out)


def s_failures(d):
    fl = d.get("failures")
    if fl is None or fl.empty:
        return NA + "\n"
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
        return NA + "\n"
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


def s_audit(d):
    m = d["main"]
    out = []
    for col, title in (("web_lookup_suspect", "Suspected web lookups"), ("edited_tests", "Runs that edited test files")):
        x = m[m[col] == 1]
        out.append(f"{title}: {len(x)} run(s).\n")
        if len(x):
            out.append(md(x[["label", "instance_id", "resolved"]].reset_index(drop=True)))
    return "\n".join(out)


def s_cost(d):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    s = d["summary"]
    if s.empty:
        return NA + "\n"
    fig_dir = d["runs"] / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(7, 5))
    for _, r in s.iterrows():
        ax.errorbar(r["mean_cost"], r["rate"], yerr=[[r["rate"] - r["lo"]], [r["hi"] - r["rate"]]], fmt="o", capsize=3)
        ax.annotate(f"{r['harness']}\n{r['model'].split('/')[-1]}", (r["mean_cost"], r["rate"]), textcoords="offset points", xytext=(6, 6), fontsize=8)
    ax.set_xlabel("mean cost per run (USD)")
    ax.set_ylabel("mean resolve rate (95% CI over tasks)")
    ax.set_ylim(-0.05, 1.05)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(fig_dir / "cost_vs_rate.png", dpi=150)
    plt.close(fig)
    hs = [h for h in ORDER if h in set(s.harness)] + sorted(set(s.harness) - set(ORDER))
    ms = sorted(s.model.unique())
    w = 0.8 / len(ms)
    fig, ax = plt.subplots(figsize=(7, 5))
    for i, m in enumerate(ms):
        x = s[s.model == m].set_index("harness").reindex(hs)
        pos = np.arange(len(hs)) + i * w - 0.4 + w / 2
        e = np.nan_to_num(np.vstack([x["rate"] - x["lo"], x["hi"] - x["rate"]]).astype(float))
        ax.bar(pos, x["rate"].fillna(0), w, yerr=e, capsize=3, label=m)
    ax.set_xticks(np.arange(len(hs)))
    ax.set_xticklabels(hs)
    ax.set_ylabel("mean resolve rate (95% CI over tasks)")
    ax.set_ylim(0, 1.05)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(fig_dir / "resolve_rate.png", dpi=150)
    plt.close(fig)
    t = s[["harness", "model", "mean_cost", "total_cost", "cost_per_resolved"]]
    return md(t) + "\nFigures: `figures/cost_vs_rate.png`, `figures/resolve_rate.png`.\n"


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
    by = df[df.kind.isin(["harness_swap", "rerun"])].groupby(["kind", "model"]).apply(agg).reset_index()
    by["n_pairs"] = by["n_pairs"].astype(int)
    return ("flip rate = share of tasks (graded in both runs) whose resolved outcome differs between the two runs.\n\n" + md(t)
            + "\n### Per model (harness_swap and rerun)\n\n" + md(by)
            + "\nIf harness_swap is about as high as rerun, then swapping the harness changes no more outcomes than rerunning the same harness.\n")


def s_overlap(d):
    m = d["main"]
    runs = {k: x.set_index("instance_id")["files_edited"].fillna("") for k, x in m.groupby(["harness", "model", "repeat"])}
    rows = []
    for kind, a, b in run_pairs(m):
        js = []
        for t in runs[a].index.intersection(runs[b].index):
            sa, sb = set(filter(None, runs[a][t].split("|"))), set(filter(None, runs[b][t].split("|")))
            if sa or sb:
                js.append(len(sa & sb) / len(sa | sb))
        if js:
            rows.append({"kind": kind, "jaccard": float(np.mean(js))})
    if not rows:
        return NA + "\n"
    df = pd.DataFrame(rows)
    t = df.groupby("kind")["jaccard"].agg(n_pairs="count", median="median", mean="mean").reindex(
        [k for k in KINDS if k in set(df.kind)]).reset_index()
    return ("Jaccard similarity of the edited source-file sets, averaged over tasks per run pair (tasks where both sets are empty are skipped).\n\n"
            + md(t))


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


def s_timeouts(d):
    m = d["main"]
    rows = []
    for (h, mo), x in ordered(m.groupby(KEY)):
        to = x[x.timed_out]
        rows.append({"harness": h, "model": mo, "timed_out": len(to), "timed_out_and_resolved": int((to.resolved == 1).sum()),
                     "timed_out_ungraded": int(to.resolved.isna().sum())})
    return md(pd.DataFrame(rows))


def s_cache(d):
    c = d["main"][d["main"].harness == "claude"]
    cols = [x for x in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "cache_read_share") if x in c]
    if not cols or c[cols].isna().all().all():
        return NA + " (no Claude Code usage data).\n"
    t = c.groupby("model")[cols].mean().reset_index()
    return (md(t) + "\nMeans per run. Parsed only for Claude Code from the final result event. "
            "Ariño de la Rubia and Pafka (2026) found that Claude Code caches far less input than other harnesses, which drives cost.\n")


SECTIONS = [("1. Main results", s_main), ("2. Breakdown by level and category", s_breakdown),
            ("3. Run-to-run variability", s_variability), ("4. Hypothesis tests across harnesses", s_tests),
            ("5. Harness versus model effect", s_glm), ("6. Contamination check (blind baseline)", s_blind),
            ("7. Behaviors", s_behaviors), ("8. Failure taxonomy", s_failures), ("9. Patch quality", s_quality),
            ("10. Protocol audit", s_audit), ("11. Cost and efficiency", s_cost),
            ("12. Outcome flip rates by comparison type", s_flip), ("13. Edited-file overlap", s_overlap),
            ("14. Paired harness differences", s_paired), ("15. Timeouts with a passing patch", s_timeouts),
            ("16. Cache use (Claude Code only)", s_cache)]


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
    d = {"runs": runs, "all": df, "main": main_df, "graded": main_df[main_df.resolved.notna()]}
    for key, name in (("failures", "failure_labels.csv"), ("review", "patch_review.csv")):
        if (runs / name).exists():
            d[key] = pd.read_csv(runs / name, dtype=str, keep_default_na=False)
    md_out = [f"# B1 report\n\n{len(df)} runs ({len(main_df)} non-blind), {len(d['graded'])} graded non-blind.\n"]
    for title, fn in SECTIONS:
        try:
            body = fn(d) if len(d["graded"]) or fn in (s_failures, s_quality, s_audit, s_overlap, s_timeouts, s_cache) else NA + " (no graded runs).\n"
        except Exception as e:
            body = f"{NA} ({type(e).__name__}: {e})\n"
        md_out.append(f"## {title}\n\n{body}")
        if fn is s_main:
            print(body)
    (runs / "report.md").write_text("\n".join(md_out))
    print(f"wrote {runs / 'report.md'}")


if __name__ == "__main__":
    main()
