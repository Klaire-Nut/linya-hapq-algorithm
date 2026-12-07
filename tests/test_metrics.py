import math

import pytest
from conftest import appt, blockers, run, walkin

from hapq_sim.config import Config
from hapq_sim.metrics import compute_run_metrics, integrate_step, jain_index


def test_integrate_step_basic_and_clipping():
    log = [(0.0, 0), (10.0, 2), (20.0, 1)]
    assert integrate_step(log, 0, 30) == pytest.approx(2 * 10 + 1 * 10)
    assert integrate_step(log, 15, 25) == pytest.approx(2 * 5 + 1 * 5)
    assert integrate_step(log, 40, 50) == pytest.approx(10)            # last value persists


def test_jain_index_known_values():
    assert jain_index([1, 1]) == pytest.approx(1.0)
    assert jain_index([1, 0]) == pytest.approx(0.5)
    assert jain_index([3, 1]) == pytest.approx(16 / (2 * 10))
    assert jain_index([0, 0]) == 1.0
    assert math.isnan(jain_index([1, float("nan")]))


def test_hand_computed_queue_length_and_utilization():
    cfg = Config(duration=100.0, warmup=0.0)
    specs = blockers(100, 100, 100) + [walkin(3, 10, 5)]          # waits 10 -> 100 under FIFO
    _, res = run(specs, "FIFO", cfg)
    m = compute_run_metrics(res, cfg, 10.0)
    assert m["avg_queue_len"] == pytest.approx(90 / 100)          # one patient waiting for 90 of 100 min
    assert m["utilization"] == pytest.approx(1.0)                  # all 3 counters busy the whole window
    assert m["max_wait"] == pytest.approx(90.0)
    assert m["avg_wait"] == pytest.approx(90 / 4)                  # three zero waits + one 90


def test_abandoned_waits_included_by_default_and_excluded_on_request():
    base = dict(duration=1000.0, warmup=0.0)
    specs = blockers(300, 300, 300) + [walkin(3, 10, 5)]           # abandons at 70 under HAPQ
    _, r1 = run(specs, "HAPQ", Config(**base))
    _, r2 = run(specs, "HAPQ", Config(**base, include_abandoned_waits=False))
    with_r = compute_run_metrics(r1, Config(**base), 10.0)
    without = compute_run_metrics(r2, Config(**base, include_abandoned_waits=False), 10.0)
    assert with_r["avg_wait"] == pytest.approx(60 / 4) and with_r["max_wait"] == pytest.approx(60)
    assert without["avg_wait"] == pytest.approx(0.0)
    assert with_r["avg_wait_served"] == pytest.approx(0.0)         # served-only mean always available


def test_warmup_patients_are_excluded_from_observation():
    cfg = Config(duration=1000.0, warmup=100.0)
    _, res = run([walkin(0, 10), walkin(1, 150)], "FIFO", cfg)
    assert compute_run_metrics(res, cfg, 10.0)["n_observed"] == 1


def test_littles_law_cross_check_is_close_in_a_real_run():
    from hapq_sim.patients import generate_patients
    cfg = Config(duration=20_000.0, warmup=1_000.0)
    res = __import__("hapq_sim.clinic", fromlist=["x"]).run_simulation(
        generate_patients(cfg, 10.0, 11), "HAPQ", cfg)
    m = compute_run_metrics(res, cfg, 10.0)
    assert m["lq_little_check"] == pytest.approx(m["avg_queue_len"], rel=0.05)
