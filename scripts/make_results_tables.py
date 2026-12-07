"""Render markdown tables from a results directory (used to build docs/FINDINGS.md)."""
import sys
import pandas as pd

def table(out_dir: str) -> str:
    df = pd.read_csv(f"{out_dir}/raw_results.csv")
    cols = {"avg_wait": "Wq (min)", "max_wait": "Max wait (min)", "avg_queue_len": "Lq",
            "utilization": "Util.", "jfi": "JFI", "walkin_abandonment_rate": "Renege rate"}
    g = df.groupby(["scenario", "algorithm"])[list(cols)].mean().reset_index()
    lines = ["| Scenario | Algorithm | " + " | ".join(cols.values()) + " |",
             "|---|---|" + "---:|" * len(cols)]
    for _, r in g.iterrows():
        vals = " | ".join(f"{r[c]:.3f}" for c in cols)
        lines.append(f"| {r['scenario']} | {r['algorithm']} | {vals} |")
    return "\n".join(lines)

def composite(out_dir: str) -> str:
    c = pd.read_csv(f"{out_dir}/ranking_composite.csv")
    lines = ["| Algorithm | " + " | ".join(c.columns[1:-2]) + " | Composite | Overall rank |",
             "|---|" + "---:|" * (len(c.columns) - 1)]
    for _, r in c.iterrows():
        cells = " | ".join(f"{r[k]:g}" for k in c.columns[1:-1])
        lines.append(f"| {r['algorithm']} | {cells} | {int(r['overall_rank'])} |")
    return "\n".join(lines)

if __name__ == "__main__":
    kind, path = sys.argv[1], sys.argv[2]
    print(table(path) if kind == "means" else composite(path))
