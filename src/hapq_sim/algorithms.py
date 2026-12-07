"""Patient-selection algorithms.

All three algorithms run on the *same* physical system (3 shared counters).
The only thing that differs is the rule used to pick the next patient when a
counter becomes free, and (for HAPQ) two admission-time rules.

Interface
---------
``admit(patient, now)``
    Called once when a patient physically arrives, before the patient joins
    the waiting list. HAPQ uses it for grace-period reclassification.
``patience_for(patient)``
    Maximum waiting time before the patient abandons, or ``None`` if the
    patient never abandons.
``select_next(waiting, now)``
    Choose one patient from ``waiting`` (never mutates it) or return ``None``.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional, Sequence

from .config import Config
from .patients import APPOINTMENT, WALKIN, Patient

# Floating-point tolerance for boundary comparisons (minutes).
EPS = 1e-9


def reclassify_if_late(patient: Patient, now: float, grace: float) -> None:
    """HAPQ grace-period rule: a late appointment becomes a walk-in (edge cases E2-E4)."""
    if patient.category == APPOINTMENT and now - patient.scheduled_time >= grace - EPS:
        patient.category = WALKIN
        patient.reclassified = True


class Algorithm(ABC):
    name: str = "BASE"

    def __init__(self, cfg: Config):
        self.cfg = cfg

    def admit(self, patient: Patient, now: float) -> None:       # noqa: B027 (optional hook)
        """Hook run on arrival. Default: do nothing."""

    #: HAPQ always models walk-in abandonment, whatever ``abandonment_scope`` says (frozen spec).
    always_models_walkin_abandonment: bool = False

    def patience_for(self, patient: Patient) -> Optional[float]:
        """Maximum wait before the patient abandons (measured from physical arrival), or None.

        ONE rule for every algorithm, so patient behaviour never depends on the policy:
        * walk-in (including a patient HAPQ has reclassified): ``walkin_patience`` when
          ``abandonment_scope == "all_algorithms"`` (primary design); under the legacy
          ``"hapq_only"`` scope only HAPQ applies it;
        * appointment patient: ``appointment_patience`` if configured (sensitivity analysis),
          otherwise never.
        """
        if patient.category == WALKIN:
            if self.cfg.abandonment_scope == "all_algorithms" or self.always_models_walkin_abandonment:
                return self.cfg.walkin_patience
            return None
        return self.cfg.appointment_patience

    @abstractmethod
    def select_next(self, waiting: Sequence[Patient], now: float) -> Optional[Patient]:
        ...


# --------------------------------------------------------------------------
class FIFO(Algorithm):
    """Single shared queue, strict arrival order, category ignored."""

    name = "FIFO"

    def select_next(self, waiting, now):
        if not waiting:
            return None
        return min(waiting, key=lambda p: (p.arrival_time, p.pid))


# --------------------------------------------------------------------------
class PriorityScheduling(Algorithm):
    """Static two-level, non-preemptive priority.

    Level 1 = appointment, Level 2 = walk-in. No grace period, no
    reclassification, no abandoning: the deliberately "naive" baseline that
    isolates what HAPQ's extra mechanisms contribute.
    """

    name = "PRIORITY"

    def select_next(self, waiting, now):
        appts = [p for p in waiting if p.category == APPOINTMENT]
        if appts:
            if self.cfg.priority_appointment_order == "scheduled_time":
                return min(appts, key=lambda p: (p.scheduled_time, p.pid))
            return min(appts, key=lambda p: (p.arrival_time, p.pid))
        walkins = [p for p in waiting if p.category == WALKIN]
        if walkins:
            return min(walkins, key=lambda p: (p.arrival_time, p.pid))
        return None


# --------------------------------------------------------------------------
class HAPQ(Algorithm):
    """Hybrid Adaptive Priority Queue: hierarchical, rule-based, no score.

    1. An appointment patient who arrives *strictly less than* ``grace_period``
       minutes after the scheduled time keeps appointment status. Arriving at
       or beyond the grace period permanently reclassifies the patient as a
       walk-in (edge cases E2-E4). Early arrivals have negative lateness and
       therefore always keep their status (E1).
    2. When a counter frees: serve the waiting appointment with the earliest
       scheduled time; otherwise the longest-waiting walk-in (FIFO); otherwise
       stay idle. A counter is never held back for a patient who has not
       physically arrived (E7, E8).
    3. Walk-ins (including reclassified ones) abandon if service has not
       started when their wait reaches ``walkin_patience`` (strict cutoff,
       E9/E10). Appointment patients never abandon (E15).
    """

    name = "HAPQ"
    always_models_walkin_abandonment = True

    def admit(self, patient, now):
        reclassify_if_late(patient, now, self.cfg.grace_period)   # boundary counts as late (E3)

    def select_next(self, waiting, now):
        appts = [p for p in waiting if p.category == APPOINTMENT]
        if appts:
            return min(appts, key=lambda p: (p.scheduled_time, p.pid))
        walkins = [p for p in waiting if p.category == WALKIN]
        if walkins:
            return min(walkins, key=lambda p: (p.arrival_time, p.pid))
        return None


# --------------------------------------------------------------------------
_REGISTRY = {"FIFO": FIFO, "PRIORITY": PriorityScheduling, "HAPQ": HAPQ}


def make_algorithm(name: str, cfg: Config) -> Algorithm:
    try:
        return _REGISTRY[name](cfg)
    except KeyError as exc:
        raise ValueError(f"unknown algorithm {name!r}; choose from {sorted(_REGISTRY)}") from exc
