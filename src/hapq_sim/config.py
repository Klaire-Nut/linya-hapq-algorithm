"""Experiment configuration.

All parameters of the study live here so that nothing is hard-coded in the
simulation model. Defaults reproduce the thesis design (see
``docs/DESIGN_SPEC.md``). A YAML file can override any field.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict, replace
from pathlib import Path
from typing import Optional, Any

import yaml

ALGORITHM_NAMES = ("FIFO", "PRIORITY", "HAPQ")
DEFAULT_ALGORITHMS = ("FIFO", "PRIORITY", "HAPQ")
ARRIVAL_MODES = ("scheduled", "poisson")
PRIORITY_ORDERS = ("scheduled_time", "arrival")
RENEGE_SCOPES = ("hapq_only", "all_algorithms")


DEFAULT_MARGINS = {
    "appointment_delay_mean": 1.0,        # minutes of extra delay a appointment patient would notice
    "appointment_promise_miss": 0.02,     # 2 percentage points more appointment patients delayed > 15 min
    "walkin_wait_p90": 2.0,        # minutes
    "walkin_promise_miss": 0.02,   # 2 percentage points
    "walkin_abandonment_rate": 0.02,         # 2 percentage points of walk-ins who give up
    "appointment_loss_rate": 0.01,      # 1 percentage point of appointment patients who give up
    "avg_wait": 1.0,               # minutes
    "total_loss_rate": 0.02,       # 2 percentage points of all patients lost
    "service_rate": 0.02,          # 2 percentage points of patients completing service (higher is better)
}


@dataclass(frozen=True)
class Scenario:
    """A load scenario: total expected arrival rate in patients/hour."""

    name: str
    arrival_rate: float


def _default_scenarios() -> list[Scenario]:
    return [
        Scenario("S1_light", 8.0),
        Scenario("S2_moderate", 10.0),
        Scenario("S3_heavy", 12.0),
    ]


@dataclass
class Config:
    # ---- system -----------------------------------------------------------
    servers: int = 3                    # shared counters (c)
    mean_service_time: float = 13.5     # minutes; mu = 60/13.5 = 4.444 /hr/server
    duration: float = 480.0             # minutes; arrivals stop at this time
    warmup: float = 60.0                # minutes; patients arriving earlier are discarded

    # ---- experiment -------------------------------------------------------
    replications: int = 30
    base_seed: int = 20260101
    scenarios: list[Scenario] = field(default_factory=_default_scenarios)
    algorithms: list[str] = field(default_factory=lambda: list(DEFAULT_ALGORITHMS))

    # ---- patient mix & arrivals ------------------------------------------
    appointment_share: float = 0.70     # fraction of expected arrivals that are appointments
    arrival_mode: str = "scheduled"     # "scheduled" (thesis design) | "poisson" (validation)
    deviation_sd: float = 10.0          # minutes; sd of appointment arrival deviation
    deviation_max: float = 30.0         # minutes; deviation truncated to +/- this value

    # ---- HAPQ rules -------------------------------------------------------
    grace_period: float = 15.0          # minutes; lateness >= this => reclassified as walk-in
    walkin_patience: float = 60.0       # minutes; strict cutoff for walk-ins
    # Who applies the patience limit?
    #   "hapq_only"      frozen thesis spec: only HAPQ models walk-in abandonment.
    #   "all_algorithms" sensitivity analysis: abandonment is treated as patient
    #                    behaviour, so walk-ins abandon under FIFO/Priority too.
    # See docs/SPEC_DISCREPANCIES.md (#1) for why this matters.
    abandonment_scope: str = "hapq_only"
    # Appointment patients' patience (minutes), identical for every algorithm. None (primary design)
    # = appointment patients never abandon unless HAPQ reclassifies them as late walk-ins (then the
    # walk-in limit applies). The clock starts at PHYSICAL ARRIVAL, like the walk-in clock and like
    # every wait statistic. Used only in the sensitivity analysis (docs/FINAL_DESIGN.md section 5).
    appointment_patience: Optional[float] = None

    # ---- service-promise yardsticks (metric thresholds, not algorithm knobs) --
    walkin_promise_threshold: float = 45.0   # a walk-in "promise is kept" if served within this (min)
    appointment_delay_threshold: float = 15.0   # an appointment "promise is kept" if delayed <= this (min)

    # ---- practical-equivalence margins (smallest differences that matter) ----
    # Pre-declared, to be confirmed by the adviser / laboratory. A policy difference
    # is called "meaningful" only if its whole 95 % CI lies beyond the margin, and
    # "equivalent" only if the whole CI lies inside it. Units: minutes, or share (0.02 = 2 points).
    margins: dict = field(default_factory=lambda: dict(DEFAULT_MARGINS))

    # ---- Priority Scheduling baseline ------------------------------------
    # How appointment patients are ordered among themselves.
    # "scheduled_time" matches the frozen pseudocode; "arrival" is plain FIFO within class.
    priority_appointment_order: str = "scheduled_time"

    # ---- analysis ---------------------------------------------------------
    alpha: float = 0.05
    # Direction used when ranking empirical utilization. The thesis states "lower is better";
    # see docs/SPEC_DISCREPANCIES.md (#6) for why this deserves a second look.
    utilization_direction: str = "lower"   # "lower" | "higher"
    # Whether abandoned walk-ins contribute their time-in-queue to wait statistics.
    # True removes the survivorship bias of averaging only patients who were served.
    include_abandoned_waits: bool = True

    # ------------------------------------------------------------------ derived
    @property
    def service_rate(self) -> float:
        """Service rate per server in patients/hour (mu)."""
        return 60.0 / self.mean_service_time

    @property
    def capacity(self) -> float:
        """Total nominal capacity c*mu in patients/hour."""
        return self.servers * self.service_rate

    def theoretical_rho(self, arrival_rate: float) -> float:
        return arrival_rate / self.capacity

    # --------------------------------------------------------------- validation
    def validate(self) -> "Config":
        if self.servers < 1:
            raise ValueError("servers must be >= 1")
        if self.mean_service_time <= 0:
            raise ValueError("mean_service_time must be > 0")
        if not (0 < self.appointment_share < 1):
            raise ValueError("appointment_share must be strictly between 0 and 1")
        if self.warmup < 0 or self.warmup >= self.duration:
            raise ValueError("need 0 <= warmup < duration")
        if self.replications < 2:
            raise ValueError("replications must be >= 2")
        if self.arrival_mode not in ARRIVAL_MODES:
            raise ValueError(f"arrival_mode must be one of {ARRIVAL_MODES}")
        if self.priority_appointment_order not in PRIORITY_ORDERS:
            raise ValueError(f"priority_appointment_order must be one of {PRIORITY_ORDERS}")
        if self.abandonment_scope not in RENEGE_SCOPES:
            raise ValueError(f"abandonment_scope must be one of {RENEGE_SCOPES}")
        if self.utilization_direction not in ("lower", "higher"):
            raise ValueError("utilization_direction must be 'lower' or 'higher'")
        if self.walkin_promise_threshold <= 0 or self.appointment_delay_threshold < 0:
            raise ValueError("walkin_promise_threshold > 0 and appointment_delay_threshold >= 0 required")
        if any(v <= 0 for v in self.margins.values()):
            raise ValueError("every practical-equivalence margin must be > 0")
        if self.grace_period < 0 or self.walkin_patience <= 0:
            raise ValueError("grace_period must be >= 0 and walkin_patience > 0")
        if self.appointment_patience is not None and self.appointment_patience <= 0:
            raise ValueError("appointment_patience must be > 0 (or None)")
        if self.deviation_sd < 0 or self.deviation_max < 0:
            raise ValueError("deviation_sd and deviation_max must be >= 0")
        bad = [a for a in self.algorithms if a not in ALGORITHM_NAMES]
        if bad:
            raise ValueError(f"unknown algorithms {bad}; choose from {ALGORITHM_NAMES}")
        if not self.scenarios:
            raise ValueError("at least one scenario is required")
        for s in self.scenarios:
            if s.arrival_rate <= 0:
                raise ValueError(f"scenario {s.name}: arrival_rate must be > 0")
            if self.theoretical_rho(s.arrival_rate) >= 1:
                raise ValueError(
                    f"scenario {s.name} violates stability: rho = "
                    f"{self.theoretical_rho(s.arrival_rate):.3f} >= 1"
                )
        return self

    # ---------------------------------------------------------------- (de)serialise
    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["scenarios"] = [asdict(s) for s in self.scenarios]
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Config":
        data = dict(data)
        if "scenarios" in data:
            data["scenarios"] = [Scenario(**s) for s in data["scenarios"]]
        known = set(cls.__dataclass_fields__)
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"unknown config keys: {sorted(unknown)}")
        return cls(**data).validate()

    @classmethod
    def from_yaml(cls, path: str | Path) -> "Config":
        with open(path, "r", encoding="utf-8") as fh:
            return cls.from_dict(yaml.safe_load(fh) or {})

    def with_overrides(self, **kwargs: Any) -> "Config":
        return replace(self, **kwargs).validate()

    def seed_for(self, scenario_index: int, replication: int) -> int:
        """Seed shared by all algorithms for (scenario, replication).

        Using the *same* seed across algorithms implements common random
        numbers (CRN). Different scenarios get different seeds, so the
        load-scenario comparison uses independent samples.
        """
        return self.base_seed + 1000 * scenario_index + replication
