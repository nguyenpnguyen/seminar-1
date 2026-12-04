# B1 report

135 runs (135 non-blind), 135 graded non-blind.

## 1. Main results

| harness | model | n_runs | resolve_rate [95% CI] | pass@3 | median_min | mean_cost | total_cost | cost_per_resolved | empty_patch_rate |
|---|---|---|---|---|---|---|---|---|---|
| claude | anthropic/claude-haiku-5.5 | 45 | 0.33 [0.13, 0.60] | 0.333 | 0.800 | 0.006 | 0.256 | 0.017 | 0.000 |
| opencode | anthropic/claude-haiku-5.5 | 45 | 0.24 [0.07, 0.47] | 0.333 | 0.610 | 0.004 | 0.202 | 0.018 | 0.044 |
| mini | anthropic/claude-haiku-5.5 | 45 | 0.38 [0.13, 0.62] | 0.400 | 1.070 | 0.005 | 0.247 | 0.015 | 0.000 |

Graded runs only; blind runs excluded. The CI resamples tasks (10,000 draws, seed 0).

## 2. Harness vs rerun vs model (H1-H3, H5)

flip rate = share of tasks (graded in both runs) whose resolved outcome differs between the two runs.

| kind | n_pairs | median_flip | mean_flip | min | max |
|---|---|---|---|---|---|
| rerun | 9 | 0.000 | 0.044 | 0.000 | 0.133 |
| harness_swap | 9 | 0.133 | 0.104 | 0.000 | 0.200 |

If harness_swap is about as high as rerun, then swapping the harness changes no more outcomes than rerunning the same harness.

### Paired harness differences

| model | pair | n_tasks | mean_diff | CI90 | CI95 | 95% CI excludes 0 |
|---|---|---|---|---|---|---|
| anthropic/claude-haiku-5.5 | claude - opencode | 15 | 0.089 | [-0.02, 0.22] | [-0.04, 0.27] | no |
| anthropic/claude-haiku-5.5 | claude - mini | 15 | -0.044 | [-0.13, 0.00] | [-0.13, 0.00] | no |
| anthropic/claude-haiku-5.5 | opencode - mini | 15 | -0.133 | [-0.27, -0.02] | [-0.29, 0.00] | no |

Difference in per-task mean resolve rate (mean over repeats, then over tasks both harnesses have graded runs for); paired bootstrap over tasks, 10,000 draws, seed 0.

## 3. Harness versus model effect (H4)

Tasks solved by every run or by no run are dropped before fitting (12 dropped, 3 kept); otherwise the task fixed effects cause perfect separation.

Model: `resolved ~ C(harness) + C(model) + C(instance_id)`, binomial GLM, likelihood-ratio tests.

| test | deviance_diff | df | p |
|---|---|---|---|
| drop harness | 11.667 | 2 | 0.0029 |

## 4. Contamination check (H7)

No graded blind runs.

## 5. Testing behavior (H6)

| behavior | n_present | rate_present | n_absent | rate_absent | odds_ratio | fisher_p |
|---|---|---|---|---|---|---|
| ran_tests_after_edit | 109 | 0.312 | 26 | 0.346 | 0.856 | 0.8157 |

This comparison is correlational: harness, model, and task difficulty are not controlled, and runs are not independent.

## 6. Protocol audit

Suspected web lookups: 14 run(s).

| label | instance_id | resolved |
|---|---|---|
| mini__anthropic_claude-haiku-5.5__r1 | networktocode__ntc-templates-2118 | 0 |
| claude__anthropic_claude-haiku-5.5__r1 | pylint-dev__pylint-10350 | 1 |
| claude__anthropic_claude-haiku-5.5__r2 | pylint-dev__pylint-10350 | 1 |
| mini__anthropic_claude-haiku-5.5__r1 | pybamm-team__pybamm-4865 | 1 |
| claude__anthropic_claude-haiku-5.5__r1 | pybamm-team__pybamm-4865 | 1 |
| claude__anthropic_claude-haiku-5.5__r2 | pybamm-team__pybamm-4865 | 1 |
| mini__anthropic_claude-haiku-5.5__r2 | pybamm-team__pybamm-4865 | 1 |
| claude__anthropic_claude-haiku-5.5__r3 | pylint-dev__pylint-10350 | 1 |
| mini__anthropic_claude-haiku-5.5__r2 | networktocode__ntc-templates-2118 | 0 |
| claude__anthropic_claude-haiku-5.5__r3 | pybamm-team__pybamm-4865 | 1 |
| mini__anthropic_claude-haiku-5.5__r3 | pybamm-team__pybamm-4865 | 1 |
| opencode__anthropic_claude-haiku-5.5__r1 | pybamm-team__pybamm-4865 | 0 |
| opencode__anthropic_claude-haiku-5.5__r2 | pybamm-team__pybamm-4865 | 0 |
| opencode__anthropic_claude-haiku-5.5__r3 | pybamm-team__pybamm-4865 | 0 |

Runs that edited test files: 0 run(s).

Timed-out runs: 1, of which 0 resolved.

Runs where the harness failed to start (exit code 127 or `timeout: failed to run command`): 0.
