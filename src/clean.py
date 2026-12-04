"""Day 2: build one clean table (ae_monthly), data-quality checks (dq_checks) and SQL views from the raw_ tables.

Reads  : data/ae.db  (tables raw_files and raw_ae_YYYY_MM, made by ingest.py)
Writes : ae_monthly, dq_checks, v_national_monthly, v_type1_monthly, v_provider_monthly
Raw tables are never changed. Safe to re-run: the clean tables are rebuilt each time.
"""
import re
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

DB_PATH = Path("data/ae.db")

# raw column name (lower case, single spaces) -> clean name
COLMAP = {
    "period": "period", "org code": "org_code", "parent org": "parent_org", "org name": "org_name",
    "a&e attendances type 1": "att_t1",
    "a&e attendances type 2": "att_t2",
    "a&e attendances other a&e department": "att_other",
    "a&e attendances booked appointments type 1": "att_booked_t1",
    "a&e attendances booked appointments type 2": "att_booked_t2",
    "a&e attendances booked appointments other department": "att_booked_other",
    "attendances over 4hrs type 1": "over4_t1",
    "attendances over 4hrs type 2": "over4_t2",
    "attendances over 4hrs other department": "over4_other",
    "attendances over 4hrs other a&e department": "over4_other",
    "attendances over 4hrs booked appointments type 1": "over4_booked_t1",
    "attendances over 4hrs booked appointments type 2": "over4_booked_t2",
    "attendances over 4hrs booked appointments other department": "over4_booked_other",
    "patients who have waited 4-12 hs from dta to admission": "dta_4_12h",
    "patients who have waited 12+ hrs from dta to admission": "dta_12h_plus",
    "emergency admissions via a&e - type 1": "adm_t1",
    "emergency admissions via a&e - type 2": "adm_t2",
    "emergency admissions via a&e - other a&e department": "adm_other",
    "other emergency admissions": "adm_other_emerg",
}
TEXT_COLS = ["period", "org_code", "parent_org", "org_name"]
NUM_COLS = [v for v in COLMAP.values() if v not in TEXT_COLS]
CHECKS = []


def norm(name):
    k = re.sub(r"\s+", " ", str(name).strip().lower())
    return re.sub(r"^number of ", "", k)


def check(file, name, n, detail=""):
    CHECKS.append({"file_name": file, "check_name": name, "n": int(n), "detail": detail})


def to_num(series):
    s = series.astype("string").str.replace(",", "", regex=False).str.strip()
    s = s.where(~s.isin(["", "-", "*", "NULL", "null"]))
    num = pd.to_numeric(s, errors="coerce").astype("float64")
    return num, int((s.notna() & num.isna()).sum())


def clean_file(con, file_name, table):
    raw = pd.read_sql(f'SELECT * FROM "{table}"', con)
    m = re.search(r"(\d{4})_(\d{2})", file_name)
    month_start = f"{m.group(1)}-{m.group(2)}-01" if m else None

    ren, unmapped = {}, []
    for c in raw.columns:
        k = norm(c)
        if k in COLMAP:
            ren[c] = COLMAP[k]
        else:
            blank = raw[c].astype("string").str.strip().fillna("").eq("").all()
            if not blank:
                unmapped.append(str(c))
    if unmapped:
        check(file_name, "unmapped_columns", len(unmapped), "; ".join(unmapped))
    df = raw[list(ren)].rename(columns=ren)
    for c in TEXT_COLS + NUM_COLS:
        if c not in df.columns:
            df[c] = pd.NA
    missing = [c for c in ["att_t1", "att_t2", "att_other", "over4_t1", "over4_t2", "over4_other"] if raw.shape[0] and c not in ren.values()]
    if missing:
        check(file_name, "core_columns_missing", len(missing), ", ".join(missing))

    for c in TEXT_COLS:
        df[c] = df[c].astype("string").str.strip()
    df["org_code"] = df["org_code"].fillna("")
    bad_total = 0
    for c in NUM_COLS:
        df[c], bad = to_num(df[c])
        bad_total += bad
    if bad_total:
        check(file_name, "non_numeric_values", bad_total)

    # month from the Period column, cross-checked against the file name
    pm = df["period"].dropna().astype(str).str.extract(r"(?i)MSitAE-([A-Z]+)-(\d{4})")
    if not pm.dropna().empty:
        mon = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST",
               "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"]
        a, y = pm.dropna().iloc[0]
        if a.upper() in mon:
            p_month = f"{y}-{mon.index(a.upper()) + 1:02d}-01"
            if month_start and p_month != month_start:
                check(file_name, "period_vs_filename_mismatch", 1, f"{p_month} vs {month_start}")
            month_start = month_start or p_month
    df["month_start"] = month_start
    df["source_file"] = file_name

    name_up = df["org_name"].fillna("").str.upper()
    df["is_total"] = ((df["org_code"].isin(["", "-"])) | name_up.str.match(r"^(ENGLAND|TOTAL)\b")).astype(int)

    def rowsum(cols):
        return df[cols].sum(axis=1, min_count=1)

    # Booked-appointment columns are NOT added in: they are treated as already inside the type totals.
    # This is an assumption to verify against the published England time series (see README).
    df["att_total"] = rowsum(["att_t1", "att_t2", "att_other"])
    df["over4_total"] = rowsum(["over4_t1", "over4_t2", "over4_other"])
    df["pct_within_4h"] = np.where(df["att_total"] > 0, 100 * (1 - df["over4_total"] / df["att_total"]), np.nan)
    df["pct_within_4h_t1"] = np.where(df["att_t1"] > 0, 100 * (1 - df["over4_t1"] / df["att_t1"]), np.nan)
    df["is_type1_provider"] = (df["att_t1"].fillna(0) > 0).astype(int)
    # A big Type 1 department with zero 4-hour breaches is not credible. In 2019-2023 this is the 14 trusts that
    # field-tested new UEC standards and stopped reporting 4-hour performance (recorded as 0). Flag, do not delete.
    df["suspect_zero_4h"] = ((df["att_t1"] >= 1000) & (df["over4_t1"] == 0) & (df["is_total"] == 0)).astype(int)

    # per-file quality checks (provider rows only)
    prov = df[df["is_total"] == 0]
    tot = df[df["is_total"] == 1]
    if len(tot) == 1:
        for col in ["att_total", "over4_total"]:
            p_sum, t_val = prov[col].sum(), tot[col].iloc[0]
            if pd.notna(t_val) and t_val:
                diff = 100 * (p_sum - t_val) / t_val
                if abs(diff) > 0.5:
                    check(file_name, "provider_sum_vs_england_total_" + col, 1, f"providers {p_sum:.0f} vs England row {t_val:.0f} ({diff:+.2f}%)")
    check(file_name, "rows", len(df), f"{len(prov)} provider rows, {int(df['is_total'].sum())} total rows")
    dups = prov.duplicated(subset=["month_start", "org_code"]).sum()
    check(file_name, "duplicate_org_rows", dups)
    neg = int((prov[NUM_COLS] < 0).any(axis=1).sum())
    check(file_name, "rows_with_negative_values", neg)
    check(file_name, "over4_exceeds_attendances", int((prov["over4_total"] > prov["att_total"]).sum()))
    check(file_name, "type1_over4_exceeds_type1", int((prov["over4_t1"] > prov["att_t1"]).sum()))
    check(file_name, "suspect_zero_4h_rows", int(prov["suspect_zero_4h"].sum()), "Type 1 >=1000 attendances, 0 over 4h")
    return df


def main():
    con = sqlite3.connect(DB_PATH)
    files = pd.read_sql("SELECT file_name, table_name FROM raw_files ORDER BY file_name", con)
    frames = [clean_file(con, r.file_name, r.table_name) for r in files.itertuples()]
    ae = pd.concat(frames, ignore_index=True)
    ae.to_sql("ae_monthly", con, if_exists="replace", index=False)
    con.execute("CREATE INDEX IF NOT EXISTS ix_ae_month_org ON ae_monthly(month_start, org_code)")

    months = sorted(ae["month_start"].dropna().unique())
    full = pd.period_range(months[0][:7], months[-1][:7], freq="M").strftime("%Y-%m-01")
    gaps = [m for m in full if m not in months]
    check("ALL", "missing_months", len(gaps), ", ".join(g[:7] for g in gaps))
    dq = pd.DataFrame(CHECKS)
    dq.to_sql("dq_checks", con, if_exists="replace", index=False)

    con.executescript("""
    DROP VIEW IF EXISTS v_national_monthly;
    CREATE VIEW v_national_monthly AS
    SELECT month_start, COUNT(*) AS n_orgs,
           SUM(att_total) AS att_total, SUM(over4_total) AS over4_total,
           100.0 * (1 - SUM(over4_total) * 1.0 / NULLIF(SUM(att_total), 0)) AS pct_within_4h,
           SUM(dta_12h_plus) AS dta_12h_plus
    FROM ae_monthly WHERE is_total = 0 GROUP BY month_start;

    DROP VIEW IF EXISTS v_type1_monthly;
    CREATE VIEW v_type1_monthly AS
    SELECT month_start, COUNT(*) AS n_type1_providers,
           SUM(att_t1) AS att_t1, SUM(over4_t1) AS over4_t1,
           100.0 * (1 - SUM(over4_t1) * 1.0 / NULLIF(SUM(att_t1), 0)) AS pct_within_4h_t1
    FROM ae_monthly WHERE is_total = 0 AND is_type1_provider = 1 GROUP BY month_start;

    DROP VIEW IF EXISTS v_national_comparable;
    CREATE VIEW v_national_comparable AS
    SELECT month_start, COUNT(*) AS n_orgs,
           SUM(att_total) AS att_total, SUM(over4_total) AS over4_total,
           100.0 * (1 - SUM(over4_total) * 1.0 / NULLIF(SUM(att_total), 0)) AS pct_within_4h
    FROM ae_monthly WHERE is_total = 0 AND suspect_zero_4h = 0 GROUP BY month_start;

    DROP VIEW IF EXISTS v_type1_comparable;
    CREATE VIEW v_type1_comparable AS
    SELECT month_start, COUNT(*) AS n_type1_providers,
           SUM(att_t1) AS att_t1, SUM(over4_t1) AS over4_t1,
           100.0 * (1 - SUM(over4_t1) * 1.0 / NULLIF(SUM(att_t1), 0)) AS pct_within_4h_t1
    FROM ae_monthly WHERE is_total = 0 AND is_type1_provider = 1 AND suspect_zero_4h = 0 GROUP BY month_start;

    DROP VIEW IF EXISTS v_provider_monthly;
    CREATE VIEW v_provider_monthly AS
    SELECT month_start, org_code, org_name, parent_org, att_total, over4_total, pct_within_4h,
           att_t1, over4_t1, pct_within_4h_t1
    FROM ae_monthly WHERE is_total = 0;
    """)
    con.commit()

    print(f"Files cleaned : {len(files)}")
    print(f"Rows in ae_monthly : {len(ae)} ({int(ae['is_total'].sum())} total rows)")
    print(f"Months        : {months[0][:7]} to {months[-1][:7]} ({len(months)} present, {len(gaps)} missing)")
    if gaps:
        print("MISSING MONTHS:", ", ".join(g[:7] for g in gaps))
    sus = ae[ae["suspect_zero_4h"] == 1]
    print(f"Suspect zero-4h rows : {len(sus)} ({sus['org_code'].nunique()} orgs, {sus['month_start'].min()} to {sus['month_start'].max()})" if len(sus) else "Suspect zero-4h rows : none")
    problems = dq[(~dq["check_name"].isin(["rows", "missing_months", "suspect_zero_4h_rows"])) & (dq["n"] > 0)]
    print("\nData-quality issues (non-zero):")
    print(problems.to_string(index=False) if len(problems) else "  none")
    print("\nNational % within 4 hours (all A&E types), sample:")
    nat = pd.read_sql("SELECT a.month_start, a.n_orgs, a.att_total, ROUND(a.pct_within_4h,1) pct_all, ROUND(b.pct_within_4h,1) pct_comparable FROM v_national_monthly a JOIN v_national_comparable b USING(month_start) ORDER BY a.month_start", con)
    print(nat.iloc[[0, len(nat) // 2, -1]].to_string(index=False))
    con.close()


if __name__ == "__main__":
    main()
