"""Statistical analysis plan (thesis Section 3.8, revised).

Algorithms are compared within each load scenario on the same replication seeds
(common random numbers): replications are *matched blocks*, and the replication
(not the patient) is the statistical unit.

Algorithm comparison (primary, matched design)
----------------------------------------------
1. Omnibus: **Friedman test** across the algorithms (blocks = replications).
   It needs no normality assumption and respects the matching.
2. Post hoc, only if the omnibus test is significant: **paired Wilcoxon
   signed-rank tests** for every pair, **Holm-adjusted** within the metric.
3. Effect size: Cohen's d for paired differences (d_z) and, as before, d on
   pooled SD in ``cohens_d``.
4. The randomized-block ANOVA and Kruskal-Wallis are computed and stored as
   *supplementary* checks (Kruskal-Wallis ignores the matching, so it is never
   primary); Shapiro-Wilk and Levene results are stored for information, not
   used to choose the method. Two algorithms only: the Wilcoxon test is the
   primary test.

Load-scenario analysis (Objective 3)
------------------------------------
Scenarios use different seeds, so their samples are independent. With the
algorithm fixed, the three loads are compared by one-way ANOVA + Tukey HSD, or
Kruskal-Wallis + Dunn (Bonferroni) when an assumption fails (maximum wait
always uses Kruskal-Wallis).

Practical equivalence and the paired contrasts live in ``paired.py``.
"""
from __future__ import annotations

import itertools
import math
import warnings
from typing import Sequence

import numpy as np
import pandas as pd
from scipy import stats as sps

from .config import Config
from .metrics import CORE_METRICS

# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def cohens_d(a: Sequence[float], b: Sequence[float]) -> float:
    """Cohen's d with pooled standard deviation."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    na, nb = a.size, b.size
    if na < 2 or nb < 2:
        return math.nan
    sp = math.sqrt(((na - 1) * a.var(ddof=1) + (nb - 1) * b.var(ddof=1)) / (na + nb - 2))
    if sp == 0:
        return 0.0 if a.mean() == b.mean() else math.inf
    return float((a.mean() - b.mean()) / sp)


def effect_label(d: float) -> str:
    """Cohen (1988) conventions as stated in the thesis (small <0.5, medium <0.8, large)."""
    if math.isnan(d):
        return "n/a"
    ad = abs(d)
    if ad < 0.5:
        return "small"
    if ad < 0.8:
        return "medium"
    return "large"


def tukey_pairs(labels: Sequence[str], means: Sequence[float], mse: float, n_eff: float,
                df_err: float, alpha: float) -> list[dict]:
    """Tukey HSD for all pairs given the model's MSE, effective n per mean and error df."""
    k = len(labels)
    out = []
    for i, j in itertools.combinations(range(k), 2):
        diff = means[i] - means[j]
        se = math.sqrt(mse / n_eff) if mse > 0 else 0.0
        q = abs(diff) / se if se > 0 else (math.inf if diff != 0 else 0.0)
        p = float(sps.studentized_range.sf(q, k, df_err)) if math.isfinite(q) else 0.0
        out.append({"group_a": labels[i], "group_b": labels[j], "mean_diff": diff,
                    "statistic": q, "p_adj": p, "significant": p < alpha, "post_hoc": "Tukey HSD"})
    return out


def dunn_pairs(groups: Sequence[Sequence[float]], labels: Sequence[str], alpha: float) -> list[dict]:
    """Dunn's test with Bonferroni correction (tie-corrected), on pooled ranks."""
    arrays = [np.asarray(g, float) for g in groups]
    pooled = np.concatenate(arrays)
    n_total = pooled.size
    ranks = sps.rankdata(pooled)
    idx = np.cumsum([0] + [a.size for a in arrays])
    mean_ranks = [ranks[idx[i]:idx[i + 1]].mean() for i in range(len(arrays))]
    _, counts = np.unique(pooled, return_counts=True)
    tie_corr = float(np.sum(counts ** 3 - counts)) / (12.0 * (n_total - 1))
    base = n_total * (n_total + 1) / 12.0 - tie_corr
    m = len(arrays) * (len(arrays) - 1) // 2
    out = []
    for i, j in itertools.combinations(range(len(arrays)), 2):
        se = math.sqrt(base * (1 / arrays[i].size + 1 / arrays[j].size)) if base > 0 else 0.0
        z = (mean_ranks[i] - mean_ranks[j]) / se if se > 0 else 0.0
        p = 2 * float(sps.norm.sf(abs(z)))
        p_adj = min(1.0, p * m)
        out.append({"group_a": labels[i], "group_b": labels[j],
                    "mean_diff": float(arrays[i].mean() - arrays[j].mean()),
                    "statistic": z, "p_adj": p_adj, "significant": p_adj < alpha,
                    "post_hoc": "Dunn (Bonferroni)"})
    return out


def rb_anova(x: np.ndarray) -> dict:
    """Randomized-block ANOVA on a (blocks x treatments) matrix, no interaction."""
    b, k = x.shape
    grand = x.mean()
    col = x.mean(axis=0)
    row = x.mean(axis=1)
    ss_total = float(((x - grand) ** 2).sum())
    ss_alg = float(b * ((col - grand) ** 2).sum())
    ss_block = float(k * ((row - grand) ** 2).sum())
    ss_err = max(ss_total - ss_alg - ss_block, 0.0)
    df_alg, df_err = k - 1, (b - 1) * (k - 1)
    mse = ss_err / df_err
    if mse > 0:
        f_stat = (ss_alg / df_alg) / mse
        p = float(sps.f.sf(f_stat, df_alg, df_err))
    else:
        f_stat, p = (math.inf, 0.0) if ss_alg > 0 else (0.0, 1.0)
    return {"F": f_stat, "p": p, "df_between": df_alg, "df_error": df_err, "mse": mse,
            "ss_between": ss_alg, "ss_block": ss_block, "ss_error": ss_err,
            "partial_eta_sq": ss_alg / (ss_alg + ss_err) if (ss_alg + ss_err) > 0 else 0.0,
            "col_means": col}


def _assumption_tests(residuals: np.ndarray, columns: Sequence[np.ndarray]) -> tuple[float, float]:
    """Return (shapiro_p, levene_p); NaN when the data are degenerate."""
    flat = np.asarray(residuals, float).ravel()
    if flat.size < 3 or np.std(flat) < 1e-12:
        sh = math.nan
    else:
        sh = float(sps.shapiro(flat).pvalue)
    try:
        lev = float(sps.levene(*columns).pvalue)
    except Exception:                                      # pragma: no cover
        lev = math.nan
    return sh, lev


def _choose(metric: str, shapiro_p: float, levene_p: float, alpha: float) -> tuple[str, str]:
    if metric == "max_wait":
        return "Kruskal-Wallis", "extreme-value statistic"
    ok_norm = (not math.isnan(shapiro_p)) and shapiro_p >= alpha
    ok_var = (not math.isnan(levene_p)) and levene_p >= alpha
    if ok_norm and ok_var:
        return "RB-ANOVA", "assumptions met"
    why = []
    if not ok_norm:
        why.append("normality")
    if not ok_var:
        why.append("equal variance")
    return "Kruskal-Wallis", "violated: " + " & ".join(why)


def holm_adjust(pvalues) -> np.ndarray:
    """Holm-Bonferroni step-down adjusted p-values; NaNs are ignored and stay NaN."""
    p = np.asarray(pvalues, float)
    out = np.full(p.shape, np.nan)
    idx = np.where(~np.isnan(p))[0]
    order = idx[np.argsort(p[idx])]
    m, running = len(order), 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * p[i])
        out[i] = min(1.0, running)
    return out


def _add_holm(df: pd.DataFrame, alpha: float, col: str = "primary_p") -> pd.DataFrame:
    """Append Holm-adjusted p-values across all omnibus tests in the table."""
    if df.empty or col not in df.columns:
        return df
    df = df.copy()
    df["holm_p"] = holm_adjust(df[col].to_numpy(float))
    df["significant_holm"] = df["holm_p"] < alpha
    return df


# --------------------------------------------------------------------------
# descriptive statistics
# --------------------------------------------------------------------------

def summarize(df: pd.DataFrame, metrics: Sequence[str]) -> pd.DataFrame:
    """Mean, SD, min, max and 95% CI per scenario x algorithm x metric."""
    rows = []
    for (scen, algo), g in df.groupby(["scenario", "algorithm"], sort=False):
        for m in metrics:
            v = g[m].dropna().to_numpy(float)
            n = v.size
            if n == 0:
                continue
            mean = float(v.mean())
            sd = float(v.std(ddof=1)) if n > 1 else math.nan
            half = float(sps.t.ppf(0.975, n - 1) * sd / math.sqrt(n)) if n > 1 else math.nan
            rows.append({"scenario": scen, "algorithm": algo, "metric": m, "n": n, "mean": mean,
                         "sd": sd, "min": float(v.min()), "max": float(v.max()),
                         "ci95_low": mean - half, "ci95_high": mean + half})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------
# algorithm comparison within each load scenario (blocked design)
# --------------------------------------------------------------------------

def _wilcoxon_pairs(wide: pd.DataFrame, algos: Sequence[str], alpha: float) -> list[dict]:
    """Paired Wilcoxon signed-rank test for every pair, Holm-adjusted within the metric."""
    raw = []
    for a, b in itertools.combinations(algos, 2):
        d = (wide[a] - wide[b]).to_numpy(float)
        if not np.any(d != 0):
            stat, p = 0.0, 1.0
        else:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                w = sps.wilcoxon(d)
            stat, p = float(w.statistic), float(w.pvalue)
        raw.append((a, b, float(d.mean()), stat, p))
    adj = holm_adjust([r[4] for r in raw])
    return [{"group_a": a, "group_b": b, "mean_diff": md, "statistic": st, "p_raw": p,
             "p_adj": float(pa), "significant": bool(pa < alpha), "post_hoc": "Wilcoxon signed-rank (Holm)"}
            for (a, b, md, st, p), pa in zip(raw, adj)]


def analyze_algorithms(df: pd.DataFrame, cfg: Config,
                       metrics: Sequence[str] = tuple(CORE_METRICS)) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Omnibus (Friedman) + post hoc (paired Wilcoxon, Holm) within each scenario."""
    alpha = cfg.alpha
    algos = [a for a in cfg.algorithms if a in set(df["algorithm"])]
    omni_rows, pair_rows = [], []
    for scen in dict.fromkeys(df["scenario"]):
        sub = df[df["scenario"] == scen]
        for metric in metrics:
            wide = sub.pivot_table(index="replication", columns="algorithm", values=metric)[algos].dropna()
            x = wide.to_numpy(float)
            b, k = x.shape
            base = {"scenario": scen, "metric": metric, "n_blocks": b}
            if k < 2 or b < 3 or np.ptp(x) == 0:
                omni_rows.append({**base, "primary_method": "n/a", "reason": "degenerate/constant data"})
                continue
            cols = [x[:, j] for j in range(k)]
            an = rb_anova(x)
            resid = x - x.mean(axis=1, keepdims=True) - x.mean(axis=0, keepdims=True) + x.mean()
            sh_p, lev_p = _assumption_tests(resid, cols)
            kw = sps.kruskal(*cols)
            fr_stat, fr_p = math.nan, math.nan
            if k >= 3:
                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", RuntimeWarning)
                        fr = sps.friedmanchisquare(*cols)
                    fr_stat, fr_p = float(fr.statistic), float(fr.pvalue)
                except Exception:                              # pragma: no cover
                    pass
                method, reason = "Friedman", "matched design (common random numbers)"
                primary_p = fr_p
            else:
                d = cols[0] - cols[1]
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    primary_p = 1.0 if not np.any(d != 0) else float(sps.wilcoxon(d).pvalue)
                method, reason = "Wilcoxon signed-rank", "two algorithms, matched design"
            if math.isnan(primary_p):
                omni_rows.append({**base, "primary_method": "n/a", "reason": "test not computable"})
                continue
            sig = primary_p < alpha
            omni_rows.append({
                **base, "primary_method": method, "reason": reason, "primary_p": primary_p,
                "significant": sig, "friedman_chi2": fr_stat, "friedman_p": fr_p,
                "kendalls_w": (fr_stat / (b * (k - 1))) if not math.isnan(fr_stat) else math.nan,
                "rb_anova_F": an["F"], "rb_anova_p": an["p"], "partial_eta_sq": an["partial_eta_sq"],
                "kruskal_H": float(kw.statistic), "kruskal_p": float(kw.pvalue),
                "shapiro_p": sh_p, "levene_p": lev_p,
            })
            if sig:
                for pr in _wilcoxon_pairs(wide, algos, alpha):
                    d = cohens_d(wide[pr["group_a"]], wide[pr["group_b"]])
                    dz = (wide[pr["group_a"]] - wide[pr["group_b"]]).to_numpy(float)
                    sdz = dz.std(ddof=1)
                    d_z = float(dz.mean() / sdz) if sdz > 0 else (0.0 if dz.mean() == 0 else math.inf)
                    pair_rows.append({"scenario": scen, "metric": metric, **pr,
                                      "cohens_d": d, "cohens_dz": d_z, "effect": effect_label(d_z)})
    return _add_holm(pd.DataFrame(omni_rows), alpha), pd.DataFrame(pair_rows)


# --------------------------------------------------------------------------
# load-scenario effect within each algorithm (Objective 3, independent samples)
# --------------------------------------------------------------------------

def analyze_load(df: pd.DataFrame, cfg: Config,
                 metrics: Sequence[str] = tuple(CORE_METRICS)) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compare the load scenarios for each algorithm separately."""
    alpha = cfg.alpha
    scenarios = list(dict.fromkeys(df["scenario"]))
    omni_rows, pair_rows = [], []
    for algo in dict.fromkeys(df["algorithm"]):
        sub = df[df["algorithm"] == algo]
        metric_list = list(metrics)
        if "walkin_abandonment_rate" in sub.columns:
            metric_list.append("walkin_abandonment_rate")          # supplementary (every policy lets walk-ins abandon)
        for metric in metric_list:
            groups = [sub.loc[sub["scenario"] == s, metric].dropna().to_numpy(float) for s in scenarios]
            base = {"algorithm": algo, "metric": metric}
            allv = np.concatenate(groups)
            if len(groups) < 2 or min(g.size for g in groups) < 3 or np.ptp(allv) == 0:
                omni_rows.append({**base, "primary_method": "n/a", "reason": "degenerate/constant data"})
                continue
            resid = np.concatenate([g - g.mean() for g in groups])
            sh_p, lev_p = _assumption_tests(resid, groups)
            method, reason = _choose(metric, sh_p, lev_p, alpha)
            f = sps.f_oneway(*groups)
            kw = sps.kruskal(*groups)
            n_tot, k = allv.size, len(groups)
            df_err = n_tot - k
            mse = float(sum(((g - g.mean()) ** 2).sum() for g in groups) / df_err)
            primary_p = float(f.pvalue) if method == "RB-ANOVA" else float(kw.pvalue)
            if method == "RB-ANOVA":
                method = "One-way ANOVA"           # independent groups here, not blocked
            sig = primary_p < alpha
            omni_rows.append({**base, "primary_method": method, "reason": reason,
                              "primary_p": primary_p, "significant": sig,
                              "shapiro_p": sh_p, "levene_p": lev_p,
                              "anova_F": float(f.statistic), "anova_p": float(f.pvalue),
                              "kruskal_H": float(kw.statistic), "kruskal_p": float(kw.pvalue)})
            if sig:
                if method == "One-way ANOVA":
                    n_eff = k / sum(1.0 / g.size for g in groups)       # harmonic mean (Tukey-Kramer)
                    pairs = tukey_pairs(scenarios, [g.mean() for g in groups], mse, n_eff, df_err, alpha)
                else:
                    pairs = dunn_pairs(groups, scenarios, alpha)
                lookup = dict(zip(scenarios, groups))
                for pr in pairs:
                    d = cohens_d(lookup[pr["group_a"]], lookup[pr["group_b"]])
                    pair_rows.append({"algorithm": algo, "metric": metric, **pr,
                                      "cohens_d": d, "effect": effect_label(d)})
    return _add_holm(pd.DataFrame(omni_rows), alpha), pd.DataFrame(pair_rows)
