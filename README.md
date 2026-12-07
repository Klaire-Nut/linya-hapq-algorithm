# HAPQ-Sim

Discrete-event simulation (Python 3 + SimPy 4) that compares three queueing
algorithms for patient flow in a medical laboratory:

| Algorithm | Rule |
|---|---|
| **FIFO** | One shared queue, strict arrival order, category ignored. |
| **Priority Scheduling** | Non-preemptive, two static levels: appointment before walk-in. |
| **HAPQ** (Hybrid Adaptive Priority Queue) | Priority Scheduling plus a 15-minute grace period (late appointments become walk-ins) and a strict 60-minute walk-in patience limit (abandoning). |

Exactly these three policies are compared, all ranked and all tested against each other.
The research question is whether HAPQ offers a *meaningful* advantage over FIFO and over
appointment-based Priority Scheduling.

It implements the *frozen* HAPQ design of the thesis *Comparative Evaluation of
Queueing Algorithms for Patient Flow Optimization in Medical Laboratory
Services in Davao City*: 3 shared counters, 2 patient categories
(Appointment 70% / Walk-in 30%), 3 load scenarios (ρ = 0.60 / 0.75 / 0.90),
followed by the statistical analysis plan of Chapter 3 (the confirmatory run uses 200 replications per cell).

> **Start with [docs/FINAL_DESIGN.md](docs/FINAL_DESIGN.md) (the locked design), then
> [results/final/RESULTS_SUMMARY.md](results/final/RESULTS_SUMMARY.md) (one page) and
> [results/final/FINAL_RESULTS.md](results/final/FINAL_RESULTS.md).** All result documents are generated from the
> CSV files; no number is typed by hand. The findings are *provisional* until `hapq-sim final` has been re-run with
> the real SimPy in your own environment.

## Quick start

```bash
git clone <this-repo> && cd hapq-sim
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

python -m pytest                    # test suite, ~20 s
hapq-sim smoke                      # 3-replication end-to-end check, a few seconds
hapq-sim validate                   # simulator vs. exact Erlang-C theory (should print PASSED)
hapq-sim all --out results/full     # the thesis design as written (30 replications) + analysis
hapq-sim final --out results/final --jobs 4   # the whole pre-declared protocol (a few minutes)
python scripts/build_final_report.py results/final   # -> RESULTS_SUMMARY.md, FINAL_RESULTS.md, docs/FINDINGS.md, ...
```

Python 3.10+ is required. The full experiment takes about one second on a
laptop, so there is no reason not to run it repeatedly.

## What `hapq-sim all` produces (in `--out`)

| File | Content |
|---|---|
| `raw_results.csv` | One row per run: all metrics, counts, seed. |
| `summary_statistics.csv` | Mean, SD, min, max, 95% CI per scenario × algorithm × metric. |
| `tests_algorithms_omnibus.csv` | Friedman omnibus test per scenario × metric (primary), with RB-ANOVA / Kruskal-Wallis as supplementary checks. |
| `tests_algorithms_pairwise.csv` | Tukey or Dunn post-hoc with Cohen's d, for significant omnibus results. |
| `paired_differences.csv` | The three paired contrasts with 95 % CI, Wilcoxon p, Holm-adjusted p (per family) and a practical verdict against the declared margin. |
| `ranking_variants.csv` | Composite ranks under four metric sets (exploratory, descriptive). |
| `margin_robustness.csv` | Every verdict recomputed at 0.5x, 1x and 2x the margins. |
| `patient_accounting.csv` | Served / abandoned / lost counts per policy and load. |
| `tests_linya_*.csv`, `ranking_linya_*.csv` | Same analysis and ranking on the four service-promise metrics. |
| `tests_load_omnibus.csv`, `tests_load_pairwise.csv` | Load-scenario effect per algorithm (Objective 3). |
| `ranking_by_metric.csv`, `ranking_composite.csv` | The 15 ranking events and composite score (Section 3.8.5). |
| `figures/*.png` | Bar charts with 95% CI, wait by category, booked-vs-walk-in trade-off, HAPQ−Priority forest plot. |
| `run_manifest.json` | Full config, package versions and UTC timestamp for reproducibility. |

The final, confirmatory run and its report are in `results/final/` (start with `FINAL_RESULTS.md`).

## Commands

```
hapq-sim run       --config C --out DIR [--replications N] [--seed S] [--jobs J] [--abandon-scope hapq_only|all_algorithms]
hapq-sim analyze   --out DIR [--config C]
hapq-sim all       (run + analyze)
hapq-sim validate  [--rates 8 10 12] [--replications 10] [--duration 100000] [--tolerance 0.05]
hapq-sim smoke
hapq-sim final    [--out DIR] [--replications 200] [--sensitivity-replications 100] [--jobs N]
```

You can also use it as a library:

```python
from hapq_sim.config import Config
from hapq_sim.experiment import run_experiments
df = run_experiments(Config(replications=10))
print(df.groupby(["scenario", "algorithm"])["avg_wait"].mean())
```

## Configuration

Everything is in one dataclass (`src/hapq_sim/config.py`) and can be overridden
from YAML. See [docs/CONFIGURATION.md](docs/CONFIGURATION.md). Ready-made files:

* `config/default.yaml` — the frozen thesis design.
* `config/sensitivity_all_abandon.yaml` — walk-ins abandon under **every** algorithm.
* `config/sensitivity_poisson.yaml` — all arrivals Poisson (the original M/M/3 assumption).
* `config/protocol_primary.yaml` — the frozen confirmatory protocol (seed 20280101, 200 replications, symmetric abandonment).

## Repository layout

```
src/hapq_sim/
  config.py       parameters, validation, YAML
  patients.py     patient model + algorithm-independent patient-stream generator (common random numbers)
  algorithms.py   FIFO, PriorityScheduling, HAPQ
  clinic.py       SimPy model: shared counters, dispatch, strict abandoning
  metrics.py      per-replication metrics (empirical utilization and queue length)
  experiment.py   runs the experiment matrix, optional multiprocessing, manifest
  stats.py        Friedman + Wilcoxon-Holm, RB-ANOVA/Kruskal-Wallis (supplementary), Tukey/Dunn (load), Cohen's d
  paired.py       paired contrasts, Holm families, practical-equivalence verdicts
  ranking.py      composite ranking and its variants
  final.py        the whole pre-declared protocol
  plots.py        figures
  validation.py   Erlang-C verification
  cli.py          command line
tests/            one test per edge case, plus generator, metrics, statistics, validation, CLI
docs/             design spec, edge cases, metrics, statistics, architecture, findings, discrepancies
config/           YAML configurations
results/          reference outputs
scripts/          helper to render result tables
```

## Documentation

| Document | Read it to learn |
|---|---|
| [docs/DESIGN_SPEC.md](docs/DESIGN_SPEC.md) | The frozen HAPQ rules and pseudocode of all three algorithms. |
| [docs/EDGE_CASES.md](docs/EDGE_CASES.md) | The decision table (E1–E16) and which test proves each row. |
| [docs/METRICS.md](docs/METRICS.md) | Exact metric definitions and the measurement window. |
| [docs/STATISTICS.md](docs/STATISTICS.md) | The analysis plan and decision rules as implemented. |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the code works; event ordering; why results are reproducible. |
| [docs/CONFIGURATION.md](docs/CONFIGURATION.md) | Every parameter. |
| [docs/FINDINGS.md](docs/FINDINGS.md) | What the simulation shows (generated from the results). |
| [results/final/FINAL_RESULTS.md](results/final/FINAL_RESULTS.md) | The final results report generated from the confirmatory run. |
| [docs/FINAL_DESIGN.md](docs/FINAL_DESIGN.md) | **The locked design**: model, algorithm rules, metrics, statistics, sensitivity plan, glossary, limitations. |
| [docs/EVALUATION_PROTOCOL.md](docs/EVALUATION_PROTOCOL.md) | How the confirmatory run is executed, the freezing statement and the release checklist. |
| [docs/DEFENDING_THE_DESIGN.md](docs/DEFENDING_THE_DESIGN.md) | The three-policy design in one page; panel Q&A. |
| [docs/SPEC_DISCREPANCIES.md](docs/SPEC_DISCREPANCIES.md) | Inconsistencies found in the spec while implementing it, with recommendations. |
| [docs/THESIS_MAPPING.md](docs/THESIS_MAPPING.md) | Thesis section ↔ code, and manuscript wording that must change. |

## Verification

* **Automated tests** (`python -m pytest`), including one per edge case E1–E16 and tests for the appointment-cohort attribution, Holm families and equivalence verdicts.
* **Erlang-C validation:** with Poisson arrivals and FIFO the model is an exact
  M/M/3 queue. Simulated Wq, Lq and utilization match theory within **0.55 %**
  at λ = 8, 10 and 12 patients/hour (10 replications × 100 000 minutes).
* **Cross-checks:** RB-ANOVA agrees with `statsmodels.AnovaRM`; Tukey agrees
  with `scipy.stats.tukey_hsd`; a Little's-law consistency column is written to
  every run.
* **Determinism:** identical seeds give byte-identical results, serial or parallel.

## Limitations

This is a simulation of a *designed* system, not of a measured laboratory. The
appointment lateness distribution, the 60-minute patience and the 15-minute
grace period are assumptions taken from the literature or chosen by the
researcher. See [docs/SPEC_DISCREPANCIES.md](docs/SPEC_DISCREPANCIES.md).
