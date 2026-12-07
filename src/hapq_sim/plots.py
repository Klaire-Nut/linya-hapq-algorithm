"""Figures for the results chapter (PNG, 150 dpi)."""
from __future__ import annotations

from pathlib import Path
from typing import Sequence

import matplotlib

matplotlib.use("Agg")                       # headless
import matplotlib.pyplot as plt             # noqa: E402
import numpy as np                          # noqa: E402
import pandas as pd                         # noqa: E402

LABELS = {
    "avg_wait": "Average waiting time (min)",
    "max_wait": "Maximum waiting time (min)",
    "avg_queue_len": "Average queue length (patients)",
    "utilization": "Empirical server utilization",
    "jfi": "Jain's Fairness Index (n = 2)",
    "walkin_abandonment_rate": "Walk-in abandoning rate",
    "appointment_loss_rate": "Appointment patients who abandoned (share)",
    "appointment_delay_mean": "Appointment delay beyond slot (min)",
    "appointment_promise_miss": "Appointment patients delayed > 15 min or lost (share)",
    "walkin_wait_p90": "Walk-in wait, 90th percentile (min)",
    "walkin_promise_miss": "Walk-ins not served within 45 min (share)",
}
COLORS = {"FIFO": "#7f7f7f", "PRIORITY": "#1f77b4", "HAPQ": "#d62728"}


def metric_bar_chart(summary: pd.DataFrame, metric: str, out_path: Path) -> Path:
    """Grouped bars (scenario x algorithm) of the mean with 95% CI error bars."""
    sub = summary[summary["metric"] == metric]
    scenarios = list(dict.fromkeys(sub["scenario"]))
    algos = list(dict.fromkeys(sub["algorithm"]))
    width = 0.8 / len(algos)
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    for i, algo in enumerate(algos):
        a = sub[sub["algorithm"] == algo].set_index("scenario").loc[scenarios]
        x = np.arange(len(scenarios)) + (i - (len(algos) - 1) / 2) * width
        err = np.vstack([a["mean"] - a["ci95_low"], a["ci95_high"] - a["mean"]])
        ax.bar(x, a["mean"], width, yerr=err, capsize=3, label=algo,
               color=COLORS.get(algo), edgecolor="black", linewidth=0.5)
    ax.set_xticks(np.arange(len(scenarios)))
    ax.set_xticklabels(scenarios)
    ax.set_ylabel(LABELS.get(metric, metric))
    ax.set_title(f"{LABELS.get(metric, metric)} by load scenario (mean, 95% CI)")
    ax.legend(title="Algorithm")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


def category_wait_chart(df: pd.DataFrame, out_path: Path) -> Path:
    """Mean wait of appointment vs walk-in patients per algorithm and scenario."""
    g = df.groupby(["scenario", "algorithm"])[["avg_wait_appointment", "avg_wait_walkin"]].mean()
    scenarios = list(dict.fromkeys(df["scenario"]))
    algos = list(dict.fromkeys(df["algorithm"]))
    fig, axes = plt.subplots(1, len(scenarios), figsize=(4.2 * len(scenarios), 4), sharey=True)
    axes = np.atleast_1d(axes)
    for ax, scen in zip(axes, scenarios):
        x = np.arange(len(algos))
        ax.bar(x - 0.2, [g.loc[(scen, a), "avg_wait_appointment"] for a in algos], 0.4,
               label="Appointment", color="#2ca02c", edgecolor="black", linewidth=0.5)
        ax.bar(x + 0.2, [g.loc[(scen, a), "avg_wait_walkin"] for a in algos], 0.4,
               label="Walk-in", color="#ff7f0e", edgecolor="black", linewidth=0.5)
        ax.set_xticks(x)
        ax.set_xticklabels(algos)
        ax.set_title(scen)
        ax.grid(axis="y", alpha=0.3)
    axes[0].set_ylabel("Mean waiting time (min)")
    axes[0].legend()
    fig.suptitle("Waiting time by patient category (mean over replications)")
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


def make_all_plots(df: pd.DataFrame, summary: pd.DataFrame, out_dir: Path,
                   metrics: Sequence[str]) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [metric_bar_chart(summary, m, out_dir / f"{m}.png") for m in metrics]
    paths.append(category_wait_chart(df, out_dir / "wait_by_category.png"))
    return paths


def tradeoff_plot(summary: pd.DataFrame, scenario: str, out_path: Path,
                  x_metric: str = "appointment_promise_miss", y_metric: str = "walkin_wait_p90") -> Path:
    """Appointment-patient service (x) versus walk-in service (y) for the three policies: lower-left is better."""
    sub = summary[summary["scenario"] == scenario]
    wide = sub.pivot(index="algorithm", columns="metric", values="mean")
    lo = sub.pivot(index="algorithm", columns="metric", values="ci95_low")
    hi = sub.pivot(index="algorithm", columns="metric", values="ci95_high")
    markers = {"FIFO": "*", "PRIORITY": "^", "HAPQ": "D"}
    k = 100 if x_metric in ("appointment_promise_miss", "walkin_promise_miss") else 1
    fig, ax = plt.subplots(figsize=(7.0, 5.0))
    for name in wide.index:
        x, y = wide.loc[name, x_metric] * k, wide.loc[name, y_metric]
        ax.errorbar(x, y,
                    xerr=[[x - lo.loc[name, x_metric] * k], [hi.loc[name, x_metric] * k - x]],
                    yerr=[[y - lo.loc[name, y_metric]], [hi.loc[name, y_metric] - y]],
                    fmt=markers.get(name, "o"), color=COLORS.get(name), capsize=3, alpha=0.9,
                    markersize=11 if name == "FIFO" else 8, label=name)
    ax.set_xlabel("Appointment patients delayed > 15 min or lost (%)" if k == 100 else LABELS.get(x_metric, x_metric))
    ax.set_ylabel(LABELS.get(y_metric, y_metric))
    ax.set_title(f"Appointment vs walk-in service ({scenario}; mean, 95% CI; lower-left is better)")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


def difference_plot(paired: pd.DataFrame, scenario: str, metrics: list[str], pair: tuple[str, str],
                    out_path: Path) -> Path:
    """Forest plot of paired differences (A - B) with 95% CI and the practical-equivalence band."""
    sub = paired[(paired["scenario"] == scenario) & (paired["policy_a"] == pair[0]) & (paired["policy_b"] == pair[1])]
    sub = sub.set_index("metric").loc[[m for m in metrics if m in set(sub["metric"])]]
    fig, axes = plt.subplots(1, len(sub), figsize=(3.0 * len(sub), 2.8))
    axes = np.atleast_1d(axes)
    for ax, (metric, r) in zip(axes, sub.iterrows()):
        k = 100 if metric in ("appointment_promise_miss", "walkin_promise_miss", "walkin_abandonment_rate", "appointment_loss_rate") else 1
        m = r["margin"] * k
        ax.axvspan(-m, m, color="#2ca02c", alpha=0.15)
        ax.axvline(0, color="black", linewidth=0.8)
        ax.errorbar(r["mean_diff_a_minus_b"] * k, 0, xerr=[[(r["mean_diff_a_minus_b"] - r["ci95_low"]) * k],
                    [(r["ci95_high"] - r["mean_diff_a_minus_b"]) * k]], fmt="o", color=COLORS.get(pair[0]), capsize=4)
        lim = max(abs(r["ci95_low"]), abs(r["ci95_high"]), r["margin"]) * k * 1.3
        ax.set_xlim(-lim, lim)
        ax.set_yticks([])
        ax.set_title(f"{LABELS.get(metric, metric).split(' (')[0]}\n{r['verdict']}", fontsize=8)
        ax.set_xlabel("pts" if k == 100 else "min", fontsize=8)
    fig.suptitle(f"{pair[0]} minus {pair[1]}, {scenario} (green band = practical-equivalence margin)", fontsize=9)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


def lateness_sweep_plot(sweep: pd.DataFrame, out_path: Path) -> Path:
    """HAPQ minus Priority against the spread of appointment lateness, with the margin band."""
    metrics = ["appointment_delay_mean", "appointment_promise_miss", "walkin_wait_p90", "walkin_promise_miss"]
    fig, axes = plt.subplots(1, 4, figsize=(15, 3.4))
    cols = {"S1_light": "#2ca02c", "S2_moderate": "#ff7f0e", "S3_heavy": "#d62728"}
    for ax, metric in zip(axes, metrics):
        k = 100 if metric in ("appointment_promise_miss", "walkin_promise_miss") else 1
        sub = sweep[sweep["metric"] == metric]
        m = sub["margin"].iloc[0] * k
        ax.axhspan(-m, m, color="#2ca02c", alpha=0.12)
        ax.axhline(0, color="black", linewidth=0.7)
        for sc, g in sub.groupby("scenario"):
            g = g.sort_values("deviation_sd")
            ax.plot(g["deviation_sd"], g["mean_diff_a_minus_b"] * k, marker="o", color=cols.get(sc), label=sc)
            ax.fill_between(g["deviation_sd"], g["ci95_low"] * k, g["ci95_high"] * k, color=cols.get(sc), alpha=0.15)
        ax.set_title(LABELS.get(metric, metric).split(" (")[0], fontsize=9)
        ax.set_xlabel("lateness sd (min)")
        ax.set_ylabel("points" if k == 100 else "minutes", fontsize=8)
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=7)
    fig.suptitle("HAPQ minus Priority versus appointment lateness (negative = HAPQ better; green = practical-equivalence margin)", fontsize=9)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path
