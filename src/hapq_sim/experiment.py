"""Run the full experiment matrix: algorithms x scenarios x replications."""
from __future__ import annotations

import json
import platform
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import pandas as pd
import scipy
import simpy

from .clinic import run_simulation
from .config import Config
from .metrics import compute_run_metrics
from .patients import generate_patients

Task = tuple[Config, int, str, int]     # (config, scenario_index, algorithm, replication)


def run_one(task: Task) -> dict:
    """Run a single (scenario, algorithm, replication) cell and return one row."""
    cfg, s_idx, algorithm, rep = task
    scenario = cfg.scenarios[s_idx]
    seed = cfg.seed_for(s_idx, rep)
    specs = generate_patients(cfg, scenario.arrival_rate, seed)    # identical for all algorithms
    result = run_simulation(specs, algorithm, cfg)
    row = compute_run_metrics(result, cfg, scenario.arrival_rate)
    row.update(
        scenario=scenario.name,
        arrival_rate=scenario.arrival_rate,
        algorithm=algorithm,
        replication=rep,
        seed=seed,
    )
    return row


def build_tasks(cfg: Config) -> list[Task]:
    return [
        (cfg, s_idx, algo, rep)
        for s_idx in range(len(cfg.scenarios))
        for algo in cfg.algorithms
        for rep in range(cfg.replications)
    ]


def run_experiments(cfg: Config, jobs: int = 1,
                    progress: Optional[Callable[[int, int], None]] = None) -> pd.DataFrame:
    """Run every cell of the matrix and return a tidy DataFrame (one row per run)."""
    cfg.validate()
    tasks = build_tasks(cfg)
    rows: list[dict] = []
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            for i, row in enumerate(pool.map(run_one, tasks, chunksize=4), 1):
                rows.append(row)
                if progress:
                    progress(i, len(tasks))
    else:
        for i, task in enumerate(tasks, 1):
            rows.append(run_one(task))
            if progress:
                progress(i, len(tasks))
    df = pd.DataFrame(rows)
    lead = ["scenario", "arrival_rate", "algorithm", "replication", "seed"]
    return df[lead + [c for c in df.columns if c not in lead]]


def write_manifest(cfg: Config, out_dir: Path, n_runs: int) -> Path:
    """Record everything needed to reproduce a run."""
    manifest = {
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_runs": n_runs,
        "config": cfg.to_dict(),
        "versions": {
            "python": platform.python_version(),
            "simpy": simpy.__version__,
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "scipy": scipy.__version__,
        },
    }
    path = Path(out_dir) / "run_manifest.json"
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path
