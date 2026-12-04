"""Day 2: compare our monthly figures with NHS England's own published England time series.

Reads  : data/raw_xls/england_monthly_time_series.xls (sheets Activity and Performance) and ae_monthly in data/ae.db
Writes : table published_compare (one row per month) and prints a summary by year.
Question answered: does the national 4-hour % match NHS England better with or without the 15 field-test trusts?
Usage  : py src/compare_published.py            (optional: a different path to the XLS as first argument)
"""
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

DB_PATH = Path("data/ae.db")
XLS = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/raw_xls/england_monthly_time_series.xls")

ACT = ["period", "pub_att_t1", "pub_att_t2", "pub_att_t3", "pub_att_total"]
PERF = ["period", "pub_u4_t1", "pub_u4_t2", "pub_u4_t3", "pub_u4_total", "pub_o4_t1", "pub_o4_t2", "pub_o4_t3",
        "pub_o4_total", "pub_pct_all", "pub_pct_t1", "pub_pct_t2", "pub_pct_t3"]


def read_sheet(xl, sheet, names):
    raw = xl.parse(sheet, header=None)
    out = raw.iloc[:, 1:1 + len(names)].copy()
    out.columns = names
    # keep only real date cells; text such as titles and "Period" headers become NaT
    out["month_start"] = pd.to_datetime(out["period"].map(lambda v: v if isinstance(v, (datetime, pd.Timestamp)) else pd.NaT))
    out = out[out["month_start"].notna()].copy()          # drops title, header and note rows
    out["month_start"] = out["month_start"].dt.strftime("%Y-%m-01")
    for c in names[1:]:
        out[c] = pd.to_numeric(out[c], errors="coerce")
    return out.drop(columns="period").drop_duplicates("month_start")


def main():
    xl = pd.ExcelFile(XLS)
    pub = read_sheet(xl, "Activity", ACT).merge(read_sheet(xl, "Performance", PERF), on="month_start")
    for c in ["pub_pct_all", "pub_pct_t1", "pub_pct_t2", "pub_pct_t3"]:
        pub[c] = pub[c] * 100                              # published as a fraction

    con = sqlite3.connect(DB_PATH)
    ours = pd.read_sql("""
        SELECT month_start, SUM(att_t1) our_att_t1, SUM(att_t2) our_att_t2, SUM(att_other) our_att_t3,
               SUM(att_total) our_att_total,
               100.0*(1-SUM(over4_total)*1.0/NULLIF(SUM(att_total),0)) our_pct_all,
               100.0*(1-SUM(over4_t1)*1.0/NULLIF(SUM(att_t1),0)) our_pct_t1
        FROM ae_monthly WHERE is_total=0 GROUP BY month_start""", con)
    cmp_ = pd.read_sql("""
        SELECT month_start,
               100.0*(1-SUM(over4_total)*1.0/NULLIF(SUM(att_total),0)) cmp_pct_all,
               100.0*(1-SUM(over4_t1)*1.0/NULLIF(SUM(att_t1),0)) cmp_pct_t1
        FROM ae_monthly WHERE is_total=0 AND suspect_zero_4h=0 GROUP BY month_start""", con)

    d = ours.merge(cmp_, on="month_start").merge(pub, on="month_start", how="left")
    for t in ["t1", "t2", "t3", "total"]:
        d[f"gap_att_{t}_pct"] = 100 * (d[f"our_att_{t}"] / d[f"pub_att_{t}"] - 1)
    d["err_all_raw"] = d["our_pct_all"] - d["pub_pct_all"]            # percentage points
    d["err_all_cmp"] = d["cmp_pct_all"] - d["pub_pct_all"]
    d["err_t1_raw"] = d["our_pct_t1"] - d["pub_pct_t1"]
    d["err_t1_cmp"] = d["cmp_pct_t1"] - d["pub_pct_t1"]
    d.to_sql("published_compare", con, if_exists="replace", index=False)

    d["year"] = d["month_start"].str[:4]
    pd.set_option("display.width", 200)
    print(f"Months compared: {int(d['pub_pct_all'].notna().sum())} of {len(d)}\n")
    print("By year - attendance gap vs published (%, ours minus published) and 4-hour % error (percentage points):")
    g = d.groupby("year").agg(
        att_t1_gap=("gap_att_t1_pct", "mean"), att_t2_gap=("gap_att_t2_pct", "mean"),
        att_t3_gap=("gap_att_t3_pct", "mean"),
        all_err_raw=("err_all_raw", lambda s: s.abs().mean()), all_err_cmp=("err_all_cmp", lambda s: s.abs().mean()),
        t1_err_raw=("err_t1_raw", lambda s: s.abs().mean()), t1_err_cmp=("err_t1_cmp", lambda s: s.abs().mean()))
    print(g.round(2).to_string())
    print("\nSelected months:")
    keep = d[d["month_start"].isin(["2019-04-01", "2020-04-01", "2023-01-01", "2024-01-01", d["month_start"].max()])]
    print(keep[["month_start", "pub_pct_all", "our_pct_all", "cmp_pct_all", "pub_pct_t1", "our_pct_t1", "cmp_pct_t1",
                "gap_att_total_pct"]].round(2).to_string(index=False))
    con.close()


if __name__ == "__main__":
    main()
