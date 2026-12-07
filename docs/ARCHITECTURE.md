# Architecture

```
Config ──► generate_patients(seed) ──► [PatientSpec ...]      (algorithm-independent, immutable)
                                              │
              make_algorithm(name) ◄──────────┤
                      │                       ▼
                      └──────────────► run_simulation ──► SimulationResult(patients, queue_log, busy_log)
                                              │
                                              ▼
                                   compute_run_metrics ──► one row
                                              │
                         run_experiments (one row per run) ──► stats / paired / ranking / plots
```

## Key design decisions

**Common random numbers.** `generate_patients` draws everything (arrival times,
categories, slots, service times) *before* the simulation from
`np.random.SeedSequence(seed).spawn(3)` (three independent streams: walk-ins,
appointment deviations, service times). The seed depends only on
`(scenario, replication)`. All algorithms receive the same list, so differences
are caused by the selection rule alone.

**One physical system, three rules.** `Clinic` knows nothing about FIFO or
HAPQ. It owns the counters and waiting list and delegates three decisions to an
`Algorithm`: `admit` (reclassification), `patience_for` (abandonment) and
`select_next` (who is served).

**Dispatch.** Run on every arrival and every service completion:
purge expired walk-ins → while a counter is free and someone waits, ask the
algorithm for the next patient. This guarantees work conservation.

**Strict 60-minute cutoff without tie-breaking.** Abandonment is enforced twice:
a SimPy timeout at `arrival + patience`, and a purge at the start of every
dispatch. Because the purge precedes selection, a counter freeing exactly at the
deadline cannot rescue the patient, independent of SimPy's ordering of
simultaneous events. Floating-point comparisons use `EPS = 1e-9`.

**Step-function logs.** Queue length and busy counters are recorded as
`(time, value)` change points and integrated exactly over the window
(`metrics.integrate_step`), so no sampling error is introduced.

**Determinism and parallelism.** Each task is a pure function of its config and
seed. `--jobs N` uses `ProcessPoolExecutor`; results equal the serial run
(tested).

## Extending
* New algorithm: subclass `Algorithm`, register it in `algorithms._REGISTRY`
  and `config.ALGORITHM_NAMES`, add edge-case tests.
* New metric: add it in `metrics.compute_run_metrics`, `CORE_METRICS` and
  `LOWER_IS_BETTER`.
* Different arrival process: add a branch in `patients.generate_patients`.
