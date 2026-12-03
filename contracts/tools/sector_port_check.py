"""Planner-run exact check of the Sectors & Themes port against the coworker's own code (contracts 0225+).

Two halves, because his code needs pandas 2.2.3 and the backend runs pandas 3:

  /tmp/ms2_venv/bin/python contracts/tools/sector_port_check.py ref      # his readers -> /tmp/sector_ref.pkl
  cd backend && DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_port_check.py inputs   # 0225 readers vs ref
  cd backend && DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_port_check.py breadth  # 0226 group_metrics vs ref
  cd backend && DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_port_check.py rotation # 0227 scores + backtest vs ref
  cd backend && DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_port_check.py page     # 0228 snapshot JSON vs his page inputs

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


def _capture_page() -> dict:
    """Run his sector_scorecard.universe_panel (pandas 2, his CSVs) and record what each drawing function received."""
    import pandas as pd
    import sector_scorecard as sc
    s, br, pe = sc.load()
    names_fn = ("table_html", "bars_svg", "rank_history_svg", "breadth_heatmap_svg", "small_multiples")
    orig = {k: getattr(sc, k) for k in names_fn}
    cap = {}
    for u in sc.UNIVERSES:
        rec = {"bars": {}, "sm": [], "pe": pe}
        def table_html(d, st, universe, rec=rec):
            rec["d"], rec["st"] = d.copy(), st.copy()
            return orig["table_html"](d, st, universe)
        def bars_svg(d, st, col, rec=rec):
            rec["bars"][col] = d[col].sort_values(ascending=False).index.tolist()
            return orig["bars_svg"](d, st, col)
        def rank_history_svg(hist, status, names, n, rec=rec):
            rec.update(hist=hist.copy(), hstat=status.copy(), names=names.copy(), n=n)
            return orig["rank_history_svg"](hist, status, names, n)
        def breadth_heatmap_svg(w, names, rec=rec):
            rec["me"] = w.copy()
            return orig["breadth_heatmap_svg"](w, names)
        def small_multiples(series, lo, hi, fmt, ref, mean, labels=None, sym=False, rec=rec):
            rec["sm"].append({"series": {k: v.copy() for k, v in series.items()}, "ref": ref, "mean": mean, "sym": sym})
            return orig["small_multiples"](series, lo, hi, fmt, ref, mean, labels, sym)
        for k, f in (("table_html", table_html), ("bars_svg", bars_svg), ("rank_history_svg", rank_history_svg),
                     ("breadth_heatmap_svg", breadth_heatmap_svg), ("small_multiples", small_multiples)):
            setattr(sc, k, f)
        try:
            html = sc.universe_panel(u, s, br, pe)
        finally:
            for k in names_fn:
                setattr(sc, k, orig[k])
        d, st = rec["d"], rec["st"]
        pil, n = sc.pillars_of(d), len(d)
        rec["subtitle"] = html.split('<div class="sub">', 1)[1].split("</div>", 1)[0]
        rec["tips"] = {(g, c): sc.tooltip(c, pd.concat([d.loc[g], st.loc[g], pd.Series({"group": g})]), n, pil)
                       for g in d.index for c in ["overall"] + pil}
        rec["bar_text"] = {(g, q): sc.fmt(q, d.at[g, q]) for g in d.index for q in pil}
        rec["colors"] = rec["me"].map(lambda v: None if pd.isna(v) else sc._div_color(v))
        cap[u] = rec
    return cap


def _his_ranges(x, ref, sym):
    """His small_multiples range and tick logic, copied verbatim (W=240, H=120, T=8, B=18)."""
    import numpy as np
    T, ih = 8, 120 - 8 - 18
    if sym:
        a = np.ceil(max(abs(x.quantile(0.01) - ref), abs(x.quantile(0.99) - ref), 0.05) * 10) / 10
        lo, hi = ref - a, ref + a
    else:
        q0, q1 = x.quantile(0.02), x.quantile(0.98)
        lo, hi = np.floor(min(q0, ref) * 10) / 10, np.ceil(max(q1, ref) * 10) / 10
    Y = lambda v: T + (hi - min(max(v, lo), hi)) / (hi - lo) * ih
    ticks = sorted({lo, ref, hi})
    ticks = [t for t in ticks if t == ref or abs(Y(t) - Y(ref)) > 11]
    return float(lo), float(hi), [float(t) for t in ticks]


def page() -> int:
    """Contract 0228: build_from_parsed(archive, pulls) JSON vs what his page functions received (pandas 2, his CSVs)."""
    import json
    from html import unescape as html_unescape
    import pandas as pd
    sys.path.insert(0, str(Path.cwd()))
    from app.sector_inputs import parse_archive, parse_pull
    from app.sector_snapshot import build_from_parsed
    r = pickle.loads(REF.read_bytes())
    if "page" not in r:
        sys.exit("ref pickle predates the page mode: re-run `ref`")
    archive = parse_archive({k: (DATA / v).read_bytes() for k, v in ARCHIVE.items()})
    pulls = [parse_pull(p.read_bytes()) for p in sorted(PULLS.glob("Sector_Theme_Update_*"))]
    t0 = time.perf_counter()
    snap = build_from_parsed(archive, pulls)
    elapsed = time.perf_counter() - t0
    body = json.dumps(snap, allow_nan=False, separators=(",", ":"))
    fails: list[str] = []

    def check(label, ok):
        if not ok:
            fails.append(label)
            print("  DIFFERS", label)

    iso = lambda ts: pd.Timestamp(ts).strftime("%Y-%m-%d")
    nn = lambda v: None if pd.isna(v) else v
    for u, rec in r["page"].items():
        j = next(x for x in snap["universes"] if x["key"] == u)
        d, st = rec["d"], rec["st"]
        print(f"{u}:")
        check(f"{u} subtitle", j["subtitle"] == html_unescape(rec["subtitle"]))  # his is HTML-escaped (S&amp;P)
        order = d.sort_values("overall_rank").index.tolist()
        check(f"{u} row order", [row["group"] for row in j["rows"]] == order)
        for row in j["rows"]:
            g = row["group"]
            check(f"{u} {g} members", row["members"] == (int(d.at[g, "members"]) if u == "Baskets" else None))
            for c in row["cells"]:
                k = c["key"]
                check(f"{u} {g} {k} cls", c["cls"] == st.at[g, f"{k}_cls"])
                check(f"{u} {g} {k} pos", c["pos"] == int(st.at[g, f"{k}_pos"]))
                check(f"{u} {g} {k} tip", c["tip"] == rec["tips"][(g, k)])
        check(f"{u} bar set", [b["key"] for b in j["bars"]] == list(rec["bars"]))
        for b in j["bars"]:
            check(f"{u} bar {b['key']} order", [i["group"] for i in b["items"]] == rec["bars"][b["key"]])
            for i in b["items"]:
                check(f"{u} bar {b['key']} {i['group']} text", i["text"] == rec["bar_text"][(i["group"], b["key"])])
        h, hs, rh = rec["hist"], rec["hstat"], j["rank_history"]
        check(f"{u} rank dates", rh["dates"] == [iso(t) for t in h.columns])
        check(f"{u} rank rows", [x["group"] for x in rh["rows"]] == h.index.tolist())
        for x in rh["rows"]:
            g = x["group"]
            check(f"{u} {g} ranks", x["ranks"] == [None if pd.isna(v) else int(v) for v in h.loc[g]])
            check(f"{u} {g} status", x["status"] == [nn(v) for v in hs.loc[g]])
        me, hm = rec["me"], j["breadth_heatmap"]
        check(f"{u} heatmap months", hm["months"] == [iso(t) for t in me.columns])
        check(f"{u} heatmap rows", [x["group"] for x in hm["rows"]] == me.index.tolist())
        for x in hm["rows"]:
            check(f"{u} {x['group']} heatmap values", x["values"] == [nn(v) for v in me.loc[x["group"]]])
            check(f"{u} {x['group']} heatmap colors", x["colors"] == list(rec["colors"].loc[x["group"]]))
        for sm, key, ref, sym in ((rec["sm"][0], "breadth_lines", 0.0, True), (rec["sm"][1], "pe_rel", 1.0, False)):
            his = {t: v.dropna() for t, v in sm["series"].items() if len(v.dropna())}
            ours = j[key]
            check(f"{u} {key} panels", [p["title"] for p in ours] == list(his))
            for p in ours:
                x = his.get(p["title"])
                if x is None:
                    continue
                check(f"{u} {key} {p['title']} t", p["t"] == [iso(t) for t in x.index])
                check(f"{u} {key} {p['title']} v", p["v"] == [float(v) for v in x.values])
                lo, hi, ticks = _his_ranges(x, ref, sym)
                check(f"{u} {key} {p['title']} range", (p["lo"], p["hi"], p["ticks"]) == (lo, hi, ticks))
                if key == "pe_rel":
                    pe = rec["pe"]
                    check(f"{u} pe {p['title']} mean", p["mean"] == float(x.mean()))
                    check(f"{u} pe {p['title']} pe", p["pe"] == [float(pe.at[t, p["group"]]) for t in x.index])
                    check(f"{u} pe {p['title']} spx", p["spx_pe"] == [float(pe.at[t, "SPX Index"]) for t in x.index])
        print(f"  checked {len(j['rows'])} rows, {len(j['bars'])} bar sets, {len(j['breadth_lines'])} breadth panels, {len(j['pe_rel'])} P/E panels")
    print(f"snapshot {len(body) / 1e6:.2f} MB JSON (allow_nan=False OK), built in {elapsed:.1f} s")
    print("RESULT:", "IDENTICAL" if not fails else f"{len(fails)} DIFFER (first: {fails[:5]})")
    return 1 if fails else 0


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
    out["page"] = _capture_page()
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
        if isinstance(df[c].dtype, pd.CategoricalDtype):  # contract 0230 may store ids compactly; compare values
            df[c] = df[c].astype(object)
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
    elif mode == "page":
        sys.exit(page())
    else:
        sys.exit("usage: sector_port_check.py ref|inputs|breadth|rotation|page")
