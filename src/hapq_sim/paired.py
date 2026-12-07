"""Paired differences between policies: intervals, Holm families, TOST equivalence, verdicts.

All policies see exactly the same patients in a replication (common random
numbers), so two policies are compared by the *paired* difference per
replication (A - B). Per scenario x metric x pair this module reports

* the mean difference, its 95 % t-interval and its 90 % t-interval,
* paired t and Wilcoxon signed-rank p-values, and d_z,
* the **TOST** (two one-sided tests) p-value for practical equivalence against a
  pre-declared margin, and Holm-adjusted p-values within the family,
* a practical **verdict**.

Statistical versus practical significance
-----------------------------------------
* *Statistical significance*: is there evidence of any difference (Wilcoxon, Holm)?
* *Practical significance*: is the difference larger than the margin?
* *Practical equivalence*: is the difference demonstrably smaller than the margin?
A significant difference can be practically negligible; a non-significant difference
does **not** prove equivalence.

Verdict for A versus B (direction-aware: for "higher is better" metrics the sign is flipped)
-------------------------------------------------------------------------------------------
``A better``      whole 95 % CI beyond the margin in A's favour
``A worse``       whole 95 % CI beyond the margin against A
``equivalent``    Holm-adjusted TOST p < alpha (i.e. the 90 % CI lies inside +-margin,
                  family-wise corrected)
``inconclusive``  none of the above (the evidence cannot separate "negligible" from "meaningful")
``n/a``           no margin declared for the metric
``verdict_strict`` is the same but demands that the whole *95 %* CI lie inside the margin.

Families
--------
``primary``    the four service-promise metrics (confirmatory; 3 pairs x 3 scenarios x 4 = 36 tests).
``secondary``  every other metric, Holm-corrected separately.

Margin robustness
-----------------
:func:`margin_robustness` re-evaluates the verdicts with every margin multiplied by a factor
(0.5, 1, 2). The data and the intervals do not change - only the yardstick does.
"""
from __future__ import annotations

import itertools
import math
import warnings
from typing import Mapping, Optional, Sequence

import numpy as np
import pandas as pd
from scipy import stats as sps

from .stats import effect_label, holm_adjust

PRIMARY_METRICS = ("appointment_delay_mean", "appointment_promise_miss", "walkin_wait_p90", "walkin_promise_miss")
HIGHER_IS_BETTER = frozenset({"service_rate", "jfi"})

#: contrasts are always "A - B"
DEFAULT_PAIRS = (("HAPQ", "PRIORITY"), ("HAPQ", "FIFO"), ("PRIORITY", "FIFO"))


def practical_verdict(low: float, high: float, margin: Optional[float], low90: Optional[float] = None,
                      high90: Optional[float] = None, higher_is_better: bool = False) -> str:
    """Classify a paired difference (A - B) against a margin.

    ``low``/``high`` is the 95 % CI. ``low90``/``high90`` is the 90 % CI used for equivalence
    (TOST at alpha = 0.05); if omitted the 95 % CI is used (strict).
    """
    if margin is None or (isinstance(margin, float) and math.isnan(margin)):
        return "n/a"
    if higher_is_better:
        low, high = -high, -low
        if low90 is not None and high90 is not None:
            low90, high90 = -high90, -low90
    if high < -margin:
        return "A better"
    if low > margin:
        return "A worse"
    lo, hi = (low, high) if low90 is None else (low90, high90)
    if lo > -margin and hi < margin:
        return "equivalent"
    return "inconclusive"


def tost_p(mean: float, se: float, df: float, margin: float) -> float:
    """Paired-t TOST p-value for H0: |true difference| >= margin."""
    if se == 0 or not math.isfinite(se):
        return 0.0 if abs(mean) < margin else 1.0
    p_low = float(sps.t.sf((mean + margin) / se, df))      # H0: diff <= -margin
    p_up = float(sps.t.cdf((mean - margin) / se, df))      # H0: diff >= +margin
    return max(p_low, p_up)


def _attach_verdicts(out: pd.DataFrame, margins: Mapping[str, float], alpha: float,
                     scale: float = 1.0) -> pd.DataFrame:
    """Add margin, TOST p (raw and Holm within family) and verdicts. Returns a new frame."""
    out = out.copy()
    out["margin"] = [margins.get(m, math.nan) * scale if m in margins else math.nan for m in out["metric"]]
    out["p_tost"] = [tost_p(r.mean_diff_a_minus_b, r.se, r.df, r.margin) if not math.isnan(r.margin) else math.nan
                     for r in out.itertuples()]
    out["holm_p_tost"] = np.nan
    for _, idx in out.groupby("family").groups.items():
        out.loc[idx, "holm_p_tost"] = holm_adjust(out.loc[idx, "p_tost"].to_numpy(float))
    verdict, strict = [], []
    for r in out.itertuples():
        hib = r.metric in HIGHER_IS_BETTER
        m = None if math.isnan(r.margin) else r.margin
        v = practical_verdict(r.ci95_low, r.ci95_high, m, higher_is_better=hib)           # strict (95 %)
        strict.append(v)
        if v == "inconclusive" and m is not None and r.holm_p_tost < alpha:
            v = "equivalent"
        elif v == "equivalent" and m is not None and not (r.holm_p_tost < alpha):
            v = "inconclusive"
        verdict.append(v)
    out["verdict"] = verdict
    out["verdict_strict"] = strict
    return out


def paired_differences(df: pd.DataFrame, metrics: Sequence[str], alpha: float = 0.05,
                       group_col: str = "algorithm",
                       pairs: Optional[Sequence[tuple[str, str]]] = None,
                       margins: Optional[Mapping[str, float]] = None) -> pd.DataFrame:
    """Paired contrasts A - B for every scenario, metric and pair."""
    groups = list(dict.fromkeys(df[group_col]))
    pairs = [(a, b) for a, b in (pairs or DEFAULT_PAIRS) if a in groups and b in groups]
    if not pairs and len(groups) >= 2:                      # generic labels: every pair, in order of appearance
        pairs = list(itertools.combinations(groups, 2))
    margins = dict(margins or {})
    rows = []
    for scen in dict.fromkeys(df["scenario"]):
        sub = df[df["scenario"] == scen]
        for metric in metrics:
            wide = sub.pivot_table(index="replication", columns=group_col, values=metric)
            for a, b in pairs:
                x = wide[[a, b]].dropna()
                d = (x[a] - x[b]).to_numpy(float)
                n = d.size
                if n < 3:
                    continue
                mean, sd = float(d.mean()), float(d.std(ddof=1))
                se = sd / math.sqrt(n)
                half95 = float(sps.t.ppf(1 - alpha / 2, n - 1) * se)
                half90 = float(sps.t.ppf(1 - alpha, n - 1) * se)       # TOST at alpha = 90 % CI
                if sd == 0:
                    p_t = 1.0 if mean == 0 else 0.0
                    dz = 0.0 if mean == 0 else math.inf
                else:
                    p_t = float(sps.ttest_rel(x[a], x[b]).pvalue)
                    dz = mean / sd
                if not np.any(d != 0):
                    p_w = 1.0
                else:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", RuntimeWarning)
                        p_w = float(sps.wilcoxon(d).pvalue)
                rows.append({"scenario": scen, "metric": metric,
                             "family": "primary" if metric in PRIMARY_METRICS else "secondary",
                             "policy_a": a, "policy_b": b, "n_pairs": n, "df": n - 1, "se": se,
                             "mean_a": float(x[a].mean()), "mean_b": float(x[b].mean()),
                             "mean_diff_a_minus_b": mean, "ci95_low": mean - half95, "ci95_high": mean + half95,
                             "ci90_low": mean - half90, "ci90_high": mean + half90,
                             "p_ttest": p_t, "p_wilcoxon": p_w, "cohens_dz": dz, "effect": effect_label(dz),
                             "ci_excludes_zero": (mean - half95 > 0) or (mean + half95 < 0)})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    out["holm_p_wilcoxon"] = np.nan
    out["holm_p_ttest"] = np.nan
    for _, idx in out.groupby("family").groups.items():
        out.loc[idx, "holm_p_wilcoxon"] = holm_adjust(out.loc[idx, "p_wilcoxon"].to_numpy())
        out.loc[idx, "holm_p_ttest"] = holm_adjust(out.loc[idx, "p_ttest"].to_numpy())
    out["significant_holm"] = out["holm_p_wilcoxon"] < alpha
    return _attach_verdicts(out, margins, alpha)


def margin_robustness(paired: pd.DataFrame, margins: Mapping[str, float], alpha: float = 0.05,
                      factors: Sequence[float] = (0.5, 1.0, 2.0)) -> pd.DataFrame:
    """Verdicts of every contrast with all margins scaled by each factor (intervals unchanged)."""
    parts = []
    for f in factors:
        t = _attach_verdicts(paired, margins, alpha, scale=f)
        t = t[~t["margin"].isna()]
        parts.append(t.assign(margin_factor=f)[["margin_factor", "scenario", "metric", "family", "policy_a", "policy_b",
                                               "mean_diff_a_minus_b", "ci90_low", "ci90_high", "ci95_low", "ci95_high",
                                               "margin", "p_tost", "holm_p_tost", "verdict", "verdict_strict"]])
    return pd.concat(parts, ignore_index=True)


def verdict_counts(robust: pd.DataFrame) -> pd.DataFrame:
    """Number of contrasts per verdict for each margin factor, per family."""
    t = robust.groupby(["family", "policy_a", "policy_b", "margin_factor", "verdict"]).size().unstack(fill_value=0)
    for c in ("A better", "A worse", "equivalent", "inconclusive"):
        if c not in t.columns:
            t[c] = 0
    return t[["A better", "A worse", "equivalent", "inconclusive"]].reset_index()
