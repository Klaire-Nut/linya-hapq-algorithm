# Spec discrepancies and open decisions

Found while turning the frozen specification into running code. Each item says
what the code does today, why it matters, and what to decide. Items 1, 2, 6–9 and 14
affect the *conclusions*; the rest are wording fixes.

## Affects conclusions

### 1. Reneging is modelled only for HAPQ (validity threat)
*Spec:* FIFO and Priority never abandon; HAPQ walk-ins abandon at 60 min.
*Problem:* abandonment is patient behaviour. Applying it to one algorithm makes
that algorithm look better by shrinking its own queue.
*Code:* `abandonment_scope: hapq_only` (spec) vs `all_algorithms` (sensitivity).
With `all_algorithms`, HAPQ no longer beats Priority (FINAL_RESULTS §6 and §8). The confirmatory protocol uses `all_algorithms`; the original spec is kept as a sensitivity run.
*Decide:* report both, or adopt `all_algorithms` as primary and state that
patience is a property of walk-in patients.

### 2. With shared counters, HAPQ ≈ Priority Scheduling
*Problem:* Priority Scheduling as specified also gives idle counters to waiting
walk-ins, so the "unused capacity goes to walk-ins" mechanism is **not unique to
HAPQ**. The sentence "Unlike static Priority Scheduling … HAPQ recovers unused
appointment capacity" in the *Frozen Spec v3* contribution paragraph is
therefore incorrect for this baseline and should not be used. What HAPQ adds is
grace-period reclassification (+ abandoning), which is small (FINAL_RESULTS §4 and §8).
*Options:* (a) accept and state this honestly; (b) use a reserved-lane Priority
(2 appointment + 1 walk-in counter, no sharing) as the baseline so dynamic
sharing is HAPQ's contribution — **not implemented**, can be added; (c) give
HAPQ a mechanism that benefits walk-ins (e.g. bounded aging), which reverses the
"walk-ins are never prioritised" decision. Discuss with the adviser.

### 6. "Utilization: lower is better" rewards abandonment
Empirical utilization differs < 1 % across algorithms and only falls when
patients leave. Treat it as descriptive, or set `utilization_direction: higher`,
or exclude it from the composite.

### 7. "Poisson arrivals / M/M/3" no longer describes the model
Appointments are scheduled (deterministic slots + lateness); only walk-ins are
Poisson. The system is not M/M/3, and is much less congested than M/M/3 at the
same ρ (S3 mean wait ≈ 9–11 min vs 36.8 min). The Erlang-C result is used only
to *verify* the simulator. Reword the assumptions list and System Model heading;
run `config/sensitivity_poisson.yaml` if you want the original assumption.

### 8. Appointment lateness distribution is an assumption
The thesis cites ±10–20 min (Chen et al., 2023) but gives no distribution.
Implemented: Normal(0, 10) truncated at ±30. About 6.7 % of appointments are
≥ 15 min late. HAPQ's unique effect scales with this parameter (at sd = 5 it
vanishes). State the distribution and justify it, or sweep `deviation_sd`.

### 9. Jain's index on mean waits favours FIFO by construction
It measures equality of waits, not fairness of treatment, so a priority policy
is penalised for intended behaviour. Consider reporting the ratio of walk-in to
appointment wait, or a need-adjusted fairness measure, alongside JFI. The ranking variants in `ranking_variants.csv` include one without JFI and maximum wait.

### 14. Metrics must follow the appointment status, not HAPQ's relabelling
*Problem:* HAPQ changes a late appointment's category to walk-in during the run. Computing appointment and walk-in metrics on the *final* category removes late bookers from HAPQ's appointment group and adds them to its walk-in group, so HAPQ is judged on an easier set of appointment patients than FIFO or Priority, and a appointment patient who abandons disappears from the appointment metrics.
*Code (v2):* all category metrics use `original_category`; abandoning appointment patients count as missed promises; the old definitions survive as `*_finalcat` diagnostics. At heavy load the old attribution made HAPQ look 1.3 points better than Priority on appointment patients; on appointment status it is 0.5 points worse.
*Decide:* adopt appointment status as the thesis definition (recommended) and say so in Table 4.

## Wording / consistency fixes

### 3. Grace boundary: `<= 15` vs "exactly 15 is late"
Pseudocode in the Final Manuscript Markup (item 11) uses `<= 15`, but edge case
E3 says exactly 15:00 late is late. **Code follows E3** (`lateness >= 15` ⇒
walk-in). Change the pseudocode to `< 15` / "15 minutes or more after the
scheduled time". (Irrelevant numerically — exact ties have probability zero —
but it must not contradict the table.)

### 4. Priority Scheduling order inside the appointment class
Frozen pseudocode: earliest scheduled time. Markup item 10 text: "FIFO within
level". **Code default = scheduled time**, so that only HAPQ's rules differ from
the baseline; `priority_appointment_order: arrival` gives FIFO. Fix the
manuscript sentence to match whichever you choose.

### 5. Kruskal-Wallis vs Friedman
Replications are blocks (common random numbers). The non-parametric test that
respects blocking is Friedman; Kruskal-Wallis ignores the matching. **Resolved in v3:** Friedman is the primary
omnibus test, with paired Wilcoxon + Holm post hoc; Kruskal-Wallis and the RB-ANOVA are stored as supplementary
checks. *Decide:* update the manuscript's Section 3.8 to match (the thesis text names RB-ANOVA/Kruskal-Wallis).

### 10. cμ = 13.33, not 13.32
60/13.5 = 4.444…, 3 × 4.444 = 13.333. The earlier *Final Manuscript Markup*
(item 13) suggested "13.32" — that was wrong; the draft's "13.33" is correct and
is what makes ρ = 8/13.33 = 0.60, 10/13.33 = 0.75, 12/13.33 = 0.90 exact.
"μ = 4.44" is a rounded display value; the code uses 60/13.5.

### 11. Nominal ρ vs measured utilization
Measured utilization over the window is lower than nominal (≈ 0.58 / 0.70 /
0.86 vs 0.60 / 0.75 / 0.90) because of the finite shift, the warm-up window and
scheduled (low-variance) appointments. Report empirical utilization and keep
the nominal ρ as the scenario label.

### 12. Wait statistic includes abandoned patients
The thesis formula averages `service_start − arrival` (served only). The code's
primary `avg_wait` also counts the time-in-queue of patients who left, to avoid
survivorship bias; the thesis-literal value is in `avg_wait_served`. Say which
one you report.

### 13. Edge effects of the generator
Appointments whose actual arrival falls after the shift are dropped; arrivals
before time 0 are clamped to 0. Both fall in the warm-up/drain periods and do
not affect observed patients materially.

### 15. Equivalence needs a test, margins need a robustness check (v3)
A non-significant difference does not show equivalence. v3 uses TOST against pre-declared margins (Holm-adjusted
within the 36-test confirmatory family), reports `verdict_strict` (whole 95 % CI inside), and recomputes every verdict
at 0.5x/1x/2x margins. The margins are researcher-defined, not laboratory standards. *Decide:* the adviser or laboratory
confirms or replaces them before the numbers go on the poster.

### 16. Patience of appointment patients (v3)
In the primary design appointment patients never abandon unless HAPQ has reclassified them (then the walk-in limit
applies). No data support a value, so a consistent patience (30 and 60 min, clock from physical arrival, every
policy) is a *sensitivity* case, not the primary rule. *Decide:* whether the laboratory can justify a limit.

### 17. "M/M/3" label
The primary model has scheduled appointment arrivals plus Poisson walk-ins; it is not an exact M/M/3 queue. M/M/3
applies only to the verification step (`arrival_mode = poisson`). The manuscript should say so.
