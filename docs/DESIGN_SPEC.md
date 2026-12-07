# Design specification (frozen)

This is the authoritative statement of the model implemented in `src/hapq_sim`.
It consolidates *HAPQ Redesign — Frozen Specification v3*.

## 1. System

| Item | Value |
|---|---|
| Counters | 3, **shared** by all patients and all algorithms (no reserved lanes) |
| Service time | Exponential, mean 13.5 min → μ = 60/13.5 = 4.444 patients/hour/server, cμ = 13.33/hour |
| Shift | 480 min; arrivals stop at 480; the simulation then runs on until the queue is empty |
| Warm-up | 60 min; patients arriving earlier are not counted |
| Categories | 2: Appointment (70 % of expected arrivals), Walk-in (30 %) |
| Load scenarios | S1 λ = 8/h (ρ = 0.60), S2 λ = 10/h (0.75), S3 λ = 12/h (0.90) |
| Replications | 30 per algorithm × scenario → 270 runs |
| Service | Non-preemptive: a service in progress is never interrupted |

## 2. Patient stream (identical for all three algorithms)

* **Appointments.** λ_appt = 0.7·λ. One slot every 60/λ_appt minutes
  (e.g. 7.14 min at λ = 12). Actual arrival = slot + deviation, deviation ~
  Normal(0, 10 min) truncated to ±30 min, clamped at 0. *Every* generated
  appointment patient arrives: "no-show" means "arrived after the grace period".
* **Walk-ins.** Poisson, rate 0.3·λ.
* Service times, arrival times and categories are drawn **before** the run from
  a seed that depends only on (scenario, replication). All algorithms therefore
  face exactly the same patients (common random numbers).

## 3. Algorithms

### FIFO
```
select_next(waiting):  RETURN patient with earliest arrival_time   (ties: lowest pid)
```

### Priority Scheduling (baseline)
```
select_next(waiting):
  IF any appointment waiting: RETURN appointment with earliest scheduled_time
  ELSE IF any walk-in waiting: RETURN walk-in with earliest arrival_time
  ELSE RETURN null
```
No grace period, no reclassification, no abandoning (unless `abandonment_scope = all_algorithms`).

### HAPQ
```
ON arrival(patient, now):
  IF patient is APPOINTMENT AND now - scheduled_time >= 15:     # boundary counts as late
      patient.category <- WALKIN   (permanent; arrival time and wait clock unchanged)
  join waiting list
  IF patient is WALKIN: schedule abandonment at arrival + 60

ON counter_free(now) / ON arrival(now):                         # "dispatch"
  1. remove every waiting patient with now >= deadline          # strict 60-min cutoff
  2. WHILE a counter is free AND someone waits:
       IF appointment waiting: serve earliest scheduled_time
       ELSE:                   serve longest-waiting walk-in (FIFO)
  3. otherwise the counter stays idle

ON deadline(patient):  IF patient still waiting: patient abandons
```

### Rules that follow from this
* Appointment priority is **priority, not a guarantee**: an appointment waits
  if all counters are busy.
* A walk-in **never overtakes** a waiting appointment, however long it has waited.
* A counter is **never idle** while an eligible patient waits, and is **never
  held** for a scheduled patient who has not physically arrived.
* Waiting time is always measured from physical arrival and **never resets**
  when a category changes.
* Appointment patients (on time, early, or within grace) **never abandon**.
* There is **no priority score**, no α/β, no normalisation: HAPQ is a
  rule-based hierarchy.

## 4. Strict 60-minute rule

A walk-in must *start service strictly before* its wait reaches 60 minutes. At
exactly 60:00 without service it abandons, **even if a counter frees at that
instant**. A counter freeing at 59:59 serves it. Because the expired-patient
purge always runs before selection, no event-ordering tie-break is needed.

## 5. Where Priority Scheduling and HAPQ differ

With shared counters both algorithms already give idle counters to walk-ins.
The *only* HAPQ-specific rules are therefore (a) grace-period reclassification
and (b) walk-in abandonment. See [FINDINGS.md](FINDINGS.md) for what that means.
