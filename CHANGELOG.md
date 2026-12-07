# Changelog

## 3.0.0: locked design, one abandonment rule, equivalence testing, generated documents
**Changed (breaking: CSV column and config names)**
* Standard vocabulary everywhere (code, CSVs, docs): *appointment patient*, *walk-in patient*, *abandonment* (was
  `reneging`), `appointment_*` (was `appt_*`), `walkin_abandonment_rate`, `appointment_loss_rate`, `n_abandoned`,
  `abandonment_scope`, `include_abandoned_waits`. Glossary: `docs/FINAL_DESIGN.md` section 11.
* **Omnibus test is Friedman** (matched replications); post hoc is paired Wilcoxon + Holm. Kruskal-Wallis and the
  RB-ANOVA are supplementary only.
* One abandonment rule for every policy (`Algorithm.patience_for`); optional `appointment_patience` (same for all
  policies, clock from physical arrival). Grace-period reclassification remains HAPQ's defining rule.
* Equivalence by **TOST** (Holm-adjusted within the 36-test family) with direction-aware verdicts; `verdict_strict`
  keeps the whole-95 %-CI rule; margins recomputed at 0.5x/1x/2x (`margin_robustness.csv`).

**Added**
* Capacity and loss metrics: `service_rate`, `total_loss_rate`, cohort counts, `n_unaccounted`; `patient_accounting.csv`;
  an assertion that observed = served + abandoned in every run.
* Sensitivity grid: mix 50/50 and 30/70; lateness sd 0, 5, 15, 20, 25; grace 10 and 20; walk-in patience 30 and 90;
  appointment patience 30 and 60; legacy only-HAPQ-abandons; Poisson. Lateness sweep table and figure. Exploratory
  record of the original design for the reconciliation table.
* `docs/FINAL_DESIGN.md` (full specification), rewritten `docs/EVALUATION_PROTOCOL.md` (honest freezing statement,
  release checklist), results summary page, verdict matrix, reconciliation table.
* `docs/FINDINGS.md` and `docs/DEFENDING_THE_DESIGN.md` are generated from templates by `scripts/build_final_report.py`.
* The run manifest records the simulator version; the report is marked PROVISIONAL when it is not real SimPy.

**Removed:** the composite ranking as a basis for conclusions (kept as an exploratory appendix).

## 2.0.0: three-policy study (FIFO, Priority, HAPQ)
**Removed:** DEADLINE and QUOTA (algorithms, sweep command, operating-point rule, tuning seed,
`walkin_promise`, `quota_k`, `reference_algorithms`, `docs/ALTERNATIVE_ALGORITHMS.md`, candidate configs).
The thesis contribution is HAPQ; a rigorous comparison of three policies replaces a thinner comparison of five.

**Fixed**
* Category metrics now follow the **appointment status**, not HAPQ's relabelling; appointment patients who
  abandon count as missed promises (`appointment_loss_rate`). The earlier apparent HAPQ advantage on
  appointment patients was largely bookkeeping. Old definitions kept as `*_finalcat` diagnostics.
* FIFO is a full competitor: ranked, tested in the omnibus tests and contrasted with both others.
* Holm correction applied per pre-declared family (36 confirmatory tests), not over every row.
* Paired contrasts have one consistent orientation: HAPQ−PRIORITY, HAPQ−FIFO, PRIORITY−FIFO.
* `walkin_abandonment_rate` is tested for every policy in the load analysis.

**Added**
* Practical-equivalence margins and verdicts (`better` / `worse` / `equivalent` / `inconclusive`).
* Ranking variants (`ranking_variants.csv`), trade-off and forest figures.
* Protocol: 200 replications on a fresh seed (20280101); nine one-at-a-time sensitivity runs
  (abandonment scope, lateness sd 5/20, grace 5/30, patience 30/90, appointment share 50 %, Poisson).
* Tests for cohort attribution, verdicts, Holm families, margin ties, and removed policies.
