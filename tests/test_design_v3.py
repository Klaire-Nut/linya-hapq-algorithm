"""Tests for the v3 design: one abandonment rule for all policies, patient accounting,
TOST equivalence, direction-aware verdicts and margin robustness."""
import math

import numpy as np
import pandas as pd
import pytest
from conftest import appt, blockers, run, walkin

from hapq_sim.config import Config
from hapq_sim.experiment import run_experiments
from hapq_sim.metrics import compute_run_metrics
from hapq_sim.paired import (margin_robustness, paired_differences, practical_verdict, tost_p,
                             verdict_counts)
from hapq_sim.patients import ABANDONED, SERVED, WALKIN


# ------------------------------------------------------------ one abandonment rule for all policies
@pytest.mark.parametrize("policy", ["FIFO", "PRIORITY", "HAPQ"])
def test_walkin_patience_is_identical_for_every_policy_when_scope_is_all(policy):
    cfg = Config(abandonment_scope="all_algorithms", duration=2000.0, warmup=0.0)
    p, _ = run(blockers(300, 300, 300) + [walkin(3, 10)], policy, cfg)
    assert p[3].state == ABANDONED and p[3].deadline == pytest.approx(70.0)      # arrival 10 + 60 min


def test_legacy_scope_lets_only_hapq_walkins_abandon():
    cfg = Config(abandonment_scope="hapq_only", duration=2000.0, warmup=0.0)
    specs = blockers(300, 300, 300) + [walkin(3, 10)]
    assert run(specs, "HAPQ", cfg)[0][3].state == ABANDONED
    assert run(specs, "FIFO", cfg)[0][3].state == SERVED
    assert run(specs, "PRIORITY", cfg)[0][3].state == SERVED


@pytest.mark.parametrize("policy", ["FIFO", "PRIORITY", "HAPQ"])
def test_appointment_patience_applies_to_every_policy_from_physical_arrival(policy):
    cfg = Config(abandonment_scope="all_algorithms", appointment_patience=30.0, duration=2000.0, warmup=0.0)
    # on-time appointment patient arrives at 100 (slot 100) and must wait: counters busy until 300
    p, _ = run(blockers(300, 300, 300) + [appt(3, arrival=100, scheduled=100)], policy, cfg)
    assert p[3].state == ABANDONED and p[3].category == "appointment"
    assert p[3].deadline == pytest.approx(130.0)         # clock starts at arrival, not at the slot


def test_default_appointment_patients_never_abandon():
    cfg = Config(abandonment_scope="all_algorithms", duration=2000.0, warmup=0.0)
    assert cfg.appointment_patience is None
    for policy in ("FIFO", "PRIORITY", "HAPQ"):
        p, _ = run(blockers(900, 900, 900) + [appt(3, arrival=100, scheduled=100)], policy, cfg)
        assert p[3].state == SERVED


def test_hapq_reclassified_patient_uses_the_walkin_limit_not_the_appointment_limit():
    cfg = Config(abandonment_scope="all_algorithms", appointment_patience=30.0, walkin_patience=60.0,
                 duration=2000.0, warmup=0.0)
    p, _ = run(blockers(900, 900, 900) + [appt(3, arrival=200, scheduled=170)], "HAPQ", cfg)   # 30 min late
    assert p[3].reclassified and p[3].category == WALKIN
    assert p[3].deadline == pytest.approx(260.0)         # 60-min walk-in limit from arrival


def test_invalid_appointment_patience_is_rejected():
    with pytest.raises(ValueError):
        Config(appointment_patience=0.0).validate()


# ------------------------------------------------------------ patient accounting
def test_accounting_identity_holds_in_every_run_and_counts_split_by_cohort():
    cfg = Config(replications=4, abandonment_scope="all_algorithms", appointment_patience=45.0)
    df = run_experiments(cfg)
    assert (df["n_unaccounted"] == 0).all()
    assert (df["n_observed"] == df["n_served"] + df["n_abandoned"]).all()
    assert (df["n_appointment_served"] + df["n_walkin_served"] == df["n_served"]).all()
    assert (df["n_appointment_abandoned"] + df["n_walkin_abandoned"] == df["n_abandoned"]).all()
    assert (df["n_appointment"] + df["n_walkin"] == df["n_observed"]).all()
    assert np.allclose(df["service_rate"] + df["total_loss_rate"], 1.0)


def test_service_and_loss_rates_on_a_hand_checked_run():
    cfg = Config(abandonment_scope="all_algorithms", duration=1000.0, warmup=0.0)
    specs = blockers(300, 300, 300) + [walkin(3, 10), walkin(4, 20), appt(5, arrival=30, scheduled=30)]
    p, res = run(specs, "PRIORITY", cfg)
    m = compute_run_metrics(res, cfg, 10.0)
    assert m["n_observed"] == 6 and m["n_abandoned"] == 2 and m["n_served"] == 4
    assert m["service_rate"] == pytest.approx(4 / 6) and m["total_loss_rate"] == pytest.approx(2 / 6)
    assert m["walkin_abandonment_rate"] == pytest.approx(2 / 5)       # 5 true walk-ins (3 blockers + 2)
    assert m["appointment_loss_rate"] == pytest.approx(0.0)


# ------------------------------------------------------------ TOST and verdicts
def test_tost_p_matches_the_ninety_percent_interval_rule():
    rng = np.random.default_rng(1)
    d = rng.normal(0.2, 1.0, 40)
    se, df_, mean = d.std(ddof=1) / math.sqrt(40), 39, d.mean()
    from scipy import stats as sps
    half90 = sps.t.ppf(0.95, df_) * se
    for margin in (0.3, 0.5, 0.7, 1.0, 2.0):
        inside = (mean - half90 > -margin) and (mean + half90 < margin)
        assert (tost_p(mean, se, df_, margin) < 0.05) == inside


def test_verdict_uses_90_ci_for_equivalence_and_95_ci_for_superiority():
    # 95 % CI crosses the margin but the 90 % CI is inside: equivalent by TOST, inconclusive if strict
    assert practical_verdict(-0.4, 1.02, 1.0, low90=-0.3, high90=0.93) == "equivalent"
    assert practical_verdict(-0.4, 1.02, 1.0) == "inconclusive"
    assert practical_verdict(-3.0, -1.5, 1.0, -2.8, -1.7) == "A better"


def test_higher_is_better_flips_the_direction_of_the_verdict():
    assert practical_verdict(0.05, 0.08, 0.02, higher_is_better=True) == "A better"
    assert practical_verdict(0.05, 0.08, 0.02, higher_is_better=False) == "A worse"


def _frame(shift_b, reps=60, sd=0.2, seed=3):
    rng = np.random.default_rng(seed)
    block = rng.normal(0, 3, reps)
    rows = []
    for algo, sh in (("A", 0.0), ("B", shift_b)):
        for r in range(reps):
            rows.append({"scenario": "S", "algorithm": algo, "replication": r,
                         "appointment_delay_mean": block[r] + sh + rng.normal(0, sd),
                         "service_rate": 0.9 + 0.01 * (sh == 0) + rng.normal(0, 0.001)})
    return pd.DataFrame(rows)


def test_paired_frame_has_tost_columns_and_equivalence_verdict():
    out = paired_differences(_frame(0.1), ["appointment_delay_mean"], pairs=[("A", "B")],
                             margins={"appointment_delay_mean": 1.0})
    r = out.iloc[0]
    assert r["verdict"] == "equivalent" and r["holm_p_tost"] < 0.05
    assert r["ci90_low"] > r["ci95_low"] and r["ci90_high"] < r["ci95_high"]      # 90 % CI is narrower


def test_service_rate_uses_the_higher_is_better_direction():
    out = paired_differences(_frame(0.1), ["service_rate"], pairs=[("A", "B")], margins={"service_rate": 0.005})
    assert out.iloc[0]["verdict"] == "A better"           # A has the higher service rate


def test_margin_robustness_changes_only_the_yardstick():
    out = paired_differences(_frame(0.6), ["appointment_delay_mean"], pairs=[("A", "B")],
                             margins={"appointment_delay_mean": 1.0})
    rob = margin_robustness(out, {"appointment_delay_mean": 1.0})
    by = rob.set_index("margin_factor")
    assert set(by.index) == {0.5, 1.0, 2.0}
    assert by.loc[0.5, "verdict"] == "A better"             # a 0.6 min gap beats a 0.5 min margin
    assert by.loc[1.0, "verdict"] == by.loc[1.0, "verdict"] == out.iloc[0]["verdict"]
    assert by.loc[2.0, "verdict"] == "equivalent"           # ... and is negligible against a 2 min margin
    assert (by["ci95_low"] == by["ci95_low"].iloc[0]).all()  # intervals untouched
    assert verdict_counts(rob)["equivalent"].tolist() != []
