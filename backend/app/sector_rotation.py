"""Bloomberg Intelligence Sector Rotation model (US methodology, Apr 2024) for the 11 S&P 500 sectors (all four
pillars, BI weights) and the GS baskets (three pillars, no Relative Value). Ranked separately.

Port of the scorecard project's `breadth/bi_rotation.py`, transcribed function by function and held to exact equality
with his output on his real files (pandas 2.2.3). Two kinds of change from his code, nothing else:
  - `DataFrame.stack()` keeps NaN on pandas 3 and dropped it on pandas 2: both stacks are `.stack().dropna()`;
  - functions that opened his workbooks take the parsed inputs of `app.sector_inputs` instead (`ParsedArchive`,
    `ParsedPull`s newest first via `order_pulls`: the order his pull listing gave).
Pure: no database, no network, no filesystem. His CSV writing, printing and `main()` are not ported.

  value      (sectors only) BI relative value: sector valuation yield / S&P 500 yield with BI's metric per sector
             (fwd EBITDA/P, fwd Sales/P, Book/P, fwd E/P; index-level Bloomberg data, blended 12M forward), as a
             z-score vs that ratio at the last 20 quarter-ends. Higher = cheaper than usual = better.

Pillars (higher = better), per group and week:
  momentum   total return from 180 to 14 days before the date
  revisions  25th percentile of company 3-month EPS revisions for the 12 months ending one year after the
             date (Bloomberg's blended-annual window = time-weighted blend of calendar-year estimates)
  trend      summed net income (GAAP or adjusted per company, REITs FFO, USD): forward 12M growth minus
             previous 12M growth, each capped at +/-100%. Quarter-end data, carried forward.
Each pillar is ranked across the group set (1 = lowest), and the weighted ranks are averaged (BI weights for
sectors; equal weights over the three pillars for baskets). Backtest: quarterly long/short, top 3 at 50/30/20, bottom 3 at -50/-30/-20.
"""
from collections.abc import Sequence

import numpy as np
import pandas as pd

from app.sector_breadth import (NAMES, _cells, _coded_members, _id_universe, _membership_codes, membership_on,
                                weekly_eps)
from app.sector_inputs import ALIASES, HOME, ParsedArchive, ParsedPull, order_pulls

SECTORS = ["S5ENRS Index", "S5MATR Index", "S5INDU Index", "S5COND Index", "S5CONS Index", "S5HLTH Index",
           "S5FINL Index", "S5INFT Index", "S5TELS Index", "S5UTIL Index", "S5RLST Index"]
BASKETS = ["GSTMTSFT Index", "GSTMTDAT Index", "GSXUROBO Index", "GSENEPOW Index", "GSXUDFNS Index",
           "GSXULOCN Index", "GSCBSMHX Index", "GSXURNEW Index", "GSTMTAIR Index", "GSTMTAIS Index"]
PILLARS = ["momentum", "revisions", "trend"]                 # baskets (themes)
SECTOR_PILLARS = PILLARS + ["value"]                         # sectors: BI's full 4-pillar model
# BI weights (momentum, revision breadth, earnings trend, relative value); others 25 each
BI_WEIGHTS = {"S5ENRS Index": (20, 40, 20, 20), "S5INFT Index": (30, 30, 30, 10), "S5UTIL Index": (30, 10, 30, 30)}
# BI's relative-value metric per sector (all yields: higher = cheaper)
VALUE_METRIC = {"S5ENRS Index": "EBITDA", "S5MATR Index": "EBITDA", "S5INDU Index": "EBITDA",
                "S5COND Index": "EBITDA", "S5TELS Index": "EBITDA", "S5CONS Index": "Sales", "S5HLTH Index": "Sales",
                "S5INFT Index": "Sales", "S5FINL Index": "Book", "S5RLST Index": "Book", "S5UTIL Index": "Earnings"}
VALUE_YEARS = 5                                              # z-score vs the last 20 quarter-end ratios
MIN_MEMBERS = 20          # baskets below this are flagged
LS_WEIGHTS = [0.5, 0.3, 0.2]


def weights(group: str, n: int = 4) -> np.ndarray:
    """Pillar weights for a group: BI's 4 for sectors; the first 3 rescaled when there is no value pillar."""
    w = np.array(BI_WEIGHTS.get(group, (25, 25, 25, 25))[:n], dtype=float)
    return w / w.sum()


# ---------------------------------------------------------------- momentum
def _newest_first(frames: list) -> pd.DataFrame:
    """Combine frames listed newest first; on overlapping dates the newer value wins."""
    out = frames[0]
    for f in frames[1:]:
        out = out.combine_first(f)
    return out.sort_index()


def total_return(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame:
    """Daily total-return index: archive, then each refresh pull chain-linked onto it. Bloomberg rebases
    TOT_RETURN_INDEX_GROSS_DVDS to the start of each request, so a refresh pull is rescaled per index by its
    median ratio to the existing series on the overlapping dates (constant to ~1e-4) before it is added."""
    frames = [p.total_return for p in order_pulls(pulls)] + [archive.total_return]
    out = frames[-1]                                    # archive
    for new in reversed(frames[:-1]):                   # oldest refresh first
        ratio = (out.reindex(new.index) / new).median()  # per index; NaN where there is no overlap
        new = new.mul(ratio.reindex(new.columns))
        out = new.combine_first(out)
    return out.sort_index()


def momentum(tr: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame:
    tr = tr.ffill()
    end = tr.reindex(dates - pd.Timedelta(days=14), method="ffill").values
    start = tr.reindex(dates - pd.Timedelta(days=180), method="ffill").values
    return pd.DataFrame(end / start - 1, index=dates, columns=tr.columns)


# ---------------------------------------------------------------- revision breadth
def _revisions(eps: dict, pit: pd.DataFrame, ids: pd.Index, groups: pd.Index) -> pd.DataFrame:
    """revisions() on a membership frame of codes (group, date_pos, id): see sector_breadth for the codes. His long
    (date, id, rev) rows are held as a dense (date, id) table (a date lies in one year, so it names one revision per
    ID), and 'merge on (date, id)' is a lookup into it."""
    grid = next(iter(eps.values())).index
    table = np.full((len(grid), len(ids)), np.nan)
    for y in sorted(eps):
        if y + 1 not in eps:
            continue
        a, b = eps[y], eps[y + 1].reindex(index=eps[y].index, columns=eps[y].columns)
        d = a.index[a.index.year == y]
        if d.empty:
            continue
        # his steps, on the rows of this year only: every row is weighted by its own date's w1, so computing blend and
        # prev for all the weeks and then taking .loc[d] gives the same numbers as computing them for d alone (and
        # keeps ~4/5 of every wide temporary out of memory)
        w1 = pd.Series(np.clip((pd.Timestamp(f"{y}-12-31") - d).days / 365, 0, 1), index=d)
        a_d, a_13 = a.loc[d], a.shift(13).loc[d]
        now = a_d.mul(w1, axis=0) + b.loc[d].mul(1 - w1, axis=0)
        # same weights 13 weeks earlier: same forward window, estimates as of 3 months before
        prev = a_13.mul(w1, axis=0) + b.shift(13).loc[d].mul(1 - w1, axis=0)
        # early in the year the 3-month-back estimate for next year predates our pull (Hist tabs start each
        # December); next year's weight is < 10% then, so use this year's revision alone
        only = prev.isna() & a_13.notna() & a_d.notna()
        now, prev = now.mask(only, a_d), prev.mask(only, a_13)
        rev = (now - prev) / prev.abs()
        rev = rev.where(prev != 0)
        # his rev.stack().dropna() keeps only dates and IDs with a revision (pandas 3 keeps NaN in stack, pandas 2
        # dropped it), so rev_n counts only companies with an estimate: NaN stays NaN here, and the lookup skips it
        table[np.ix_(a.index.get_indexer(d), ids.get_indexer(rev.columns))] = rev.to_numpy()
    known = pit["id"].to_numpy() >= 0
    found = table[pit["date_pos"].to_numpy(), np.where(known, pit["id"].to_numpy(), 0)]
    found[~known] = np.nan
    row = np.flatnonzero(~np.isnan(found))
    n_dates = len(grid)
    key = pit["group"].to_numpy()[row].astype(np.int64) * n_dates + pit["date_pos"].to_numpy()[row]
    cells, n, p25, median = _cells(key, found[row])
    index = pd.MultiIndex.from_arrays([groups.take(cells // n_dates), grid.take(cells % n_dates)],
                                      names=["group", "date"])
    return pd.DataFrame({"revisions": p25, "rev_median": median, "rev_n": n}, index=index)


def revisions(eps: dict, pit: pd.DataFrame) -> pd.DataFrame:
    """25th percentile per group and date of company revisions to the blended 12M-forward estimate."""
    ids, groups = _id_universe(eps), pd.Index(sorted(pit["group"].unique()))
    grid = next(iter(eps.values())).index
    coded = pd.DataFrame({"group": groups.get_indexer(pit["group"]).astype(np.int16),
                          "date_pos": grid.get_indexer(pit["date"]).astype(np.int32),
                          "id": ids.get_indexer(pit["id"]).astype(np.int32)})
    return _revisions(eps, coded, ids, groups)


# ---------------------------------------------------------------- earnings trend
def _fx(ccy_new: dict, archive: ParsedArchive, pulls: Sequence[ParsedPull]):
    """(currency per company, FX table units-per-USD): archive ADR/FX file + refresh pulls, or (None, None)."""
    frames = [p.bdh["FX"] for p in order_pulls(pulls) if "FX" in p.bdh]
    ccy = dict(archive.currency)
    frames.append(archive.fx)
    if not frames:
        return None, None
    fx = _newest_first(frames).ffill()
    fx.columns = [c[3:6] for c in fx.columns]
    return {**ccy, **ccy_new}, fx


TREND_VALUES = [f"v{k}" for k in range(12)]


def trend_table(rows) -> pd.DataFrame:
    """(date, id, items) trend rows as columns: date, id, the GAAP flag (item 6) and items 0-11 as float, read as his loop's
    num() reads them (int or float -> float, anything else -> NaN). The consolidated state stores its trend rows this way:
    as tuples they were the largest part of its memory."""
    num = lambda v: float(v) if isinstance(v, (int, float)) else np.nan
    rows = list(rows)
    cols = {"date": [r[0] for r in rows], "id": [r[1] for r in rows],
            "gaap": [isinstance(r[2][6], str) and r[2][6].upper().startswith("GAAP") for r in rows]}
    for k, c in enumerate(TREND_VALUES):
        cols[c] = [num(r[2][k]) for r in rows]
    return pd.DataFrame(cols)


def trend_inputs(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame:
    """Per company and calculation date: prev / cur / fwd net income in USD (REITs: FFO x shares). Archive
    quarter-ends + one 'today' per refresh pull (which also carries currency and industry group). `archive.trend` is
    either the parsed rows or, in a consolidated state, already a trend_table."""
    reit = set(archive.reit_ids)
    parts = [archive.trend if isinstance(archive.trend, pd.DataFrame) else trend_table(archive.trend)]
    ccy_new = {}
    for p in order_pulls(pulls):
        for date, i, items in p.trend:
            if isinstance(items[12], str) and len(items[12]) == 3:
                ccy_new[i] = items[12]
            if str(items[13]).startswith("6010"):
                reit.add(i)
        parts.append(trend_table(p.trend))
    nonempty = [part for part in parts if len(part)]
    f = pd.concat(nonempty, ignore_index=True) if nonempty else parts[0]

    v = f[TREND_VALUES].to_numpy(dtype=float)
    ni = np.where(f["gaap"].to_numpy(dtype=bool)[:, None], v[:, 3:6], v[:, 0:3])
    ids = f["id"].astype(object)
    is_reit = ids.isin(reit).to_numpy() & ~np.isnan(v[:, 8])
    ni = np.where(is_reit[:, None], np.column_stack([v[:, 7] * v[:, 11], v[:, 8] * v[:, 10], v[:, 9] * v[:, 10]]), ni)
    # re-domiciled companies appear under the old and the current ID: count them once, preferring the current ID
    t = (pd.DataFrame({"date": f["date"].to_numpy(), "id": ids.map(lambda i: ALIASES.get(i, i)).to_numpy(),
                       "old_id": ids.isin(set(ALIASES)).to_numpy(), "prev": ni[:, 0], "cur": ni[:, 1], "fwd": ni[:, 2]})
         .sort_values("old_id", kind="stable").drop_duplicates(["date", "id"]).drop(columns="old_id"))
    ccy, fx = _fx(ccy_new, archive, pulls)
    if ccy is None:     # no currency data yet: leave out the foreign reporters rather than mix currencies
        t = t[~t["id"].isin(set(HOME) - {"BRK/B UN Equity"})]
    else:
        c = t["id"].map(ccy).fillna("USD")
        rate = [1.0 if k == "USD" or k not in fx else fx[k].asof(d) for k, d in zip(c, t["date"])]
        t[["prev", "cur", "fwd"]] = t[["prev", "cur", "fwd"]].div(rate, axis=0)
    return t.dropna()


def _growth(new, old):
    g = np.where(old < 0, (new - old) / np.abs(old), new / old - 1)
    return np.clip(g, -1, 1)


def trend(t: pd.DataFrame, mem: pd.DataFrame) -> pd.DataFrame:
    pit = membership_on(mem, pd.DatetimeIndex(sorted(t["date"].unique())))
    m = pit.merge(t, on=["date", "id"])
    # share classes of one company (GOOG/GOOGL, FOX/FOXA, NWS/NWSA) carry identical company net income
    m = m.drop_duplicates(["group", "date", "prev", "cur", "fwd"])
    s = m.groupby(["group", "date"])[["prev", "cur", "fwd"]].sum()
    s["fwd_growth"], s["prev_growth"] = _growth(s["fwd"], s["cur"]), _growth(s["cur"], s["prev"])
    s["trend"] = s["fwd_growth"] - s["prev_growth"]
    return s[["trend", "fwd_growth", "prev_growth"]]


# ---------------------------------------------------------------- relative value (sectors)
def _value_tab(name: str, archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame:
    """Index-level BDH series, newest first: refresh pulls, then the Nov-2026 value archive (or the main archive
    for Fwd PE)."""
    tabs = [p.bdh[name] for p in order_pulls(pulls) if name in p.bdh]
    if name == "Fwd PE (BDH)":
        tabs.append(archive.fwd_pe)
    elif name in archive.value:
        tabs.append(archive.value[name])
    return _newest_first(tabs)


def value_inputs(archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame:
    """Weekly sector valuation yield relative to the S&P 500's, per BI's sector metric:
    fwd EBITDA / P, fwd Sales / P (blended 12M forward), Book / P, fwd Earnings / P."""
    px = _value_tab("Price (BDH)", archive, pulls)
    y = {"EBITDA": _value_tab("EBITDA (BDH)", archive, pulls) / px,
         "Sales": _value_tab("Sales (BDH)", archive, pulls) / px,
         "Book": 1 / _value_tab("PB (BDH)", archive, pulls), "Earnings": 1 / _value_tab("Fwd PE (BDH)", archive, pulls)}
    y = {k: v.where(v > 0) for k, v in y.items()}
    rel = pd.DataFrame({g: y[m][g] / y[m]["SPX Index"] for g, m in VALUE_METRIC.items()})
    return rel.sort_index()


def value(rel: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame:
    """BI relative value: (ratio now - mean) / std of the ratio at the last 20 quarter-ends (5 years)."""
    rel = rel.ffill()
    qe = pd.date_range(rel.index.min(), dates.max(), freq="QE")
    q = rel.reindex(rel.index.union(qe)).ffill().reindex(qe)
    n = 4 * VALUE_YEARS
    rows = []
    for d in dates:
        hist = q[q.index <= d].tail(n)
        now = rel[rel.index <= d].iloc[-1] if (rel.index <= d).any() else pd.Series(dtype=float)
        ok = hist.count() >= n
        z = ((now - hist.mean()) / hist.std()).where(ok)
        rows.append(pd.DataFrame({"date": d, "group": z.index, "value": z.values, "value_ratio": now.reindex(z.index).values}))
    out = pd.concat(rows, ignore_index=True)
    out["value_metric"] = out["group"].map(VALUE_METRIC)
    return out


# ---------------------------------------------------------------- scores
def scores(hist: pd.DataFrame, members: pd.DataFrame, archive: ParsedArchive,
           pulls: Sequence[ParsedPull]) -> pd.DataFrame:
    return scores_of(weekly_eps(hist), members, archive, pulls)


def scores_of(eps: dict, members: pd.DataFrame, archive: ParsedArchive, pulls: Sequence[ParsedPull]) -> pd.DataFrame:
    """scores from the weekly frames, which the breadth model shares (so they are built once)."""
    mem = members
    grid = eps[max(eps)].index
    dates = grid[grid >= "2022-01-01"]
    ids, groups = _id_universe(eps), pd.Index(sorted(mem["group"].unique()))
    pit = _membership_codes(_coded_members(mem, ids, groups), dates, grid.get_indexer(dates))

    rev = _revisions(eps, pit, ids, groups)
    # pandas 3 keeps NaN in stack (pandas 2 dropped it): a group-date with no total-return value is not a row
    mom = momentum(total_return(archive, pulls), dates).stack().dropna().rename("momentum")
    mom.index.names = ["date", "group"]
    tr = trend(trend_inputs(archive, pulls), mem).reset_index().sort_values("date")
    tr["trend_date"] = tr["date"]
    df = rev.join(mom.swaplevel(), how="outer").reset_index()
    df = df[df["date"].isin(dates)].sort_values("date")
    df = pd.merge_asof(df, tr, on="date", by="group", direction="backward")
    n = pit.groupby(["group", "date_pos"]).size().rename("members").reset_index()
    n = pd.DataFrame({"group": groups.take(n["group"]), "date": grid.take(n["date_pos"]), "members": n["members"]})
    df = df.merge(n, on=["group", "date"], how="left")
    df = df.merge(value(value_inputs(archive, pulls), dates), on=["date", "group"], how="left")

    out = []
    for universe, groups, pillars in (("Sectors", SECTORS, SECTOR_PILLARS), ("Baskets", BASKETS, PILLARS)):
        d = df[df["group"].isin(groups)].dropna(subset=pillars).copy()
        for p in pillars:
            d[f"{p}_rank"] = d.groupby("date")[p].rank(method="min")
        w = np.vstack(d["group"].map(lambda g: weights(g, len(pillars))))
        # rounded so exact ties (e.g. 24/3 vs 2.5+5+0.5) are not split by floating-point noise
        d["score"] = (d[[f"{p}_rank" for p in pillars]].values * w).sum(axis=1).round(9)
        d["overall_rank"] = d.groupby("date")["score"].rank(method="min", ascending=False)
        d["universe"] = universe
        out.append(d)
    out.append(df[df["group"] == "SPX Index"].assign(universe="Benchmark"))     # reference row, not ranked
    s = pd.concat(out, ignore_index=True)
    s.insert(1, "name", s["group"].map(NAMES))
    s["small"] = (s["universe"] == "Baskets") & (s["members"] < MIN_MEMBERS)
    return s


# ---------------------------------------------------------------- backtest
def ls_weights(sc: pd.Series) -> pd.Series:
    """Top 3 at 50/30/20, bottom 3 at -50/-30/-20; ties share the lower slot, then each side rescales to 100%."""
    w = pd.Series(0.0, index=sc.index)
    for sign, r in ((1, sc.rank(method="min", ascending=False)), (-1, sc.rank(method="min"))):
        side = r[r <= 3].map(lambda k: LS_WEIGHTS[int(k) - 1])
        w[side.index] += sign * side / side.sum()
    return w


def backtest(s: pd.DataFrame, tr: pd.DataFrame) -> pd.DataFrame:
    qe = pd.date_range("2022-03-31", s["date"].max(), freq="QE")
    rows = []
    for universe, d in s[s["universe"] != "Benchmark"].groupby("universe"):
        for a, b in zip(qe[:-1], list(qe[1:-1]) + [min(qe[-1], s["date"].max())]):
            snap = d[d["date"] <= a]
            snap = snap[snap["date"] == snap["date"].max()].set_index("group")
            if len(snap) < 6:
                continue
            px = tr[snap.index].ffill()
            ret = px.asof(b) / px.asof(a) - 1
            w = ls_weights(snap["score"])
            top = snap["overall_rank"] <= 3
            rows.append({"universe": universe, "start": a.date(), "end": b.date(), "n": len(snap),
                         "long_short": float((w * ret).sum()), "top3": ret[top].mean(),
                         "equal_all": ret.mean(), "spx": float(tr["SPX Index"].asof(b) / tr["SPX Index"].asof(a) - 1)})
    return pd.DataFrame(rows)
