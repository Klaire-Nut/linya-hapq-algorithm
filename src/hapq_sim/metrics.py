"""Per-replication performance metrics.

Measurement window
------------------
Patients are *observed* if they arrive in ``[warmup, duration]``. Time-averaged
quantities (queue length, utilization) are integrated over the same window
``[warmup, duration]``. The simulation keeps running after ``duration`` until
everyone has been served or has abandoned, so observed patients are never
censored.

Appointment cohorts (like-for-like attribution)
-------------------------------------------
Every category-specific metric is computed on the patient's **appointment status**
(``original_category``): "appointment patient" = held an appointment, "walk-in" = did not.
HAPQ may reclassify a late appointment patient as a walk-in *during* the run; if
metrics followed that final label, HAPQ's appointment group would silently drop
its late (hard-to-serve) patients and its walk-in group would absorb them, so
HAPQ would be judged on a different, easier set of patients than FIFO and
Priority. Appointment patients who abandon are counted as broken promises, not
dropped. The old final-label versions are kept as ``*_finalcat`` diagnostics.

Wait definition
---------------
A patient's wait is measured from physical arrival to service start; for a
patient who abandoned it is measured to the moment of abandonment. With
``include_abandoned_waits = True`` (default) these abandonment waits are part of
the "all patients" statistics. Averaging only the patients who were served
would reward an algorithm for letting its longest-waiting patients leave, which
is survivorship bias; the served-only mean is still reported as
``avg_wait_served`` for comparison with the thesis formula.
"""
from __future__ import annotations

import math
from typing import Sequence

import numpy as np

from .clinic import SimulationResult
from .config import Config
from .patients import APPOINTMENT, ABANDONED, SERVED, WALKIN, Patient

CORE_METRICS = ["avg_wait", "max_wait", "avg_queue_len", "utilization", "jfi"]
#: Capacity and patient-loss metrics (reported next to waiting times, never instead of them).
#: service_rate        share of observed patients who completed service
#: total_loss_rate     share of observed patients who left without service (= 1 - service_rate)
SUPPLEMENTARY_METRICS = ["walkin_abandonment_rate", "appointment_loss_rate", "total_loss_rate", "service_rate"]
#: Counts that must reconcile in every run: observed = served + abandoned (nobody is left waiting,
#: because the simulation runs until the queue is empty).
COUNT_COLUMNS = ["n_observed", "n_served", "n_abandoned", "n_appointment", "n_walkin",
                 "n_appointment_served", "n_walkin_served", "n_appointment_abandoned", "n_walkin_abandoned"]
#: Service-promise metrics: what an appointment service actually promises its users.
#: appointment_delay_mean       mean minutes an appointment patient waits beyond max(arrival, slot) (abandoners: to abandonment)
#: appointment_promise_miss     share of appointment patients who abandoned or were delayed > appointment_delay_threshold
#: walkin_wait_p90       90th percentile wait of true walk-ins (abandoned waits included)
#: walkin_promise_miss   share of true walk-ins who abandoned or waited > walkin_promise_threshold
LINYA_METRICS = ["appointment_delay_mean", "appointment_promise_miss", "walkin_wait_p90", "walkin_promise_miss"]

#: True when a smaller value is better; None = depends on config (utilization)
LOWER_IS_BETTER = {
    "avg_wait": True,
    "max_wait": True,
    "avg_queue_len": True,
    "utilization": None,
    "jfi": False,
    "walkin_abandonment_rate": True,
    "appointment_loss_rate": True,
    "total_loss_rate": True,
    "service_rate": False,
    "appointment_delay_mean": True,
    "appointment_promise_miss": True,
    "walkin_wait_p90": True,
    "walkin_promise_miss": True,
}


def integrate_step(log: Sequence[tuple[float, float]], t0: float, t1: float) -> float:
    """Area under a right-continuous step function over ``[t0, t1]``.

    ``log`` is a list of ``(time, value)`` change points sorted by time; the
    value holds from its time until the next change point.
    """
    area = 0.0
    for i, (t, v) in enumerate(log):
        t_next = log[i + 1][0] if i + 1 < len(log) else math.inf
        a, b = max(t, t0), min(t_next, t1)
        if b > a:
            area += v * (b - a)
    return area


def jain_index(values: Sequence[float]) -> float:
    """Jain's Fairness Index (sum x)^2 / (n * sum x^2); 1.0 if all values are 0."""
    x = np.asarray(values, dtype=float)
    if x.size == 0 or np.any(np.isnan(x)):
        return math.nan
    denom = x.size * float(np.sum(x ** 2))
    if denom == 0.0:
        return 1.0
    return float(np.sum(x) ** 2 / denom)


def _mean(values: Sequence[float]) -> float:
    return float(np.mean(values)) if len(values) else math.nan


def _appt_delay(p: Patient) -> float:
    """Delay of a appointment patient beyond max(arrival, slot); an abandoner is measured to abandonment."""
    end = p.service_start if p.service_start is not None else p.abandon_time
    return max(0.0, end - max(p.arrival_time, p.scheduled_time))


def compute_run_metrics(result: SimulationResult, cfg: Config, arrival_rate: float) -> dict:
    """Compute every reported metric for one finished simulation run."""
    t0, t1 = cfg.warmup, cfg.duration
    window = t1 - t0

    observed: list[Patient] = [p for p in result.patients if t0 <= p.arrival_time <= t1]
    served = [p for p in observed if p.state == SERVED]
    abandoned = [p for p in observed if p.state == ABANDONED]

    def waits(ps: Sequence[Patient]) -> list[float]:
        if cfg.include_abandoned_waits:
            return [p.wait for p in ps if p.wait is not None]
        return [p.wait for p in ps if p.state == SERVED]

    all_waits = waits(observed)
    # appointment cohorts (primary) and final-label groups (diagnostic only)
    booked = [p for p in observed if p.original_category == APPOINTMENT]
    walk = [p for p in observed if p.original_category == WALKIN]
    appt_final = [p for p in observed if p.category == APPOINTMENT]
    walk_final = [p for p in observed if p.category == WALKIN]

    w_appt = _mean(waits(booked))
    w_walk = _mean(waits(walk))
    avg_wait = _mean(all_waits)

    queue_area = integrate_step(result.queue_log, t0, t1)
    busy_area = integrate_step(result.busy_log, t0, t1)

    thr = cfg.appointment_delay_threshold
    delays = [_appt_delay(p) for p in booked]
    appt_miss = [p.state == ABANDONED or d > thr for p, d in zip(booked, delays)]
    walk_waits = waits(walk)
    walk_miss = [p.state == ABANDONED or (p.wait is not None and p.wait > cfg.walkin_promise_threshold) for p in walk]

    # diagnostic: the same three metrics on the FINAL label, served-only appointment delays (old definition)
    d_final = [max(0.0, p.service_start - max(p.arrival_time, p.scheduled_time))
               for p in appt_final if p.state == SERVED and p.scheduled_time is not None]
    wf = waits(walk_final)

    n_obs = len(observed)
    obs_rate = n_obs / window if window > 0 else math.nan        # patients / minute
    return {
        "avg_wait": avg_wait,
        "max_wait": max(all_waits) if all_waits else math.nan,
        "avg_queue_len": queue_area / window,
        "utilization": busy_area / (cfg.servers * window),
        "jfi": jain_index([w_appt, w_walk]),
        "walkin_abandonment_rate": (sum(p.state == ABANDONED for p in walk) / len(walk)) if walk else math.nan,
        "total_loss_rate": (len(abandoned) / n_obs) if n_obs else math.nan,
        "service_rate": (len(served) / n_obs) if n_obs else math.nan,
        "appointment_loss_rate": (sum(p.state == ABANDONED for p in booked) / len(booked)) if booked else math.nan,
        "appointment_delay_mean": _mean(delays),
        "appointment_promise_miss": _mean(appt_miss),
        "walkin_wait_p90": float(np.percentile(walk_waits, 90)) if walk_waits else math.nan,
        "walkin_promise_miss": _mean(walk_miss),
        # ---- diagnostics: old final-label attribution (HAPQ looks better/worse for bookkeeping reasons)
        "appointment_delay_mean_finalcat": _mean(d_final),
        "appointment_promise_miss_finalcat": _mean([d > thr for d in d_final]),
        "walkin_wait_p90_finalcat": float(np.percentile(wf, 90)) if wf else math.nan,
        # ---- supporting / diagnostic columns --------------------------------
        "avg_wait_served": _mean([p.wait for p in served]),
        "avg_wait_appointment": w_appt,
        "avg_wait_walkin": w_walk,
        "n_observed": n_obs,
        "n_served": len(served),
        "n_abandoned": len(abandoned),
        "n_appointment_served": sum(p.state == SERVED for p in booked),
        "n_walkin_served": sum(p.state == SERVED for p in walk),
        "n_appointment_abandoned": sum(p.state == ABANDONED for p in booked),
        "n_walkin_abandoned": sum(p.state == ABANDONED for p in walk),
        "n_unaccounted": n_obs - len(served) - len(abandoned),   # always 0: the run ends with an empty queue
        "n_appointment": len(booked),
        "n_walkin": len(walk),
        "n_reclassified": sum(1 for p in observed if p.reclassified),
        "lq_little_check": obs_rate * avg_wait if not math.isnan(avg_wait) else math.nan,
        "rho_theoretical": cfg.theoretical_rho(arrival_rate),
        "drain_end_time": result.end_time,
    }
