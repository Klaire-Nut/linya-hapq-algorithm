import numpy as np
import pandas as pd
import pytest

from hapq_sim.config import Config
from hapq_sim.paired import paired_differences
from hapq_sim.stats import holm_adjust
from hapq_sim.paired import practical_verdict
from hapq_sim.ranking import _rank_with_margin


def test_holm_matches_hand_calculation_and_statsmodels():
    p = [0.01, 0.04, 0.03]
    assert holm_adjust(p) == pytest.approx([0.03, 0.06, 0.06])
    assert np.isnan(holm_adjust([0.01, np.nan, 0.5])[1])
    sm = pytest.importorskip("statsmodels.stats.multitest")
    rng = np.random.default_rng(0)
    q = rng.uniform(0, 0.2, 30)
    assert holm_adjust(q) == pytest.approx(sm.multipletests(q, method="holm")[1])


def _paired_frame(shift, noise=0.5, reps=40, seed=0):
    rng = np.random.default_rng(seed)
    base = rng.normal(10, 3, reps)                                   # shared replication effect
    rows = []
    for r in range(reps):
        rows.append({"scenario": "S", "algorithm": "A", "replication": r, "m": base[r] + shift + rng.normal(0, noise)})
        rows.append({"scenario": "S", "algorithm": "B", "replication": r, "m": base[r] + rng.normal(0, noise)})
    return pd.DataFrame(rows)


def test_paired_ci_excludes_zero_for_a_real_shift_and_recovers_its_size():
    out = paired_differences(_paired_frame(2.0), ["m"]).iloc[0]
    assert out["ci_excludes_zero"] and out["significant_holm"]
    assert out["mean_diff_a_minus_b"] == pytest.approx(2.0, abs=0.4)
    assert out["ci95_low"] < out["mean_diff_a_minus_b"] < out["ci95_high"]


def test_paired_ci_covers_zero_when_there_is_no_difference():
    out = paired_differences(_paired_frame(0.0, seed=3), ["m"]).iloc[0]
    assert not out["ci_excludes_zero"] and not out["significant_holm"]


def test_paired_handles_identical_policies_without_nan():
    df = _paired_frame(0.0)
    df.loc[df.algorithm == "A", "m"] = df.loc[df.algorithm == "B", "m"].to_numpy()
    out = paired_differences(df, ["m"]).iloc[0]
    assert out["p_wilcoxon"] == 1.0 and out["p_ttest"] == 1.0 and out["cohens_dz"] == 0.0


def test_pairing_beats_unpaired_comparison_when_replications_vary_a_lot():
    from scipy import stats as sps
    df = _paired_frame(1.0, noise=0.3, seed=5)
    a = df[df.algorithm == "A"]["m"]; b = df[df.algorithm == "B"]["m"]
    assert sps.ttest_ind(a, b).pvalue > 0.05                          # unpaired misses it
    assert paired_differences(df, ["m"]).iloc[0]["p_ttest"] < 0.001   # paired finds it


def test_practical_verdict_classes():
    assert practical_verdict(-3.0, -1.5, 1.0) == "A better"
    assert practical_verdict(1.5, 3.0, 1.0) == "A worse"
    assert practical_verdict(-0.4, 0.3, 1.0) == "equivalent"
    assert practical_verdict(-0.9, -0.1, 1.0) == "equivalent"        # detectable but smaller than the margin
    assert practical_verdict(-2.0, 0.5, 1.0) == "inconclusive"
    assert practical_verdict(-1.0, 1.0, None) == "n/a"


def test_paired_frame_carries_verdict_and_holm_is_per_family():
    df = _paired_frame(2.0)
    df2 = df.assign(m2=df["m"] * 2)
    out = paired_differences(df2, ["m", "m2"], pairs=[("A", "B")],
                             margins={"m": 1.0})
    r = out[out.metric == "m"].iloc[0]
    assert r["verdict"] in {"A worse", "inconclusive"} and r["margin"] == 1.0
    assert out[out.metric == "m2"].iloc[0]["verdict"] == "n/a"
    assert set(out["family"]) == {"secondary"}


def test_holm_family_separates_primary_from_secondary():
    rng = np.random.default_rng(1)
    rows = []
    for r in range(30):
        base = rng.normal(0, 1)
        for algo, shift in (("A", 0.0), ("B", 0.0)):
            rows.append({"scenario": "S", "algorithm": algo, "replication": r,
                         "appointment_delay_mean": base + shift + rng.normal(0, .3),
                         "avg_wait": base + shift + rng.normal(0, .3)})
    out = paired_differences(pd.DataFrame(rows), ["appointment_delay_mean", "avg_wait"], pairs=[("A", "B")])
    assert dict(zip(out.metric, out.family)) == {"appointment_delay_mean": "primary", "avg_wait": "secondary"}
    assert (out.holm_p_wilcoxon == out.p_wilcoxon).all()          # one test per family: Holm leaves p unchanged


def test_ties_within_margin_share_the_average_rank():
    assert _rank_with_margin([1.0, 1.4, 5.0], 1.0) == [1.5, 1.5, 3.0]
    assert _rank_with_margin([5.0, 1.0, 1.4], 0.1) == [3.0, 1.0, 2.0]
