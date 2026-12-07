"""SimPy model of the laboratory: ``c`` shared counters and one waiting list.

Event handling
--------------
* Patients arrive via a single driver process in (arrival_time, pid) order.
* Whenever a patient arrives or a counter becomes free, ``_dispatch`` runs:
  it first removes every waiting patient whose abandonment deadline has been
  reached, then repeatedly asks the algorithm for the next patient while a
  counter is free. A counter is therefore never left idle while someone
  eligible is waiting.
* Service is non-preemptive: once started, a service always runs to completion.

Strict 60-minute rule without tie-break logic
---------------------------------------------
Abandonment is enforced in two redundant places: a per-patient timeout
process fires at ``arrival + patience``, and ``_dispatch`` purges expired
patients *before* choosing anyone. Because the purge always precedes
selection, a counter freeing at exactly the deadline cannot rescue the
patient, regardless of how SimPy orders events scheduled for the same instant.
This is edge case E9; a counter freeing even slightly earlier (E10) is handled
at that earlier time and serves the patient normally.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import simpy

from .algorithms import EPS, Algorithm, make_algorithm
from .config import Config
from .patients import (
    IN_SERVICE,
    ABANDONED,
    SERVED,
    WAITING,
    Patient,
    PatientSpec,
)


@dataclass
class SimulationResult:
    """Everything needed to compute metrics after a run."""

    patients: list[Patient]
    queue_log: list[tuple[float, int]]      # (time, number waiting) step function
    busy_log: list[tuple[float, int]]       # (time, number of busy counters) step function
    end_time: float
    algorithm: str
    config: Config = field(repr=False, default=None)


class Clinic:
    def __init__(self, env: simpy.Environment, cfg: Config, algorithm: Algorithm,
                 patients: Sequence[Patient]):
        self.env = env
        self.cfg = cfg
        self.algorithm = algorithm
        self.patients = list(patients)
        self.free = cfg.servers
        self.waiting: list[Patient] = []
        self.queue_log: list[tuple[float, int]] = [(0.0, 0)]
        self.busy_log: list[tuple[float, int]] = [(0.0, 0)]

    # ------------------------------------------------------------------ logging
    @staticmethod
    def _log(log: list[tuple[float, int]], t: float, value: int) -> None:
        if log[-1][1] != value:
            log.append((t, value))

    def _log_queue(self) -> None:
        self._log(self.queue_log, self.env.now, len(self.waiting))

    def _log_busy(self) -> None:
        self._log(self.busy_log, self.env.now, self.cfg.servers - self.free)

    # ------------------------------------------------------------------ processes
    def run(self) -> None:
        self.env.process(self._arrivals())
        self.env.run()          # until no events remain => queue fully drained

    def _arrivals(self):
        for p in self.patients:
            delay = p.arrival_time - self.env.now
            if delay > 0:
                yield self.env.timeout(delay)
            self._arrive(p)

    def _arrive(self, p: Patient) -> None:
        now = self.env.now
        p.state = WAITING
        # Reclassification (HAPQ) is resolved BEFORE dispatch so a freshly
        # reclassified late arrival is treated as an ordinary walk-in (E14).
        self.algorithm.admit(p, now)
        p.queue_join_time = now
        self.waiting.append(p)
        patience = self.algorithm.patience_for(p)
        if patience is not None:
            p.deadline = now + patience
            self.env.process(self._abandon_watch(p, patience))
        self._log_queue()
        self._dispatch()

    def _abandon_watch(self, p: Patient, patience: float):
        yield self.env.timeout(patience)
        if p.state == WAITING:          # still waiting => service never started (E16)
            self._abandon(p)

    def _abandon(self, p: Patient) -> None:
        self.waiting.remove(p)
        p.state = ABANDONED
        p.abandon_time = p.deadline if p.deadline is not None else self.env.now
        self._log_queue()

    def _dispatch(self) -> None:
        now = self.env.now
        # 1. strict cutoff: anyone whose deadline has been reached leaves first
        expired = [p for p in self.waiting
                   if p.deadline is not None and now >= p.deadline - EPS]
        for p in expired:
            self._abandon(p)
        # 2. fill every free counter while somebody eligible is waiting
        while self.free > 0 and self.waiting:
            nxt = self.algorithm.select_next(self.waiting, now)
            if nxt is None:
                break
            self.waiting.remove(nxt)
            self._start(nxt)
        self._log_queue()

    def _start(self, p: Patient) -> None:
        self.free -= 1
        p.state = IN_SERVICE
        p.service_start = self.env.now
        self._log_busy()
        self.env.process(self._serve(p))

    def _serve(self, p: Patient):
        yield self.env.timeout(p.service_time)      # non-preemptive
        p.service_end = self.env.now
        p.state = SERVED
        self.free += 1
        self._log_busy()
        self._dispatch()


def run_simulation(specs: Sequence[PatientSpec], algorithm_name: str, cfg: Config) -> SimulationResult:
    """Run one simulation of ``algorithm_name`` over a fixed patient stream."""
    env = simpy.Environment()
    algorithm = make_algorithm(algorithm_name, cfg)
    patients = [Patient.from_spec(s) for s in specs]
    clinic = Clinic(env, cfg, algorithm, patients)
    clinic.run()
    unfinished = [p.pid for p in patients if p.state not in (SERVED, ABANDONED)]
    if unfinished:   # pragma: no cover - indicates a bug, never expected
        raise RuntimeError(f"patients left unprocessed: {unfinished[:5]}")
    return SimulationResult(
        patients=patients,
        queue_log=clinic.queue_log,
        busy_log=clinic.busy_log,
        end_time=env.now,
        algorithm=algorithm_name,
        config=cfg,
    )
