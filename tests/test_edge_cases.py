"""One test per row of the frozen edge-case decision table (docs/EDGE_CASES.md).

Convention: ``blockers(a, b, c)`` puts three walk-ins into service at t=0, so
the counters become free at times a, b and c. Everything that arrives earlier
has to wait, which makes the selection rule observable.
"""
import math

import pytest
from conftest import appt, blockers, run, walkin

from hapq_sim.config import Config
from hapq_sim.metrics import compute_run_metrics
from hapq_sim.patients import APPOINTMENT, ABANDONED, SERVED, WALKIN, generate_patients
from hapq_sim.patients import appointment_slots


# ----------------------------------------------------------------- E1 - E4
def test_E1_early_appointment_keeps_status_and_beats_earlier_walkin(cfg):
    specs = blockers(200, 205, 220) + [
        walkin(3, 150),                          # waiting since 150
        appt(4, arrival=140, scheduled=150),     # arrived 10 min EARLY
    ]
    p, _ = run(specs, "HAPQ", cfg)
    assert not p[4].reclassified and p[4].category == APPOINTMENT
    assert p[4].service_start == 200             # first counter goes to the appointment
    assert p[3].service_start == 205             # walk-in is served next, not overtaken-forever


def test_E2_appointment_within_grace_keeps_status(cfg):
    p, _ = run(blockers(200, 205, 220) + [appt(3, arrival=160, scheduled=150)], "HAPQ", cfg)   # 10 min late
    assert not p[3].reclassified and p[3].category == APPOINTMENT


def test_E3_exactly_at_grace_boundary_is_late(cfg):
    p, _ = run(blockers(200, 205, 220) + [appt(3, arrival=165, scheduled=150)], "HAPQ", cfg)   # exactly 15.0 late
    assert p[3].reclassified and p[3].category == WALKIN


def test_E3b_just_inside_grace_is_still_on_time(cfg):
    p, _ = run(blockers(200, 205, 220) + [appt(3, arrival=164.999, scheduled=150)], "HAPQ", cfg)
    assert not p[3].reclassified


def test_E4_late_appointment_becomes_walkin_and_wait_is_not_reset(cfg):
    specs = blockers(200, 205, 220) + [appt(3, arrival=170, scheduled=150)]   # 20 min late
    p, _ = run(specs, "HAPQ", cfg)
    assert p[3].reclassified and p[3].category == WALKIN
    assert p[3].original_category == APPOINTMENT
    assert p[3].service_start == 200
    assert p[3].wait == pytest.approx(200 - 170)          # measured from physical arrival
    assert p[3].queue_join_time == 170                    # no separate conversion timestamp


# ----------------------------------------------------------------- E5
def test_E5_every_generated_appointment_arrives_with_bounded_deviation():
    cfg = Config()
    specs = generate_patients(cfg, 10.0, seed=7)
    appts = [s for s in specs if s.category == APPOINTMENT]
    slots = appointment_slots(10.0, cfg)
    assert len(slots) - 3 <= len(appts) <= len(slots)     # only slots whose arrival falls after the shift are dropped
    for s in appts:
        dev = s.arrival_time - s.scheduled_time
        assert dev >= -cfg.deviation_max - 1e-9 or s.arrival_time == 0.0   # clamped at 0
        assert dev <= cfg.deviation_max + 1e-9


# ----------------------------------------------------------------- E6 - E8
def test_E6_appointments_ordered_by_earliest_scheduled_time_not_arrival(cfg):
    specs = blockers(200, 205, 220) + [
        appt(3, arrival=100, scheduled=190),      # arrived first, later slot
        appt(4, arrival=120, scheduled=150),      # arrived second, earlier slot
    ]
    p, _ = run(specs, "HAPQ", cfg)
    assert p[4].service_start == 200 and p[3].service_start == 205


def test_E7_free_counter_goes_to_waiting_walkin_not_held_for_absent_appointment(cfg):
    specs = blockers(200, 205, 220) + [
        walkin(3, 150),
        appt(4, arrival=202, scheduled=202),      # scheduled but has NOT arrived at t=200
    ]
    p, _ = run(specs, "HAPQ", cfg)
    assert p[3].service_start == 200              # counter not held vacant for the appointment


def test_E8_counter_stays_idle_when_nobody_waits(cfg):
    p, res = run([walkin(0, 10, 20)], "HAPQ", cfg)
    assert p[0].service_start == 10
    assert res.busy_log[-1][1] == 0               # all counters idle at the end
    assert res.queue_log[-1][1] == 0


# ----------------------------------------------------------------- E9 - E10, E16
def test_E9_walkin_abandons_at_exactly_60_even_if_counter_frees_at_that_instant(cfg):
    specs = blockers(210, 210, 210) + [walkin(3, 150)]       # deadline = 210 = moment counters free
    p, _ = run(specs, "HAPQ", cfg)
    assert p[3].state == ABANDONED
    assert p[3].wait == pytest.approx(60.0)
    assert p[3].service_start is None


def test_E10_walkin_served_if_counter_frees_just_before_60(cfg):
    specs = blockers(209.9, 209.9, 209.9) + [walkin(3, 150)]
    p, _ = run(specs, "HAPQ", cfg)
    assert p[3].state == SERVED
    assert p[3].service_start == pytest.approx(209.9)
    assert p[3].wait == pytest.approx(59.9)


def test_E16_timeout_is_a_noop_when_service_already_started(cfg):
    specs = blockers(200, 205, 220) + [walkin(3, 150)]       # served at 200, wait 50 < 60
    p, _ = run(specs, "HAPQ", cfg)
    assert p[3].state == SERVED and p[3].abandon_time is None


# ----------------------------------------------------------------- E11, E12
def test_E11_two_appointments_can_never_share_a_scheduled_time():
    cfg = Config()
    for lam in (8.0, 10.0, 12.0):
        slots = appointment_slots(lam, cfg)
        assert len(set(slots)) == len(slots)
        gaps = [b - a for a, b in zip(slots, slots[1:])]
        assert all(g == pytest.approx(60.0 / (0.7 * lam)) for g in gaps)


def test_E12_simultaneous_arrivals_are_ordered_by_patient_id(cfg):
    specs = blockers(200, 205, 220) + [walkin(3, 150), walkin(4, 150)]
    p, _ = run(specs, "HAPQ", cfg)
    assert p[3].service_start < p[4].service_start


# ----------------------------------------------------------------- E13, E14
def test_E13_reclassified_patient_stays_in_the_booked_cohort_and_a_lost_booking_is_a_broken_promise():
    """Metrics follow the APPOINTMENT status, not the label HAPQ assigns during the run."""
    cfg = Config(duration=1000.0, warmup=0.0)
    specs = blockers(300, 300, 300) + [appt(3, arrival=100, scheduled=80)]   # 20 min late -> walk-in rules, abandons at 160
    p, res = run(specs, "HAPQ", cfg)
    assert p[3].state == ABANDONED and p[3].category == WALKIN and p[3].original_category == APPOINTMENT
    m = compute_run_metrics(res, cfg, arrival_rate=10.0)
    assert m["n_walkin"] == 3 and m["n_appointment"] == 1           # 3 blockers are true walk-ins
    assert m["n_reclassified"] == 1
    assert m["appointment_loss_rate"] == pytest.approx(1.0)              # the appointment patient gave up
    assert m["appointment_promise_miss"] == pytest.approx(1.0)             # ... which is a missed promise, not a dropped record
    assert m["appointment_delay_mean"] == pytest.approx(60.0)              # measured to abandonment (arrival 100 -> 160)
    assert m["walkin_abandonment_rate"] == pytest.approx(0.0)                 # the 3 true walk-ins are served
    assert math.isnan(m["appointment_promise_miss_finalcat"])              # old attribution would have erased the patient


def test_cohort_attribution_makes_hapq_comparable_with_priority():
    """A late appointment patient who is served late counts against the policy under BOTH policies."""
    cfg = Config(duration=1000.0, warmup=0.0)
    specs = blockers(300, 300, 300) + [appt(3, arrival=100, scheduled=80, service=5)]
    mh = compute_run_metrics(run(specs, "HAPQ", cfg)[1], cfg, 10.0)
    mp = compute_run_metrics(run(specs, "PRIORITY", cfg)[1], cfg, 10.0)
    assert mp["n_appointment"] == mh["n_appointment"] == 1          # same cohort denominator
    assert mp["appointment_promise_miss"] == pytest.approx(1.0)            # served at 300: delayed 200 > 15
    assert mh["appointment_promise_miss"] == pytest.approx(1.0)            # HAPQ: abandoned at 160


def test_E14_reclassified_late_arrival_is_served_immediately_if_a_counter_is_free(cfg):
    p, _ = run([appt(0, arrival=100, scheduled=70)], "HAPQ", cfg)     # 30 min late, nobody else present
    assert p[0].reclassified and p[0].service_start == 100 and p[0].wait == 0


# ----------------------------------------------------------------- E15
def test_E15_appointment_patients_never_abandon(cfg):
    p, _ = run(blockers(500, 500, 500) + [appt(3, arrival=10, scheduled=10)], "HAPQ", cfg)
    assert p[3].state == SERVED and p[3].wait == pytest.approx(490.0)


# ----------------------------------------------------------------- core HAPQ rules
def test_non_preemption_running_service_is_never_interrupted(cfg):
    specs = blockers(200, 200, 200) + [appt(3, arrival=50, scheduled=50)]
    p, _ = run(specs, "HAPQ", cfg)
    assert [p[i].service_end for i in range(3)] == [200, 200, 200]
    assert p[3].service_start == 200


def test_no_counter_is_idle_while_an_eligible_patient_waits(cfg):
    specs = blockers(200, 200, 200) + [appt(3, 150, 150), walkin(4, 151), walkin(5, 152)]
    p, _ = run(specs, "HAPQ", cfg)
    assert {p[3].service_start, p[4].service_start, p[5].service_start} == {200}


def test_walkin_never_overtakes_a_waiting_appointment_regardless_of_wait(cfg):
    specs = blockers(209, 300, 300) + [walkin(3, 150), appt(4, arrival=208, scheduled=208)]
    p, _ = run(specs, "HAPQ", cfg)
    assert p[4].service_start == 209              # fresh appointment beats a walk-in waiting 59 min
    assert p[3].state == ABANDONED                  # and the walk-in then reaches 60 min


def test_walkins_are_served_fifo(cfg):
    # first counter frees at 200; walk-ins arrived 145, 146, 150 (deadlines 205, 206, 210)
    specs = blockers(200, 300, 300) + [walkin(3, 145), walkin(4, 146), walkin(5, 150)]
    p, _ = run(specs, "HAPQ", cfg)
    assert p[3].service_start == 200                 # earliest arrival is served first
    assert p[4].state == ABANDONED and p[5].state == ABANDONED   # no counter frees before their deadlines


# ----------------------------------------------------------------- baselines
def test_fifo_ignores_category(cfg):
    specs = blockers(200, 300, 300) + [walkin(3, 100), appt(4, arrival=110, scheduled=110)]
    fifo, _ = run(specs, "FIFO", cfg)
    prio, _ = run(specs, "PRIORITY", cfg)
    assert fifo[3].service_start == 200 and fifo[4].service_start == 210   # arrival order wins
    assert prio[4].service_start == 200 and prio[3].service_start == 210   # category wins


def test_priority_serves_appointments_first_never_reclassifies_never_abandons(cfg):
    specs = blockers(500, 500, 500) + [
        walkin(3, 10),
        appt(4, arrival=100, scheduled=50),       # 50 min late -> still an appointment under PRIORITY
    ]
    p, _ = run(specs, "PRIORITY", cfg)
    assert not p[4].reclassified and p[4].category == APPOINTMENT
    assert p[3].state == SERVED and p[3].wait > 60       # nobody abandons in the frozen baseline
    assert p[4].service_start <= p[3].service_start


def test_priority_appointment_order_is_configurable():
    specs = blockers(200, 205, 220) + [appt(3, 100, 190), appt(4, 120, 150)]
    sched, _ = run(specs, "PRIORITY", Config(duration=1000, warmup=0, priority_appointment_order="scheduled_time"))
    arriv, _ = run(specs, "PRIORITY", Config(duration=1000, warmup=0, priority_appointment_order="arrival"))
    assert sched[4].service_start == 200 and arriv[3].service_start == 200


def test_abandonment_scope_all_algorithms_applies_patience_to_baseline_walkins():
    cfg = Config(duration=1000, warmup=0, abandonment_scope="all_algorithms")
    specs = blockers(300, 300, 300) + [walkin(3, 100), appt(4, 100, 100)]
    for algo in ("FIFO", "PRIORITY"):
        p, _ = run(specs, algo, cfg)
        assert p[3].state == ABANDONED and p[3].wait == pytest.approx(60.0)
        assert p[4].state == SERVED                       # appointments never abandon
