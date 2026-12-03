"""The Sectors & Themes page as data: everything the tab draws, as one JSON-ready dict.

Port of the data half of the scorecard project's `breadth/sector_scorecard.py` (`universe_panel`, `small_multiples`'
range and tick logic, the tooltip / status / colour helpers). The page's HTML, SVG, CSS and JS are not ported: Python
computes values, colours and tooltip text, and the frontend draws them (the same split as `macro_snapshot.py`).

His page reads the model's two CSVs back, and they were written with `float_format="%.4f"`: every colour, rank,
tooltip and chart value on his page comes from 4-decimal numbers. `_csv_round` reproduces that round trip, and
`build_sector_snapshot` applies it to the scores and the breadth frames before anything else. Forward P/E is not
rounded (his page reads it from the workbooks).

Pure: no database, no network, no filesystem. Every date is an ISO string and every NaN is None.
"""
from collections.abc import Sequence

import numpy as np
import pandas as pd

from app.sector_breadth import group_metrics_of, merged_weekly_eps
from app.sector_inputs import ParsedArchive, ParsedPull, load_members, merge_hist
from app.sector_rotation import _value_tab, scores_of, weights

UNIVERSES = {"Sectors": ("Sector Rotation Scorecard", "S&P 500 sectors"),
             "Baskets": ("GS Theme Rotation Scorecard", "Goldman Sachs themes")}
TAB_LABEL = {"Sectors": "Sectors", "Baskets": "Themes"}       # data keeps the "Baskets" universe name
PILLARS = {"momentum": "Momentum", "revisions": "Revision Breadth", "trend": "Earnings Trend",
           "value": "Relative Value"}                         # value: sectors only
METRIC_LABEL = {"EBITDA": "fwd EBITDA / price", "Sales": "fwd sales / price", "Book": "book / price",
                "Earnings": "fwd earnings / price"}
SHORT = {"Information Technology": "Info Tech", "Communication Services": "Comm Services",
         "Consumer Discretionary": "Cons Discretionary", "Consumer Staples": "Cons Staples"}


def pillars_of(d: pd.DataFrame) -> list:
    """Pillars this universe uses (themes have no Relative Value)."""
    return [p for p in PILLARS if p in d and d[p].notna().any()]


def fmt(p: str, v) -> str:
    return "n/a" if pd.isna(v) else f"{v:+.2f}" if p == "value" else f"{v:+.1%}"


def short(name: str) -> str:
    return SHORT.get(name, name.replace("GS ", ""))


# ---------------------------------------------------------------- data
def _csv_round(df: pd.DataFrame) -> pd.DataFrame:
    """His CSV round trip: every float64 column goes through '%.4f' and back (NaN stays NaN); others unchanged."""
    out = df.copy()
    for c in out.columns[out.dtypes == "float64"]:
        out[c] = [v if v != v else float(f"{v:.4f}") for v in out[c]]
    return out


def statuses(d: pd.DataFrame) -> pd.DataFrame:
    """Per row: best-first rank and g / y / r status for each pillar and overall (ties share the better slot)."""
    out = pd.DataFrame(index=d.index)
    for p in pillars_of(d) + ["score"]:
        hi = d[p].rank(method="min", ascending=False)
        lo = d[p].rank(method="min")
        key = "overall" if p == "score" else p
        out[f"{key}_pos"] = hi.astype(int)
        out[f"{key}_cls"] = np.where(hi <= 3, "g", np.where(lo <= 3, "r", "y"))
    return out


# ---------------------------------------------------------------- table
def pct(v, signed=True):
    return "n/a" if pd.isna(v) else f"{v:+.1%}" if signed else f"{v:.1%}"


def tooltip(col: str, r: pd.Series, n: int, pillars: list, rank_txt: bool = True) -> str:
    pos = f" — rank {int(r[f'{col}_pos'])} of {n}" if rank_txt else ""
    if col == "overall":
        w = weights(r["group"], len(pillars))
        mix = ", ".join(f"{PILLARS[p].lower()} {x:.0%}" for p, x in zip(pillars, w))
        return (f"Weighted average of the {len(pillars)} pillar ranks: {r['score']:.2f} ({mix}){pos}. "
                f"Top 3 = BI long bucket, bottom 3 = short bucket.")
    if col == "value":
        return (f"Relative value ({METRIC_LABEL[r['value_metric']]}): yield {r['value_ratio']:.2f}x the S&P 500's; "
                f"z-score vs the last 5 years {r['value']:+.2f} (higher = cheaper than usual){pos}")
    if col == "momentum":
        return f"Total return from 180 to 14 days ago: {pct(r['momentum'])}{pos}"
    if col == "revisions":
        return (f"25th percentile of companies' 3-month EPS revisions (next 12 months): {pct(r['revisions'])}; "
                f"median {pct(r['rev_median'])}; {int(r['rev_n'])} companies{pos}")
    return (f"Forward 12M net income growth {pct(r['fwd_growth'])} minus previous 12M growth "
            f"{pct(r['prev_growth'])} = {pct(r['trend'])} (as of {r['trend_date']:%d %b %Y}){pos}")


# ---------------------------------------------------------------- charts
def _div_color(v: float) -> str:
    """Diverging red - light gray - green, full color at +/-50%."""
    t = float(np.clip(v / 0.5, -1, 1))
    a, b = (np.array([0xF1, 0xF3, 0xF5]), np.array([0x0F, 0x7B, 0x4D] if t > 0 else [0xC0, 0x15, 0x2F]))
    c = (a + (b - a) * abs(t)).round().astype(int)
    return "#%02X%02X%02X" % tuple(c)


def sym_range(x: pd.Series, ref: float) -> tuple[float, float]:
    """A line panel's own range, symmetric around ref so the zero line sits mid-panel (1st-99th percentile,
    at least 0.05, rounded up to 10 points)."""
    a = np.ceil(max(abs(x.quantile(0.01) - ref), abs(x.quantile(0.99) - ref), 0.05) * 10) / 10
    lo, hi = ref - a, ref + a
    return float(lo), float(hi)


def own_range(x: pd.Series, ref: float) -> tuple[float, float]:
    """A panel's own range: 2nd-98th percentile, always including ref, rounded out to 10 points."""
    q0, q1 = x.quantile(0.02), x.quantile(0.98)
    lo, hi = np.floor(min(q0, ref) * 10) / 10, np.ceil(max(q1, ref) * 10) / 10
    return float(lo), float(hi)


def ticks(lo: float, hi: float, ref: float) -> list[float]:
    """Axis ticks lo / ref / hi, dropping an end tick that would print on top of the reference label. His pixel
    geometry (a 240 x 120 panel with T = 8 above and 18 below) decides it: a tick stays when it is the reference or
    more than 11 px from it."""
    T, ih = 8, 120 - 8 - 18
    Y = lambda v: T + (hi - min(max(v, lo), hi)) / (hi - lo) * ih
    return [float(t) for t in sorted({lo, ref, hi}) if t == ref or abs(Y(t) - Y(ref)) > 11]


# ---------------------------------------------------------------- page
def _num(v):
    return None if pd.isna(v) else float(v)


def _iso(index) -> list:
    return [pd.Timestamp(t).strftime("%Y-%m-%d") for t in index]


def _panel(group: str, title: str, x: pd.Series, lo: float, hi: float, ref: float) -> dict:
    return {"group": group, "title": title, "t": _iso(x.index), "v": x.tolist(), "lo": lo, "hi": hi,
            "ticks": ticks(lo, hi, ref)}


def _universe(universe: str, s: pd.DataFrame, br: pd.DataFrame, pe: pd.DataFrame) -> dict:
    title, sub = UNIVERSES[universe]
    u = s[s["universe"] == universe]
    asof = u["date"].max()
    d = u[u["date"] == asof].set_index("group")
    st = statuses(d)
    names = pd.concat([u.drop_duplicates("group").set_index("group")["name"], pd.Series({"SPX Index": "S&P 500"})])

    # rank history, last 52 weeks
    h = u[u["date"] > asof - pd.Timedelta(weeks=52)].copy()
    h["red"] = h.groupby("date")["score"].rank(method="min") <= 3
    h["stt"] = np.where(h["overall_rank"] <= 3, "g", np.where(h["red"], "r", "y"))
    order = d.sort_values("overall_rank").index
    hist = h.pivot(index="group", columns="date", values="overall_rank").reindex(order)
    hstat = h.pivot(index="group", columns="date", values="stt").reindex(order)

    # our breadth: 4-week net, month-end over the last 12 months; lines since 2022
    groups = list(order) + ["SPX Index"]
    b = br[br["group"].isin(groups)].pivot(index="date", columns="group", values="net").sort_index()
    sm4 = b                     # the 4-week revision window is the only smoothing (no extra moving average)
    me = sm4.groupby(sm4.index.to_period("M")).tail(1)
    me = me[me.index > asof - pd.DateOffset(months=12)].T
    me = me.reindex(me.iloc[:, -1].sort_values(ascending=False).index)
    me.columns = pd.DatetimeIndex(me.columns)
    lines = {g: sm4[g][sm4.index >= "2022-01-01"] for g in groups if g in sm4}

    n = len(d)
    pillars = pillars_of(d)
    rows = []
    for g in order:
        r = pd.concat([d.loc[g], st.loc[g], pd.Series({"group": g})])
        rows.append({"group": g, "name": d.at[g, "name"],
                     "members": int(d.at[g, "members"]) if universe == "Baskets" else None,
                     "cells": [{"key": c, "cls": st.at[g, f"{c}_cls"], "pos": int(st.at[g, f"{c}_pos"]),
                                "tip": tooltip(c, r, n, pillars)} for c in ["overall"] + pillars]})

    bars = []
    for p in pillars:
        v = d[p].sort_values(ascending=False)
        bars.append({"key": p, "label": PILLARS[p] + (" (z-score)" if p == "value" else ""),
                     "items": [{"group": g, "name": d.at[g, "name"], "short": short(d.at[g, "name"]),
                                "value": _num(val), "text": fmt(p, val), "cls": st.at[g, f"{p}_cls"],
                                "pos": int(st.at[g, f"{p}_pos"])} for g, val in v.items()]})

    rank_rows = []
    for g in order:
        ranks = hist.loc[g]
        seen = ranks.dropna()
        rank_rows.append({"group": g, "name": names[g], "short": short(names[g]),
                          "ranks": [None if pd.isna(v) else int(v) for v in ranks],
                          "status": [None if pd.isna(v) else v for v in hstat.loc[g]],
                          "latest": int(seen.iloc[-1]) if len(seen) else None})

    heat_rows = [{"group": g, "name": names[g], "short": short(names[g]), "benchmark": g == "SPX Index",
                  "values": [_num(v) for v in me.loc[g]],
                  "colors": [None if pd.isna(v) else _div_color(v) for v in me.loc[g]]} for g in me.index]

    breadth_lines = []
    for g, x in lines.items():
        x = x.dropna()
        if x.empty:
            continue
        lo, hi = sym_range(x, 0.0)
        breadth_lines.append(_panel(g, short(names[g]), x, lo, hi, 0.0))

    # forward P/E relative to the S&P 500
    pe_rel = []
    for g in order:
        if g not in pe:
            continue
        x = (pe[g] / pe["SPX Index"]).dropna()
        x = x[x.index >= "2010-01-01"]
        if x.empty:
            continue
        lo, hi = own_range(x, 1.0)
        pe_rel.append(_panel(g, short(names[g]), x, lo, hi, 1.0)
                      | {"pe": pe[g].reindex(x.index).tolist(), "spx_pe": pe["SPX Index"].reindex(x.index).tolist(),
                         "mean": float(x.mean())})

    return {"key": universe, "label": TAB_LABEL[universe], "title": title,
            "subtitle": f"{sub}  |  as of {asof:%d %b %Y}", "asof": asof.strftime("%Y-%m-%d"), "n": n,
            "columns": [{"key": "overall", "label": "Overall"}] + [{"key": p, "label": PILLARS[p]} for p in pillars],
            "rows": rows, "bars": bars,
            "rank_history": {"dates": _iso(hist.columns), "rows": rank_rows},
            "breadth_heatmap": {"months": _iso(me.columns), "rows": heat_rows},
            "breadth_lines": breadth_lines, "pe_rel": pe_rel}


def build_sector_snapshot(scores: pd.DataFrame, breadth: pd.DataFrame, fwd_pe: pd.DataFrame) -> dict:
    """The page as data. `scores` = sector_rotation.scores, `breadth` = sector_breadth.group_metrics, `fwd_pe` = the
    unfiltered Fwd PE (BDH) frame. Scores and breadth are rounded as his CSVs were; fwd_pe is filtered as his load() does."""
    s, br = _csv_round(scores), _csv_round(breadth)
    pe = fwd_pe.where(fwd_pe > 0)
    return {"universes": [_universe(u, s, br, pe) for u in UNIVERSES]}


def build_from_parsed(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> dict:
    """The whole chain from parsed uploads: merge, breadth, rotation scores, forward P/E, snapshot. The two models
    read the same weekly frames, built once from the merged rows (load_hist + weekly_eps without the merged frame)."""
    members = load_members(archive, pulls)
    eps = merged_weekly_eps(merge_hist(archive, pulls))
    breadth = group_metrics_of(eps, members)
    s = scores_of(eps, members, archive, pulls)
    del eps
    pe = _value_tab("Fwd PE (BDH)", archive, pulls)
    return build_sector_snapshot(s, breadth, pe)
