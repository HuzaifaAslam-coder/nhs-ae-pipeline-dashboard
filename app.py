"""Dashboard: NHS England A&E four-hour performance, with SPC charts, a forecast check and data-quality findings.

Run from the project folder:
    py src/export_dashboard_data.py        (once, after the pipeline has run)
    py -m streamlit run app.py
"""
import io
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import altair as alt
import streamlit as st
from scipy.stats import norm

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
import spc  # noqa: E402  (the same SPC code the scripts use)

DATA = ROOT / "dashboard_data"
FIG = ROOT / "docs" / "figures"
TARGET = 82.0                       # planning framework target for every trust by March 2027 (to be checked against the source)
LICENCE_NOTE = ("Source: NHS England, A&E Attendances and Emergency Admissions statistics. "
    "Contains public sector information licensed under the Open Government Licence v3.0. "
    "Independent project; not an official NHS England product and not endorsed by NHS England.")

st.set_page_config(page_title="NHS A&E four-hour performance", layout="wide")


# ---------- loading ----------
@st.cache_data
def load_england():
    d = pd.read_csv(DATA / "england_published.csv", parse_dates=["month"]).set_index("month")
    return d.asfreq("MS")


@st.cache_data
def load_trusts():
    return pd.read_csv(DATA / "trust_monthly.csv", parse_dates=["month"])


@st.cache_data
def load_compare():
    p = DATA / "published_compare.csv"
    if not p.exists():
        return None
    d = pd.read_csv(p, parse_dates=["month_start"])
    return d.set_index("month_start")


@st.cache_data
def load_meta():
    p = DATA / "meta.json"
    return json.loads(p.read_text()) if p.exists() else {}


SMALL_WORDS = {"And", "Of", "The", "For", "In", "At", "To", "On"}


def nice_name(name):
    """Organisation names are stored in capitals: make them read normally (NHS, Children's, and, of)."""
    t = re.sub(r"'S\b", "'s", str(name).title().replace("Nhs", "NHS"))
    return " ".join(w.lower() if i > 0 and w in SMALL_WORDS else w for i, w in enumerate(t.split(" ")))


def line_chart(df, labels, ylabel):
    """Two-line chart with a zero line, drawn with matplotlib so the axis always covers all the data."""
    fig, ax = plt.subplots(figsize=(10, 3.6), dpi=120)
    for col, lab, colour in zip(df.columns, labels, [spc.BLUE, spc.ORANGE]):
        ax.plot(df.index, df[col], color=colour, linewidth=2, label=lab)
    ax.axhline(0, color=spc.MUTED, linewidth=0.8)
    ax.grid(axis="y", color=spc.GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.set_ylabel(ylabel)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), frameon=False, ncol=len(labels), fontsize=9)
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)


def spc_chart(series, title, phases):
    """Return the analysed table and a PNG made by the same code as src/spc.py."""
    d = spc.analyse(series, phases)
    buf = io.BytesIO()
    spc.draw(d, title, buf)
    return d, buf.getvalue()


def phase_summary(d):
    rows = []
    for ph, g in d.groupby("phase"):
        sig = g[g["signal"] & ~g["in_baseline"]]
        rows.append({
            "Phase": ph,
            "Baseline": f"{g[g['in_baseline']].index.min():%b %Y} to {g[g['in_baseline']].index.max():%b %Y}",
            "Mean %": round(g["mean"].iloc[0], 1),
            "Lower limit %": round(g["lpl"].iloc[0], 1),
            "Upper limit %": round(g["upl"].iloc[0], 1),
            "Months after baseline": int((~g["in_baseline"]).sum()),
            "Outside limits": int(g.loc[~g["in_baseline"], "outside"].sum()),
            "Signals above mean": int((sig["side"] == "above").sum()),
            "Signals below mean": int((sig["side"] == "below").sum()),
        })
    return pd.DataFrame(rows)


def months_between(index, lo, hi):
    return [m.strftime("%Y-%m") for m in index if lo <= m.strftime("%Y-%m") <= hi]


# ---------- pages ----------
def page_national():
    st.header("England: four-hour performance")
    st.caption("NHS England's published England series. XmR chart: mean and natural process limits from a baseline period.")
    kind = st.radio("Departments", ["All A&E types", "Type 1 only"], horizontal=True)
    kind_label = "all A&E types" if kind.startswith("All") else "Type 1 departments"
    s = load_england()["pct_all" if kind.startswith("All") else "pct_t1"].dropna()

    with st.expander("Baselines (the analyst's choice, change them to see what happens)"):
        c1, c2 = st.columns(2)
        opts1 = months_between(s.index, "2019-09", "2020-02")
        opts2 = months_between(s.index, "2023-12", "2024-06")
        b1 = c1.selectbox("Baseline 1 starts April 2019 and ends", opts1, index=len(opts1) - 1)
        b2 = c2.selectbox("Baseline 2 starts April 2023 and ends", opts2, index=min(3, len(opts2) - 1))
    phases = [(pd.Timestamp("2019-04-01"), pd.Timestamp(b1 + "-01")), (pd.Timestamp("2023-04-01"), pd.Timestamp(b2 + "-01"))]
    d, png = spc_chart(s, f"England, {kind_label} (NHS England published series): XmR chart", phases)

    last = s.iloc[-1]
    m1, m2, m3 = st.columns(3)
    m1.metric(f"Latest month ({s.index[-1]:%B %Y})", f"{last:.1f}%")
    m2.metric("Points below the 82% target", f"{TARGET - last:.1f}")
    m3.metric("Latest month signal", "Yes" if bool(d['signal'].iloc[-1]) else "No")
    st.image(png, width="stretch")
    st.subheader("Phase summary")
    st.dataframe(phase_summary(d), hide_index=True, width="stretch")
    st.caption("A signal is a point outside the limits, 7 points on one side of the mean, 7 rising or falling, or 2 of 3 beyond 2 sigma. "
               "Both baselines contain signals, so the mean and limits are rough. XmR charts do not model seasonality, "
               "so winter dips can be flagged without a special cause. The incentive-month dates and the month of the 2023 recovery plan are still to be sourced.")
    with st.expander("Month-by-month table"):
        st.dataframe(d[["value", "phase", "mean", "lpl", "upl", "signal", "side"]].round(2), width="stretch")


def page_trust():
    st.header("One trust")
    t = load_trusts()
    t = t[(t["suspect_zero_4h"] == 0) & (t["month"] >= "2023-04-01")]
    kind = st.radio("Departments", ["All A&E types", "Type 1 only"], horizontal=True)
    col = "pct_within_4h" if kind.startswith("All") else "pct_within_4h_t1"
    kind_label = "all A&E types" if kind.startswith("All") else "Type 1 departments"
    counts = t.dropna(subset=[col]).groupby("org_code").agg(name=("org_name", "last"), n=("month", "size"))
    eligible = counts[counts["n"] >= 20].sort_values("name")
    if eligible.empty:
        st.info("No organisation has 20 months of data from April 2023.")
        return
    codes = list(eligible.index)
    names = {c: f"{nice_name(eligible.loc[c, 'name'])} ({c})" for c in codes}
    default = codes.index("RM3") if "RM3" in codes else 0
    code = st.selectbox("Organisation", codes, index=default, format_func=lambda c: names[c])
    n_base = st.slider("Baseline length in months, from April 2023 or the first month reported", 8, 18, 12)

    s = t[t["org_code"] == code].set_index("month")[col].dropna().sort_index().asfreq("MS")
    if s.isna().any():
        st.warning("This organisation has gaps in its monthly series; months with no value are dropped, which can distort the chart.")
        s = s.dropna()
    phases = [(s.index.min(), s.index[n_base - 1])]
    d, png = spc_chart(s, f"{names[code]}, {kind_label}: XmR chart", phases)

    eng = load_england()["pct_all" if kind.startswith("All") else "pct_t1"]
    m1, m2, m3 = st.columns(3)
    m1.metric(f"Latest month ({s.index[-1]:%B %Y})", f"{s.iloc[-1]:.1f}%")
    if s.index[-1] in eng.index and not np.isnan(eng.loc[s.index[-1]]):
        m2.metric("England, same month", f"{eng.loc[s.index[-1]]:.1f}%", f"{s.iloc[-1] - eng.loc[s.index[-1]]:+.1f} points for this trust")
    m3.metric("Points below the 82% target", f"{TARGET - s.iloc[-1]:.1f}")
    st.image(png, width="stretch")
    st.dataframe(phase_summary(d), hide_index=True, width="stretch")
    st.caption("Rows flagged as not credible (Type 1 department, 1,000+ attendances, zero four-hour breaches) are left out. "
               "The trust series is built from the cleaned provider files, which sit slightly below NHS England's published national totals from 2021. "
               "The 82% target is for every trust; check the exact definition in the planning framework before quoting it.")


def page_league():
    st.header("All trusts, latest month")
    t = load_trusts()
    latest = t["month"].max()
    prev_month = latest - pd.DateOffset(years=1)
    cur = t[(t["month"] == latest) & (t["att_t1"] >= 1000)][["org_code", "org_name", "pct_within_4h", "att_t1"]]
    prev = t[(t["month"] == prev_month) & (t["suspect_zero_4h"] == 0)][["org_code", "pct_within_4h"]].rename(columns={"pct_within_4h": "year_earlier"})
    d = cur.merge(prev, on="org_code", how="left")
    d["change"] = d["pct_within_4h"] - d["year_earlier"]
    d["to_target"] = TARGET - d["pct_within_4h"]
    d["org_name"] = d["org_name"].map(nice_name)
    d = d.rename(columns={"org_code": "Code", "org_name": "Organisation", "pct_within_4h": f"{latest:%b %Y} %", "att_t1": "Type 1 attendances",
                          "year_earlier": f"{prev_month:%b %Y} %", "change": "Change, points", "to_target": "Points below 82%"})
    d = d.sort_values("Points below 82%")
    n_met = int((d["Points below 82%"] <= 0).sum())
    st.write(f"{n_met} of {len(d)} organisations with at least 1,000 Type 1 attendances were at or above {TARGET:g}% in {latest:%B %Y} (all A&E types, provider files).")
    cfg = {c: st.column_config.NumberColumn(format="%.1f") for c in d.columns if c not in ("Code", "Organisation", "Type 1 attendances")}
    cfg["Type 1 attendances"] = st.column_config.NumberColumn(format="%d")
    st.dataframe(d, hide_index=True, width="stretch", column_config=cfg)
    st.caption("Walk-in centres and community services are left out by the 1,000 Type 1 attendances rule. "
               "Percentages come from the cleaned provider files, not from NHS England's published tables.")


def summarise_validation(v):
    g = v.groupby("model").agg(MAE=("abs_err", "mean"), bias=("err", "mean"), coverage95=("in95", "mean"), n=("abs_err", "size"))
    for h in (1, 3, 5):
        g[f"MAE, {h} month{'s' if h > 1 else ''}"] = v[v["h"] == h].groupby("model")["abs_err"].mean()
    g = g.round(2).sort_values("MAE")
    g["coverage95"] = g["coverage95"].map(lambda x: "n/a" if pd.isna(x) else f"{x:.0%}")
    return g.rename(columns={"coverage95": "95% interval coverage", "bias": "Mean error", "n": "Forecasts"})


def forecast_block(title, tag):
    st.subheader(title)
    f_csv, v_csv, png = FIG / f"{tag}.csv", FIG / f"{tag}_validation.csv", FIG / f"{tag}.png"
    if not (f_csv.exists() and v_csv.exists()):
        st.info(f"{tag} files not found in docs/figures. Run the forecast script first.")
        return
    fc, v = pd.read_csv(f_csv, parse_dates=["month"]), pd.read_csv(v_csv)
    summ = summarise_validation(v)
    sarima = summ[summ.index.str.startswith("sarima")].copy()
    sarima["cov"] = [v[v["model"] == m]["in95"].mean() for m in sarima.index]
    naive_best = summ.loc[[m for m in summ.index if "naive" in m], "MAE"].min()
    best_sarima = sarima["MAE"].idxmin()
    not_validated = bool(sarima.loc[best_sarima, "MAE"] > naive_best)
    last = fc.iloc[-1]
    n_orig = v["origin"].nunique()
    st.write(f"Rolling-origin validation: {n_orig} origins, {len(v[v['model'] == best_sarima])} forecasts, errors in percentage points.")
    st.dataframe(summ, width="stretch")
    if not_validated:
        st.error(f"Not validated: the best SARIMA model ({best_sarima}) had a larger error ({sarima.loc[best_sarima, 'MAE']:.2f}) "
                 f"than the better naive baseline ({naive_best:.2f}). The forecast below is shown for completeness and is not relied on.")
    st.write(f"{last['month']:%B %Y}: {last['best']:.1f}% (95% interval {last['lo95']:.1f}% to {last['hi95']:.1f}%); "
             f"seasonal naive {last['seasonal_naive']:.1f}%.")
    if not not_validated:
        p = 1 - norm.cdf((TARGET - last["best"]) / last["se"])
        st.write(f"Chance of reaching {TARGET:g}% by {last['month']:%B %Y}, on a normal approximation: "
                 f"{'less than 0.1%' if p < 0.001 else f'{100 * p:.1f}%'}.")
        if sarima.loc[best_sarima, "cov"] >= 0.99:
            st.caption("Every validation value fell inside its 95% interval, so the intervals may be wider than needed. Read the chance as low, not as a precise figure.")
    if png.exists():
        st.image(str(png), width="stretch")


def page_forecast():
    st.header("Forecast to March 2027")
    st.caption("Naive, seasonal naive and two SARIMA models, compared by rolling-origin validation. "
               "The forecasts hold no information about interventions: they show what recent behaviour implies, not what a policy push could achieve.")
    forecast_block("England, all A&E types", "forecast_england_all")
    forecast_block("Northern Care Alliance (RM3), 43-month run", "forecast_trust_all_RM3")


def page_quality():
    st.header("Data quality")
    cmp_ = load_compare()
    t = load_trusts()
    st.subheader("Field-test trusts")
    flag = t[t["suspect_zero_4h"] == 1]
    if flag.empty:
        st.write("No rows are flagged.")
    else:
        per_month = flag.groupby("month").size().rename("Flagged organisations")
        st.write(f"{len(flag):,} organisation-months from {flag['org_code'].nunique()} organisations are flagged "
                 f"({flag['month'].min():%B %Y} to {flag['month'].max():%B %Y}): Type 1 departments with at least 1,000 attendances and zero four-hour breaches. "
                 "They are left out of the comparable series.")
        chart_df = per_month.reset_index()
        chart_df.columns = ["month", "organisations"]
        chart = (
            alt.Chart(chart_df)
            .mark_bar(color="#005eb8")
            .encode(
                x=alt.X("month:T", title=None),
                y=alt.Y("organisations:Q", title="Organisations flagged",
                        scale=alt.Scale(domain=[0, 16])),
                tooltip=[alt.Tooltip("month:T", format="%b %Y"), "organisations:Q"],
            )
        )
        st.altair_chart(chart, width="stretch")
        by_org = flag.groupby(["org_code", "org_name"]).agg(months=("month", "size"), first=("month", "min"), last=("month", "max")).reset_index()
        by_org["first"], by_org["last"] = by_org["first"].dt.strftime("%b %Y"), by_org["last"].dt.strftime("%b %Y")
        by_org["org_name"] = by_org["org_name"].map(nice_name)
        st.dataframe(by_org.sort_values("months", ascending=False), hide_index=True, width="stretch")
    st.subheader("Provider files against the published England series")
    if cmp_ is None:
        st.info("published_compare.csv not found. Run src/compare_published.py and src/export_dashboard_data.py.")
        return
    st.write("Four-hour percentage, our figure minus the published figure, in percentage points. One line keeps the flagged rows and the other leaves them out.")
    line_chart(cmp_[["err_all_raw", "err_all_cmp"]], ["Flagged rows kept", "Flagged rows left out"], "Percentage points")
    st.write("Attendances, our total minus the published total, as a percentage of the published figure.")
    line_chart(cmp_[["gap_att_total_pct"]], ["Provider files against published"], "% of published")
    st.caption("From 2021 the provider files give about 3% fewer attendances than the published series. The cause has not been established.")


def page_about():
    st.header("About")
    meta = load_meta()
    st.write("This dashboard accompanies the open repository nhs-ae-pipeline-dashboard. The pipeline downloads NHS England's monthly A&E provider files, "
             "stores them unchanged with a hash per file, cleans and validates them, checks them against the published England series, "
             "and reports four-hour performance with statistical process control charts and a forecast check.")
    if meta:
        st.write(f"Data built on {meta.get('built')}: {meta.get('first_month')} to {meta.get('last_month')}, "
                 f"{meta.get('organisations')} organisations.")
    st.subheader("Limitations")
    st.markdown(
        "- Open aggregate data cannot explain why a trust performs as it does, and supports no claims about patients or causes.\n"
        "- From 2021 the provider files give about 3% fewer attendances than the published England series. The cause is not established, so national figures use the published series.\n"
        "- Fifteen trusts reported no usable four-hour figures between May 2019 and May 2023 and are left out of the comparable series.\n"
        "- Both SPC baselines contain signals, so means and limits are rough. XmR charts do not model seasonality.\n"
        "- Trust-level forecasts have too little history to validate. National forecasts hold no information about interventions.\n"
        "- The latest months may be provisional and may be revised.")
    st.caption(LICENCE_NOTE)


PAGES = {
    "England": page_national,
    "One trust": page_trust,
    "All trusts, latest month": page_league,
    "Forecast": page_forecast,
    "Data quality": page_quality,
    "About": page_about,
}

if not DATA.exists():
    st.error("dashboard_data/ not found. Run `py src/export_dashboard_data.py` first.")
    st.stop()

choice = st.sidebar.radio("Page", list(PAGES))
st.sidebar.caption(LICENCE_NOTE)
PAGES[choice]()
