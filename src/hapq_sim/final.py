"""The complete, pre-declared evaluation procedure in one function (docs/EVALUATION_PROTOCOL.md).

Question: does HAPQ offer a *meaningful* advantage over FIFO and over appointment-based
Priority Scheduling, and what does each policy cost? Exactly three policies; nothing is tuned.

Steps
-----
0. Verification: simulator versus exact Erlang-C results.
1. CONFIRMATORY experiment (primary design): 200 matched replications x 3 scenarios x
   3 policies = 1,800 runs on a fresh seed; abandonment identical for every policy.
2. SENSITIVITY experiments, exploratory, one assumption at a time, 100 replications each
   (never pooled with step 1): patient mix, lateness spread, grace period, walk-in patience,
   appointment patience, plus two assumption checks (legacy asymmetric abandonment; Poisson arrivals).
3. EXPLORATORY record: the original design as first run (30 replications, only HAPQ abandons),
   kept only so the reconciliation table can show what each later change did.
"""
from __future__ import annotations

import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd
import scipy
import simpy

from .cli import analyze_results
from .config import Config
from .experiment import run_experiments, write_manifest
from .paired import PRIMARY_METRICS
from .plots import lateness_sweep_plot
from .validation import validate_mmc

ALL_ALGORITHMS = ["FIFO", "PRIORITY", "HAPQ"]
CONFIRM_SEED = 20280101
EXPLORATORY_SEED = 20260101          # the seed of the original 30-replication design

#: name -> (group, overrides, note). The primary values are: 70/30 mix, lateness sd 10, grace 15,
#: walk-in patience 60, appointment patients never abandon.
SENSITIVITY = {
    "mix_50_50": ("patient mix", {"appointment_share": 0.50}, ""),
    "mix_30_70": ("patient mix", {"appointment_share": 0.30}, ""),
    "lateness_sd0": ("lateness spread", {"deviation_sd": 0.0},
                     "SANITY CHECK: nobody is late, so HAPQ's rule never fires; a zero difference is expected, not evidence"),
    "lateness_sd5": ("lateness spread", {"deviation_sd": 5.0}, ""),
    "lateness_sd15": ("lateness spread", {"deviation_sd": 15.0}, ""),
    "lateness_sd20": ("lateness spread", {"deviation_sd": 20.0}, "truncated at +-30 min like every run"),
    "lateness_sd25": ("lateness spread", {"deviation_sd": 25.0}, "truncated at +-30 min like every run"),
    "grace_10": ("grace period", {"grace_period": 10.0}, ""),
    "grace_20": ("grace period", {"grace_period": 20.0}, ""),
    "walkin_patience_30": ("walk-in patience", {"walkin_patience": 30.0}, ""),
    "walkin_patience_90": ("walk-in patience", {"walkin_patience": 90.0}, ""),
    "appointment_patience_30": ("appointment patience", {"appointment_patience": 30.0},
                                "every appointment patient abandons after 30 min wait, clock from arrival, all policies"),
    "appointment_patience_60": ("appointment patience", {"appointment_patience": 60.0},
                                "every appointment patient abandons after 60 min wait, clock from arrival, all policies"),
    "legacy_only_hapq_abandons": ("assumption check", {"abandonment_scope": "hapq_only"},
                                  "the original specification: only HAPQ's walk-ins can abandon (unfair; shown to quantify the artefact)"),
    "poisson_arrivals": ("assumption check", {"arrival_mode": "poisson"},
                         "nobody is late (appointments arrive at random), so HAPQ's rule never fires"),
}

LATENESS_SWEEP = ["lateness_sd0", "lateness_sd5", None, "lateness_sd15", "lateness_sd20", "lateness_sd25"]   # None = baseline (sd 10)


def _run_and_analyze(cfg: Config, out: Path, jobs: int, figures: bool = True) -> None:
    out.mkdir(parents=True, exist_ok=True)
    df = run_experiments(cfg, jobs=jobs)
    df.to_csv(out / "raw_results.csv", index=False)
    write_manifest(cfg, out, len(df))
    analyze_results(out, cfg, quiet=True, figures=figures)


def _collect(root: Path, names: dict[str, str]) -> pd.DataFrame:
    """Stack paired_differences.csv of several runs into one long table with a ``variant`` column."""
    parts = []
    for variant, folder in names.items():
        t = pd.read_csv(root / folder / "paired_differences.csv")
        parts.append(t.assign(variant=variant))
    return pd.concat(parts, ignore_index=True)


def run_final(out: Path, confirm_seed: int = CONFIRM_SEED, replications: int = 200,
              sensitivity_replications: int = 100, jobs: int = 1, include_validation: bool = True,
              log: Callable[[str], None] = print) -> dict:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    base = Config(replications=replications, base_seed=confirm_seed, abandonment_scope="all_algorithms",
                  algorithms=list(ALL_ALGORITHMS)).validate()

    if include_validation:
        log("0/3 verification against Erlang-C ...")
        vdir = out / "0_verification"
        vdir.mkdir(exist_ok=True)
        validate_mmc(Config(), arrival_rates=(8.0, 10.0, 12.0), replications=10, duration=100_000.0,
                     warmup=5_000.0).to_csv(vdir / "erlang_c_validation.csv", index=False)

    log(f"1/3 CONFIRMATORY experiment (seed {confirm_seed}, {replications} replications = "
        f"{replications * 9} runs) ...")
    _run_and_analyze(base, out / "1_confirmatory_primary", jobs)

    log(f"2/3 sensitivity experiments ({sensitivity_replications} replications each, exploratory) ...")
    sens = base.with_overrides(replications=sensitivity_replications)
    _run_and_analyze(sens, out / "2_sensitivity_baseline_same_replications", jobs, figures=False)
    for name, (_, kw, _) in SENSITIVITY.items():
        _run_and_analyze(sens.with_overrides(**kw), out / f"2_sensitivity_{name}", jobs, figures=False)

    folders = {"baseline": "2_sensitivity_baseline_same_replications", **{n: f"2_sensitivity_{n}" for n in SENSITIVITY}}
    long = _collect(out, folders)
    meta = {n: (g, note) for n, (g, _, note) in SENSITIVITY.items()}
    long["group"] = long["variant"].map(lambda v: meta.get(v, ("baseline", ""))[0])
    long["note"] = long["variant"].map(lambda v: meta.get(v, ("baseline", ""))[1])
    long.to_csv(out / "sensitivity_paired_differences.csv", index=False)

    sweep_names = {("baseline" if n is None else n): ("2_sensitivity_baseline_same_replications" if n is None
                                                      else f"2_sensitivity_{n}") for n in LATENESS_SWEEP}
    sd = {"baseline": 10.0, **{n: SENSITIVITY[n][1]["deviation_sd"] for n in SENSITIVITY if n.startswith("lateness_sd")}}
    sweep = _collect(out, sweep_names)
    sweep["deviation_sd"] = sweep["variant"].map(sd)
    hp = sweep[(sweep.policy_a == "HAPQ") & (sweep.policy_b == "PRIORITY")].sort_values(["scenario", "metric", "deviation_sd"])
    hp.to_csv(out / "lateness_sweep_hapq_minus_priority.csv", index=False)
    lateness_sweep_plot(hp[hp["metric"].isin(PRIMARY_METRICS)], out / "lateness_sweep_hapq_minus_priority.png")

    log("3/3 exploratory record of the original design (30 replications, only HAPQ abandons) ...")
    expl = Config(replications=30, base_seed=EXPLORATORY_SEED, abandonment_scope="hapq_only",
                  algorithms=list(ALL_ALGORITHMS)).validate()
    _run_and_analyze(expl, out / "3_exploratory_original_design", jobs, figures=False)

    manifest = {
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "procedure": "docs/EVALUATION_PROTOCOL.md",
        "command": f"hapq-sim final --out {out} --replications {replications} "
                   f"--sensitivity-replications {sensitivity_replications} --confirm-seed {confirm_seed}",
        "confirmatory_seed": confirm_seed, "confirmatory_replications": replications,
        "confirmatory_runs": replications * 9,
        "sensitivity_replications": sensitivity_replications, "sensitivity_runs": list(SENSITIVITY),
        "exploratory_seed": EXPLORATORY_SEED,
        "policies": ALL_ALGORITHMS, "primary_metrics": list(PRIMARY_METRICS),
        "margins": base.margins,
        "versions": {"python": platform.python_version(), "simpy": simpy.__version__, "numpy": np.__version__,
                     "pandas": pd.__version__, "scipy": scipy.__version__},
    }
    (out / "final_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    log(f"done: {out}/")
    return manifest
