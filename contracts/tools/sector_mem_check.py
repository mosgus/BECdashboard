"""Peak memory of the weekly Sectors & Themes rebuild, as production will run it (contracts 0230, 0234).

Run from backend/:

    DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_mem_check.py                     # 0230: list path, 3 real pulls
    DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_mem_check.py --stream            # 0234: streaming path, 3 real pulls
    DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_mem_check.py --stream --pulls 52 # streaming path, a year of pulls
    DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_mem_check.py --state [--pulls 52] # 0234: rebuild from the consolidated state
    DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_mem_check.py --fold [--pulls 52]  # 0234: one upload-time fold into the state

Two child processes, so neither inherits the other's memory:
  1. prepare (not measured): parse the real archive + pulls from /tmp/ms2_probe with the CURRENT code. The archive is pickled to
     one file and EACH pull to its own file, so the streaming path can really load them one at a time (as
     sector_store.iter_live_pulls does from the database). With --pulls N > 3, the extra pulls are copies of the newest real pull
     with `pulled` moved on a week at a time (and their membership snapshots re-dated to match): a stress test of the per-pull
     overhead. Since 2026-12-03 their trend rows are re-dated too (each real pull's "Trend today" block carries its own date, so
     those rows accumulate). Their Hist rows duplicate the real pull's, so they add no merged-history rows; a real year adds roughly 3-5k rows a
     week (~5-10 MB in total), which the planner allows for in the budget's margin. Their output is NOT the real snapshot.
  2. measure: a fresh interpreter loads the pickles and runs sector_snapshot.build_from_parsed (default) or build_from_stream
     (--stream, pulls loaded lazily oldest first), then reports peak RSS (ru_maxrss), wall time and the snapshot sha.

Budget (planner, 2026-12-02): the web process alone measured ~230 MB locally, and Render gives 512 MB, so the rebuild child must
peak at or below 240 MB. The sha is only meaningful for the 3 real pulls: dae3b4e201a769cb. macOS reports ru_maxrss in bytes,
Linux in KB.
"""
import argparse
import json
import subprocess
import sys
import textwrap

BUDGET_MB = 240
REAL_SHA = "dae3b4e201a769cb"
DIR = "/tmp/sector_mem_check"

PREPARE = textwrap.dedent("""
    import dataclasses, os, pickle, shutil, sys
    from pathlib import Path
    import pandas as pd
    sys.path.insert(0, ".")
    from app.sector_inputs import ARCHIVE_FILES, order_pulls, parse_archive, parse_pull
    n_pulls, out = int(sys.argv[1]), sys.argv[2]
    shutil.rmtree(out, ignore_errors=True); os.makedirs(out)
    D = Path("/tmp/ms2_probe/2_data"); P = Path("/tmp/ms2_probe/1_terminal/saved pulls")
    archive = parse_archive({k: (D / v).read_bytes() for k, v in ARCHIVE_FILES.items()})
    pulls = order_pulls(parse_pull(p.read_bytes()) for p in P.iterdir() if p.name.lower().startswith("sector_theme_update_"))
    pulls = list(reversed(pulls))                                   # oldest first
    newest = pulls[-1]
    for k in range(1, n_pulls - len(pulls) + 1):
        when = newest.pulled + pd.Timedelta(weeks=k)
        trend = [(when if d == newest.pulled else d, i, it) for d, i, it in newest.trend]  # its own "Trend today" date, as a real pull has
        pulls.append(dataclasses.replace(newest, pulled=when, members=newest.members.assign(asof=when), trend=trend))
    with open(f"{out}/archive.pkl", "wb") as f:
        pickle.dump(archive, f, protocol=pickle.HIGHEST_PROTOCOL)
    for i, p in enumerate(pulls):
        with open(f"{out}/pull_{i:03d}.pkl", "wb") as f:
            pickle.dump(p, f, protocol=pickle.HIGHEST_PROTOCOL)
    print(len(pulls))
""")

STATE_PREPARE = textwrap.dedent("""
    import glob, pickle, sys
    sys.path.insert(0, ".")
    from app.sector_state import fold, initial_state
    out, leave_last = sys.argv[1], sys.argv[2] == "fold"
    def load(path):
        with open(path, "rb") as f:
            return pickle.load(f)
    files = sorted(glob.glob(f"{out}/pull_*.pkl"))
    state = initial_state(load(f"{out}/archive.pkl"))
    for f in (files[:-1] if leave_last else files):
        state = fold(state, load(f))
    with open(f"{out}/state.pkl", "wb") as f:
        pickle.dump(state, f, protocol=pickle.HIGHEST_PROTOCOL)
    print(len(files))
""")

STATE_MEASURE = textwrap.dedent("""
    import glob, hashlib, json, pickle, resource, sys, time
    sys.path.insert(0, ".")
    from app.sector_state import build_from_state, fold
    mode, out = sys.argv[1], sys.argv[2]
    def load(path):
        with open(path, "rb") as f:
            return pickle.load(f)
    t0 = time.perf_counter()
    state = load(f"{out}/state.pkl")
    if mode == "fold":       # what the upload-time child does: the stored state + the new pull's parsed blob -> new state blob
        state = fold(state, load(sorted(glob.glob(f"{out}/pull_*.pkl"))[-1]))
        blob = pickle.dumps(state, protocol=pickle.HIGHEST_PROTOCOL)
        sha = f"state {len(blob) / 1e6:.1f} MB"
    else:
        body = json.dumps(build_from_state(state), allow_nan=False, separators=(",", ":"), sort_keys=True).encode()
        sha = hashlib.sha256(body).hexdigest()[:16]
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_mb = peak / 1e6 if sys.platform == "darwin" else peak / 1e3
    print(json.dumps({"peak_mb": round(peak_mb), "seconds": round(time.perf_counter() - t0, 1), "sha": sha}))
""")


MEASURE = textwrap.dedent("""
    import glob, hashlib, json, pickle, resource, sys, time
    sys.path.insert(0, ".")
    stream, out = sys.argv[1] == "stream", sys.argv[2]
    t0 = time.perf_counter()
    def load(path):
        with open(path, "rb") as f:
            return pickle.load(f)
    files = sorted(glob.glob(f"{out}/pull_*.pkl"))
    if stream:
        from app.sector_snapshot import build_from_stream
        snap = build_from_stream(load(f"{out}/archive.pkl"), (load(f) for f in files))
    else:
        from app.sector_snapshot import build_from_parsed
        snap = build_from_parsed(load(f"{out}/archive.pkl"), [load(f) for f in files])
    body = json.dumps(snap, allow_nan=False, separators=(",", ":"), sort_keys=True).encode()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_mb = peak / 1e6 if sys.platform == "darwin" else peak / 1e3
    print(json.dumps({"peak_mb": round(peak_mb), "seconds": round(time.perf_counter() - t0, 1),
                      "sha": hashlib.sha256(body).hexdigest()[:16]}))
""")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stream", action="store_true", help="measure build_from_stream (pulls loaded lazily)")
    ap.add_argument("--state", action="store_true", help="measure build_from_state on the consolidated state (contract 0234)")
    ap.add_argument("--fold", action="store_true", help="measure one upload-time fold of the newest pull into the state (0234)")
    ap.add_argument("--pulls", type=int, default=3, help="total pulls; extras are synthetic copies (default 3 = the real ones)")
    args = ap.parse_args()
    n = subprocess.run([sys.executable, "-c", PREPARE, str(args.pulls), DIR], capture_output=True, text=True, check=True).stdout.strip()
    if args.state or args.fold:
        mode = "fold" if args.fold else "state"
        prep = subprocess.run([sys.executable, "-c", STATE_PREPARE, DIR, mode], capture_output=True, text=True)
        if prep.returncode != 0:
            print(prep.stderr[-2000:])
            return 2
        done = subprocess.run([sys.executable, "-c", STATE_MEASURE, mode, DIR], capture_output=True, text=True)
    else:
        mode = "stream" if args.stream else "list"
        done = subprocess.run([sys.executable, "-c", MEASURE, mode, DIR], capture_output=True, text=True)
    if done.returncode != 0:
        print(done.stderr[-2000:])
        return 2
    r = json.loads(done.stdout.strip().splitlines()[-1])
    print(f"{mode} path, pulls: {n}; rebuild from parsed inputs: peak {r['peak_mb']} MB, {r['seconds']} s, snapshot sha {r['sha']}")
    ok = r["peak_mb"] <= BUDGET_MB
    if args.pulls == 3 and not args.fold:
        same = r["sha"] == REAL_SHA
        print(f"snapshot {'IDENTICAL to' if same else 'DIFFERS from'} the real page ({REAL_SHA})")
        ok = ok and same
    print(f"RESULT: {'WITHIN' if r['peak_mb'] <= BUDGET_MB else 'OVER'} BUDGET ({BUDGET_MB} MB)" + ("" if ok or r["peak_mb"] > BUDGET_MB else " but sha differs"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
