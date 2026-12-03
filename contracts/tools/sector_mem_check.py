"""Peak memory of the weekly Sectors & Themes rebuild, as production will run it (contract 0230+).

Run from backend/:

    DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_mem_check.py

Two child processes, so neither inherits the other's memory:
  1. prepare (not measured): parse the real archive + pulls from /tmp/ms2_probe with the CURRENT code and pickle the parsed
     objects to /tmp/sector_parsed_current.pkl. That pickle stands in for the parsed frames phase 5 will store per upload.
  2. measure: a fresh interpreter loads that pickle and runs sector_snapshot.build_from_parsed, then reports peak RSS
     (ru_maxrss), wall time and a hash of the JSON. Parsing the archive (one-time, ~350 MB in openpyxl) is deliberately
     not in the measured process: phase 5 does it once, offline.

Budget (planner, 2026-12-02): the web process alone measured ~230 MB locally (import app.main + a few requests), and
Render gives 512 MB, so the rebuild child must peak at or below 240 MB. macOS reports ru_maxrss in bytes, Linux in KB.
"""
import hashlib
import json
import subprocess
import sys
import textwrap

BUDGET_MB = 240
PICKLE = "/tmp/sector_parsed_current.pkl"

PREPARE = textwrap.dedent(f"""
    import pickle, sys
    from pathlib import Path
    sys.path.insert(0, ".")
    from app.sector_inputs import ARCHIVE_FILES, parse_archive, parse_pull
    D = Path("/tmp/ms2_probe/2_data"); P = Path("/tmp/ms2_probe/1_terminal/saved pulls")
    archive = parse_archive({{k: (D / v).read_bytes() for k, v in ARCHIVE_FILES.items()}})
    pulls = [parse_pull(p.read_bytes()) for p in sorted(P.iterdir()) if p.name.lower().startswith("sector_theme_update_")]
    with open("{PICKLE}", "wb") as f:
        pickle.dump((archive, pulls), f, protocol=pickle.HIGHEST_PROTOCOL)
    print(len(pulls))
""")

MEASURE = textwrap.dedent(f"""
    import hashlib, json, pickle, resource, sys, time
    sys.path.insert(0, ".")
    t0 = time.perf_counter()
    with open("{PICKLE}", "rb") as f:
        archive, pulls = pickle.load(f)
    from app.sector_snapshot import build_from_parsed
    snap = build_from_parsed(archive, pulls)
    body = json.dumps(snap, allow_nan=False, separators=(",", ":"), sort_keys=True).encode()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_mb = peak / 1e6 if sys.platform == "darwin" else peak / 1e3
    print(json.dumps({{"peak_mb": round(peak_mb), "seconds": round(time.perf_counter() - t0, 1),
                      "sha": hashlib.sha256(body).hexdigest()[:16]}}))
""")


def main() -> int:
    n = subprocess.run([sys.executable, "-c", PREPARE], capture_output=True, text=True, check=True).stdout.strip()
    out = subprocess.run([sys.executable, "-c", MEASURE], capture_output=True, text=True, check=True).stdout.strip()
    r = json.loads(out.splitlines()[-1])
    print(f"pulls: {n}; rebuild from parsed inputs: peak {r['peak_mb']} MB, {r['seconds']} s, snapshot sha {r['sha']}")
    ok = r["peak_mb"] <= BUDGET_MB
    print(f"RESULT: {'WITHIN' if ok else 'OVER'} BUDGET ({BUDGET_MB} MB)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
