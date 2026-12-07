import numpy as np
import pytest

from hapq_sim.config import Config
from hapq_sim.patients import APPOINTMENT, WALKIN, appointment_slots, generate_patients


def test_same_seed_gives_identical_stream_common_random_numbers():
    cfg = Config()
    assert generate_patients(cfg, 10.0, 123) == generate_patients(cfg, 10.0, 123)


def test_different_seeds_differ():
    cfg = Config()
    assert generate_patients(cfg, 10.0, 1) != generate_patients(cfg, 10.0, 2)


def test_stream_is_sorted_with_sequential_ids():
    specs = generate_patients(Config(), 12.0, 5)
    assert [s.pid for s in specs] == list(range(len(specs)))
    arr = [s.arrival_time for s in specs]
    assert arr == sorted(arr)
    assert all(0 <= a <= 480 for a in arr)


def test_slot_interval_matches_thesis_example():
    cfg = Config()
    slots = appointment_slots(12.0, cfg)           # heavy load: 8.4 appointments/hr
    assert slots[1] - slots[0] == pytest.approx(60 / 8.4)     # ~7.14 minutes


def test_scheduled_mode_long_run_rates_match_targets():
    cfg = Config(duration=200_000.0, warmup=0.0)
    specs = generate_patients(cfg, 10.0, 9)
    hours = cfg.duration / 60
    n_a = sum(s.category == APPOINTMENT for s in specs)
    n_w = sum(s.category == WALKIN for s in specs)
    assert n_a / hours == pytest.approx(7.0, rel=0.01)
    assert n_w / hours == pytest.approx(3.0, rel=0.03)


def test_service_times_are_exponential_with_configured_mean():
    cfg = Config(duration=200_000.0, warmup=0.0)
    s = np.array([x.service_time for x in generate_patients(cfg, 10.0, 3)])
    assert s.mean() == pytest.approx(13.5, rel=0.03)
    assert s.std() == pytest.approx(13.5, rel=0.05)           # exponential: sd == mean


def test_poisson_mode_category_split_and_punctuality():
    cfg = Config(arrival_mode="poisson", duration=200_000.0, warmup=0.0)
    specs = generate_patients(cfg, 10.0, 4)
    share = np.mean([s.category == APPOINTMENT for s in specs])
    assert share == pytest.approx(0.7, abs=0.01)
    assert all(s.scheduled_time == s.arrival_time for s in specs if s.category == APPOINTMENT)


def test_deviation_is_truncated_and_roughly_symmetric():
    cfg = Config(duration=100_000.0, warmup=0.0)
    devs = np.array([s.arrival_time - s.scheduled_time for s in generate_patients(cfg, 10.0, 8)
                     if s.category == APPOINTMENT and s.arrival_time > 0])
    assert devs.max() <= 30 + 1e-9 and devs.min() >= -30 - 1e-9
    assert abs(devs.mean()) < 0.5
