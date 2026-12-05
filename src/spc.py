"""Day 3: XmR (individuals and moving range) SPC chart with signal rules.

Examples (run from the project folder):
    py src/spc.py                                   England, all types, published series
    py src/spc.py --kind t1                         England, Type 1 departments
    py src/spc.py --source trust --org RM3          one organisation from our cleaned data

Phases: each phase has a start month and a baseline end month. The mean and the natural process limits are
calculated from the baseline months only, then extended across the whole phase (they are re-set, 'rebased',
at the start of the next phase). Default phases: 2019-04:2020-02 (before the first lockdown) and
2023-04:2024-03 (the months after the 2023 recovery plan). Change them with repeated --phase START:BASELINE_END.

Signals marked (rule names follow the NHSRplotthedots package; thresholds are set below and can be changed):
    outside     a point beyond the natural process limits (mean +/- 2.66 x average moving range)
    shift       7 or more points in a row on the same side of the mean
    trend       7 or more points in a row all rising or all falling
    two_in_three  2 of 3 points in a row beyond the same 2-sigma line
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd

from series import load_series

SHIFT_N, TREND_N = 7, 7
K_LIMIT, K_2SIGMA = 2.66, 1.772                     # 3 sigma and 2 sigma as multiples of the average moving range
BLUE, ORANGE, INK, MUTED, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"


def parse_phases(items):
    items = items or ["2019-04:2020-02", "2023-04:2024-03"]
    out = []
    for it in items:
        start, base_end = it.split(":")
        out.append((pd.Timestamp(start + "-01"), pd.Timestamp(base_end + "-01")))
    return sorted(out)


def runs(flags, min_len):
    """Indices belonging to runs of True of length >= min_len."""
    hit, i = np.zeros(len(flags), bool), 0
    while i < len(flags):
        if flags[i]:
            j = i
            while j + 1 < len(flags) and flags[j + 1]:
                j += 1
            if j - i + 1 >= min_len:
                hit[i:j + 1] = True
            i = j + 1
        else:
            i += 1
    return hit


def analyse(s, phases):
    rows = []
    for k, (start, base_end) in enumerate(phases):
        end = phases[k + 1][0] if k + 1 < len(phases) else s.index.max() + pd.offsets.MonthBegin(1)
        part = s[(s.index >= start) & (s.index < end)]
        base = part[part.index <= base_end]
        if len(base) < 8:
            print(f"WARNING: phase {start:%Y-%m} has only {len(base)} baseline points (8 or more is advised)")
        mean = base.mean()
        mr = base.diff().abs().mean()
        d = pd.DataFrame({"value": part, "phase": k + 1, "mean": mean, "mr_bar": mr,
                          "upl": mean + K_LIMIT * mr, "lpl": mean - K_LIMIT * mr,
                          "up2": mean + K_2SIGMA * mr, "lo2": mean - K_2SIGMA * mr,
                          "in_baseline": part.index <= base_end})
        v = d["value"].values
        d["outside"] = (v > d["upl"].values) | (v < d["lpl"].values)
        above, below = v > d["mean"].values, v < d["mean"].values
        d["shift"] = runs(above, SHIFT_N) | runs(below, SHIFT_N)
        diff = np.diff(v, prepend=np.nan)
        d["trend"] = np.zeros(len(d), bool)
        for sign in (1, -1):
            up = (np.sign(diff) == sign)
            r = runs(up, TREND_N - 1)                       # N points = N-1 consecutive changes
            r2 = r.copy()
            r2[:-1] |= r[1:] & ~r[:-1]                      # include the first point of the run
            d["trend"] |= r2
        hi, lo = v > d["up2"].values, v < d["lo2"].values
        t3 = np.zeros(len(d), bool)
        for i in range(len(d) - 2):
            for side in (hi, lo):
                w = side[i:i + 3]
                if w.sum() >= 2:
                    t3[i:i + 3] |= w
        d["two_in_three"] = t3
        rows.append(d)
    out = pd.concat(rows)
    out["signal"] = out[["outside", "shift", "trend", "two_in_three"]].any(axis=1)
    out["side"] = np.where(out["value"] > out["mean"], "above", "below")   # side of the mean (higher % is better)
    return out


def months(idx):
    """Compact ranges such as 2020-03 to 2020-06, 2021-01."""
    idx = list(idx)
    if not idx:
        return "none"
    parts, a, b = [], idx[0], idx[0]
    for x in idx[1:]:
        if x == b + pd.offsets.MonthBegin(1):
            b = x
        else:
            parts.append((a, b)); a = b = x
    parts.append((a, b))
    return ", ".join(f"{a:%Y-%m}" if a == b else f"{a:%Y-%m} to {b:%Y-%m}" for a, b in parts)


def draw(d, title, path, note_events=True):
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": MUTED})
    fig, ax = plt.subplots(figsize=(11, 5.6), dpi=150)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.plot(d.index, d["value"], color=BLUE, linewidth=2, zorder=3)
    ax.scatter(d.index, d["value"], s=22, color=BLUE, zorder=4, edgecolor="white", linewidth=1)
    sig = d[d["signal"]]
    for side, mk in (("above", "^"), ("below", "v")):
        g = sig[sig["side"] == side]
        ax.scatter(g.index, g["value"], s=70, marker=mk, color=ORANGE, zorder=5, edgecolor="white", linewidth=1.2)
    ax.set_ylim(min(d["value"].min(), d["lpl"].min()) - 1.5, max(d["value"].max(), d["upl"].max()) + 4.0)
    for ph, g in d.groupby("phase"):
        x0, x1 = g.index.min(), g.index.max()
        ax.hlines(g["mean"].iloc[0], x0, x1, color=INK, linewidth=1.2, zorder=2)
        for col in ("upl", "lpl"):
            ax.hlines(g[col].iloc[0], x0, x1, color=MUTED, linewidth=1.2, linestyle=(0, (5, 3)), zorder=2)
        ax.text(x1, g["upl"].iloc[0], f" limit {g['upl'].iloc[0]:.0f}%", color=MUTED, fontsize=8, va="center")
        ax.text(x1, g["lpl"].iloc[0], f" limit {g['lpl'].iloc[0]:.0f}%", color=MUTED, fontsize=8, va="center")
        ax.text(x1, g["mean"].iloc[0], f" mean {g['mean'].iloc[0]:.1f}%", color=INK, fontsize=8, va="center")
        if ph > 1:
            ax.axvline(x0, color=MUTED, linewidth=0.8, linestyle=":")
            ax.text(x0, ax.get_ylim()[0] + 0.2, " new baseline", fontsize=8, color=MUTED, va="bottom", ha="left")
    if note_events:
        for dt, txt in [("2020-03-01", "First lockdown\n(March 2020)"), ("2023-01-01", "2023 recovery plan\n(month to confirm)")]:
            t = pd.Timestamp(dt)
            if d.index.min() <= t <= d.index.max():
                ax.axvline(t, color=MUTED, linewidth=0.8, linestyle=":")
                ax.text(t, ax.get_ylim()[1], txt, fontsize=8, color=MUTED, va="top", ha="left", rotation=0)
        for dt in ("2025-03-01", "2026-03-01"):
            t = pd.Timestamp(dt)
            if t in d.index:
                ax.annotate("incentive\nmonth", (t, d.loc[t, "value"]), textcoords="offset points", xytext=(0, 32),
                            ha="center", fontsize=8, color=INK, bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.9),
                            arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8))
    ax.set_ylabel("Seen within 4 hours (%)", color=INK)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.set_xlim(d.index.min() - pd.Timedelta(days=20), d.index.max() + pd.Timedelta(days=330))
    ax.tick_params(colors=INK)
    ax.set_title(title, loc="left", fontsize=12, color=INK, pad=12)
    ax.plot([], [], color=BLUE, linewidth=2, marker="o", markersize=4, label="Monthly value")
    ax.plot([], [], color=ORANGE, linestyle="", marker="^", markersize=7, label="Signal, above mean")
    ax.plot([], [], color=ORANGE, linestyle="", marker="v", markersize=7, label="Signal, below mean")
    ax.plot([], [], color=MUTED, linestyle=(0, (5, 3)), label="Natural process limits")
    ax.plot([], [], color=INK, label="Mean")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.07), frameon=False, fontsize=8, ncol=5)
    fig.tight_layout()
    if hasattr(path, "write"):                       # an in-memory buffer (used by the dashboard)
        fig.savefig(path, format="png")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="england", choices=["england", "trust"])
    ap.add_argument("--kind", default="all", choices=["all", "t1"])
    ap.add_argument("--org")
    ap.add_argument("--start", default="2019-04")
    ap.add_argument("--end")
    ap.add_argument("--phase", action="append", help="START:BASELINE_END, e.g. 2023-04:2024-03 (repeatable)")
    ap.add_argument("--xls", default=None, help="path to the England time series XLS")
    ap.add_argument("--db", default=None)
    ap.add_argument("--out-dir", default="docs/figures")
    a = ap.parse_args()

    kw = {}
    if a.xls: kw["xls"] = a.xls
    if a.db: kw["db"] = a.db
    s, label = load_series(a.source, a.kind, a.org, a.start, a.end, **kw)
    phases = parse_phases(a.phase)
    d = analyse(s, phases)

    tag = f"{a.source}_{a.kind}" + (f"_{a.org}" if a.org else "")
    out = Path(a.out_dir)
    draw(d, f"{label}: XmR chart", out / f"spc_{tag}.png")
    d.reset_index().to_csv(out / f"spc_{tag}_signals.csv", index=False)

    print(f"{label}\n{len(s)} months, {s.index.min():%Y-%m} to {s.index.max():%Y-%m}\n")
    for ph, g in d.groupby("phase"):
        print(f"Phase {ph}: {g.index.min():%Y-%m} to {g.index.max():%Y-%m}  baseline to {g[g['in_baseline']].index.max():%Y-%m}"
              f"  mean {g['mean'].iloc[0]:.1f}%  limits {g['lpl'].iloc[0]:.1f}% to {g['upl'].iloc[0]:.1f}%")
        for rule in ("outside", "shift", "trend", "two_in_three"):
            print(f"   {rule:13s} {int(g[rule].sum()):3d} points  {months(g[g[rule]].index)}")
        gs = g[g["signal"]]
        print(f"   signals: {int((gs['side']=='above').sum())} above the mean, {int((gs['side']=='below').sum())} below")
    print(f"\nSaved {out / ('spc_' + tag + '.png')} and the signals table.")


if __name__ == "__main__":
    main()
