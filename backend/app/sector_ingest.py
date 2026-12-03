"""Validate and parse one weekly Sectors & Themes pull in a child process (contract 0233).

    python -m app.sector_ingest <in.xlsx> <out.pkl>

Parsing a pull costs ~100 MB in openpyxl, and the web process does not hand freed memory back to the OS: parsing in
process would leave it ~100 MB larger for good, and the rebuild (which runs beside it) needs the room. A child's memory
is returned when it exits, so `parse_in_child` runs this module for every upload and the web process never unpickles or
parses a workbook itself (the same reason the Markets rebuild and the price job are subprocesses).

The child refuses, with a message for the person who uploaded, a workbook that still holds formulas, that cannot be
read as a pull, or whose Bloomberg refresh had not finished. Port of the checks in the scorecard project's
run_all.prepare_sector, reworded for an upload.

Tier 1: app.sector_inputs only. No database, so no app.config.
"""

import json
import pickle
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import date
from io import BytesIO
from pathlib import Path

from app.sector_inputs import ParsedPull, SectorInputError, parse_pull

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_STDERR_LINES = 6
_FORMULAS = ("This weekly pull still contains formulas. At the Bloomberg terminal, refresh it, then save a values copy "
             "(File > Save As, then Paste Values on each tab) and upload that.")


def _unfinished(tab: str) -> str:
    return (f"The weekly pull's '{tab}' tab has no numbers: the Bloomberg refresh had not finished when it was saved. "
            "Refresh it at the terminal, wait until it finishes, and save the values copy again.")


def _has_formulas(content: bytes) -> bool:
    """True when any cell holds a formula (read with data_only=False, so a formula shows as its '=...' text)."""
    from openpyxl import load_workbook

    try:
        wb = load_workbook(BytesIO(content), read_only=True, data_only=False)
    except (zipfile.BadZipFile, KeyError):
        return False  # not a workbook: parse_pull says so in its own words
    try:
        return any(isinstance(cell, str) and cell.startswith("=")
                   for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for cell in row)
    finally:
        wb.close()


def validate(content: bytes) -> ParsedPull:
    """The parsed pull, or a SectorInputError saying what to fix."""
    if _has_formulas(content):
        raise SectorInputError(_FORMULAS)
    parsed = parse_pull(content)
    # His prepare_sector: a refresh that had not finished leaves these tabs empty (a pull may lack the optional tabs, never these).
    if "Price (BDH)" not in parsed.bdh or parsed.bdh["Price (BDH)"].empty:
        raise SectorInputError(_unfinished("Price (BDH)"))
    if parsed.hist.empty:
        raise SectorInputError(_unfinished("Hist Y"))
    if parsed.total_return.empty:
        raise SectorInputError(_unfinished("Total Return"))
    return parsed


def _iso(day) -> str | None:
    return None if day is None else day.strftime("%Y-%m-%d")


def main(argv: list[str]) -> int:
    source, target = Path(argv[0]), Path(argv[1])
    try:
        parsed = validate(source.read_bytes())
    except SectorInputError as error:
        print(json.dumps({"error": str(error)}))
        return 2
    target.write_bytes(pickle.dumps(parsed, protocol=pickle.HIGHEST_PROTOCOL))
    print(json.dumps({"pulled": _iso(parsed.pulled), "starts": _iso(parsed.starts)}))
    return 0


def parse_in_child(content: bytes, timeout_s: float = 180) -> tuple[bytes, date, date | None]:
    """(the pickled ParsedPull, its pull date, its look-back start) for an uploaded workbook, parsed by a child.
    A SectorInputError is the child's refusal. The parent never unpickles the result: it stores the bytes."""
    work = Path(tempfile.mkdtemp(prefix="sector_ingest_"))
    try:
        source, target = work / "in.xlsx", work / "out.pkl"
        source.write_bytes(content)
        try:
            done = subprocess.run([sys.executable, "-m", "app.sector_ingest", str(source), str(target)],
                                  cwd=_BACKEND_DIR, capture_output=True, text=True, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"Parsing the weekly pull did not finish within {timeout_s:g} s") from None
        if done.returncode == 2:
            raise SectorInputError(json.loads(done.stdout.strip().splitlines()[-1])["error"])
        if done.returncode != 0:
            tail = "\n".join(done.stderr.strip().splitlines()[-_STDERR_LINES:])
            raise RuntimeError(f"Parsing the weekly pull failed (exit {done.returncode}): {tail}")
        found = json.loads(done.stdout.strip().splitlines()[-1])
        starts = None if found["starts"] is None else date.fromisoformat(found["starts"])
        return target.read_bytes(), date.fromisoformat(found["pulled"]), starts
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
