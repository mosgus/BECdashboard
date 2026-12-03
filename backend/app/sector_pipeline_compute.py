"""The compute steps of the Sectors & Themes update chain (contract 0235): `initial`, `parse`, `fold` and `rebuild`.

    python -m app.sector_pipeline_compute <step> <dir> [<pull_id>]

Files in, files out, no database: this is the model half of the chain, and it never imports SQLAlchemy (the database half is
app/sector_pipeline_db.py; see there for why no process holds both). Each step is its own process, so its memory is returned to
the operating system when it exits, and the chain's peak is its largest step (a fold, ~220 MB), not the sum.

  initial <dir>      archive.pkl                 -> state.pkl      (the archive as a state with nothing folded)
  parse <dir> <id>   pull_<id>.xlsx              -> pull_<id>.pkl  (a pull whose parsed copy was pruned; a parse peaks near 100 MB)
  fold <dir> <id>    state.pkl + pull_<id>.pkl   -> state.pkl      (one pull folded in, written atomically)
  rebuild <dir>      state.pkl                   -> snapshot.json  (the page, in the format of hard_data/sector_snapshot.json)

Every invocation prints, as its last stdout line, one JSON object {"step", "peak_mb", "seconds"}.

Tier 3: app.sector_inputs, app.sector_state.
"""

import json
import os
import resource
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def _peak_mb() -> int:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / 1e6 if sys.platform == "darwin" else peak / 1e3)  # bytes on macOS, KB on Linux


def _load(path: Path):
    from app.sector_blob import load

    with open(path, "rb") as f:
        return load(f)  # written only by this app's own steps


def _dump_atomically(obj, path: Path) -> None:
    """Pickle to a temporary file in the same folder, then rename over the target: a step killed halfway never leaves a torn file."""
    from app.sector_blob import dump

    temp = path.with_name(path.name + ".tmp")
    with open(temp, "wb") as f:
        dump(obj, f)
    os.replace(temp, path)


def initial(directory: Path) -> None:
    from app.sector_state import initial_state

    _dump_atomically(initial_state(_load(directory / "archive.pkl")), directory / "state.pkl")


def parse(directory: Path, pull_id: int) -> None:
    from app.sector_inputs import parse_pull

    _dump_atomically(parse_pull((directory / f"pull_{pull_id}.xlsx").read_bytes()), directory / f"pull_{pull_id}.pkl")


def fold(directory: Path, pull_id: int) -> None:
    from app.sector_state import fold as fold_pull

    state = _load(directory / "state.pkl")
    pull = _load(directory / f"pull_{pull_id}.pkl")
    _dump_atomically(fold_pull(state, pull, pull_id=pull_id), directory / "state.pkl")


def rebuild(directory: Path) -> None:
    from app.sector_state import build_from_state

    snapshot = build_from_state(_load(directory / "state.pkl"))
    # allow_nan=False: a NaN in the JSON breaks JSON.parse in the browser, so such a build must fail and leave the old page live.
    body = json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **snapshot},
                      allow_nan=False, separators=(",", ":"), ensure_ascii=False)
    (directory / "snapshot.json").write_text(body, encoding="utf-8")


def main(argv: list[str]) -> int:
    steps = {"initial": (initial, 0), "rebuild": (rebuild, 0), "parse": (parse, 1), "fold": (fold, 1)}
    if len(argv) < 2 or argv[0] not in steps or len(argv) != 2 + steps[argv[0]][1]:
        print("usage: python -m app.sector_pipeline_compute initial|rebuild <dir> | parse|fold <dir> <pull_id>", file=sys.stderr)
        return 1
    step, directory = argv[0], Path(argv[1])
    t0 = time.perf_counter()
    steps[step][0](directory, *(int(a) for a in argv[2:]))
    print(json.dumps({"step": step, "peak_mb": _peak_mb(), "seconds": round(time.perf_counter() - t0, 1)}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
