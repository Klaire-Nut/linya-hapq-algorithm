"""Shared helpers for building small hand-made scenarios.

The edge-case tests drive the simulator with explicit patient lists so every
expected start time can be worked out by hand.
"""
from __future__ import annotations

import pytest

from hapq_sim.clinic import run_simulation
from hapq_sim.config import Config
from hapq_sim.patients import APPOINTMENT, WALKIN, PatientSpec


@pytest.fixture
def cfg() -> Config:
    return Config(duration=1000.0, warmup=0.0)


def walkin(pid: int, arrival: float, service: float = 10.0) -> PatientSpec:
    return PatientSpec(pid=pid, arrival_time=arrival, category=WALKIN, service_time=service)


def appt(pid: int, arrival: float, scheduled: float, service: float = 10.0) -> PatientSpec:
    return PatientSpec(pid=pid, arrival_time=arrival, category=APPOINTMENT,
                       service_time=service, scheduled_time=scheduled)


def blockers(*services: float) -> list[PatientSpec]:
    """Walk-ins arriving at t=0 that occupy the 3 counters for the given durations."""
    assert len(services) == 3
    return [walkin(i, 0.0, s) for i, s in enumerate(services)]


def run(specs, algorithm: str, cfg: Config):
    """Run and return ({pid: Patient}, SimulationResult)."""
    res = run_simulation(specs, algorithm, cfg)
    return {p.pid: p for p in res.patients}, res
