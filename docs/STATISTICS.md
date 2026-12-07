# Statistical analysis (as implemented in `stats.py`)

## Design
Within a load scenario the three algorithms are run on the same seeds
(common random numbers), so each replication is a **block** and the three
algorithm results in it are correlated by design. Different scenarios use
different seeds, so the load-scenario comparison uses independent samples.

## A. Comparing the three algorithms (per scenario × metric, matched design)
The statistical unit is the **replication**, never the patient.
1. **Omnibus: Friedman test** across FIFO, PRIORITY and HAPQ (blocks = replications); Kendall's W is reported.
   It needs no normality assumption and respects the matching. With two algorithms the paired Wilcoxon test is used.
2. **Post hoc** (only if the omnibus test is significant): **paired Wilcoxon signed-rank** for every pair,
   Holm-adjusted within the metric, with Cohen's d and d_z.
3. The randomized-block ANOVA and Kruskal-Wallis statistics are stored as **supplementary checks** (Kruskal-Wallis
   ignores the matching, so it is never primary). Shapiro-Wilk and Levene are stored for information; they do not
   choose the test.

Output: `tests_algorithms_omnibus.csv`, `tests_algorithms_pairwise.csv`, `tests_linya_*.csv`.

## B. Effect of load on each algorithm (Objective 3)
For each algorithm and metric: one-way ANOVA across S1/S2/S3 on independent
samples (Tukey–Kramer post hoc), with the same assumption checks and
Kruskal-Wallis/Dunn fallback. HAPQ's abandoning rate is tested as a supplementary
metric. Output: `tests_load_*.csv`.

## C. Composite ranking (Section 3.8.5): exploratory and descriptive only
Per scenario and core metric, algorithms are ranked by mean (ties share the
average rank); ranks are summed over 5 metrics × 3 scenarios = 15 events; the
lowest total wins. Output: `ranking_*.csv`.

## D. Paired differences, Holm families, TOST and practical verdicts (`paired.py`, `paired_differences.csv`)
Because policies share patients within a replication, the sharpest comparison is the **paired
difference** per replication, for the three contrasts HAPQ−PRIORITY, HAPQ−FIFO, PRIORITY−FIFO: mean
difference, 95 % t-interval, paired t and Wilcoxon p, d_z.

* **Holm families.** The confirmatory family is every pair × scenario × primary metric
  (3 × 3 × 4 = 36). Every other metric forms a separate secondary family, so descriptive extras can
  neither dilute nor inflate the confirmatory correction.
* **Practical verdict.** Against a pre-declared margin *m* (`Config.margins`): *A better/worse* if the whole
  95 % CI lies beyond ∓*m*; *equivalent* if the **Holm-adjusted TOST p < 0.05** (equivalently the 90 % CI lies
  inside ±*m*, corrected for the family); *inconclusive* otherwise. `verdict_strict` demands that the whole 95 % CI
  lie inside. A non-significant difference never counts as equivalence. For "higher is better" metrics (service
  rate, Jain's index) the direction is flipped.
* **Margin robustness** (`margin_robustness.csv`, `margin_robustness_counts.csv`): every verdict is recomputed with
  the margins multiplied by 0.5, 1 and 2. The data and the intervals do not change, only the yardstick.

## E. Ranking variants (`ranking_variants.csv`)
Composite ranks (A, C above) are reported with: thesis composite; service-promise composite;
service-promise with ties inside the practical margin; Wq and Lq only. If the order changes between
variants the ranking is not evidence.

## Caveats you must state
* Composite ranks use **means regardless of significance**; interpret them only with the paired intervals.
* Kruskal-Wallis ignores blocking; Friedman is its blocked analogue (SPEC_DISCREPANCIES #5).
* Margins are policy choices (EVALUATION_PROTOCOL §5, adviser sign-off).
