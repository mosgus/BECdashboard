"""Builds hard_data/sector_snapshot.json: the fixed Sectors & Themes snapshot the Macro tab serves.

Stopgap storage for the Sectors & Themes tab (2026-12-02), the same path the Markets tab took with its static
macro_scorecard.json. It parses the coworker's five archive workbooks and his weekly pulls with the app's own
readers, runs the whole model (app.sector_snapshot.build_from_parsed) and writes the page data as JSON.
Live uploads replace this file in a later phase.

Run from backend/:

    DATABASE_URL="" .venv/bin/python hard_data/build_sector_snapshot.py <archive_dir> <pulls_dir>

archive_dir holds the five files named in app.sector_inputs.ARCHIVE_FILES. pulls_dir holds the weekly pulls:
every .xlsx whose lower-cased name starts with "sector_theme_update_". The match is case-insensitive on purpose:
his own case-sensitive glob silently skipped a pull saved as "..._Values.xlsx" off Windows.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.sector_inputs import ARCHIVE_FILES, parse_archive, parse_pull  # noqa: E402
from app.sector_snapshot import build_from_parsed  # noqa: E402

OUT_PATH = Path(__file__).resolve().parent / "sector_snapshot.json"
PULL_PREFIX = "sector_theme_update_"


def pull_files(pulls_dir: Path) -> list[Path]:
    return sorted(p for p in pulls_dir.iterdir() if p.suffix.lower() == ".xlsx" and p.name.lower().startswith(PULL_PREFIX))


def main(archive_dir: Path, pulls_dir: Path) -> None:
    archive = parse_archive({key: (archive_dir / name).read_bytes() for key, name in ARCHIVE_FILES.items()})
    files = pull_files(pulls_dir)
    pulls = [parse_pull(path.read_bytes()) for path in files]
    snapshot = build_from_parsed(archive, pulls)
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    body = json.dumps({"generated_at": generated_at, **snapshot}, allow_nan=False, separators=(",", ":"), ensure_ascii=False)
    OUT_PATH.write_text(body, encoding="utf-8")
    print(f"{len(pulls)} pulls used; wrote {OUT_PATH.name}, {len(body.encode('utf-8')) / 1e6:.2f} MB")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(Path(sys.argv[1]), Path(sys.argv[2]))
