"""Command-line interface.

    hapq-sim run       simulate the full experiment matrix -> raw_results.csv
    hapq-sim analyze   statistics, ranking and figures from raw_results.csv
    hapq-sim all       run + analyze
    hapq-sim final     the whole pre-declared protocol in one command
    hapq-sim validate  check the simulator against Erlang-C theory
    hapq-sim smoke     tiny end-to-end run (a few seconds) to verify the install
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd

from . import __version__
from .config import Config
from .experiment import run_experiments, write_manifest
from .metrics import COUNT_COLUMNS, CORE_METRICS, LINYA_METRICS, SUPPLEMENTARY_METRICS
from .paired import margin_robustness, paired_differences, verdict_counts
from .plots import difference_plot, make_all_plots, tradeoff_plot
from .ranking import rank_algorithms, ranking_variants
from .stats import analyze_algorithms, analyze_load, summarize
from .validation import validate_mmc


def _load_config(path: str | None, replications: int | None = None, seed: int | None = None,
                 abandonment_scope: str | None = None) -> Config:
    cfg = Config.from_yaml(path) if path else Config().validate()
    overrides = {}
    if replications is not None:
        overrides["replications"] = replications
    if seed is not None:
        overrides["base_seed"] = seed
    if abandonment_scope is not None:
        overrides["abandonment_scope"] = abandonment_scope
    return cfg.with_overrides(**overrides) if overrides else cfg


def _progress(done: int, total: int) -> None:
    if done == total or done % max(1, total // 10) == 0:
        print(f"  simulated {done}/{total} runs", file=sys.stderr, flush=True)


# --------------------------------------------------------------------------
def cmd_run(args) -> Path:
    cfg = _load_config(args.config, args.replications, args.seed, args.abandonment_scope)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    df = run_experiments(cfg, jobs=args.jobs, progress=_progress)
    raw = out / "raw_results.csv"
    df.to_csv(raw, index=False)
    write_manifest(cfg, out, len(df))
    print(f"wrote {raw} ({len(df)} runs, {time.time() - t0:.1f}s)")
    return raw


def analyze_results(out: Path, cfg: Config, quiet: bool = False, figures: bool = True) -> dict:
    """Statistics, rankings and figures for the raw results in ``out``.

    All algorithms in the file are compared with each other: omnibus tests, paired
    contrasts with practical-equivalence verdicts, composite rankings and their
    sensitivity variants.
    """
    out = Path(out)
    df = pd.read_csv(out / "raw_results.csv")
    all_metrics = CORE_METRICS + SUPPLEMENTARY_METRICS + LINYA_METRICS
    diag = ["avg_wait_served", "avg_wait_appointment", "avg_wait_walkin", "appointment_delay_mean_finalcat",
            "appointment_promise_miss_finalcat", "walkin_wait_p90_finalcat", "n_served", "n_abandoned"]
    summary = summarize(df, all_metrics + diag)
    summary.to_csv(out / "summary_statistics.csv", index=False)

    alg_omni, alg_pairs = analyze_algorithms(df, cfg)
    alg_omni.to_csv(out / "tests_algorithms_omnibus.csv", index=False)
    alg_pairs.to_csv(out / "tests_algorithms_pairwise.csv", index=False)

    load_omni, load_pairs = analyze_load(df, cfg)
    load_omni.to_csv(out / "tests_load_omnibus.csv", index=False)
    load_pairs.to_csv(out / "tests_load_pairwise.csv", index=False)

    ly_omni, ly_pairs = analyze_algorithms(df, cfg, LINYA_METRICS)
    ly_omni.to_csv(out / "tests_linya_omnibus.csv", index=False)
    ly_pairs.to_csv(out / "tests_linya_pairwise.csv", index=False)
    ly_long, ly_comp = rank_algorithms(df, cfg, LINYA_METRICS)
    ly_long.to_csv(out / "ranking_linya_by_metric.csv", index=False)
    ly_comp.to_csv(out / "ranking_linya_composite.csv", index=False)

    paired = paired_differences(df, LINYA_METRICS + SUPPLEMENTARY_METRICS + CORE_METRICS, cfg.alpha,
                                margins=cfg.margins)
    paired.to_csv(out / "paired_differences.csv", index=False)
    robust = margin_robustness(paired, cfg.margins, cfg.alpha)
    robust.to_csv(out / "margin_robustness.csv", index=False)
    verdict_counts(robust).to_csv(out / "margin_robustness_counts.csv", index=False)
    accounting = (df.groupby(["scenario", "algorithm"])[COUNT_COLUMNS + ["n_unaccounted"]].mean()
                  .round(3).reset_index())
    accounting.to_csv(out / "patient_accounting.csv", index=False)
    if (df["n_unaccounted"] != 0).any() or (df["n_observed"] != df["n_served"] + df["n_abandoned"]).any():
        raise RuntimeError("patient accounting does not reconcile: observed != served + abandoned")
    ranking_variants(df, cfg).to_csv(out / "ranking_variants.csv", index=False)

    ranks_long, composite = rank_algorithms(df, cfg)
    ranks_long.to_csv(out / "ranking_by_metric.csv", index=False)
    composite.to_csv(out / "ranking_composite.csv", index=False)

    figs = make_all_plots(df, summary, out / "figures", all_metrics) if figures else []
    for sc in (cfg.scenarios if figures else []):
        figs.append(tradeoff_plot(summary, sc.name, out / "figures" / f"tradeoff_{sc.name}.png"))
    if figures and {"HAPQ", "PRIORITY"} <= set(df["algorithm"]):
        figs.append(difference_plot(paired, cfg.scenarios[-1].name,
                                    ["appointment_delay_mean", "appointment_promise_miss", "walkin_wait_p90", "walkin_promise_miss", "walkin_abandonment_rate"],
                                    ("HAPQ", "PRIORITY"), out / "figures" / "hapq_minus_priority_heavy.png"))

    sig = int(alg_omni.get("significant", pd.Series(dtype=bool)).fillna(False).sum())
    sig_h = int(alg_omni.get("significant_holm", pd.Series(dtype=bool)).fillna(False).sum())
    if not quiet:
        print("\nComposite ranking - descriptive only (lowest = best):")
        print(composite.to_string(index=False))
        print("\nService-promise ranking - descriptive only (lowest = best):")
        print(ly_comp.to_string(index=False))
        print(f"\n{sig_h} of {len(alg_omni)} omnibus comparisons remain significant after Holm correction "
              f"({sig} unadjusted at alpha={cfg.alpha})")
        print(f"wrote tables and {len(figs)} figures to {out}/")
    return {"composite": composite, "ly_composite": ly_comp, "n_omnibus": len(alg_omni),
            "n_sig": sig, "n_sig_holm": sig_h}


def cmd_analyze(args) -> None:
    out = Path(args.out)
    raw = out / "raw_results.csv"
    if not raw.exists():
        sys.exit(f"{raw} not found - run `hapq-sim run --out {out}` first")
    cfg = _load_config(args.config)
    # use the configuration that actually produced the data when available
    manifest = out / "run_manifest.json"
    if manifest.exists() and not args.config:
        import json
        cfg = Config.from_dict(json.loads(manifest.read_text())["config"])
    analyze_results(out, cfg)


def cmd_final(args) -> None:
    from .final import run_final
    run_final(Path(args.out), confirm_seed=args.confirm_seed, replications=args.replications,
              sensitivity_replications=args.sensitivity_replications, jobs=args.jobs,
              include_validation=not args.skip_validation)


def cmd_all(args) -> None:
    cmd_run(args)
    cmd_analyze(args)


def cmd_validate(args) -> None:
    cfg = _load_config(args.config)
    rates = tuple(args.rates)
    tab = validate_mmc(cfg, arrival_rates=rates, replications=args.replications,
                       duration=args.duration, warmup=args.duration * 0.05)
    pd.set_option("display.float_format", lambda v: f"{v:,.4f}")
    print(tab.to_string(index=False))
    worst = tab["rel_error"].abs().max()
    print(f"\nlargest relative error: {worst:.2%}")
    if worst > args.tolerance:
        sys.exit(f"FAILED: error exceeds tolerance {args.tolerance:.0%}")
    print("PASSED")


def cmd_smoke(args) -> None:
    args.replications = 3
    args.out = args.out or "results/smoke"
    cmd_all(args)


# --------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hapq-sim", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"hapq-sim {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp, with_run=True):
        sp.add_argument("--config", help="YAML config (default: built-in thesis defaults)")
        sp.add_argument("--out", default="results/full", help="output directory")
        if with_run:
            sp.add_argument("--replications", type=int, help="override replications per cell")
            sp.add_argument("--seed", type=int, help="override base seed")
            sp.add_argument("--jobs", type=int, default=1, help="parallel worker processes")
            sp.add_argument("--abandonment-scope", choices=["hapq_only", "all_algorithms"],
                            help="who models walk-in abandonment (default: from config)")

    sp = sub.add_parser("run", help="run the experiment matrix")
    common(sp)
    sp.set_defaults(func=cmd_run)

    sp = sub.add_parser("analyze", help="statistics, ranking, figures")
    common(sp, with_run=False)
    sp.set_defaults(func=cmd_analyze)

    sp = sub.add_parser("all", help="run + analyze")
    common(sp)
    sp.set_defaults(func=cmd_all)

    sp = sub.add_parser("final", help="run the whole pre-declared protocol (verification, confirmatory run, sensitivity runs)")
    sp.add_argument("--out", default="results/final")
    sp.add_argument("--replications", type=int, default=200)
    sp.add_argument("--sensitivity-replications", type=int, default=100)
    sp.add_argument("--confirm-seed", type=int, default=20280101)
    sp.add_argument("--jobs", type=int, default=1)
    sp.add_argument("--skip-validation", action="store_true", help="skip the (slower) Erlang-C verification")
    sp.set_defaults(func=cmd_final)

    sp = sub.add_parser("validate", help="compare FIFO against Erlang-C theory")
    sp.add_argument("--config")
    sp.add_argument("--rates", type=float, nargs="+", default=[8.0, 10.0, 12.0])
    sp.add_argument("--replications", type=int, default=10)
    sp.add_argument("--duration", type=float, default=100_000.0, help="minutes per replication")
    sp.add_argument("--tolerance", type=float, default=0.05, help="max allowed relative error")
    sp.set_defaults(func=cmd_validate)

    sp = sub.add_parser("smoke", help="3-replication end-to-end check")
    common(sp)
    sp.set_defaults(func=cmd_smoke, out=None)
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
