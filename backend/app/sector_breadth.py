"""Weekly earnings revision breadth for sectors and themes."""
import numpy as np
import pandas as pd

UNCH_TOL = 0.001
SHORT, LONG = 4, 13            # weeks
NAMES: dict[str, str] = {"SPX Index": "S&P 500", "S5INFT Index": "Information Technology", "S5FINL Index": "Financials",
         "S5HLTH Index": "Health Care", "S5COND Index": "Consumer Discretionary",
         "S5TELS Index": "Communication Services", "S5INDU Index": "Industrials",
         "S5CONS Index": "Consumer Staples", "S5ENRS Index": "Energy", "S5UTIL Index": "Utilities",
         "S5MATR Index": "Materials", "S5RLST Index": "Real Estate",
         "GSTMTSFT Index": "GS Software", "GSTMTDAT Index": "GS AI Data Centers",
         "GSXUROBO Index": "GS Robotics/Automation", "GSENEPOW Index": "GS Power Up America",
         "GSXUDFNS Index": "GS Defense", "GSXULOCN Index": "GS Low Income Consumer",
         "GSCBSMHX Index": "GS AI Semis", "GSXURNEW Index": "GS Renewables", "GSTMTAIR Index": "GS AI At Risk",
         "GSTMTAIS Index": "GS AI Software"}


def weekly_eps(h: pd.DataFrame) -> dict:
    last = pd.Timestamp(h["date"].max())
    grid = pd.date_range(h["date"].min(), last, freq="W-FRI").union([last])
    out = {}
    for y, g in h.groupby("fpr"):
        w = g.pivot_table(index="date", columns="id", values="eps", aggfunc="last").sort_index()
        out[y] = w.reindex(w.index.union(grid)).ffill(limit=1).reindex(grid)
    return out


def cy1_year(d: pd.Timestamp) -> int:
    return d.year if (d.month, d.day) >= (3, 15) else d.year - 1


def cy1_weight(dates) -> pd.Series:
    d = pd.to_datetime(pd.Series(dates))
    end = pd.to_datetime(d.map(lambda x: f"{cy1_year(x)}-12-31"))
    return ((end - d).dt.days / 365).clip(0, 1).set_axis(pd.Series(dates).index)


def revisions(eps: dict, weeks: int) -> pd.DataFrame:
    out = []
    for y, w in eps.items():
        chg = (w - w.shift(weeks)) / w.shift(weeks).abs().clip(lower=0.01)
        s = chg.stack().dropna().rename("chg").reset_index().rename(columns={"level_0": "date"})
        # pandas 3 retains NaNs in stack; drop them to preserve the original counts.
        s["cy"] = s["date"].map(cy1_year).rsub(y).add(1)
        out.append(s[s["cy"].isin([1, 2])])
    return pd.concat(out, ignore_index=True)


def membership_on(mem: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame:
    snaps = np.sort(mem["asof"].unique())
    pos = np.searchsorted(snaps, dates.values, side="right") - 1
    use = pd.DataFrame({"date": dates, "asof": snaps[np.clip(pos, 0, None)]})
    return use.merge(mem, on="asof")[["group", "date", "id"]]


def group_metrics(hist: pd.DataFrame, members: pd.DataFrame) -> pd.DataFrame:
    eps = weekly_eps(hist)
    short, long_ = revisions(eps, SHORT), revisions(eps, LONG)
    dates = pd.DatetimeIndex(sorted(short["date"].unique()))
    pit = membership_on(members, dates)

    s = pit.merge(short, on=["date", "id"])
    s = s.assign(up=s["chg"] > UNCH_TOL, down=s["chg"] < -UNCH_TOL)
    b = s.groupby(["group", "date", "cy"]).agg(n=("chg", "size"), up=("up", "sum"), down=("down", "sum"))
    b["net"] = (b["up"] - b["down"]) / b["n"]

    q = pit.merge(long_, on=["date", "id"]).groupby(["group", "date", "cy"])["chg"]
    b = b.join(pd.DataFrame({"p25": q.quantile(0.25), "median": q.median()}), how="outer")
    w = b.unstack("cy")
    w.columns = [f"{k}_CY{c}" for k, c in w.columns]
    w = w.reset_index()
    w1 = cy1_weight(w["date"])
    for k in ("net", "p25", "median"):
        a, b2 = w[f"{k}_CY1"], w[f"{k}_CY2"]
        w[k] = (w1 * a + (1 - w1) * b2).fillna(a.where(b2.isna())).fillna(b2.where(a.isna()))
    w.insert(1, "name", w["group"].map(NAMES))
    return w
