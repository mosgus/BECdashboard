"""Planner-run end-to-end check of the Sectors & Themes update pipeline (contract 0235), exactly as production runs it.

    cd backend && DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_pipeline_check.py

The pipeline's database steps are child processes that read DATABASE_URL. app/config.py refuses a non-empty ambient value that
differs from backend/.env, so (as for the 0221 audit) the backend is copied to /tmp/be_pipeline WITHOUT .env, and every child
there points at a throwaway SQLite file. Production is unreachable from the copy.

Steps:
  1. seed: create the tables, load the real archive + the 3 real pulls with the developer CLI (sector_archive_load.main).
  2. run 1: sector_job.run_once() -> a from-scratch refold (initial + 3 folds) + rebuild + import. Every step must report its peak
     (each step prints a final JSON line {"step", "peak_mb", ...}; run_once returns them) and each must be <= 240 MB. The served
     snapshot body, minus generated_at, must hash to the real page's sha.
  3. run 2: nothing changed -> "unchanged", and no child beyond export runs.
  4. run 3: a synthetic newer pull (the 12-02 workbook re-dated 2026-12-09) -> an incremental fold of exactly 1 pull, all steps
     <= 240 MB.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"
COPY = Path("/tmp/be_pipeline")
DB = Path("/tmp/be_pipeline.db")
BUDGET_MB = 240
REAL_SHA = "dae3b4e201a769cb"
ARCHIVE_DIR = "/tmp/ms2_probe/2_data"
PULLS_DIR = "/tmp/ms2_probe/1_terminal/saved pulls"

SEED = f"""
import sys; sys.path.insert(0, ".")
from app.db import get_engine
from app.models import Base
Base.metadata.create_all(get_engine())
from app import sector_archive_load
sys.exit(sector_archive_load.main([{ARCHIVE_DIR!r}, "--by", "Planner", "--pulls", {PULLS_DIR!r}]))
"""

RUN = """
import json, sys; sys.path.insert(0, ".")
from app import sector_job
print("RESULT " + json.dumps(sector_job.run_once(), default=str))
"""

ADD_PULL = f"""
import io, sys; sys.path.insert(0, ".")
from datetime import datetime, timezone
import openpyxl
from app import sector_store
content = open({PULLS_DIR!r} + "/Sector_Theme_Update_2026-12-02_values.xlsx", "rb").read()
wb = openpyxl.load_workbook(io.BytesIO(content)); wb["Settings"]["B3"] = "2026-12-09"; wb["Settings"]["B4"] = "2026-08-11"
b = io.BytesIO(); wb.save(b)
sector_store.store_pull("Sector_Theme_Update_2026-12-09_values.xlsx", b.getvalue(), "Planner", datetime.now(timezone.utc), enforce_gate=False)
print("stored 2026-12-09")
"""

SERVED_SHA = """
import hashlib, json, sys; sys.path.insert(0, ".")
from sqlalchemy import select
from app.db import session
from app.models import SectorSnapshot
with session() as db:
    body = db.scalar(select(SectorSnapshot.body).order_by(SectorSnapshot.id.desc()).limit(1))
snap = json.loads(bytes(body)); snap.pop("generated_at", None)
print(hashlib.sha256(json.dumps(snap, allow_nan=False, separators=(",", ":"), sort_keys=True).encode()).hexdigest()[:16])
"""


def child(code: str) -> str:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{DB}"}
    done = subprocess.run([str(BACKEND / ".venv" / "bin" / "python"), "-c", code], cwd=COPY, env=env, capture_output=True, text=True)
    if done.returncode != 0:
        print(done.stdout[-2000:], done.stderr[-3000:])
        raise SystemExit(f"child failed with exit {done.returncode}")
    return done.stdout


def result_of(out: str) -> dict:
    return json.loads(next(line for line in out.splitlines() if line.startswith("RESULT "))[len("RESULT "):])


def show(label: str, r: dict) -> bool:
    steps = r.get("steps", [])
    print(f"{label}: {r.get('result')}")
    ok = True
    for s in steps:
        within = s.get("peak_mb", 10 ** 6) <= BUDGET_MB
        ok = ok and within
        print(f"   {s.get('step'):<14} peak {s.get('peak_mb')} MB  {s.get('seconds', '?')} s  {'' if within else 'OVER BUDGET'}")
    return ok


def main() -> int:
    shutil.rmtree(COPY, ignore_errors=True)
    shutil.copytree(BACKEND, COPY, ignore=shutil.ignore_patterns(".env", ".venv", "__pycache__", ".pytest_cache"))
    assert not (COPY / ".env").exists()
    DB.unlink(missing_ok=True)
    print(child(SEED).strip().splitlines()[-1])
    ok = True
    r1 = result_of(child(RUN))
    ok &= show("run 1 (expect a refold)", r1) and str(r1.get("result", "")).startswith("refolded")
    sha = child(SERVED_SHA).strip()
    same = sha == REAL_SHA
    ok &= same
    print(f"   served snapshot sha {sha} -> {'IDENTICAL to the real page' if same else 'DIFFERS'}")
    r2 = result_of(child(RUN))
    ok &= show("run 2 (expect unchanged)", r2) and r2.get("result") == "unchanged"
    print("   " + child(ADD_PULL).strip())
    r3 = result_of(child(RUN))
    ok &= show("run 3 (expect an incremental fold of 1)", r3) and r3.get("result") == "folded 1"
    DB.unlink(missing_ok=True)
    shutil.rmtree(COPY, ignore_errors=True)
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
