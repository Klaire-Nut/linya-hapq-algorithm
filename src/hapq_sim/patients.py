"""Patient entities and the algorithm-independent patient stream generator.

Design note (common random numbers)
-----------------------------------
Every random quantity of a patient -- arrival time, category, scheduled slot
and service time -- is drawn *before* the simulation starts, from a seed that
depends only on (scenario, replication). All three algorithms therefore see
exactly the same patients. Differences in results are caused by the selection
rule alone, not by luck of the draw.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

from .config import Config

APPOINTMENT = "appointment"
WALKIN = "walkin"

# patient lifecycle states
PENDING = "pending"
WAITING = "waiting"
IN_SERVICE = "in_service"
SERVED = "served"
ABANDONED = "abandoned"


@dataclass(frozen=True)
class PatientSpec:
    """Immutable, algorithm-independent description of one patient."""

    pid: int
    arrival_time: float
    category: str                       # APPOINTMENT or WALKIN as generated
    service_time: float
    scheduled_time: Optional[float] = None   # only for appointments


@dataclass
class Patient:
    """Mutable runtime record of a patient inside one simulation run."""

    pid: int
    arrival_time: float
    category: str                       # current category (HAPQ may change it)
    original_category: str
    service_time: float
    scheduled_time: Optional[float] = None

    state: str = PENDING
    reclassified: bool = False
    queue_join_time: Optional[float] = None
    deadline: Optional[float] = None    # abandon deadline (HAPQ walk-ins only)
    service_start: Optional[float] = None
    service_end: Optional[float] = None
    abandon_time: Optional[float] = None

    @classmethod
    def from_spec(cls, spec: PatientSpec) -> "Patient":
        return cls(
            pid=spec.pid,
            arrival_time=spec.arrival_time,
            category=spec.category,
            original_category=spec.category,
            service_time=spec.service_time,
            scheduled_time=spec.scheduled_time,
        )

    @property
    def wait(self) -> Optional[float]:
        """Time spent waiting, from physical arrival to service start or abandonment."""
        if self.service_start is not None:
            return self.service_start - self.arrival_time
        if self.abandon_time is not None:
            return self.abandon_time - self.arrival_time
        return None


# --------------------------------------------------------------------------
# generation
# --------------------------------------------------------------------------
def _truncated_normal(rng: np.random.Generator, sd: float, limit: float, size: int) -> np.ndarray:
    """Normal(0, sd) truncated to [-limit, +limit] by rejection sampling."""
    if size == 0:
        return np.empty(0)
    if sd == 0 or limit == 0:
        return np.zeros(size)
    out = rng.normal(0.0, sd, size)
    bad = np.abs(out) > limit
    while bad.any():
        out[bad] = rng.normal(0.0, sd, int(bad.sum()))
        bad = np.abs(out) > limit
    return out


def appointment_slots(arrival_rate: float, cfg: Config) -> list[float]:
    """Deterministic slot times: one every 60/lambda_appointment minutes.

    lambda_appointment = appointment_share * arrival_rate (patients/hour).
    Slot k is at k * interval for k = 1, 2, ... while the slot lies inside the
    shift. Slots are strictly increasing, so two appointments can never share
    a scheduled time (edge case E11).
    """
    lam_a = cfg.appointment_share * arrival_rate
    interval = 60.0 / lam_a
    slots: list[float] = []
    k = 1
    while k * interval <= cfg.duration:
        slots.append(k * interval)
        k += 1
    return slots


def generate_patients(cfg: Config, arrival_rate: float, seed: int) -> list[PatientSpec]:
    """Generate the full patient stream for one replication.

    ``arrival_mode == "scheduled"`` (thesis design)
        * Appointments: one per deterministic slot. Actual arrival = slot +
          truncated-normal deviation (clamped at 0). Every appointment patient
          arrives; "no-show" means "arrives after the grace period" (E5).
        * Walk-ins: Poisson process with rate (1 - share) * arrival_rate.

    ``arrival_mode == "poisson"`` (validation / sensitivity)
        * All patients arrive as one Poisson process with rate arrival_rate;
          each is an appointment with probability ``appointment_share`` and is
          punctual (scheduled_time == arrival_time).

    Returns specs sorted by (arrival_time, generation order) with ``pid``
    assigned in that order, which makes tie-breaking deterministic (E12).
    """
    ss = np.random.SeedSequence(seed)
    rng_walk, rng_dev, rng_svc = (np.random.default_rng(s) for s in ss.spawn(3))

    raw: list[tuple[float, int, str, Optional[float]]] = []   # (arrival, gen_order, cat, sched)

    if cfg.arrival_mode == "scheduled":
        slots = appointment_slots(arrival_rate, cfg)
        devs = _truncated_normal(rng_dev, cfg.deviation_sd, cfg.deviation_max, len(slots))
        for i, (slot, dev) in enumerate(zip(slots, devs)):
            arr = max(0.0, slot + float(dev))
            if arr <= cfg.duration:
                raw.append((arr, i, APPOINTMENT, slot))
        lam_w = (1.0 - cfg.appointment_share) * arrival_rate        # per hour
        mean_gap = 60.0 / lam_w
        t = 0.0
        j = 0
        while True:
            t += float(rng_walk.exponential(mean_gap))
            if t > cfg.duration:
                break
            raw.append((t, 1_000_000 + j, WALKIN, None))
            j += 1
    else:  # poisson
        mean_gap = 60.0 / arrival_rate
        t = 0.0
        j = 0
        while True:
            t += float(rng_walk.exponential(mean_gap))
            if t > cfg.duration:
                break
            is_appt = rng_dev.random() < cfg.appointment_share
            raw.append((t, j, APPOINTMENT if is_appt else WALKIN, t if is_appt else None))
            j += 1

    raw.sort(key=lambda r: (r[0], r[1]))
    services = rng_svc.exponential(cfg.mean_service_time, size=len(raw))
    return [
        PatientSpec(
            pid=pid,
            arrival_time=arr,
            category=cat,
            service_time=float(services[pid]),
            scheduled_time=sched,
        )
        for pid, (arr, _order, cat, sched) in enumerate(raw)
    ]
