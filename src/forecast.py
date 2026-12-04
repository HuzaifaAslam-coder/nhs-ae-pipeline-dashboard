"""Day 3: baseline forecasts of four-hour performance with rolling-origin validation.

Models compared (all forecast the next months from a history of monthly percentages):
    naive            the last observed value, carried forward
    seasonal_naive   the value for the same month one year earlier
    sarima_ar1       SARIMA(1,0,0)(0,1,0,12) with a constant: last year's pattern plus an AR(1) adjustment and drift
    sarima_ma1       SARIMA(0,1,1)(0,1,0,12): last year's pattern with a moving-average adjustment

Validation: expanding window. The model is refitted at every origin month, from --min-train months onward,
and scored on the next 1 to --horizon months. The best SARIMA by mean absolute error is refitted on all data and
forecasts through --target-month, with 80% and 95% intervals and the chance of reaching --target.

Examples:
    py src/forecast.py
    py src/forecast.py --kind t1
    py src/forecast.py --source trust --org RM3
"""
import argparse
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from scipy.stats import norm
from statsmodels.tsa.statespace.sarimax import SARIMAX

from series import load_series

warnings.filterwarnings("ignore")
BLUE, ORANGE, INK, MUTED, GRID, BAND = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6", "#cce3fd"
SPECS = {"sarima_ar1": dict(order=(1, 0, 0), seasonal_order=(0, 1, 0, 12), trend="c"),
         "sarima_ma1": dict(order=(0, 1, 1), seasonal_order=(0, 1, 0, 12), trend="n")}


def fit_forecast(name, y, steps):
    """Return (mean, se) arrays for the next `steps` months. se is NaN for the baselines."""
    v = y.values
    if name == "naive":
        return np.repeat(v[-1], steps), np.full(steps, np.nan)
    if name == "seasonal_naive":
        return np.array([v[len(v) - 12 + (h % 12)] for h in range(steps)]), np.full(steps, np.nan)
    res = SARIMAX(y, enforce_stationarity=False, enforce_invertibility=False, **SPECS[name]).fit(disp=False)
    f = res.get_forecast(steps=steps)
    return f.predicted_mean.values, f.se_mean.values


def rolling_origin(y, min_train, horizon):
    rows = []
    for o in range(min_train - 1, len(y) - 1):
        train = y.iloc[:o + 1]
        steps = min(horizon, len(y) - 1 - o)
        for name in ["naive", "seasonal_naive"] + list(SPECS):
            try:
                mean, se = fit_forecast(name, train, steps)
            except Exception:
                continue
            for h in range(1, steps + 1):
                rows.append(dict(origin=train.index[-1], h=h, month=y.index[o + h], model=name, actual=y.iloc[o + h],
                                 pred=mean[h - 1], se=se[h - 1]))
    d = pd.DataFrame(rows)
    d["err"] = d["pred"] - d["actual"]
    d["abs_err"] = d["err"].abs()
    d["in95"] = np.where(d["se"].notna(), d["abs_err"] <= 1.96 * d["se"], np.nan)
    return d


def draw(y, fc, target_month, target, label, path):
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig, ax = plt.subplots(figsize=(11, 5.6), dpi=150)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.plot(y.index, y.values, color=INK, linewidth=2, label="Actual", zorder=3)
    ax.fill_between(fc.index, fc["lo95"], fc["hi95"], color=BAND, alpha=0.6, linewidth=0, label="95% interval")
    ax.fill_between(fc.index, fc["lo80"], fc["hi80"], color=BAND, alpha=1.0, linewidth=0, label="80% interval")
    ax.plot([y.index[-1], *fc.index], [y.iloc[-1], *fc["best"]], color=BLUE, linewidth=2, label="Forecast: " + fc.attrs["best_name"], zorder=4)
    ax.plot([y.index[-1], *fc.index], [y.iloc[-1], *fc["seasonal_naive"]], color=ORANGE, linewidth=2,
            linestyle=(0, (5, 3)), label="Forecast: seasonal naive", zorder=4)
    tm = pd.Timestamp(target_month + "-01")
    ax.scatter([tm], [target], marker="*", s=170, color=INK, zorder=6, label=f"Target {target:g}% ({tm:%B %Y})")
    m78 = pd.Timestamp("2026-03-01")
    if y.index.min() <= m78 <= y.index.max():
        ax.scatter([m78], [78], marker="o", s=60, facecolor="white", edgecolor=INK, linewidth=1.6, zorder=6,
                   label="Target 78% (March 2026)")
    ax.set_ylabel("Seen within 4 hours (%)", color=INK)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.tick_params(colors=INK)
    ax.set_title(f"{label}: forecast to {tm:%B %Y}", loc="left", fontsize=12, color=INK, pad=12)
    note = f"Model fitted on data from {fc.attrs['train_start']}."
    if fc.attrs.get("not_validated"):
        note = "NOT VALIDATED: the SARIMA forecast had a larger error than a naive baseline in the rolling-origin test. Do not rely on it. " + note
    ax.text(0.0, 1.01, note, transform=ax.transAxes, fontsize=7.5, color=("#b3261e" if fc.attrs.get("not_validated") else MUTED), va="bottom")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.07), frameon=False, fontsize=8, ncol=4)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="england", choices=["england", "trust"])
    ap.add_argument("--kind", default="all", choices=["all", "t1"])
    ap.add_argument("--org")
    ap.add_argument("--train-start", default="2021-04", help="first month used; the default leaves out the 2020 shock")
    ap.add_argument("--min-train", type=int, default=36)
    ap.add_argument("--horizon", type=int, default=5)
    ap.add_argument("--target-month", default="2027-03")
    ap.add_argument("--target", type=float, default=82.0)
    ap.add_argument("--xls")
    ap.add_argument("--db")
    ap.add_argument("--out-dir", default="docs/figures")
    a = ap.parse_args()

    kw = {}
    if a.xls: kw["xls"] = a.xls
    if a.db: kw["db"] = a.db
    y, label = load_series(a.source, a.kind, a.org, a.train_start, None, **kw)
    if len(y) < a.min_train + a.horizon + 2:
        raise SystemExit(f"Only {len(y)} months from {a.train_start}; need at least {a.min_train + a.horizon + 2}.")
    print(f"{label}\n{len(y)} months, {y.index.min():%Y-%m} to {y.index.max():%Y-%m}; last value {y.iloc[-1]:.1f}%\n")

    val = rolling_origin(y, a.min_train, a.horizon)
    n_orig = val["origin"].nunique()
    summ = val.groupby("model").agg(MAE=("abs_err", "mean"), bias=("err", "mean"), coverage95=("in95", "mean"), n=("abs_err", "size"))
    for h in (1, 3, a.horizon):
        summ[f"MAE_h{h}"] = val[val["h"] == h].groupby("model")["abs_err"].mean()
    print(f"Rolling-origin validation: {n_orig} origins, horizons 1 to {a.horizon} months (errors in percentage points)")
    print(summ.round(2).sort_values("MAE").to_string(), "\n")

    best = summ.loc[list(SPECS)].sort_values("MAE").index[0]
    steps = (pd.Timestamp(a.target_month + "-01").year - y.index[-1].year) * 12 + pd.Timestamp(a.target_month + "-01").month - y.index[-1].month
    if steps < 1:
        raise SystemExit("The target month is not after the last month of data.")
    mean, se = fit_forecast(best, y, steps)
    sn, _ = fit_forecast("seasonal_naive", y, steps)
    idx = pd.date_range(y.index[-1] + pd.offsets.MonthBegin(1), periods=steps, freq="MS")
    fc = pd.DataFrame({"best": mean, "se": se, "seasonal_naive": sn,
                       "lo80": mean - norm.ppf(0.9) * se, "hi80": mean + norm.ppf(0.9) * se,
                       "lo95": mean - 1.96 * se, "hi95": mean + 1.96 * se}, index=idx)
    fc.attrs["best_name"] = best
    base_mae = min(summ.loc["naive", "MAE"], summ.loc["seasonal_naive", "MAE"])
    fc.attrs["not_validated"] = bool(summ.loc[best, "MAE"] > base_mae)
    fc.attrs["train_start"] = f"{y.index.min():%B %Y}"
    p_hit = 1 - norm.cdf((a.target - mean[-1]) / se[-1])
    print(f"Forecast with {best} (best SARIMA by validation MAE):")
    print(fc.round(1).rename(columns={"best": best}).to_string(), "\n")
    print(f"{idx[-1]:%B %Y}: {mean[-1]:.1f}% (95% interval {fc['lo95'].iloc[-1]:.1f}% to {fc['hi95'].iloc[-1]:.1f}%), "
          f"seasonal naive {sn[-1]:.1f}%. Last observed value {y.iloc[-1]:.1f}%; the target is {a.target - y.iloc[-1]:.1f} points higher.")
    chance = "less than 0.1%" if p_hit < 0.001 else (f"{100 * p_hit:.1f}%" if p_hit < 0.999 else "more than 99.9%")
    print(f"Chance of reaching {a.target:g}% by {idx[-1]:%B %Y} on the normal approximation: {chance}. "
          f"Validation coverage of the 95% interval for {best}: {100 * summ.loc[best, 'coverage95']:.0f}%.")

    if fc.attrs["not_validated"]:
        print(f"\nWARNING: {best} had MAE {summ.loc[best, 'MAE']:.2f}, worse than the best naive baseline ({base_mae:.2f}). "
              "Do not rely on this forecast or on the chance of reaching the target.")
    tag = f"{a.source}_{a.kind}" + (f"_{a.org}" if a.org else "")
    out = Path(a.out_dir)
    draw(y, fc, a.target_month, a.target, label, out / f"forecast_{tag}.png")
    fc.reset_index(names="month").to_csv(out / f"forecast_{tag}.csv", index=False)
    val.to_csv(out / f"forecast_{tag}_validation.csv", index=False)
    print(f"\nSaved {out / ('forecast_' + tag + '.png')}, the forecast table and the validation errors.")


if __name__ == "__main__":
    main()
