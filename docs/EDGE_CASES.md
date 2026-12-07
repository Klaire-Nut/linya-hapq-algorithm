# Edge-case decision table and test coverage

Each row is a rule the code must follow. Each has an automated test in
`tests/test_edge_cases.py` (or `tests/test_generation.py` where noted). In the
tests `blockers(a, b, c)` puts three patients into service at t = 0 so the
counters free up at times a, b, c.

| # | Situation | Rule | Test |
|---|---|---|---|
| E1 | Appointment arrives early / on time | Keeps appointment status and priority | `test_E1_early_appointment_keeps_status_and_beats_earlier_walkin` |
| E2 | Arrives 1–14.99 min late | Still on time; keeps status | `test_E2_appointment_within_grace_keeps_status`, `test_E3b_just_inside_grace_is_still_on_time` |
| E3 | Arrives exactly 15:00 late | Treated as **late** (protection ends *at* the boundary, like the 60-min rule) | `test_E3_exactly_at_grace_boundary_is_late` |
| E4 | Arrives > 15 min late | Permanently a walk-in; wait measured from physical arrival; no separate clock | `test_E4_late_appointment_becomes_walkin_and_wait_is_not_reset` |
| E5 | Where does lateness come from? | Every appointment patient arrives; arrival = slot + bounded deviation; no "never arrives" probability | `test_E5_every_generated_appointment_arrives_with_bounded_deviation` |
| E6 | Several appointments waiting | Earliest **scheduled time** first (not earliest arrival) | `test_E6_appointments_ordered_by_earliest_scheduled_time_not_arrival` |
| E7 | Counter frees, only walk-ins present | Longest-waiting walk-in is served; counter is not held for an absent appointment | `test_E7_free_counter_goes_to_waiting_walkin_not_held_for_absent_appointment` |
| E8 | Counter frees, nobody waiting | Counter idles | `test_E8_counter_stays_idle_when_nobody_waits` |
| E9 | Walk-in reaches exactly 60:00 unserved | Abandons, even if a counter frees at that instant | `test_E9_walkin_abandons_at_exactly_60_even_if_counter_frees_at_that_instant` |
| E10 | Counter frees at 59:59 | Walk-in is served | `test_E10_walkin_served_if_counter_frees_just_before_60` |
| E11 | Two appointments, same scheduled time | Impossible by construction (one slot per fixed interval) | `test_E11_two_appointments_can_never_share_a_scheduled_time` |
| E12 | Simultaneous arrivals | Lower patient id first (deterministic) | `test_E12_simultaneous_arrivals_are_ordered_by_patient_id` |
| E13 | Metrics for a reclassified patient | Counted as walk-in everywhere (JFI, abandoning-rate denominator, category waits) | `test_E13_reclassified_patient_counts_as_walkin_in_metrics` |
| E14 | Reclassified at the instant a counter is free | Reclassify first, then dispatch → served immediately | `test_E14_reclassified_late_arrival_is_served_immediately_if_a_counter_is_free` |
| E15 | Does an appointment patient ever abandon? | No | `test_E15_appointment_patients_never_abandon` |
| E16 | Walk-in already served when its 60-min timer fires | Timer is a no-op | `test_E16_timeout_is_a_noop_when_service_already_started` |

Additional rule tests: non-preemption, no idle capacity, walk-in never
overtakes an appointment, walk-ins FIFO, FIFO ignores category, Priority never
reclassifies or abandons, configurable appointment order, `abandonment_scope`.

**If a situation arises that is not in this table, add a row and a test before
changing the code.**
