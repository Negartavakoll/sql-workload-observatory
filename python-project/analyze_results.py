"""LEGACY / DIAGNOSTIC MODULE - not part of the active experiment path.

Kept for reference only. See README.md section 10. The active entry point is
run_experiment.py. Configuration is read from environment variables, so this
module no longer contains hardcoded credentials.
"""

import pandas as pd

filename = "results/workload_20261127_184326.csv"

df = pd.read_csv(filename)

summary = (
    df.groupby(["Workload", "Concurrency"])
    .agg(
        TotalRequests=("Status", "count"),
        Successful=("Status", lambda x: (x == "Success").sum()),
        Failed=("Status", lambda x: (x == "Failed").sum()),
        AverageMs=("ResponseTimeMs", "mean"),
        MinMs=("ResponseTimeMs", "min"),
        MaxMs=("ResponseTimeMs", "max"),
        P95Ms=("ResponseTimeMs", lambda x: x.quantile(0.95))
    )
    .round(2)
    .reset_index()
)

print(summary.to_string(index=False))

summary.to_csv(
    "results/workload_summary.csv",
    index=False,
    encoding="utf-8-sig"
)

print("\nSummary saved to results/workload_summary.csv")
