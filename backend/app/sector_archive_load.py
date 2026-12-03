"""One-time loader for the Sectors & Themes archive and any existing weekly pulls (contract 0233). A developer tool.

    cd backend
    DATABASE_URL=<as in .env> .venv/bin/python -m app.sector_archive_load <archive_dir> --by "<name>" [--pulls <pulls_dir>]

THIS WRITES TO WHATEVER `DATABASE_URL` POINTS AT, which on a developer's machine is production through backend/.env.
Migrations are manual: run `alembic upgrade head` first, or the tables do not exist. It is meant to be run once, locally,
by a developer: the archive's five workbooks are too big to parse on Render (~380 MB in openpyxl), so they are parsed
here and only the parse is stored (app.sector_store.store_archive). It refuses to run when no database is configured.

archive_dir holds the five files named in sector_inputs.ARCHIVE_FILES. With --pulls, every .xlsx there whose lower-cased
name starts with "sector_theme_update_" is stored too, oldest date in the name first, outside the upload rule (it opens no
correction window) but through the same checks as an upload; a refused file prints why, and the load carries on.

Tier 3: app.db, app.sector_inputs, app.sector_store.
"""

import argparse
import pickle
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.db import is_enabled
from app.sector_inputs import ARCHIVE_FILES, SectorInputError, parse_archive
from app.macro_store import InvalidSignature, UploadTooLarge
from app.sector_store import DuplicatePull, HistoryGap, store_archive, store_pull

PULL_PREFIX = "sector_theme_update_"
_DATE_IN_NAME = re.compile(r"\d{4}-\d{2}-\d{2}")


def pull_files(pulls_dir: Path) -> list[Path]:
    """The weekly pulls in a folder, oldest first by the date in the name (files without one go last, by name).
    Matched case-insensitively: the real 2 Dec pull is saved as `..._Values.xlsx`."""
    found = [p for p in pulls_dir.iterdir() if p.suffix.lower() == ".xlsx" and p.name.lower().startswith(PULL_PREFIX)]

    def order(path: Path) -> tuple[str, str]:
        match = _DATE_IN_NAME.search(path.name)
        return (match.group(0) if match else "9999-99-99", path.name.lower())

    return sorted(found, key=order)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.sector_archive_load", description=__doc__.splitlines()[0])
    parser.add_argument("archive_dir", type=Path)
    parser.add_argument("--by", required=True, help="the name the load is signed with")
    parser.add_argument("--pulls", type=Path, help="a folder of weekly pulls to store as well")
    args = parser.parse_args(argv)
    # The database check comes first, so a missing database fails the same way whatever else is wrong.
    if not is_enabled():
        print("DATABASE_URL is not set: the archive load writes to a database and refuses to run without one (no database).",
              file=sys.stderr)
        return 1
    missing = [name for name in ARCHIVE_FILES.values() if not (args.archive_dir / name).is_file()]
    if missing:
        print(f"The archive folder is missing: {', '.join(missing)}", file=sys.stderr)
        return 1
    now = datetime.now(timezone.utc)
    try:
        archive = parse_archive({key: (args.archive_dir / name).read_bytes() for key, name in ARCHIVE_FILES.items()})
    except SectorInputError as error:
        print(f"The archive could not be read: {error}", file=sys.stderr)
        return 1
    try:
        info = store_archive(pickle.dumps(archive, protocol=pickle.HIGHEST_PROTOCOL), args.by, now)
    except InvalidSignature as error:
        print(error, file=sys.stderr)
        return 1
    del archive
    stored = refused = 0
    for path in pull_files(args.pulls) if args.pulls else []:
        try:
            status = store_pull(path.name, path.read_bytes(), args.by, now, enforce_gate=False)
        except (SectorInputError, DuplicatePull, HistoryGap, UploadTooLarge, RuntimeError) as error:
            refused += 1
            print(f"refused {path.name}: {error}")
            continue
        stored += 1
        print(f"stored {max(status.pulls, key=lambda p: p.id).pulled}")
    print(f"archive stored ({info.size_bytes / 1e6:.1f} MB); pulls stored {stored}, refused {refused}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
