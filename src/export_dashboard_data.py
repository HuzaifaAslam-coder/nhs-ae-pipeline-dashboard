"""Day 4: write small CSV files for the dashboard, so the app runs without the 100 MB database.

Run from the project folder, after the pipeline (download, ingest, clean, compare_published) has run:
    py src/export_dashboard_data.py

Writes dashboard_data/
    england_published.csv   month, pct_all, pct_t1       NHS England published England series (percent)
    trust_monthly.csv       one row per organisation and month, with the suspect_zero_4h flag
    published_compare.csv   provider files against the published series (output of compare_published.py)
    meta.json               build date, first and last month, row counts
"""
import json
import sqlite3
from datetime import date
from pathlib import Path

import pandas as pd

from series import DB_PATH, XLS, load_series

OUT = Path("dashboard_data")


def main():
    if not Path(DB_PATH).exists():
        raise SystemExit(f"{DB_PATH} not found. Run the pipeline first (see section 11 of the project log).")
    OUT.mkdir(exist_ok=True)

    # 1. published England series
    s_all, _ = load_series("england", "all", start="2019-04", xls=XLS)
    s_t1, _ = load_series("england", "t1", start="2019-04", xls=XLS)
    eng = pd.DataFrame({"pct_all": s_all, "pct_t1": s_t1}).round(3)
    eng.index.name = "month"
    eng.to_csv(OUT / "england_published.csv")

    con = sqlite3.connect(DB_PATH)

    # 2. organisation-level monthly figures (England total rows are not included)
    t = pd.read_sql("""
        SELECT month_start AS month, org_code, org_name, parent_org, att_total, att_t1,
               pct_within_4h, pct_within_4h_t1, suspect_zero_4h
        FROM ae_monthly WHERE is_total = 0 AND org_code IS NOT NULL AND org_code NOT IN ('', '-')
        ORDER BY org_code, month_start""", con)
    t["pct_within_4h"] = t["pct_within_4h"].round(3)
    t["pct_within_4h_t1"] = t["pct_within_4h_t1"].round(3)
    t.to_csv(OUT / "trust_monthly.csv", index=False)

    # 3. reconciliation with the published series
    try:
        cmp_ = pd.read_sql("SELECT * FROM published_compare ORDER BY month_start", con)
        cmp_.round(3).to_csv(OUT / "published_compare.csv", index=False)
        n_cmp = len(cmp_)
    except Exception:
        n_cmp = 0
        print("published_compare table not found: run py src/compare_published.py first.")

    meta = {"built": date.today().isoformat(), "first_month": str(eng.index.min().date()),
            "last_month": str(eng.index.max().date()), "england_rows": len(eng),
            "trust_rows": len(t), "organisations": int(t["org_code"].nunique()), "compare_rows": n_cmp}
    (OUT / "meta.json").write_text(json.dumps(meta, indent=2))

    sizes = {p.name: round(p.stat().st_size / 1024) for p in OUT.iterdir()}
    print("Wrote", OUT)
    for k, v in sizes.items():
        print(f"  {k:26s} {v:6d} KB")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
