# Evaluation protocol: how the confirmatory run is executed

The model, algorithms, metrics, statistics and sensitivity plan are specified in
[FINAL_DESIGN.md](FINAL_DESIGN.md). This page fixes the *procedure* and the wording about what was
decided when.

## Statement on freezing
The evaluation protocol was finalised before the designated confirmatory run. Earlier exploratory
simulations (the original 30-replication design and development runs on seeds 20260101 and 20270101)
were conducted during model development, and their results informed the refinement of the experimental
design, including the metric definitions, the abandonment rule and the practical-equivalence margins.
The reported confirmatory results use a separate seed (20280101) that played no part in that development.
After the confirmatory run no algorithm, metric or margin was changed; any later change is reported as
a separate, labelled experiment.

## Procedure
| Step | Command | Output folder |
|---|---|---|
| 0 Verification against Erlang-C | part of `hapq-sim final` | `0_verification/` |
| 1 Confirmatory experiment: 200 replications x 3 scenarios x 3 policies = **1,800 runs**, seed 20280101 | part of `hapq-sim final` | `1_confirmatory_primary/` |
| 2 Sensitivity experiments: 100 replications each, one factor at a time | part of `hapq-sim final` | `2_sensitivity_*/`, `sensitivity_paired_differences.csv`, `lateness_sweep_*` |
| 3 Exploratory record of the original design (30 replications, only HAPQ abandons) | part of `hapq-sim final` | `3_exploratory_original_design/` |
| 4 Documents generated from the CSVs | `python scripts/build_final_report.py results/final` | `FINAL_RESULTS.md`, `RESULTS_SUMMARY.md`, `docs/FINDINGS.md`, `docs/DEFENDING_THE_DESIGN.md` |

```
hapq-sim final --out results/final --jobs 4
python scripts/build_final_report.py results/final
```
Both commands are deterministic: the same code, environment and seed reproduce `raw_results.csv`
byte for byte. Individual steps: `hapq-sim all --config config/protocol_primary.yaml --out results/confirmatory`.

## Rules during analysis
1. Every number in a document is produced by the build script from the CSV files.
2. Composite ranks are an appendix (exploratory, descriptive); they never name a winner.
3. Waiting times are shown beside service rate and loss rates.
4. Unfavourable and favourable results are reported alike; the sensitivity analysis is never used to find
   settings under which one policy wins.
5. A sensitivity case in which HAPQ's mechanism cannot activate (lateness sd 0, Poisson arrivals) is labelled a
   sanity check and is never read as evidence of equivalence.

## Release checklist (tick before using any number in the thesis or on the poster)
- [ ] `python -m pytest` passes in the project environment (SimPy, statsmodels installed).
- [ ] `run_manifest.json` and `final_manifest.json` show the real SimPy version.
- [ ] `raw_results.csv` of the confirmatory run has 1,800 rows (200 per policy x scenario).
- [ ] `patient_accounting.csv`: `n_unaccounted` is 0 in every row.
- [ ] All statistics were produced from that `raw_results.csv`; figures were regenerated from it.
- [ ] `FINAL_RESULTS.md`, `RESULTS_SUMMARY.md`, `docs/FINDINGS.md` and the poster agree with the CSVs.
- [ ] The adviser has confirmed (or replaced) the margins.

## Known limits
See FINAL_DESIGN.md section 12.
