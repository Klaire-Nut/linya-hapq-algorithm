"""Validate the simulator against exact M/M/c theory.

With ``arrival_mode = "poisson"`` and FIFO the model *is* an M/M/c queue, so
the simulated mean wait, mean queue length and utilization must agree with the
closed-form Erlang-C results. This is the standard verification step of a
discrete-event study and should be reported in the thesis.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .clinic import run_simulation
from .config import Config, Scenario
from .metrics import compute_run_metrics
from .patients import generate_patients


def erlang_c(c: int, a: float) -> float:
    """Probability of waiting in an M/M/c queue with offered load a = lambda/mu."""
    rho = a / c
    if rho >= 1:
        raise ValueError("unstable queue (rho >= 1)")
    s = sum(a ** n / math.factorial(n) for n in range(c))
    top = a ** c / (math.factorial(c) * (1 - rho))
    return top / (s + top)


def mmc_theory(lam_per_hr: float, mean_service_min: float, c: int) -> dict:
    """Exact M/M/c steady-state results (times in minutes)."""
    mu = 60.0 / mean_service_min              # per hour
    a = lam_per_hr / mu
    rho = a / c
    pw = erlang_c(c, a)
    wq = pw / (c * mu - lam_per_hr) * 60.0    # minutes
    lq = lam_per_hr / 60.0 * wq               # Little's law, lambda in per-minute
    return {"rho": rho, "p_wait": pw, "Wq": wq, "Lq": lq}


@dataclass
class ValidationRow:
    arrival_rate: float
    metric: str
    theory: float
    simulated: float
    rel_error: float


def validate_mmc(cfg: Config, arrival_rates=(8.0, 10.0), replications: int = 10,
                 duration: float = 60_000.0, warmup: float = 3_000.0) -> pd.DataFrame:
    """Simulate a pure M/M/c FIFO queue and compare against Erlang-C."""
    vcfg = cfg.with_overrides(
        arrival_mode="poisson", duration=duration, warmup=warmup, replications=replications,
        scenarios=[Scenario(f"lam{r:g}", r) for r in arrival_rates],
    )
    rows: list[ValidationRow] = []
    for idx, lam in enumerate(arrival_rates):
        runs = []
        for rep in range(replications):
            specs = generate_patients(vcfg, lam, vcfg.seed_for(idx, rep))
            res = run_simulation(specs, "FIFO", vcfg)
            runs.append(compute_run_metrics(res, vcfg, lam))
        th = mmc_theory(lam, vcfg.mean_service_time, vcfg.servers)
        sim = {
            "Wq (min)": float(np.mean([r["avg_wait"] for r in runs])),
            "Lq": float(np.mean([r["avg_queue_len"] for r in runs])),
            "utilization": float(np.mean([r["utilization"] for r in runs])),
        }
        theory = {"Wq (min)": th["Wq"], "Lq": th["Lq"], "utilization": th["rho"]}
        for key in sim:
            rows.append(ValidationRow(lam, key, theory[key], sim[key],
                                      (sim[key] - theory[key]) / theory[key]))
    return pd.DataFrame([r.__dict__ for r in rows])
