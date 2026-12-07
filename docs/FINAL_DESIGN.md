# LINYA queue-policy study: final design specification

> **Status.** This document fixes the experiment *before* the confirmatory run. It contains no
> result numbers; results are generated from the output files (`results/final/`) into
> `FINAL_RESULTS.md`, `RESULTS_SUMMARY.md`, `docs/FINDINGS.md` and `docs/DEFENDING_THE_DESIGN.md`.
> Anything not listed here is not part of the confirmatory experiment. A later change becomes a
> separately labelled experiment, never an edit of the primary design.

## 0. Provenance (what was exploratory, what is confirmatory)
| Stage | Purpose | Replications | Used as |
|---|---|---|---|
| Smoke tests, unit tests | check the code runs and the rules behave | small | not a finding |
| Original design, as first run (`hapq-sim all`, seed 20260101) | explore initial behaviour; only HAPQ's walk-ins could abandon | 30 | exploratory background; reproduced in `3_exploratory_original_design` for the reconciliation table |
| Development runs (seeds 20260101, 20270101) | settle the metric definitions, abandonment rule and margins | 30 / 100 | informed this design; **not** reported as results |
| **Confirmatory experiment** (seed 20280101) | the comparison reported in the thesis | **200 per policy x scenario** | **main results** |
| Sensitivity experiments (seed 20280101) | test one assumption at a time | 100 each | supporting, exploratory |

The exploratory runs informed the revised protocol; the protocol was then fixed and run once on a
seed that played no part in its development. The metric definitions and margins below were
settled after exploratory results had been seen; this is stated, not hidden.

## 1. Research question and scope
Does HAPQ offer a **meaningful** advantage over FIFO and over appointment-based Priority
Scheduling, and what does each policy cost in efficiency (waiting, completed services) versus
service commitments (appointment patients seen near their slot)? The study compares three
policies on identical patients; it does not try to make HAPQ win. Unfavourable results are
reported exactly like favourable ones.

## 2. System model
| Element | Specification |
|---|---|
| Tool | Python, SimPy (discrete-event) |
| Structure | 3 identical service counters, one shared waiting list, non-preemptive service |
| Operating period | arrivals over 480 min; **warm-up 60 min**: only patients arriving in [60, 480] are observed |
| Run end | the run continues until the waiting list is empty, so no observed patient is censored |
| Appointment arrivals | deterministic slots, one every 60/(0.7 x lambda) min; actual arrival = slot + lateness, lateness ~ Normal(0, sd = 10 min) truncated to +-30 min, arrival clamped at 0; every appointment patient arrives |
| Walk-in arrivals | Poisson process, rate 0.3 x lambda |
| Mix | 70 % appointment, 30 % walk-in (share of expected arrivals) |
| Service time | Exponential, mean 13.5 min, same for every patient and policy (3 counters give capacity 13.33 patients/h) |
| Scenarios | light lambda = 8/h (rho 0.60), moderate 10/h (0.75), heavy 12/h (0.90) |

*Note on "M/M/3".* The primary model is **not** an exact M/M/3 queue: appointments arrive on a
schedule. M/M/3 appears only in the verification step (`arrival_mode = poisson`), where the
simulator is checked against Erlang-C.

## 3. Patient behaviour (identical for every policy)
* **Appointment patient**: held a slot. **Walk-in patient**: did not. Both are tracked by
  `original_category` for the whole run; this is the label every metric uses.
* **Walk-in abandonment**: every walk-in leaves if service has not *started* when its wait
  reaches 60 min (strict cutoff, wait measured from physical arrival). The same rule applies
  under FIFO, Priority and HAPQ (`abandonment_scope = all_algorithms`).
* **Appointment patients never abandon** in the primary design. Sensitivity runs give every
  appointment patient a patience limit (30 or 60 min) under all policies, with the clock
  starting at **physical arrival**: the same clock as the walk-in limit and every wait statistic.
* **Abandonment is behaviour of patients, not a feature of a policy.** The only thing that is
  allowed to differ between policies is the order in which waiting patients are served and
  HAPQ's grace rule.
* **The grace rule is HAPQ's algorithm, not a patient-loss rule.** A late appointment patient
  is reclassified by HAPQ only. Giving the rule to FIFO or Priority would turn them into HAPQ.

## 4. The three algorithms (explicit rules)
Dispatch runs whenever a patient arrives or a counter becomes free: (1) every waiting patient whose
abandonment deadline has been reached leaves first; (2) while a counter is free and someone is
waiting, the algorithm picks the next patient; (3) otherwise the counter stays idle. A counter is
never idle while an eligible patient waits and is never held for a patient who has not arrived.

| | FIFO | Priority Scheduling | HAPQ |
|---|---|---|---|
| **Eligible** | any waiting patient | any waiting patient | any waiting patient (a patient is eligible from physical arrival; an early appointment patient is eligible at arrival, not at the slot) |
| **Selection** | earliest arrival time | an appointment patient if any waits (earliest scheduled time), else the earliest-arrived walk-in | an appointment patient if any waits (earliest scheduled time), else the earliest-arrived walk-in |
| **Late appointment patient** | served in arrival order | keeps appointment priority however late | arriving **at or beyond 15 min** after the slot: permanently reclassified as a walk-in at arrival; arrival time and wait clock are unchanged; arriving earlier or within 15 min keeps status |
| **Walk-in may be chosen when** | at its turn | only if no appointment patient waits | only if no appointment patient waits |
| **Tie-breaking** | lowest patient id | lowest patient id | lowest patient id |
| **Abandonment** | primary rule (section 3) | primary rule | primary rule |
| **Counted as** | by `original_category` | by `original_category` | by `original_category`; a reclassified patient is also counted in `n_reclassified` |

No scoring formula, extra tier or other feature exists. HAPQ differs from Priority in exactly one
way: the grace rule. Where nobody is late enough to be reclassified, HAPQ and Priority coincide.

## 5. Outcome measures
Column identifiers are the standard vocabulary (see glossary, section 11). Measures are reported in
groups so the trade-offs are visible; no single score decides a winner.

| Group | Measure (column) | Definition |
|---|---|---|
| Overall efficiency | mean waiting time (`avg_wait`) | mean wait of all observed patients; abandoners contribute their wait until abandonment |
| | maximum wait (`max_wait`), mean queue length (`avg_queue_len`) | as named |
| Appointment service | appointment delay (`appointment_delay_mean`) | mean of max(0, service start - max(arrival, slot)); abandoners measured to abandonment |
| | appointment promise miss (`appointment_promise_miss`) | share of appointment patients delayed > 15 min **or lost** |
| | appointment loss rate (`appointment_loss_rate`) | appointment patients who left without service / appointment patients |
| Walk-in service | walk-in p90 wait (`walkin_wait_p90`) | 90th percentile of true walk-in waits |
| | walk-in promise miss (`walkin_promise_miss`) | share of walk-ins who abandoned or waited > 45 min |
| | walk-in abandonment rate (`walkin_abandonment_rate`) | walk-ins who abandoned / walk-ins |
| Capacity and loss | patients served (`n_served`), service rate (`service_rate`) | completed services; share of observed patients served |
| | total loss rate (`total_loss_rate`) | patients who left without service / all observed |
| | utilization (`utilization`) | busy counter time / capacity. A capacity measure, **not** a score to minimise |
| Fairness | Jain's index (`jfi`) and category waits (`avg_wait_appointment`, `avg_wait_walkin`) | with two categories the index is almost determined by the ratio of the two waits; the waits themselves are reported |

**Accounting identity (checked in every run).**
`observed = served + abandoned`. The run ends with an empty queue, so the "still waiting at closing"
term is zero by construction (column `n_unaccounted`, asserted equal to 0). Counts are also split
by cohort (`n_appointment_served`, `n_walkin_abandoned`, ...). No patient is counted twice or
silently removed; there is no turn-away rule.

**Reporting rule.** A lower mean wait is never presented without the service rate and loss rates,
because a policy can shorten waits partly by letting patients leave.

## 6. Randomness
Common random numbers: the patient stream of a replication is generated once from
`base_seed + 1000 x scenario index + replication` and replayed identically to every policy. Streams
for walk-in arrivals, lateness and service times are separate. Different scenarios use different
seeds (independent samples for the load analysis). Confirmatory `base_seed` = 20280101.

## 7. Statistical analysis plan
The statistical unit is the **replication**, never the patient.
1. Descriptives per policy x scenario: mean, SD, min, max, 95 % CI of the mean (`summary_statistics.csv`).
2. **Omnibus: Friedman test** across the three policies (blocks = replications); Kendall's W reported.
   Kruskal-Wallis and the randomized-block ANOVA are stored as supplementary checks only (the former
   ignores the matching). Shapiro-Wilk/Levene are stored for information; they do not choose the test.
3. **Pairwise: paired Wilcoxon signed-rank**, Holm-corrected within the family (below), with mean paired
   differences, 95 % CIs and d_z (`paired_differences.csv`).
4. **Families.** Confirmatory family = 3 pairs x 3 scenarios x 4 service-promise metrics = 36 tests.
   All other metrics are a separate secondary family. Omnibus tests are Holm-corrected as a table.
5. **Practical equivalence (TOST).** For a paired difference A - B and margin m: A is *better/worse*
   if the whole 95 % CI lies beyond m; *equivalent* if the Holm-adjusted TOST p < 0.05 (the 90 % CI lies
   inside +-m); otherwise *inconclusive*. The stricter "whole 95 % CI inside m" rule is stored as
   `verdict_strict`. Equivalence is never inferred from a non-significant test.
6. **Margins** (researcher-defined; **not** facility service standards; to be confirmed by the adviser
   and the laboratory): appointment delay 1 min; appointment promise miss 2 points; walk-in p90 2 min;
   walk-in promise miss 2 points; walk-in abandonment 2 points; appointment loss 1 point; mean wait
   1 min; total loss 2 points; service rate 2 points. Robustness: every verdict is recomputed at
   0.5x, 1x and 2x the margins (`margin_robustness.csv`); data and intervals do not change.
7. **Load analysis** (secondary): per policy, ANOVA/Tukey or Kruskal-Wallis/Dunn across the three loads.
8. **Composite ranking** is descriptive and **exploratory**, shown only in an appendix with the direction
   of each metric stated; it is never used to name an overall winner (`ranking_*.csv`).
9. Evidence statements in the thesis cite paired intervals and verdicts, not ranks.

## 8. Sensitivity analysis (exploratory; one factor at a time; never pooled with the confirmatory runs)
| Factor | Primary | Tested values | Purpose |
|---|---|---|---|
| Patient mix (appointment share) | 70 % | 50 %, 30 % | dependence on the assumed mix |
| Lateness spread (sd, truncated at +-30) | 10 min | 0*, 5, 15, 20, 25 | does HAPQ depend on the lateness assumption? sweep shown as a figure |
| Grace period | 15 min | 10, 20 | dependence on the grace choice |
| Walk-in patience | 60 min | 30, 90 | patience drives losses |
| Appointment patience (all policies, clock from arrival) | never abandon | 30, 60 min | is HAPQ's appointment loss an artefact of the patience rule? |
| Assumption check: only HAPQ's walk-ins abandon | all policies | legacy | quantifies the artefact of the original specification |
| Assumption check: Poisson arrivals | scheduled | Poisson* | nobody is late |

\* A case in which HAPQ's mechanism cannot activate (sd 0, Poisson). A zero difference there is a
sanity check (HAPQ must equal Priority), **not** evidence of equivalence under realistic lateness.
Sensitivity runs use 100 replications and are labelled exploratory. Their intervals are wider than
the primary run's, so some cells that the primary run resolves read "inconclusive".

## 9. Verification and validation
* **Verification**: with Poisson arrivals and FIFO the model is an exact M/M/3 queue; simulated Wq, Lq and
  utilization must match Erlang-C (pass threshold 5 %; the observed worst error is reported in the results).
* **Rules**: one automated test per edge case E1-E16 (`docs/EDGE_CASES.md`), plus tests of the abandonment
  rule per policy, the accounting identity, TOST and the verdicts.
* **Real-environment requirement**: the confirmatory numbers must come from the SimPy installed in the project
  environment. `run_manifest.json` records the simulator version; a result produced with another
  discrete-event engine is provisional.
* **Release checklist**: all policies use identical patient inputs within a replication; the same abandonment
  rule; accounting identity holds; 480/60-minute window applied; 200 replications x 3 policies x 3 scenarios =
  1,800 confirmatory runs present; all statistics run on `raw_results.csv`; tests pass; report and figures regenerated
  from the CSVs.

## 10. Software and execution
```
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest
hapq-sim final --out results/final --jobs 4          # verification + confirmatory + sensitivity + exploratory record
python scripts/build_final_report.py results/final    # all reports, summaries and documents from the CSVs
```
Source-of-truth files per run folder: `raw_results.csv`, `summary_statistics.csv`, `paired_differences.csv`,
`tests_algorithms_omnibus.csv`, `margin_robustness.csv`, `patient_accounting.csv`, `run_manifest.json`;
at the top level `sensitivity_paired_differences.csv`, `lateness_sweep_hapq_minus_priority.csv`, `final_manifest.json`.
No result is typed into a document by hand.

## 11. Glossary (one term per concept; identifiers in code and CSVs use the same words)
| Term | Meaning | Identifier |
|---|---|---|
| Appointment patient | patient with a scheduled slot | `appointment`, `n_appointment` |
| Walk-in patient | patient without a slot | `walkin`, `n_walkin` |
| Appointment delay | time beyond max(arrival, slot) before service starts | `appointment_delay_mean` |
| Walk-in waiting time | arrival until service starts (or abandonment) | `avg_wait_walkin`, `walkin_wait_p90` |
| Abandonment | leaving before service starts after reaching the patience limit | `n_abandoned` (code: `ABANDONED`, `abandon_time`) |
| Lost appointment | appointment patient who left without service | `appointment_loss_rate` |
| Promise miss | exceeding the defined target (appointment > 15 min or lost; walk-in > 45 min or abandoned) | `*_promise_miss` |
| Completed service | patient who finished service | `n_served`, `service_rate` |
| Patients remaining at closing | patients still waiting when observation ends: always 0 here | `n_unaccounted` |
| Statistical significance | evidence of a difference (Wilcoxon, Holm) | `holm_p_wilcoxon` |
| Practical equivalence | difference demonstrably smaller than the margin (TOST) | `verdict` |
"Priority Scheduling" is the name of the policy; `PRIORITY` is its identifier in files.

## 12. Limitations (to be stated in the thesis)
Exponential service times for every patient; assumed lateness distribution and mix; no test types; one
fixed 60-minute walk-in patience; margins are researcher-defined; the model is a simplification of a
laboratory and no facility data were used. Results describe the model, not a measured laboratory.

## 13. Decisions that need sign-off
The margins (section 7); the lateness distribution; whether appointment patients should be given a patience
limit in the primary design (it is a sensitivity case because no data support a value); the 15/45-minute
promise thresholds.
