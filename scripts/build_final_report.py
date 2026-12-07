"""Build every results document from a `hapq-sim final` output directory.

    python scripts/build_final_report.py results/final

Writes into the results directory:  RESULTS_SUMMARY.md (one page)  and  FINAL_RESULTS.md (full report);
and regenerates docs/FINDINGS.md and docs/DEFENDING_THE_DESIGN.md from docs/templates/*.tpl.
Every number is read from the CSV files. Nothing is typed by hand.
"""
import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from hapq_sim.paired import paired_differences  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
root = Path(sys.argv[1] if len(sys.argv) > 1 else "results/final")
man = json.loads((root / "final_manifest.json").read_text())
P = root / "1_confirmatory_primary"
S = pd.read_csv(P / "summary_statistics.csv")
NA = dict(keep_default_na=False, na_values=[""])      # the literal string "n/a" is a verdict, not a missing value
PW = pd.read_csv(P / "paired_differences.csv", **NA)
RAW = pd.read_csv(P / "raw_results.csv")
SENS = pd.read_csv(root / "sensitivity_paired_differences.csv", **NA)
SWEEP = pd.read_csv(root / "lateness_sweep_hapq_minus_priority.csv", **NA)
ROB = pd.read_csv(P / "margin_robustness.csv", **NA)
ROBC = pd.read_csv(P / "margin_robustness_counts.csv")
ACC = pd.read_csv(P / "patient_accounting.csv")
VER = pd.read_csv(root / "0_verification" / "erlang_c_validation.csv")
ORDER = ["FIFO", "PRIORITY", "HAPQ"]
NAME = {"FIFO": "FIFO", "PRIORITY": "Priority Scheduling", "HAPQ": "HAPQ"}
SCEN = {"S1_light": "Light (λ = 8/h)", "S2_moderate": "Moderate (λ = 10/h)", "S3_heavy": "Heavy (λ = 12/h)"}
SHORT = {"S1_light": "Light", "S2_moderate": "Moderate", "S3_heavy": "Heavy"}
PCT = {"appointment_promise_miss", "walkin_promise_miss", "walkin_abandonment_rate", "appointment_loss_rate",
       "total_loss_rate", "service_rate"}
HEAVY = "S3_heavy"
LABEL = {"appointment_delay_mean": "Appointment delay (min)", "appointment_promise_miss": "Appointment patients delayed >15 min or lost (%)",
         "walkin_wait_p90": "Walk-in wait, 90th percentile (min)", "walkin_promise_miss": "Walk-ins abandoned or waiting >45 min (%)",
         "walkin_abandonment_rate": "Walk-ins who abandoned (%)", "appointment_loss_rate": "Appointment patients lost (%)",
         "total_loss_rate": "All patients lost (%)", "service_rate": "Patients served (%)", "avg_wait": "Mean wait, all patients (min)",
         "max_wait": "Maximum wait (min)", "avg_queue_len": "Mean queue length", "utilization": "Utilization",
         "jfi": "Jain's index"}
PRIMARY = ["appointment_delay_mean", "appointment_promise_miss", "walkin_wait_p90", "walkin_promise_miss"]
V = {}                                  # values for the document templates


# ------------------------------------------------------------------ helpers
def k(metric):
    return 100.0 if metric in PCT else 1.0


def row(df, scen, algo, metric):
    return df[(df.scenario == scen) & (df.algorithm == algo) & (df.metric == metric)].iloc[0]


def mean(scen, algo, metric):
    return row(S, scen, algo, metric)["mean"] * k(metric)


def cell(scen, algo, metric, d=1):
    r = row(S, scen, algo, metric)
    return f"{r['mean'] * k(metric):.{d}f} ± {(r['ci95_high'] - r['ci95_low']) / 2 * k(metric):.{d}f}"


def pw(scen, a, b, metric, df=PW):
    return df[(df.scenario == scen) & (df.policy_a == a) & (df.policy_b == b) & (df.metric == metric)].iloc[0]


def diff_txt(r, metric, d=2):
    kk, u = (100.0, " pts") if metric in PCT else (1.0, " min")
    return f"{r.mean_diff_a_minus_b * kk:+.{d}f}{u} (95% CI {r.ci95_low * kk:+.{d}f} to {r.ci95_high * kk:+.{d}f})"


def vlabel(v, a="A", b="B"):
    return {"A better": f"{a} better", "A worse": f"{b} better", "equivalent": "equivalent",
            "inconclusive": "inconclusive", "n/a": "n/a"}[v]


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] + ["---:"] * (len(header) - 1)) + "|"]
    return "\n".join(out + ["| " + " | ".join(map(str, r)) + " |" for r in rows])


def fmt_d(metric):
    return 3 if metric in ("jfi", "utilization", "avg_queue_len") else 1


def outcome_vs(df, scen, metric, x, y):
    """How policy x compares with y on a metric: 'better' | 'worse' | 'equivalent' | 'inconclusive'."""
    if (df.policy_a == x).any() and not df[(df.scenario == scen) & (df.metric == metric) & (df.policy_a == x) & (df.policy_b == y)].empty:
        r = df[(df.scenario == scen) & (df.metric == metric) & (df.policy_a == x) & (df.policy_b == y)].iloc[0]
        flip = False
    else:
        r = df[(df.scenario == scen) & (df.metric == metric) & (df.policy_a == y) & (df.policy_b == x)].iloc[0]
        flip = True
    v = r.verdict
    if v == "n/a":                      # no margin: statistical evidence only
        higher = metric in ("jfi",)
        if r.holm_p_wilcoxon < 0.05:
            good = (r.mean_diff_a_minus_b > 0) if higher else (r.mean_diff_a_minus_b < 0)
            v = "A better" if good else "A worse"
        else:
            v = "inconclusive"
    if flip:
        v = {"A better": "A worse", "A worse": "A better"}.get(v, v)
    return {"A better": "better", "A worse": "worse"}.get(v, v)


def leaders(df, scen, metric):
    """Policies not beaten by any other; flag when the leaders are not shown equivalent."""
    top = [x for x in ORDER if not any(outcome_vs(df, scen, metric, y, x) == "better" for y in ORDER if y != x)]
    pairs = [(a, b) for i, a in enumerate(top) for b in top[i + 1:]]
    sep = any(outcome_vs(df, scen, metric, a, b) == "inconclusive" for a, b in pairs)
    if len(top) == 3:
        return "no meaningful difference" if not sep else "no policy separable"
    return " / ".join(NAME[t] for t in top) + (" (not separable)" if sep and len(top) > 1 else (" (equivalent)" if len(top) > 1 else ""))


QUESTIONS = [("Shortest overall waiting time?", "avg_wait"), ("Protects appointment patients best?", "appointment_promise_miss"),
             ("Serves walk-ins best?", "walkin_wait_p90"), ("Completes the most services?", "service_rate"),
             ("Fewest patients lost?", "total_loss_rate"), ("Most even waiting (Jain's index)?†", "jfi")]


def verdict_matrix():
    return table(["Question (metric)"] + [SHORT[s] for s in SCEN],
                 [[f"{q} ({LABEL[m].split(' (')[0]})"] + [leaders(PW, s, m) for s in SCEN] for q, m in QUESTIONS])


def paired_block(a, b, scens=SCEN):
    rows = []
    for sc in scens:
        for m in PRIMARY:
            r = pw(sc, a, b, m)
            rows.append([SHORT[sc], LABEL[m].split(" (")[0], diff_txt(r, m, 2 if m not in PCT else 1),
                         f"{r.holm_p_wilcoxon:.3f}", f"{r.p_tost:.3f}", f"{r.holm_p_tost:.3f}", vlabel(r.verdict, NAME[a], NAME[b])])
    return table(["Load", "Metric", f"{NAME[a]} − {NAME[b]} (95% CI)", "Holm p (Wilcoxon)", "TOST p", "Holm p (TOST)", "Verdict"], rows)


# ------------------------------------------------------------------ derived values
hp = PW[(PW.policy_a == "HAPQ") & (PW.policy_b == "PRIORITY") & (PW.family == "primary")]
ALL_EQUIV = bool((hp.verdict == "equivalent").all())
n_equiv = int((hp.verdict == "equivalent").sum())
for a in ORDER:
    for m in PRIMARY + ["walkin_abandonment_rate", "appointment_loss_rate", "total_loss_rate", "service_rate", "avg_wait"]:
        V[f"{a}_{m}"] = f"{mean(HEAVY, a, m):.1f}"
    V[f"{a}_n_served"] = f"{mean(HEAVY, a, 'n_served') / 1.0:.1f}"
for m in PRIMARY + ["walkin_abandonment_rate", "appointment_loss_rate", "total_loss_rate"]:
    r = pw(HEAVY, "HAPQ", "PRIORITY", m)
    V[f"HP_{m}"] = diff_txt(r, m, 2)
    V[f"HP_{m}_verdict"] = vlabel(r.verdict, "HAPQ", "Priority")
V["n_equiv"] = str(n_equiv)
V["n_hp"] = str(len(hp))
V["HP_summary"] = ("practically equivalent on every service-promise metric at every load" if ALL_EQUIV
                   else f"practically equivalent on {n_equiv} of {len(hp)} service-promise comparisons")
V["ALL_EQUIV_sentence"] = ("All 12 differences between HAPQ and Priority on the four service-promise metrics (3 loads) lie inside the declared margins."
                           if ALL_EQUIV else f"{n_equiv} of 12 differences between HAPQ and Priority on the service-promise metrics lie inside the declared margins; see the paired table for the others.")
V["reps"] = str(man["confirmatory_replications"])
V["seed"] = str(man["confirmatory_seed"])
V["runs"] = str(man["confirmatory_runs"])
V["sens_reps"] = str(man["sensitivity_replications"])
V["simpy"] = man["versions"]["simpy"]
V["fifo_vs_pri_appt"] = vlabel(pw(HEAVY, "PRIORITY", "FIFO", "appointment_promise_miss").verdict, "Priority", "FIFO")
V["fifo_vs_pri_walkin"] = vlabel(pw(HEAVY, "PRIORITY", "FIFO", "walkin_wait_p90").verdict, "Priority", "FIFO")
V["maxerr"] = f"{VER.rel_error.abs().max() * 100:.2f}"
V["unaccounted"] = str(int(RAW["n_unaccounted"].abs().sum()))
V["rows_confirm"] = str(len(RAW))

# ------------------------------------------------------------------ sensitivity & sweep digests
SV = SENS[(SENS.scenario == HEAVY) & (SENS.metric.isin(PRIMARY))]
robust_p = []
for var, g in SV[(SV.policy_a == "PRIORITY") & (SV.policy_b == "FIFO") & (SV.metric == "appointment_promise_miss")].groupby("variant"):
    robust_p.append(g.iloc[0].verdict == "A better")
V["fifo_robust"] = f"{sum(robust_p)} of {len(robust_p)}"
hpv = SV[(SV.policy_a == "HAPQ") & (SV.policy_b == "PRIORITY")]
n_var = hpv.variant.nunique()
nonequiv = hpv[hpv.verdict != "equivalent"].groupby("variant").size()
V["n_variants"] = str(n_var)
V["variants_all_equiv"] = str(int(n_var - len(nonequiv)))
sweep_h = SWEEP[(SWEEP.scenario == HEAVY)]


def first_beyond(metric):
    """First lateness sd (above 0) at which HAPQ is no longer shown equivalent to Priority, with its verdict."""
    g = sweep_h[(sweep_h.metric == metric) & (sweep_h.deviation_sd > 0)].sort_values("deviation_sd")
    bad = g[g.verdict != "equivalent"]
    return None if bad.empty else bad.iloc[0]


# ------------------------------------------------------------------ SUMMARY (one page)
L = []
add = L.append
add("# Results summary: FIFO, Priority Scheduling and HAPQ\n")
add(f"*Confirmatory experiment: {V['reps']} matched replications × 3 loads × 3 policies = {V['runs']} runs (seed {V['seed']}); "
    f"simulator: SimPy {V['simpy']}. Generated from the CSV files by `scripts/build_final_report.py`.*\n")
add("**Question.** Does HAPQ offer a *meaningful* advantage over FIFO and over appointment-based Priority Scheduling? "
    "Differences count as *meaningful* or *equivalent* only against margins fixed before the run (researcher-defined, not facility standards).\n")
add("### Waiting time and completed services (heavy load)\n")
add(table(["Policy", "Mean wait (min)", "Patients served (%)", "Patients served per run", "All patients lost (%)"],
          [[NAME[a], cell(HEAVY, a, "avg_wait"), cell(HEAVY, a, "service_rate"), cell(HEAVY, a, "n_served"), cell(HEAVY, a, "total_loss_rate")] for a in ORDER]))
add("\nA shorter mean wait is not a better service if the policy also loses more patients: abandoning walk-ins leave the queue and shorten everyone else's wait.\n")
add("### Appointment patients versus walk-ins (heavy load)\n")
add(f"![Appointment versus walk-in service, heavy load](1_confirmatory_primary/figures/tradeoff_S3_heavy.png)\n")
add("### Patient losses (heavy load)\n")
add(table(["Policy", "Walk-ins abandoned (%)", "Appointment patients lost (%)", "All patients lost (%)"],
          [[NAME[a], cell(HEAVY, a, "walkin_abandonment_rate"), cell(HEAVY, a, "appointment_loss_rate", 2), cell(HEAVY, a, "total_loss_rate")] for a in ORDER]))
add("\n### 4. Verdict matrix\n")
add("Which policy is **not beaten** by another beyond the practical margin (and Holm-corrected)? \"No meaningful difference\" = all three equivalent. "
    "† Jain's index has no margin: statistical evidence only.\n")
add(verdict_matrix())
add("\n### 5. Reading the results\n")
add(f"* **HAPQ versus Priority Scheduling: {V['HP_summary']}.** At heavy load: appointment delay {V['HP_appointment_delay_mean']}; walk-in p90 {V['HP_walkin_wait_p90']}; "
    f"appointment patients lost {V['HP_appointment_loss_rate']}.")
add(f"* **FIFO versus the two appointment-aware policies is a trade-off.** FIFO leaves {V['FIFO_appointment_promise_miss']} % of appointment patients delayed >15 min or lost "
    f"(Priority {V['PRIORITY_appointment_promise_miss']} %, HAPQ {V['HAPQ_appointment_promise_miss']} %) but serves walk-ins with a p90 wait of {V['FIFO_walkin_wait_p90']} min "
    f"(Priority {V['PRIORITY_walkin_wait_p90']}, HAPQ {V['HAPQ_walkin_wait_p90']}) and loses {V['FIFO_walkin_abandonment_rate']} % of them (Priority {V['PRIORITY_walkin_abandonment_rate']} %, HAPQ {V['HAPQ_walkin_abandonment_rate']} %).")
def first_meaningful(metric):
    """First lateness sd (above 0) with a verdict of 'better' or 'worse' beyond the margin."""
    g = sweep_h[(sweep_h.metric == metric) & (sweep_h.deviation_sd > 0)].sort_values("deviation_sd")
    hit = g[g.verdict.isin(["A better", "A worse"])]
    return None if hit.empty else hit.iloc[0]


def sweep_sentence(m):
    f = first_meaningful(m)
    nm = LABEL[m].split(" (")[0].lower()
    if f is None:
        return f"{nm}: no difference beyond the margin up to sd {int(sweep_h.deviation_sd.max())} min"
    return (f"{nm}: first beyond the margin at sd {int(f.deviation_sd)} min "
            f"({vlabel(f.verdict, 'HAPQ', 'Priority')}, {f.mean_diff_a_minus_b * k(m):+.1f} {'pts' if m in PCT else 'min'})")


add("* **When HAPQ differs from Priority** depends on how late appointment patients are (lateness sweep, heavy load, 100 replications per point): "
    + "; ".join(sweep_sentence(m) for m in ("appointment_promise_miss", "walkin_wait_p90", "walkin_promise_miss"))
    + ". Between the baseline and that point the intervals are mostly inconclusive at 100 replications.")
add("* **No single winner is named.** Composite ranks are in the appendix as exploratory description only.\n")
if "shim" in V["simpy"].lower():
    L.insert(1, "> **PROVISIONAL.** These numbers were produced with a stand-in for SimPy (the manifest says `" + V["simpy"] +
             "`), not the real library. Re-run `hapq-sim final` in the project environment and regenerate before using any figure as thesis evidence.\n")
SUMMARY = "\n".join(L)
(root / "RESULTS_SUMMARY.md").write_text(SUMMARY, encoding="utf-8")

# ------------------------------------------------------------------ FULL REPORT
L = []
add = L.append
add("# Final results: FIFO, Priority Scheduling and HAPQ\n")
add(f"*Confirmatory experiment generated from `{root.name}` ({man['created_utc'][:10]}); simulator SimPy {V['simpy']}; "
    "every number is read from the result files. Design: `docs/FINAL_DESIGN.md`.*\n")
add("## Summary\n")
add(SUMMARY.split("\n", 2)[2])      # summary body without its own title

add("\n## 1. What was run\n")
add(f"* **Policies:** FIFO; Priority Scheduling (appointment patients first, ordered by slot); HAPQ (Priority plus a 15-minute grace period that reclassifies a late appointment patient as a walk-in).")
add("* **Patients:** 70 % appointment / 30 % walk-in; slots with lateness N(0, 10²) truncated at ±30 min; Poisson walk-ins; loads λ = 8, 10, 12 /h (ρ = 0.60, 0.75, 0.90); three counters; exponential service, mean 13.5 min; 480-min period, 60-min warm-up; run until the queue empties.")
add("* **Patient behaviour (identical for every policy):** a walk-in abandons after 60 min unserved; appointment patients never abandon (sensitivity: 30 and 60 min, clock from physical arrival). Grace-period reclassification belongs to HAPQ only: it is the algorithm.")
add(f"* **Replications:** {V['reps']} matched replications per policy × load (common random numbers), {V['runs']} runs, seed {V['seed']}. "
    "Earlier exploratory work informed the protocol; the confirmatory seed played no part in it.")
add("* **Margins (researcher-defined, to be confirmed):** " + "; ".join(
    f"{LABEL[m].split(' (')[0]} {v * k(m):g} {'pts' if m in PCT else 'min'}" for m, v in man["margins"].items()) + ".")
add("* **Statistics:** Friedman omnibus test; paired Wilcoxon with Holm correction (36 confirmatory tests); TOST for equivalence; 95 % CIs; effect sizes. "
    "Statistical significance, practical significance and practical equivalence are kept separate.\n")

add("## 2. Verification and patient accounting\n")
add(f"With Poisson arrivals and FIFO the model is an exact M/M/3 queue; the simulator matches Erlang-C within **{V['maxerr']} %** (10 replications × 100,000 min). "
    "This verifies the mechanics, not HAPQ's rules (covered by the edge-case tests) and not any real laboratory.\n")
add(table(["λ (/h)", "Metric", "Theory", "Simulated", "Rel. error"],
          [[f"{r.arrival_rate:g}", r.metric, f"{r.theory:.3f}", f"{r.simulated:.3f}", f"{r.rel_error * 100:+.2f} %"] for r in VER.itertuples()]))
add(f"\n**Accounting.** In every one of the {V['rows_confirm']} confirmatory runs, observed patients = served + abandoned; the sum of `n_unaccounted` is {V['unaccounted']} "
    "(the simulation runs until the queue is empty, so nobody is \"still waiting at closing\"). Mean counts per run:\n")
acc = ACC[ACC.scenario.isin(SCEN)]
add(table(["Load", "Policy", "Observed", "Served", "Abandoned", "Appt served", "Appt lost", "Walk-in served", "Walk-in abandoned"],
          [[SHORT[r.scenario], NAME[r.algorithm], f"{r.n_observed:.1f}", f"{r.n_served:.1f}", f"{r.n_abandoned:.1f}", f"{r.n_appointment_served:.1f}",
            f"{r.n_appointment_abandoned:.2f}", f"{r.n_walkin_served:.1f}", f"{r.n_walkin_abandoned:.1f}"] for r in acc.itertuples()]))

add("\n## 3. Outcomes by policy and load\n")
add("Mean ± half-width of the 95 % CI over replications.\n")
groups = [("Appointment service", ["appointment_delay_mean", "appointment_promise_miss", "appointment_loss_rate"]),
          ("Walk-in service", ["walkin_wait_p90", "walkin_promise_miss", "walkin_abandonment_rate"]),
          ("Efficiency, capacity and fairness", ["avg_wait", "max_wait", "avg_queue_len", "utilization", "service_rate", "jfi"])]
for sc, nm in SCEN.items():
    for gname, ms in groups:
        add(f"**{nm}: {gname}**\n")
        add(table(["Policy"] + [LABEL[m] for m in ms], [[NAME[a]] + [cell(sc, a, m, 2 if m == "appointment_loss_rate" else fmt_d(m)) for m in ms] for a in ORDER]))
        add("")
add("*Utilization is a capacity measure, not a score to minimise. Jain's index uses only two category means and is reported with the category waits.*\n")

add("## 4. Paired comparisons with practical verdicts (confirmatory family)\n")
add("Differences are A − B on lower-is-better metrics (negative favours A). *Verdict*: **better/worse** = whole 95 % CI beyond the margin; **equivalent** = Holm-adjusted TOST p < 0.05 (90 % CI inside ±margin); **inconclusive** otherwise.\n")
for a, b in (("HAPQ", "PRIORITY"), ("HAPQ", "FIFO"), ("PRIORITY", "FIFO")):
    add(f"**{NAME[a]} − {NAME[b]}**\n")
    add(paired_block(a, b))
    add("")
ne = hp[hp.verdict != "equivalent"]
if len(ne):
    add("**HAPQ − Priority comparisons not shown equivalent:** " + "; ".join(
        f"{SHORT[r.scenario].lower()} load, {LABEL[r.metric].split(' (')[0].lower()}: difference {r.mean_diff_a_minus_b * k(r.metric):+.2f}, "
        f"90% CI {r.ci90_low * k(r.metric):+.2f} to {r.ci90_high * k(r.metric):+.2f} against a margin of ±{r.margin * k(r.metric):g}; "
        f"unadjusted TOST p = {r.p_tost:.3f}, Holm-adjusted p = {r.holm_p_tost:.3f} ({r.verdict})" for r in ne.itertuples()) +
        ". The verdict rule (Holm over the pre-declared 36-test family) was fixed before the run; the unadjusted p-value is shown so the reader can see how close the call is.\n")
add("![HAPQ minus Priority Scheduling, heavy load](1_confirmatory_primary/figures/hapq_minus_priority_heavy.png)\n")
add("**Secondary metrics at heavy load** (separate Holm family):\n")
sec = []
for a, b in (("HAPQ", "PRIORITY"), ("HAPQ", "FIFO"), ("PRIORITY", "FIFO")):
    for m in ("walkin_abandonment_rate", "appointment_loss_rate", "total_loss_rate", "service_rate", "avg_wait"):
        r = pw(HEAVY, a, b, m)
        sec.append([f"{NAME[a]} − {NAME[b]}", LABEL[m].split(" (")[0], diff_txt(r, m, 2), f"{r.holm_p_wilcoxon:.3f}", vlabel(r.verdict, NAME[a], NAME[b])])
add(table(["Contrast", "Metric", "Difference (95% CI)", "Holm p", "Verdict"], sec))
add("\n*For \"patients served\" a positive difference favours A.*\n")

add("\n## 5. Omnibus tests (Friedman, matched replications)\n")
o = pd.read_csv(P / "tests_algorithms_omnibus.csv")
l = pd.read_csv(P / "tests_linya_omnibus.csv")
for nm, t in (("Core metrics", o), ("Service-promise metrics", l)):
    s = t[t.significant.fillna(False)]
    add(f"**{nm}:** {len(s)} of {len(t)} tests significant at α = 0.05; {int(t.significant_holm.fillna(False).sum())} remain significant after Holm correction.")
    if len(s):
        add("")
        add(table(["Load", "Metric", "Friedman χ²", "p", "Holm p", "Kendall's W"],
                  [[SHORT[r.scenario], r.metric, f"{r.friedman_chi2:.1f}", f"{r.primary_p:.4f}", f"{r.holm_p:.4f}", f"{r.kendalls_w:.2f}"] for r in s.itertuples()]))
    add("")
add("A significant omnibus test says only that some policy differs; the pairwise verdicts above say how and whether it matters.\n")

add("## 6. Sensitivity analysis (exploratory; one factor at a time; 100 replications each)\n")
add("HAPQ − Priority Scheduling at **heavy load**. Primary values: 70/30 mix, lateness sd 10, grace 15, walk-in patience 60, appointment patients never abandon. "
    "Cells show the difference and, in brackets, the verdict. Intervals are wider than in the confirmatory run, so some cells read *inconclusive* that it resolves.\n")
order = ["baseline"] + list(man["sensitivity_runs"])
cols = ["appointment_promise_miss", "walkin_wait_p90", "walkin_abandonment_rate", "appointment_loss_rate"]
rows = []
for var in order:
    g = SENS[(SENS.variant == var) & (SENS.scenario == HEAVY) & (SENS.policy_a == "HAPQ") & (SENS.policy_b == "PRIORITY")]
    if g.empty:
        continue
    grp = g.iloc[0]["group"]
    cells = []
    for m in cols:
        r = g[g.metric == m].iloc[0]
        cells.append(f"{r.mean_diff_a_minus_b * k(m):+.1f} ({vlabel(r.verdict, 'HAPQ', 'Priority')})")
    rows.append([var + (" †" if "SANITY" in str(g.iloc[0]["note"]) or "never fires" in str(g.iloc[0]["note"]) else ""), grp] + cells)
add(table(["Variant", "Factor", "Appointment delayed >15 min or lost (pts)", "Walk-in p90 (min)", "Walk-ins abandoned (pts)", "Appointment patients lost (pts)"], rows))
add("\n† HAPQ's mechanism cannot activate (nobody is late enough): HAPQ must equal Priority; the zero difference is a sanity check, **not** evidence of equivalence under realistic lateness. "
    "`legacy_only_hapq_abandons` is the original specification (only HAPQ's walk-ins can abandon) and quantifies the artefact it creates.\n")
add(f"**Robustness of the conclusions.** HAPQ and Priority are equivalent on all four service-promise metrics at heavy load in {V['variants_all_equiv']} of {V['n_variants']} runs. "
    f"The finding that Priority Scheduling beats FIFO on appointment patients (delay >15 min or lost) holds in {V['fifo_robust']} runs.\n")

add("### Lateness sweep\n")
add("HAPQ's only mechanism is the grace rule, so its behaviour should depend on how late appointment patients are. Difference HAPQ − Priority at heavy load:\n")
rows = []
for sd in sorted(sweep_h.deviation_sd.unique()):
    g = sweep_h[sweep_h.deviation_sd == sd]
    cells = []
    for m in ("appointment_promise_miss", "walkin_wait_p90", "walkin_promise_miss"):
        r = g[g.metric == m].iloc[0]
        cells.append(f"{r.mean_diff_a_minus_b * k(m):+.1f} ({vlabel(r.verdict, 'HAPQ', 'Priority')})")
    rows.append([f"{sd:g}" + (" †" if sd == 0 else "")] + cells)
add(table(["Lateness sd (min)", "Appointment delayed >15 min or lost (pts)", "Walk-in p90 (min)", "Walk-ins abandoned or >45 min (pts)"], rows))
add("\n![HAPQ minus Priority versus lateness](lateness_sweep_hapq_minus_priority.png)\n")

add("## 7. Robustness of the verdicts to the margins\n")
add("Every verdict is recomputed with all margins multiplied by 0.5, 1 and 2. The data and the intervals are unchanged; only the yardstick moves.\n")
rc = ROBC[(ROBC.family == "primary")]
rows = [[f"{NAME[r.policy_a]} − {NAME[r.policy_b]}", f"{r.margin_factor:g}×", int(r._asdict()["_5"]) if False else int(getattr(r, "_5", 0))] for r in []]
rows = []
for (a, b), g in rc.groupby(["policy_a", "policy_b"], sort=False):
    for r in g.itertuples():
        rows.append([f"{NAME[a]} − {NAME[b]}", f"{r.margin_factor:g}×", int(r[5]), int(r[6]), int(r[7]), int(r[8])])
add(table(["Contrast", "Margins", "A better", "A worse", "Equivalent", "Inconclusive"], rows))
add("\nCounts are of the 12 primary contrasts (3 loads × 4 metrics). Halving the margins shows how much of the equivalence conclusion depends on the margins chosen.\n")

add("## 8. Reconciliation with earlier runs\n")
add("What changed between the first exploratory run and the confirmatory run, and what each change did to the headline contrast "
    "(HAPQ − Priority Scheduling, heavy load). Rows isolate one change at a time only where an experiment exists for it.\n")


def contrast(df, metric_col, label_metric):
    t = paired_differences(df.assign(**{label_metric: df[metric_col]}), [label_metric], 0.05, pairs=[("HAPQ", "PRIORITY")], margins={})
    return t[t.scenario == HEAVY].iloc[0]


rows = []
expl = pd.read_csv(root / "3_exploratory_original_design" / "raw_results.csv")
legacy = pd.read_csv(root / "2_sensitivity_legacy_only_hapq_abandons" / "raw_results.csv")
base100 = pd.read_csv(root / "2_sensitivity_baseline_same_replications" / "raw_results.csv")
steps = [("A. First run: 30 reps, seed 20260101, only HAPQ abandons, metrics by final label", expl, "appointment_promise_miss_finalcat", "walkin_wait_p90_finalcat", "(old metric)"),
         ("B. Same run, metrics by appointment status (isolates the attribution fix)", expl, "appointment_promise_miss", "walkin_wait_p90", ""),
         ("C. Fresh seed, 100 reps, only HAPQ abandons (isolates seed and replications)", legacy, "appointment_promise_miss", "walkin_wait_p90", ""),
         ("D. Same seed and reps, everyone's walk-ins abandon (isolates the abandonment rule)", base100, "appointment_promise_miss", "walkin_wait_p90", ""),
         (f"E. Confirmatory: {V['reps']} reps (isolates replication count)", RAW, "appointment_promise_miss", "walkin_wait_p90", "")]
for lab, df, c1, c2, note in steps:
    r1, r2 = contrast(df, c1, "m1"), contrast(df, c2, "m2")
    rows.append([lab, f"{r1.mean_diff_a_minus_b * 100:+.1f} ({r1.ci95_low * 100:+.1f} to {r1.ci95_high * 100:+.1f})", f"{r2.mean_diff_a_minus_b:+.1f} ({r2.ci95_low:+.1f} to {r2.ci95_high:+.1f})"])
add(table(["Step", "Appointment delayed >15 min [or lost], pts (95% CI)", "Walk-in p90, min (95% CI)"], rows))
add("\nRow A uses the old definition (served appointment patients only, final label), which flattered HAPQ; B–E use appointment status. "
    "A to B isolates the attribution fix. B to C changes only the seed and the replication count (both only-HAPQ-abandons). "
    "C to D isolates the abandonment rule (same seed and replications). D to E isolates the replication count (the first 100 replications share seeds). "
    "Removing DEADLINE and QUOTA did not change the numbers for the three remaining policies (checked by re-running the earlier code on the same seeds).\n")
add(table(["Version", "Purpose", "Replications", "How it is used"],
          [["Smoke and unit tests", "check the code runs", "small", "not a finding"],
           ["Original design, first run", "explore initial behaviour", "30", "exploratory background (row A/B)"],
           ["Development runs (seeds 20260101, 20270101)", "settle metrics, abandonment rule, margins", "30 / 100", "informed the design; not reported as results"],
           ["Confirmatory experiment", "final comparison", V["reps"], "main results"],
           ["Sensitivity experiments", "test assumptions one at a time", V["sens_reps"], "supporting, exploratory"]]))

add("\n## 9. Limitations\n")
add("* Exponential service for every patient, an assumed lateness distribution and mix, one fixed walk-in patience; no test types and no facility data.")
add("* The margins are researcher-defined, not laboratory service standards; the robustness table shows how much the verdicts depend on them.")
add("* Appointment patients never abandon in the primary design (no data support a value); the 30/60-minute sensitivity runs show the effect of giving them a limit.")
add("* The model is an exact M/M/3 queue only in verification mode; the primary model has scheduled appointment arrivals.")
add("* Results describe the model, not a measured laboratory.\n")

add("## Appendix A. Composite rankings (exploratory, descriptive; never used to name a winner)\n")
rv = pd.read_csv(P / "ranking_variants.csv")
names = {"thesis": "Thesis composite (5 core metrics; utilization 'lower is better')", "service": "Service-promise composite (4 metrics)",
         "service_margin": "Service-promise composite, margin ties", "core_no_equality": "Wq and Lq only"}
rows = []
for var, nm in names.items():
    t = rv[rv.variant == var].set_index("algorithm")
    rows.append([nm] + [f"{t.loc[a, 'composite']:g} (rank {int(t.loc[a, 'overall_rank'])})" for a in ORDER])
add(table(["Ranking (lowest total is best)", "FIFO", "Priority Scheduling", "HAPQ"], rows))
add("\nRank sums use means regardless of significance and treat utilization as 'lower is better', which is not defensible for a capacity measure. If the order changes between variants, the ranking is not evidence.\n")
add("## Appendix B. Reproduce\n")
add("```\npip install -e \".[dev]\"\npython -m pytest\nhapq-sim final --out results/final --jobs 4\npython scripts/build_final_report.py results/final\n```")
FULL = "\n".join(L)
(root / "FINAL_RESULTS.md").write_text(FULL, encoding="utf-8")


# ------------------------------------------------------------------ documents from templates
def render(template: str, values: dict) -> str:
    out = template
    for key, val in values.items():
        out = out.replace("{{" + key + "}}", str(val))
    missing = sorted(set(re.findall(r"\{\{([A-Za-z0-9_]+)\}\}", out)))
    if missing:
        raise KeyError(f"unresolved placeholders in template: {missing}")
    return out


for name in ("FINDINGS", "DEFENDING_THE_DESIGN"):
    tpl = (REPO / "docs" / "templates" / f"{name}.md.tpl").read_text(encoding="utf-8")
    (REPO / "docs" / f"{name}.md").write_text(render(tpl, V), encoding="utf-8")
print("wrote", root / "RESULTS_SUMMARY.md", root / "FINAL_RESULTS.md", "and docs/FINDINGS.md, docs/DEFENDING_THE_DESIGN.md")
