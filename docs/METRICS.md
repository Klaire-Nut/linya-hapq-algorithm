# Metrics

## Measurement window
A patient is **observed** if it arrives in `[warmup, duration]` = `[60, 480]`
minutes. Time-averaged quantities are integrated over the same window. The
simulation runs on after 480 until every patient has been served or has
abandoned, so no observed patient is censored.

## Five core metrics (used in the composite ranking)

| Metric | Definition | Better |
|---|---|---|
| `avg_wait` (Wq) | Mean wait of observed patients; wait = service start − arrival, or abandonment time − arrival for abandoned patients (`include_abandoned_waits`) | lower |
| `max_wait` | Longest wait among observed patients (a abandoned walk-in contributes its wait at abandonment, 60 min) | lower |
| `avg_queue_len` (Lq) | Time-integral of the number waiting over the window ÷ window length. **Measured**, not derived from Little's law | lower |
| `utilization` | Busy server-time in the window ÷ (3 × window length). **Measured**, not `λ/(cμ)` | configurable (thesis: lower) |
| `jfi` | Jain's index `(Σw)² / (n Σw²)` over the two category mean waits, n = 2 | higher |

## Capacity and patient loss (reported beside every waiting time)
| Metric | Definition |
|---|---|
| `service_rate` | observed patients who completed service / observed patients |
| `total_loss_rate` | observed patients who left without service / observed patients (= 1 − `service_rate`) |
| `walkin_abandonment_rate` | **true walk-ins** who abandoned / true walk-ins |
| `appointment_loss_rate` | **appointment patients** who left without service / appointment patients (only HAPQ's reclassification, or the appointment-patience sensitivity runs, can cause this) |
| `n_served`, `n_abandoned` and cohort splits | counts per run (`n_appointment_served`, `n_walkin_abandoned`, ...) |

**Accounting identity.** `n_observed = n_served + n_abandoned` in every run. The run ends with an empty
queue, so there is no "still waiting at closing" group (`n_unaccounted`, asserted 0). A lower mean wait is
never evidence of better service if the same policy loses more patients.

## Service-promise metrics (what LINYA promises its users) — primary, confirmatory family

| Metric | Definition |
|---|---|
| `appointment_delay_mean` | Mean over **appointment** patients of `max(0, start − max(arrival, slot))`; an abandoner is measured to the moment of abandonment |
| `appointment_promise_miss` | Share of appointment patients who abandoned **or** were delayed more than `appointment_delay_threshold` (15 min) |
| `walkin_wait_p90` | 90th percentile of true walk-in waits (abandonment waits included) |
| `walkin_promise_miss` | Share of true walk-ins who abandoned or waited longer than `walkin_promise_threshold` (45 min) |

They do not reward equal waiting, so unlike Jain's index they do not favour FIFO by construction.

## Diagnostic columns
`avg_wait_served` (served-only mean, the literal thesis formula),
`avg_wait_appointment`, `avg_wait_walkin`, `n_observed`, `n_served`,
`n_abandoned`, `n_appointment`, `n_walkin`, `n_reclassified` (appointment patients treated as late walk-ins by HAPQ),
`lq_little_check` (observed arrival rate × avg_wait; should be close to
`avg_queue_len`), `rho_theoretical` (λ/(cμ)), `drain_end_time`.

## Why "avg_wait" includes abandoned patients
Averaging only served patients lets an algorithm look good by letting its
longest-waiting patients walk out. `avg_wait_served` is stored so you can
report both; set `include_abandoned_waits: false` to make the primary metric the
served-only mean.

## Category attribution (appointment status)
Every category-specific metric (`appt_*`, `walkin_*`, `avg_wait_appointment`, `avg_wait_walkin`,
`jfi`, both loss rates) uses the patient's **appointment status** (`original_category`), not the label
HAPQ assigns during the run. A late booker that HAPQ reclassifies stays in the appointment cohort. If the
final label were used, HAPQ's appointment group would drop its late patients and its walk-in group
absorb them, so HAPQ would be scored on an easier set of appointment patients than FIFO or Priority.
The final-label versions are kept as diagnostics: `appointment_delay_mean_finalcat`,
`appointment_promise_miss_finalcat`, `walkin_wait_p90_finalcat` (served-only, as in version 1).

## Known properties of the metrics
* `utilization` is almost identical across algorithms (differences < 1 %),
  because all three are work-conserving; it differs only when patients abandon.
* JFI on *mean waits* rewards equal waits, so it structurally favours FIFO and
  penalises any priority scheme for doing what it is designed to do.
  See [SPEC_DISCREPANCIES.md](SPEC_DISCREPANCIES.md) #6 and #9.
