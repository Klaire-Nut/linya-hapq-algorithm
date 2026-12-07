import json

import pandas as pd
import pytest

from hapq_sim.cli import main
from hapq_sim.config import Config, Scenario
from hapq_sim.experiment import build_tasks, run_experiments
from hapq_sim.validation import erlang_c, mmc_theory, validate_mmc


def small(**kw):
    return Config(replications=4, **kw)


def test_matrix_shape_is_algorithms_x_scenarios_x_replications():
    cfg = Config()
    assert len(build_tasks(cfg)) == 3 * 3 * 30 == 270


def test_run_is_deterministic_and_parallel_matches_serial():
    a = run_experiments(small())
    b = run_experiments(small())
    c = run_experiments(small(), jobs=2)
    pd.testing.assert_frame_equal(a, b)
    pd.testing.assert_frame_equal(a, c)


def test_common_random_numbers_same_patients_across_algorithms():
    df = run_experiments(small())
    counts = df.pivot_table(index=["scenario", "replication"], columns="algorithm", values="n_observed")
    assert (counts.nunique(axis=1) == 1).all()           # identical patient counts per cell
    apt = df.pivot_table(index=["scenario", "replication"], columns="algorithm", values="n_observed")
    assert not apt.isna().any().any()


def test_frozen_spec_only_hapq_abandons_and_only_hapq_reclassifies():
    df = run_experiments(small())
    base = df[df.algorithm != "HAPQ"]
    assert (base["n_abandoned"] == 0).all() and (base["n_reclassified"] == 0).all()
    assert df[df.algorithm == "HAPQ"]["n_reclassified"].sum() > 0


def test_sensitivity_mode_lets_baselines_abandon():
    df = run_experiments(small(abandonment_scope="all_algorithms"))
    assert df[df.algorithm == "PRIORITY"]["n_abandoned"].sum() > 0
    assert (df[df.algorithm == "FIFO"]["n_reclassified"] == 0).all()


def test_all_runs_drain_and_have_valid_ranges():
    df = run_experiments(small())
    assert df["utilization"].between(0, 1).all()
    assert df["jfi"].between(0, 1).all() and df["walkin_abandonment_rate"].between(0, 1).all()
    assert (df["avg_wait"] >= 0).all() and (df["max_wait"] >= df["avg_wait"]).all()


def test_erlang_c_known_value_and_unstable_rejected():
    assert erlang_c(1, 0.5) == pytest.approx(0.5)                 # M/M/1: P(wait) = rho
    assert mmc_theory(8, 13.5, 3)["Wq"] == pytest.approx(3.9909, abs=1e-3)
    with pytest.raises(ValueError):
        erlang_c(3, 3.5)


def test_simulator_matches_erlang_c_within_tolerance():
    tab = validate_mmc(Config(), arrival_rates=(8.0, 10.0), replications=8, duration=60_000.0, warmup=3_000.0)
    assert tab["rel_error"].abs().max() < 0.06, tab


def test_config_validation_and_roundtrip(tmp_path):
    with pytest.raises(ValueError):
        Config(scenarios=[Scenario("x", 14.0)]).validate()            # rho >= 1
    with pytest.raises(ValueError):
        Config(appointment_share=1.0).validate()
    with pytest.raises(ValueError):
        Config.from_dict({"nonsense": 1})
    cfg = Config(replications=7, abandonment_scope="all_algorithms")
    assert Config.from_dict(cfg.to_dict()) == cfg
    assert cfg.seed_for(0, 3) != cfg.seed_for(1, 3)
    assert Config().service_rate == pytest.approx(60 / 13.5) and Config().capacity == pytest.approx(40 / 3)


def test_cli_smoke_end_to_end(tmp_path):
    out = tmp_path / "smoke"
    main(["smoke", "--out", str(out)])
    for name in ("raw_results.csv", "run_manifest.json", "summary_statistics.csv", "ranking_composite.csv",
                 "tests_algorithms_omnibus.csv", "tests_load_omnibus.csv"):
        assert (out / name).exists(), name
    assert (out / "figures" / "avg_wait.png").stat().st_size > 1000
    assert len(pd.read_csv(out / "raw_results.csv")) == 27
    assert json.loads((out / "run_manifest.json").read_text())["n_runs"] == 27


def test_cli_analyze_requires_raw_results(tmp_path):
    with pytest.raises(SystemExit):
        main(["analyze", "--out", str(tmp_path / "missing")])
