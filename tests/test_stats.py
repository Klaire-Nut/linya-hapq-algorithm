import math

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from hapq_sim.config import Config
from hapq_sim.ranking import rank_algorithms
from hapq_sim.stats import (analyze_algorithms, analyze_load, cohens_d, dunn_pairs,
                            effect_label, rb_anova, summarize, tukey_pairs)


def test_cohens_d_and_labels():
    assert cohens_d([1, 2, 3], [2, 3, 4]) == pytest.approx(-1.0)
    assert cohens_d([1, 2, 3], [1, 2, 3]) == 0.0
    assert [effect_label(x) for x in (0.2, 0.6, 1.2, -1.0)] == ["small", "medium", "large", "large"]


def test_rb_anova_matches_statsmodels_anovarm():
    sm = pytest.importorskip("statsmodels.stats.anova")
    rng = np.random.default_rng(1)
    b, k = 12, 3
    x = rng.normal(size=(b, 1)) * 3 + np.array([0.0, 0.8, 1.5]) + rng.normal(size=(b, k))
    long = pd.DataFrame({"subj": np.repeat(range(b), k), "alg": np.tile(range(k), b), "y": x.ravel()})
    ref = sm.AnovaRM(long, "y", "subj", within=["alg"]).fit().anova_table
    mine = rb_anova(x)
    assert mine["F"] == pytest.approx(ref["F Value"].iloc[0], rel=1e-9)
    assert mine["p"] == pytest.approx(ref["Pr > F"].iloc[0], rel=1e-9)


def test_tukey_pairs_match_scipy_for_one_way_design():
    rng = np.random.default_rng(2)
    g = [rng.normal(m, 1, 30) for m in (0.0, 0.4, 1.2)]
    mse = sum(((x - x.mean()) ** 2).sum() for x in g) / (90 - 3)
    mine = tukey_pairs(["a", "b", "c"], [x.mean() for x in g], mse, 30, 87, 0.05)
    ref = sps.tukey_hsd(*g).pvalue
    assert mine[0]["p_adj"] == pytest.approx(ref[0, 1], rel=1e-6)
    assert mine[1]["p_adj"] == pytest.approx(ref[0, 2], rel=1e-6)
    assert mine[2]["p_adj"] == pytest.approx(ref[1, 2], rel=1e-6)


def test_dunn_detects_separated_groups_and_not_identical_ones():
    rng = np.random.default_rng(3)
    a, b, c = rng.normal(0, 1, 30), rng.normal(0, 1, 30), rng.normal(5, 1, 30)
    res = {(r["group_a"], r["group_b"]): r for r in dunn_pairs([a, b, c], ["a", "b", "c"], 0.05)}
    assert res[("a", "c")]["significant"] and res[("b", "c")]["significant"]
    assert not res[("a", "b")]["significant"]


def _frame(means, sd=1.0, reps=30, scen="S", seed=0, metrics=("avg_wait", "max_wait", "avg_queue_len", "utilization", "jfi")):
    rng = np.random.default_rng(seed)
    block = rng.normal(0, 2, reps)                       # shared replication effect (CRN)
    rows = []
    for algo, mu in means.items():
        for r in range(reps):
            row = {"scenario": scen, "algorithm": algo, "replication": r}
            row.update({m: mu + block[r] + rng.normal(0, sd) for m in metrics})
            rows.append(row)
    return pd.DataFrame(rows)


def test_analyze_algorithms_flags_real_differences_with_friedman_and_wilcoxon_holm():
    cfg = Config()
    omni, pairs = analyze_algorithms(_frame({"FIFO": 10, "PRIORITY": 10, "HAPQ": 14}), cfg, ["avg_wait"])
    row = omni.iloc[0]
    assert row["significant"] and row["primary_method"] == "Friedman"
    assert row["friedman_p"] == row["primary_p"] and 0 <= row["kendalls_w"] <= 1
    big = pairs[(pairs.group_a == "FIFO") & (pairs.group_b == "HAPQ")].iloc[0]
    assert big["significant"] and big["effect"] == "large" and big["post_hoc"].startswith("Wilcoxon")
    assert big["p_adj"] >= big["p_raw"]                        # Holm never lowers a p-value
    same = pairs[(pairs.group_a == "FIFO") & (pairs.group_b == "PRIORITY")].iloc[0]
    assert not same["significant"]


def test_analyze_algorithms_no_difference_is_not_significant():
    omni, pairs = analyze_algorithms(_frame({"FIFO": 10, "PRIORITY": 10, "HAPQ": 10}, seed=5), Config(), ["avg_wait"])
    assert not omni.iloc[0]["significant"] and pairs.empty


def test_friedman_is_primary_for_every_metric_including_max_wait_and_skewed_data():
    omni, _ = analyze_algorithms(_frame({"FIFO": 10, "PRIORITY": 11, "HAPQ": 12}), Config(), ["max_wait"])
    assert omni.iloc[0]["primary_method"] == "Friedman"
    rng = np.random.default_rng(4)
    rows = []
    for algo, scale in (("FIFO", 1.0), ("PRIORITY", 1.0), ("HAPQ", 30.0)):     # wildly unequal variances
        for r in range(30):
            rows.append({"scenario": "S", "algorithm": algo, "replication": r, "avg_wait": rng.normal(10, scale)})
    omni, _ = analyze_algorithms(pd.DataFrame(rows), Config(), ["avg_wait"])
    assert omni.iloc[0]["primary_method"] == "Friedman"        # assumptions no longer choose the test
    assert "kruskal_p" in omni.columns and "rb_anova_p" in omni.columns   # kept as supplementary checks


def test_friedman_respects_the_matched_design_where_kruskal_does_not():
    """A huge shared replication effect hides a tiny but perfectly consistent policy shift from
    Kruskal-Wallis, but not from Friedman."""
    rng = np.random.default_rng(0)
    block = rng.normal(0, 50, 30)
    rows = [{"scenario": "S", "algorithm": a, "replication": r, "avg_wait": block[r] + shift + rng.normal(0, 0.05)}
            for a, shift in (("FIFO", 0.0), ("PRIORITY", 0.5), ("HAPQ", 1.0)) for r in range(30)]
    omni, _ = analyze_algorithms(pd.DataFrame(rows), Config(), ["avg_wait"])
    row = omni.iloc[0]
    assert row["friedman_p"] < 1e-6 and row["kruskal_p"] > 0.05


def test_two_algorithms_use_the_wilcoxon_test():
    cfg = Config(algorithms=["FIFO", "HAPQ"])
    omni, _ = analyze_algorithms(_frame({"FIFO": 10, "HAPQ": 14}), cfg, ["avg_wait"])
    assert omni.iloc[0]["primary_method"] == "Wilcoxon signed-rank" and omni.iloc[0]["significant"]


def test_constant_metric_is_skipped_gracefully():
    df = _frame({"FIFO": 1, "PRIORITY": 1, "HAPQ": 1}, sd=0.0)
    df["avg_wait"] = 3.0
    omni, _ = analyze_algorithms(df, Config(), ["avg_wait"])
    assert omni.iloc[0]["primary_method"] == "n/a"


def test_analyze_load_detects_scenario_effect_per_algorithm():
    parts = []
    for i, (scen, mu) in enumerate((("S1", 2.0), ("S2", 5.0), ("S3", 11.0))):
        f = _frame({"FIFO": mu, "HAPQ": mu}, scen=scen, seed=i + 10, metrics=("avg_wait",))
        parts.append(f)
    omni, pairs = analyze_load(pd.concat(parts), Config(), ["avg_wait"])
    assert omni["significant"].all() and set(omni["algorithm"]) == {"FIFO", "HAPQ"}
    assert (pairs["effect"] == "large").all()


def test_summarize_ci_matches_t_interval():
    df = _frame({"FIFO": 10}, metrics=("avg_wait",))
    s = summarize(df, ["avg_wait"]).iloc[0]
    v = df["avg_wait"].to_numpy()
    half = sps.t.ppf(0.975, len(v) - 1) * v.std(ddof=1) / math.sqrt(len(v))
    assert s["ci95_low"] == pytest.approx(v.mean() - half) and s["ci95_high"] == pytest.approx(v.mean() + half)


def test_ranking_directions_and_ties():
    rows = []
    vals = {"FIFO": dict(avg_wait=5, max_wait=30, avg_queue_len=1, utilization=0.7, jfi=0.9),
            "HAPQ": dict(avg_wait=4, max_wait=30, avg_queue_len=2, utilization=0.6, jfi=0.8)}
    for a, m in vals.items():
        rows.append({"scenario": "S", "algorithm": a, "replication": 0, **m})
    df = pd.DataFrame(rows)
    long, comp = rank_algorithms(df, Config())
    r = long.pivot(index="metric", columns="algorithm", values="rank")
    assert r.loc["avg_wait", "HAPQ"] == 1 and r.loc["jfi", "FIFO"] == 1        # jfi: higher is better
    assert r.loc["max_wait", "FIFO"] == r.loc["max_wait", "HAPQ"] == 1.5      # tie -> average rank
    assert r.loc["utilization", "HAPQ"] == 1                                   # default: lower is better
    _, comp_hi = rank_algorithms(df, Config(utilization_direction="higher"))
    long_hi, _ = rank_algorithms(df, Config(utilization_direction="higher"))
    assert long_hi.pivot(index="metric", columns="algorithm", values="rank").loc["utilization", "FIFO"] == 1
