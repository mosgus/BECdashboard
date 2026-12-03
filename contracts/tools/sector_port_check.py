"""Planner-run exact check of the Sectors & Themes port against the coworker's own code (contracts 0225+).

Two halves, because his code needs pandas 2.2.3 and the backend runs pandas 3:

  /tmp/ms2_venv/bin/python contracts/tools/sector_port_check.py ref      # his readers -> /tmp/sector_ref.pkl
  cd backend && DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_port_check.py inputs   # 0225 readers vs ref
  cd backend && DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_port_check.py breadth  # 0226 group_metrics vs ref
  cd backend && DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_port_check.py rotation # 0227 scores + backtest vs ref

Setup (lost on reboot; rebuild like this):
  - /tmp/ms2_probe: copy of "reference files/new integration/Market Scorecards 2" with code/, 2_data/ (cp -Rp keeps
    the 2026-11-11 archive mtimes his code dates by) and the three Sector_Theme_Update_* pulls in
    "1_terminal/saved pulls". Rename ..._2026-12-02_Values.xlsx to ..._values.xlsx: his glob is case-sensitive
    off Windows and would silently skip it.
  - /tmp/ms2_venv: python3.13 -m venv, then pip install pandas==2.2.3 openpyxl==3.1.5 (his requirements.txt).
pandas 2 pickles load in pandas 3, which is what lets the halves talk.
"""
import pickle
import resource
import sys
import time
from pathlib import Path

PROBE = Path("/tmp/ms2_probe")
PULLS = PROBE / "1_terminal" / "saved pulls"
DATA = PROBE / "2_data"
REF = Path("/tmp/sector_ref.pkl")
ARCHIVE = {"main": "Sector_Basket_Bloomberg_values.xlsx", "topup": "Sector_Basket_Topup_values.xlsx",
           "bi": "Sector_Basket_BI_values.xlsx", "adr_fx": "Sector_Basket_ADR_FX_values.xlsx",
           "value": "Sector_Value_Pull_values.xlsx"}
BDH_TABS = ("Fwd PE (BDH)", "Price (BDH)", "EBITDA (BDH)", "Sales (BDH)", "PB (BDH)", "FX")
VALUE_TABS = ("Price (BDH)", "EBITDA (BDH)", "Sales (BDH)", "PB (BDH)")


def ref() -> None:
    sys.path[:0] = [str(PROBE / "code"), str(PROBE / "code" / "breadth")]
    import openpyxl
    import bbg_groups as bg
    import bi_rotation as m

    def book(p):
        return openpyxl.load_workbook(p, read_only=True, data_only=True)

    out = {"hist": bg.load_hist(), "members": bg.load_members(), "pull_order": [p.name for p in bg.update_files()],
           "pulls": {}, "group_metrics": bg.group_metrics()}
    out["scores"] = m.scores()
    out["backtest"] = m.backtest(out["scores"], m.total_return())
    for f in bg.update_files():
        wb = book(f)
        d = bg.update_date(wb)
        out["pulls"][f.name] = {
            "pulled": d,
            "members": bg._members_tab(wb["Members today"], d),
            "bdh": {n: m._bdh_tab(wb[n]) for n in BDH_TABS if n in wb.sheetnames},
            "total_return": m._bdh_tab(wb["Total Return"], "TOT_RETURN_INDEX_GROSS_DVDS"),
            "trend": list(m._trend_blocks(wb["Trend today"], d, 14)),
        }
    wb_bi, wb_main, wb_adr, wb_val = book(bg.BI), book(bg.MAIN), book(bg.ADR_FX), book(bg.VALUE)
    today = bg.pd.Timestamp("2026-11-11")
    trend = []
    for ws in wb_bi.worksheets:
        if ws.title.startswith("Trend 20"):
            trend += list(m._trend_blocks(ws, today, 12))
    out["archive"] = {
        "fwd_pe": m._bdh_tab(wb_main["Fwd PE (BDH)"]),
        "total_return": m._bdh_tab(wb_bi["Total Return"], "TOT_RETURN_INDEX_GROSS_DVDS"),
        "reit_ids": {r[2] for r in wb_bi["IDs"].iter_rows(min_row=2, values_only=True)
                     if isinstance(r[2], str) and str(r[3]).startswith("6010")},
        "trend": trend,
        "currency": {r[2]: r[3] for r in wb_adr["Currency"].iter_rows(min_row=3, values_only=True)
                     if isinstance(r[2], str) and r[2].endswith("Equity")},
        "fx": m._bdh_tab(wb_adr["FX"]),
        "value": {n: m._bdh_tab(wb_val[n]) for n in VALUE_TABS if n in wb_val.sheetnames},
    }
    REF.write_bytes(pickle.dumps(out))
    print(f"wrote {REF}: hist {out['hist'].shape}, members {out['members'].shape}, pulls {out['pull_order']}")


def _norm(df):
    """Object/str and datetime unit differences are pandas-version noise, not data."""
    import pandas as pd
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].astype("datetime64[ns]")
        elif df[c].dtype == object or pd.api.types.is_string_dtype(df[c]):
            df[c] = df[c].astype(object)
    df.columns = pd.Index(list(df.columns), dtype=object)  # pandas 3 makes text labels str, pandas 2 object
    if isinstance(df.index, pd.DatetimeIndex):
        df.index = df.index.astype("datetime64[ns]")
    return df


def inputs() -> int:
    import pandas as pd
    sys.path.insert(0, str(Path.cwd()))
    from app.sector_inputs import load_hist, load_members, order_pulls, parse_archive, parse_pull

    r = pickle.loads(REF.read_bytes())
    t0 = time.perf_counter()
    archive = parse_archive({k: (DATA / v).read_bytes() for k, v in ARCHIVE.items()})
    t_archive = time.perf_counter() - t0
    pulls = {p.name: parse_pull(p.read_bytes()) for p in sorted(PULLS.glob("Sector_Theme_Update_*"))}
    ours_hist, ours_members = load_hist(archive, list(pulls.values())), load_members(archive, list(pulls.values()))
    elapsed = time.perf_counter() - t0
    fails: list[str] = []

    def frame(name, theirs, ours, numeric_fpr=False):
        a, b = _norm(theirs), _norm(ours)
        if numeric_fpr:
            a["fpr"] = a["fpr"].astype("int64")
        try:
            pd.testing.assert_frame_equal(a, b, check_dtype=False, check_index_type=False, check_freq=False)
            print(f"  IDENTICAL {name} {b.shape}")
        except AssertionError as e:
            fails.append(name)
            print(f"  DIFFERS   {name}: {str(e).splitlines()[0:4]}")

    def same(name, theirs, ours):
        ok = theirs == ours
        print(f"  {'IDENTICAL' if ok else 'DIFFERS  '} {name} ({len(ours)})")
        if not ok:
            fails.append(name)

    print("merged:")
    frame("load_hist (index included)", r["hist"], ours_hist, numeric_fpr=True)
    frame("load_members (index included)", r["members"], ours_members)
    pulled_of = {n: p.pulled for n, p in pulls.items()}
    same("pull order", r["pull_order"], sorted(pulls, key=lambda n: pulled_of[n], reverse=True))
    same("order_pulls dates", [r["pulls"][n]["pulled"] for n in r["pull_order"]], [p.pulled for p in order_pulls(pulls.values())])
    for name, rp in r["pulls"].items():
        ours = pulls[name]
        print(f"pull {name}:")
        same("pulled", [rp["pulled"]], [ours.pulled])
        frame("members", pd.DataFrame(rp["members"], columns=["group", "asof", "id"]), ours.members)
        same("bdh tab set", sorted(rp["bdh"]), sorted(ours.bdh))
        for tab in rp["bdh"]:
            frame(f"bdh[{tab}]", rp["bdh"][tab], ours.bdh[tab])
        frame("total_return", rp["total_return"], ours.total_return)
        same("trend", [(d, i, tuple(x)) for d, i, x in rp["trend"]], ours.trend)
    a = r["archive"]
    print("archive:")
    for key in ("fwd_pe", "total_return", "fx"):
        frame(key, a[key], getattr(archive, key))
    same("value tab set", sorted(a["value"]), sorted(archive.value))
    for tab in a["value"]:
        frame(f"value[{tab}]", a["value"][tab], archive.value[tab])
    same("reit_ids", a["reit_ids"], set(archive.reit_ids))
    same("currency", a["currency"], archive.currency)
    same("trend", [(d, i, tuple(x)) for d, i, x in a["trend"]], archive.trend)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_mb = peak / 1e6 if sys.platform == "darwin" else peak / 1e3
    print(f"\nparse_archive {t_archive:.1f} s; archive + 3 pulls + merges {elapsed:.1f} s; peak RSS {peak_mb:.0f} MB")
    print("RESULT:", "ALL IDENTICAL" if not fails else f"{len(fails)} DIFFER: {fails}")
    return 1 if fails else 0


def _parsed():
    sys.path.insert(0, str(Path.cwd()))
    from app.sector_inputs import load_hist, load_members, parse_archive, parse_pull
    archive = parse_archive({k: (DATA / v).read_bytes() for k, v in ARCHIVE.items()})
    pulls = [parse_pull(p.read_bytes()) for p in sorted(PULLS.glob("Sector_Theme_Update_*"))]
    return load_hist(archive, pulls), load_members(archive, pulls)


def breadth() -> int:
    """Contract 0226: sector_breadth.group_metrics on our parsed inputs vs his unrounded group_metrics()."""
    import pandas as pd
    sys.path.insert(0, str(Path.cwd()))
    from app.sector_breadth import group_metrics
    r = pickle.loads(REF.read_bytes())
    if "group_metrics" not in r:
        sys.exit("ref pickle predates the breadth mode: re-run `ref`")
    hist, members = _parsed()
    t0 = time.perf_counter()
    ours = group_metrics(hist, members)
    elapsed = time.perf_counter() - t0
    a, b = _norm(r["group_metrics"]).reset_index(drop=True), _norm(ours).reset_index(drop=True)
    print(f"group_metrics: ref {a.shape}, ours {b.shape}, {elapsed:.1f} s")
    try:
        pd.testing.assert_frame_equal(a, b, check_dtype=False, check_exact=True)
        print("RESULT: IDENTICAL (exact, NaN positions included)")
        return 0
    except AssertionError as e:
        print("RESULT: DIFFERS:", "\n".join(str(e).splitlines()[:8]))
        return 1


def rotation() -> int:
    """Contract 0227: sector_rotation.scores / backtest on our parsed inputs vs his unrounded output.
    Exact on every column except `value` (BI relative-value z-score), held to abs 1e-12: pandas 3's mean/std reductions differ from
    pandas 2's in the last bits (max seen 9e-15; plain numpy matches neither), and no rank, score or overall_rank changes."""
    import numpy as np
    import pandas as pd
    sys.path.insert(0, str(Path.cwd()))
    from app.sector_inputs import load_hist, load_members, parse_archive, parse_pull
    from app.sector_rotation import backtest, scores, total_return
    r = pickle.loads(REF.read_bytes())
    if "scores" not in r:
        sys.exit("ref pickle predates the rotation mode: re-run `ref`")
    archive = parse_archive({k: (DATA / v).read_bytes() for k, v in ARCHIVE.items()})
    pulls = [parse_pull(p.read_bytes()) for p in sorted(PULLS.glob("Sector_Theme_Update_*"))]
    hist, members = load_hist(archive, pulls), load_members(archive, pulls)
    t0 = time.perf_counter()
    s = scores(hist, members, archive, pulls)
    bt = backtest(s, total_return(archive, pulls))
    elapsed = time.perf_counter() - t0
    fails = 0
    for name, a, b, loose in (("scores", r["scores"], s, ["value"]), ("backtest", r["backtest"], bt, [])):
        a, b = _norm(a).reset_index(drop=True), _norm(b).reset_index(drop=True)
        print(f"{name}: ref {a.shape}, ours {b.shape}")
        try:
            pd.testing.assert_frame_equal(a.drop(columns=loose), b.drop(columns=loose), check_dtype=False, check_exact=True)
            for c in loose:
                d = float(np.nanmax(np.abs(a[c].astype(float).values - b[c].astype(float).values)))
                same_nan = bool((a[c].isna() == b[c].isna()).all())
                ok = d <= 1e-12 and same_nan
                print(f"  {c}: max abs diff {d:.2e}, NaN positions equal {same_nan} -> {'OK' if ok else 'FAIL'}")
                fails += not ok
            print(f"  IDENTICAL (exact{' except ' + ', '.join(loose) if loose else ''})")
        except AssertionError as e:
            fails += 1
            print("  DIFFERS:", "\n".join(str(e).splitlines()[:8]))
    print(f"scores + backtest {elapsed:.1f} s")
    print("RESULT:", "IDENTICAL" if not fails else f"{fails} FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "ref":
        ref()
    elif mode == "inputs":
        sys.exit(inputs())
    elif mode == "breadth":
        sys.exit(breadth())
    elif mode == "rotation":
        sys.exit(rotation())
    else:
        sys.exit("usage: sector_port_check.py ref|inputs|breadth|rotation")
