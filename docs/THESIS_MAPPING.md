# Thesis ↔ code mapping, and manuscript text the code forces you to change

## Where each part of Chapter 3 lives

| Thesis section | Implemented in |
|---|---|
| 3.3 System Model (3 shared counters, non-preemptive) | `clinic.py` |
| 3.4 Experimental variables / Table 1 | `config.py`, `experiment.py` |
| 3.5.1 FIFO | `algorithms.FIFO` |
| 3.5.2 Priority Scheduling | `algorithms.PriorityScheduling` |
| 3.6 HAPQ (grace period, reclassification, strict 60-min abandoning) | `algorithms.HAPQ`, `clinic._dispatch` |
| Table 2 (priority levels / thresholds) | `algorithms.py` docstrings, `config.grace_period`, `walkin_patience` |
| 3.7 Load scenarios, experiment matrix (270 runs) | `config.scenarios`, `experiment.build_tasks` |
| Table 3 (controlled parameters) | `config.py` defaults |
| Table 4 (metrics) | `metrics.py` (empirical ρ and Lq) |
| 3.8.1 Descriptive statistics, 95 % CI | `stats.summarize` |
| 3.8.2 ANOVA, assumption tests, Kruskal-Wallis | `stats.analyze_algorithms`, `stats.analyze_load` |
| 3.8.3 Tukey HSD / 3.8.4 Cohen's d | `stats.tukey_pairs`, `stats.cohens_d` |
| 3.8.5 Composite ranking (descriptive; with sensitivity variants) | `ranking.py` |
| Paired contrasts, Holm families, practical-equivalence verdicts | `paired.py` |
| Final protocol (confirmatory run + sensitivity runs) | `final.py`, `docs/EVALUATION_PROTOCOL.md` |
| Verification of the simulator (add to the thesis) | `validation.py`, `hapq-sim validate` |

## Manuscript statements that no longer match what the code must do

1. **Arrival assumption** ("Patient arrivals follow a Poisson process", "M/M/3").
   Appointments are scheduled slots with bounded lateness; only walk-ins are
   Poisson. Rewrite the assumption and the System Model heading.
   (SPEC_DISCREPANCIES #7)
2. **Slot generation.** State: one slot every 60/λ_appt minutes, deterministic;
   actual arrival = slot + Normal(0, 10) truncated at ±30 min.  (#8)
3. **"No-show".** Define as "arrives ≥ 15 min after the scheduled time", not
   "never arrives".
4. **Grace boundary.** "15 minutes or more late ⇒ walk-in" (pseudocode `< 15`
   keeps status).  (#3)
5. **Priority Scheduling.** Appointments ordered by scheduled time (or change
   `priority_appointment_order`).  (#4)
6. **Utilization and queue length** are *measured* (busy time, time-integral),
   with λ/(cμ) and Little's law reported only as references/cross-checks.
7. **Wait statistic.** State whether abandoned patients' waits are included.  (#12)
8. **Statistical plan.** Replications are blocks (common random numbers);
   say RB-ANOVA, and name Friedman as the blocked non-parametric counterpart.  (#5)
9. **Contribution paragraph.** Remove the claim that HAPQ's recovery of unused
   capacity distinguishes it from Priority Scheduling.  (#2)
10. **cμ = 13.33**, not 13.32.  (#10)
11. **Report the verification** (Erlang-C agreement < 0.6 %) in Chapter 3.
12. **Report both abandoning scopes** or justify the one used.  (#1)
13. **Metric attribution.** Category metrics follow the appointment status; a appointment patient who abandons is a missed promise (#14).
14. **Three policies only.** FIFO, Priority and HAPQ are all compared and ranked; no policy is a reference. Describe composite ranks as descriptive, next to the paired intervals and verdicts.
15. **State the margins** of the practical-equivalence analysis and who approved them.
16. **Omnibus test.** Friedman (matched design), paired Wilcoxon + Holm post hoc; RB-ANOVA/Kruskal-Wallis only as supplementary checks (#5).
17. **Equivalence.** TOST with declared margins, margin robustness at 0.5x/1x/2x (#15).
18. **Patient accounting.** Report served, abandoned and lost counts beside every waiting time; the identity `observed = served + abandoned` holds because runs end with an empty queue.
19. **Model name.** The primary model is scheduled arrivals plus Poisson walk-ins; M/M/3 is verification only (#17).
20. **Specification.** `docs/FINAL_DESIGN.md` is the single design document; `docs/EVALUATION_PROTOCOL.md` the run procedure.
