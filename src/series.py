"""Load a monthly four-hour performance series for the Day 3 scripts.

Sources
  england : NHS England's published England time series (data/raw_xls/england_monthly_time_series.xls)
  trust   : one organisation from our cleaned table ae_monthly (rows flagged suspect_zero_4h are left out)

Kinds
  all : all A&E types     t1 : Type 1 departments only

Find an organisation code:   py src/series.py find "northern care"
"""
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

DB_PATH = Path("data/ae.db")
XLS = Path("data/raw_xls/england_monthly_time_series.xls")


def load_series(source="england", kind="all", org=None, start="2019-04", end=None, xls=XLS, db=DB_PATH):
    """Return (series, label). The series is indexed by month start, in percent (0 to 100)."""
    if source == "england":
        raw = pd.ExcelFile(xls).parse("Performance", header=None)
        col = {"all": 10, "t1": 11}[kind]                      # column positions in the Performance sheet
        d = raw[[1, col]].copy()
        d.columns = ["period", "value"]
        d = d[d["period"].map(lambda v: isinstance(v, (datetime, pd.Timestamp)))]
        s = pd.Series(pd.to_numeric(d["value"], errors="coerce").values * 100,
                      index=pd.to_datetime(d["period"].values)).sort_index()
        s = s[~s.index.duplicated()]
        label = "England, " + ("all A&E types" if kind == "all" else "Type 1 departments") + " (NHS England published series)"
    elif source == "trust":
        if not org:
            raise SystemExit("--org is required for --source trust (find the code with: py src/series.py find \"name\")")
        col = {"all": "pct_within_4h", "t1": "pct_within_4h_t1"}[kind]
        con = sqlite3.connect(db)
        d = pd.read_sql(f"SELECT month_start, org_name, {col} AS value FROM ae_monthly "
                        "WHERE org_code = ? AND is_total = 0 AND suspect_zero_4h = 0 ORDER BY month_start", con, params=(org,))
        con.close()
        if d.empty:
            raise SystemExit(f"No rows for organisation code {org}")
        s = pd.Series(d["value"].values, index=pd.to_datetime(d["month_start"]))
        label = f"{d['org_name'].iloc[-1].title().replace('Nhs','NHS')} ({org}), " + ("all A&E types" if kind == "all" else "Type 1 departments")
    else:
        raise SystemExit("source must be england or trust")

    s = s[s.index >= pd.Timestamp(start + "-01")]
    if end:
        s = s[s.index <= pd.Timestamp(end + "-01")]
    s = s.dropna()
    s.index.name = "month"
    full = pd.date_range(s.index.min(), s.index.max(), freq="MS")
    missing = full.difference(s.index)
    if len(missing):
        print("WARNING: months with no value:", ", ".join(m.strftime("%Y-%m") for m in missing))
    return s.asfreq("MS"), label


def find_org(text, db=DB_PATH):
    con = sqlite3.connect(db)
    d = pd.read_sql("SELECT org_code, org_name, MIN(month_start) first_month, MAX(month_start) last_month, COUNT(*) months "
                    "FROM ae_monthly WHERE is_total = 0 AND UPPER(org_name) LIKE ? GROUP BY org_code, org_name ORDER BY org_name",
                    con, params=("%" + text.upper() + "%",))
    con.close()
    print(d.to_string(index=False) if len(d) else "No organisation names match.")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "find":
        find_org(" ".join(sys.argv[2:]))
    else:
        print(__doc__)
