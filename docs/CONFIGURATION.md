# Configuration reference

All keys are optional in YAML; defaults are in `Config` (`src/hapq_sim/config.py`).
`Config.validate()` rejects unknown keys and unstable scenarios (ρ ≥ 1).

| Key | Default | Meaning |
|---|---|---|
| `servers` | 3 | Shared counters |
| `mean_service_time` | 13.5 | Minutes; μ = 60/this |
| `duration` | 480 | Shift length; arrivals stop here |
| `warmup` | 60 | Arrivals before this are discarded |
| `replications` | 30 | Per algorithm × scenario |
| `base_seed` | 20260101 | Seed = base + 1000·scenario_index + replication |
| `scenarios` | S1 8, S2 10, S3 12 | List of `{name, arrival_rate}` (patients/hour) |
| `algorithms` | FIFO, PRIORITY, HAPQ | Any subset of FIFO, PRIORITY, HAPQ |
| `appointment_share` | 0.70 | Appointment fraction of expected arrivals |
| `arrival_mode` | `scheduled` | `scheduled` = slots + Poisson walk-ins; `poisson` = all Poisson (validation / M/M/3 sensitivity) |
| `deviation_sd`, `deviation_max` | 10, 30 | Appointment lateness: truncated Normal(0, sd) ± max (**assumption**) |
| `grace_period` | 15 | Lateness ≥ this ⇒ walk-in |
| `walkin_patience` | 60 | Strict abandoning cutoff |
| `abandonment_scope` | `hapq_only` | `hapq_only` (frozen spec) or `all_algorithms` (sensitivity) |
| `priority_appointment_order` | `scheduled_time` | Order of appointments inside Priority Scheduling: `scheduled_time` or `arrival` |
| `walkin_promise_threshold` | 45 | Yardstick of the `walkin_promise_miss` metric |
| `appointment_delay_threshold` | 15 | Yardstick of the `appointment_promise_miss` metric |
| `appointment_patience` | none | Appointment patients' patience (min), identical for every policy, clock from physical arrival. None = never abandon (primary design); 30 and 60 are sensitivity cases |
| `margins` | see below | Practical-equivalence margins per metric (minutes, or share) |
| `alpha` | 0.05 | Significance level |
| `utilization_direction` | `lower` | Direction used when ranking utilization |
| `include_abandoned_waits` | true | Count abandonment waits in wait statistics |

CLI overrides: `--replications`, `--seed`, `--abandonment-scope`, `--jobs`.

The `reference_algorithms`, `walkin_promise` and `quota_k` keys of earlier versions were removed with DEADLINE/QUOTA; the config loader rejects them.

`margins` defaults (`DEFAULT_MARGINS`): `appointment_delay_mean` 1 min, `appointment_promise_miss` 0.02, `walkin_wait_p90` 2 min, `walkin_promise_miss` 0.02, `walkin_abandonment_rate` 0.02, `appointment_loss_rate` 0.01, `avg_wait` 1 min, `total_loss_rate` 0.02, `service_rate` 0.02. They are declared before the confirmatory run and need adviser sign-off.
