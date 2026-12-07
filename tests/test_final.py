import json

import pandas as pd
import pytest

from hapq_sim.cli import analyze_results
from hapq_sim.config import Config
from hapq_sim.experiment import run_experiments, write_manifest
from hapq_sim.final import run_final
from hapq_sim.algorithms import make_algorithm


def test_exactly_three_policies_exist():
    cfg = Config()
    assert set(Config().algorithms) == {"FIFO", "PRIORITY", "HAPQ"}
    for name in ("DEADLINE", "QUOTA"):
        with pytest.raises(ValueError):
            make_algorithm(name, cfg)
        with pytest.raises(ValueError):
            Config(algorithms=[name]).validate()


def test_all_three_policies_are_tested_ranked_and_contrasted(tmp_path):
    cfg = Config(replications=6, abandonment_scope="all_algorithms").validate()
    df = run_experiments(cfg)
    df.to_csv(tmp_path / "raw_results.csv", index=False)
    write_manifest(cfg, tmp_path, len(df))
    analyze_results(tmp_path, cfg, quiet=True)
    assert set(pd.read_csv(tmp_path / "ranking_composite.csv")["algorithm"]) == {"FIFO", "PRIORITY", "HAPQ"}
    pw = pd.read_csv(tmp_path / "paired_differences.csv")
    assert {("HAPQ", "PRIORITY"), ("HAPQ", "FIFO"), ("PRIORITY", "FIFO")} == set(zip(pw.policy_a, pw.policy_b))
    assert {"verdict", "margin", "family"} <= set(pw.columns)
    omni = pd.read_csv(tmp_path / "tests_algorithms_omnibus.csv")
    assert omni["n_blocks"].min() == 6
    assert (tmp_path / "ranking_variants.csv").exists() and (tmp_path / "figures" / "tradeoff_S3_heavy.png").exists()


def test_run_final_end_to_end_small(tmp_path):
    m = run_final(tmp_path, replications=3, sensitivity_replications=3, jobs=1, include_validation=False,
                  log=lambda *_: None)
    for d in ("1_confirmatory_primary", "2_sensitivity_legacy_only_hapq_abandons", "2_sensitivity_grace_10",
              "2_sensitivity_poisson_arrivals", "2_sensitivity_walkin_patience_30", "2_sensitivity_appointment_patience_30",
              "2_sensitivity_lateness_sd0", "3_exploratory_original_design"):
        assert (tmp_path / d).is_dir(), d
    man = json.loads((tmp_path / "final_manifest.json").read_text())
    assert man["policies"] == ["FIFO", "PRIORITY", "HAPQ"] and m["confirmatory_seed"] == 20280101
    assert man["confirmatory_runs"] == 3 * 9 and "simpy" in man["versions"]
    assert (tmp_path / "lateness_sweep_hapq_minus_priority.png").exists()
    sens = pd.read_csv(tmp_path / "sensitivity_paired_differences.csv")
    assert {"baseline", "lateness_sd25", "mix_30_70", "grace_20"} <= set(sens["variant"])
    assert (pd.read_csv(tmp_path / "1_confirmatory_primary" / "patient_accounting.csv")["n_unaccounted"] == 0).all()
