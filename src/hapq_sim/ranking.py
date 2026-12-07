"""Composite algorithm ranking (thesis Section 3.8.5) and its sensitivity analysis.

For each metric and load scenario the algorithms are ranked by their mean value
(1 = best); the composite score is the sum of ranks (lowest wins). Ties share the
average rank. The composite is **descriptive**: it uses means regardless of
significance, so it is reported together with variants that show how much the
ordering depends on the choices behind it:

* ``thesis``            the five core metrics (Wq, max wait, Lq, utilization, Jain) x 3 scenarios
* ``service``           the four service-promise metrics x 3 scenarios
* ``service_margin``    as ``service`` but means closer than the practical margin tie
* ``core_no_equality``  Wq and Lq only: drops Jain's index and maximum wait (equality by
                        construction favours FIFO) and utilization (no agreed direction)
"""
from __future__ import annotations

from typing import Mapping, Optional, Sequence

import pandas as pd
from scipy.stats import rankdata

from .config import Config
from .metrics import CORE_METRICS, LINYA_METRICS, LOWER_IS_BETTER

VARIANTS = {
    "thesis": tuple(CORE_METRICS),
    "service": tuple(LINYA_METRICS),
    "service_margin": tuple(LINYA_METRICS),
    "core_no_equality": ("avg_wait", "avg_queue_len"),
}


def _lower_better(metric: str, cfg: Config) -> bool:
    flag = LOWER_IS_BETTER[metric]
    if flag is None:                       # utilization: configurable
        return cfg.utilization_direction == "lower"
    return flag


def _rank_with_margin(values, margin: float) -> list[float]:
    """Rank ascending (1 = smallest); values within ``margin`` of each other tie (single-link groups)."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    groups, cur = [], [order[0]]
    for i in order[1:]:
        if values[i] - values[cur[-1]] < margin:
            cur.append(i)
        else:
            groups.append(cur)
            cur = [i]
    groups.append(cur)
    ranks, pos = [0.0] * len(values), 1
    for g in groups:
        avg = pos + (len(g) - 1) / 2
        for i in g:
            ranks[i] = avg
        pos += len(g)
    return ranks


def rank_algorithms(df: pd.DataFrame, cfg: Config, metrics: Sequence[str] = tuple(CORE_METRICS),
                    margins: Optional[Mapping[str, float]] = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (long-format rank table, composite score table)."""
    means = df.groupby(["scenario", "algorithm"])[list(metrics)].mean()
    rows = []
    for scen in dict.fromkeys(df["scenario"]):
        for metric in metrics:
            vals = means.xs(scen, level="scenario")[metric]
            lower = _lower_better(metric, cfg)
            signed = vals.to_numpy() if lower else -vals.to_numpy()
            if margins and metric in margins:
                ranks = _rank_with_margin(list(signed), margins[metric])
            else:
                ranks = rankdata(signed, method="average")
            for algo, mean, rank in zip(vals.index, vals.to_numpy(), ranks):
                rows.append({"scenario": scen, "metric": metric, "algorithm": algo,
                             "mean": float(mean), "rank": float(rank),
                             "direction": "lower is better" if lower else "higher is better"})
    long = pd.DataFrame(rows)
    comp = (long.pivot_table(index="algorithm", columns="scenario", values="rank", aggfunc="sum")
            .assign(composite=lambda t: t.sum(axis=1))
            .sort_values("composite"))
    comp["overall_rank"] = rankdata(comp["composite"].to_numpy(), method="min").astype(int)
    return long, comp.reset_index()


def ranking_variants(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """Composite score and overall rank of every algorithm under each ranking variant."""
    out = []
    for name, metrics in VARIANTS.items():
        _, comp = rank_algorithms(df, cfg, metrics, cfg.margins if name == "service_margin" else None)
        comp = comp[["algorithm", "composite", "overall_rank"]].assign(variant=name, n_events=len(metrics) * df["scenario"].nunique())
        out.append(comp)
    return pd.concat(out, ignore_index=True)[["variant", "algorithm", "composite", "overall_rank", "n_events"]]
