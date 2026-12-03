# Contract 0233 — Sectors & Themes: storage, weekly-pull ingest and the archive loader (phase 5a)

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

The database can hold the one-time sector archive and every weekly pull. A pull is validated and parsed **in a separate process**, then
stored under the Markets upload rule (a 1-hour correction window, then a 24-hour lock), with plain-English refusals. A developer CLI loads the
archive (and any existing pulls) once. There are **no routes, no rebuild and no UI** yet: those are 5b and 5c.

## Why

`REBUILD.md`, "Macro: Sectors & Themes", phase 5. These are decisions already made:
- **Upload rule (Gunnar, 2026-12-02):** weekly pulls reuse the Markets rule. One upload opens a 1-hour correction window at `T`; then the
  uploads are locked until `T + 24 h`. Deleting the newest pull is a signed action and is always allowed.
- **512 MB (measured).** The web process sits at about 230 MB, and parsing one pull peaks at about 100 MB. The web process does **not** hand freed memory
  back, so parsing in-process would permanently raise its baseline to about 330 MB and leave no room for the 240 MB rebuild. **So every pull is
  parsed in a child process**, the same reason the Markets rebuild and the price job are subprocesses (`app/macro_build.py`, `app/macro_price_job.py`).
- **The archive is too big to parse on Render** (about 380 MB in openpyxl), and it is loaded once. So a developer runs a **local CLI** against the
  production database. That is the precedent of 0220's price downloader.
- **Pulls are kept forever** (each is the only record of its date's membership and trend). A deleted pull is soft-deleted, not removed.
- **The rebuild in 5b will fold pulls in one at a time,** so this contract's reader yields them **one at a time, oldest first**, and never as a list.

## Files

Create:
- `backend/app/sector_store.py`: storage, the gate, the duplicate and gap checks, delete-newest, status, and the readers (§2).
- `backend/app/sector_ingest.py`: the child-process validator and parser, plus the parent helper that runs it (§3).
- `backend/app/sector_archive_load.py`: the developer CLI (§4).
- `backend/migrations/versions/0014_sector_storage.py`: the two tables (§1), following `0013_macro_snapshots.py`'s format exactly.
- `backend/tests/test_sector_store.py`

Modify:
- `backend/app/models.py`: add `SectorArchive` and `SectorPull` (§1).

**Touch nothing else**, in particular `macro_store.py`, `sector_inputs.py` and the model modules. Import from them; do not edit them. If the work appears
to require editing a file not on this list, stop and report `BLOCKED` instead of editing it. The one exception is this contract's own
`Status:` line, which you set as your prompt instructs.

**`reference files/` is read-only and never belongs on a file list.** Read it as much as the work
needs — that is what it is for — but it is a snapshot of other working software kept so its behaviour
can be compared against this rebuild, and an edited reference stops being evidence of anything.
`.claude/settings.json` denies Edit and Write there; that deny list cannot see a shell redirect,
`sed -i`, `cp` or `mv`, so do not route around it.

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## Interface

### §1 Tables (`models.py` and migration `0014`, `down_revision = "0013"`)

```python
class SectorArchive(Base):      # __tablename__ = "sector_archive"; the newest row is the live archive
    id: int (PK, autoincrement)
    parsed: bytes               # pickle of app.sector_inputs.ParsedArchive
    parse_version: int
    size_bytes: int             # len(parsed)
    loaded_by: str
    loaded_at: datetime (tz)

class SectorPull(Base):         # __tablename__ = "sector_pulls"
    id: int (PK, autoincrement)
    pulled: date (index)        # Settings!B3
    starts: date | None         # Settings!B4
    filename: str
    content: bytes              # the uploaded .xlsx, kept so a pull can be re-parsed after a parser change
    parsed: bytes               # pickle of ParsedPull
    parse_version: int
    size_bytes: int             # len(content)
    uploaded_by: str
    uploaded_at: datetime (tz)
    opens_window: bool
    deleted_by: str | None
    deleted_at: datetime (tz) | None
```

Uniqueness of a live (non-deleted) date is enforced in code, under the lock. It is not a DB constraint, because a deleted pull's date may be uploaded again.

### §2 `app/sector_store.py`

```python
PARSE_VERSION = 1   # bump when ParsedPull/ParsedArchive change shape; older rows are then re-parsed from `content` on read

class DuplicatePull(ValueError): ...     # str() is the user message
class HistoryGap(ValueError): ...        # str() is the user message
class NothingToDelete(Exception): ...

@dataclass(frozen=True)
class PullInfo:
    id: int; pulled: date; starts: date | None; filename: str; size_bytes: int
    uploaded_by: str; uploaded_at: datetime; deleted_by: str | None; deleted_at: datetime | None

@dataclass(frozen=True)
class ArchiveInfo:
    loaded_by: str; loaded_at: datetime; size_bytes: int

@dataclass(frozen=True)
class PullsStatus:
    pulls: list[PullInfo]         # every row including deleted ones, newest `pulled` first (ties: newest upload first)
    gate: Gate                    # app.macro_store.Gate
    archive: ArchiveInfo | None

def store_archive(parsed_blob: bytes, loaded_by: str, now: datetime) -> ArchiveInfo: ...
def store_pull(filename: str, content: bytes, uploaded_by: str, now: datetime, *, enforce_gate: bool = True) -> PullsStatus: ...
def delete_newest(deleted_by: str, now: datetime) -> PullsStatus: ...
def pulls_status(now: datetime) -> PullsStatus: ...
def live_pull_ids() -> list[int]: ...                       # non-deleted pull ids, oldest `pulled` first (5b's rebuild key)
def load_archive() -> ParsedArchive | None: ...             # newest archive row, unpickled (re-parse is impossible: archive bytes aren't stored)
def iter_live_pulls() -> Iterator[ParsedPull]: ...          # non-deleted, oldest `pulled` first, ONE ROW AT A TIME (see below)
```

Reuse from `app.macro_store`, importing and not copying: `gate`, `Gate`, `UploadLocked`, `UploadTooLarge`, `InvalidSignature`, `MAX_UPLOAD_BYTES`,
`_clean_signature` and `_final_component`. Use a module-level `threading.Lock` for writes, as `macro_store` does.

**`store_pull`, in this order:**
1. Clean the signature (`InvalidSignature`) and check the size against `MAX_UPLOAD_BYTES` (`UploadTooLarge`).
2. If `enforce_gate`: read the gate under the lock and raise `UploadLocked` if it is not allowed. **This happens before parsing.** The gate's `T` is the
   `uploaded_at` of the newest row with `opens_window`, deleted or not, as Markets reads its newest opener.
3. Parse **outside the lock, in a child process**, via `sector_ingest.parse_in_child(content)`. A `SectorInputError` propagates, and nothing is written.
4. Under the lock, re-read and decide in this order:
   - the gate again, if `enforce_gate`;
   - **duplicate:** a live pull with the same `pulled` raises `DuplicatePull(f"A pull for {pulled:%d %b %Y} is already stored. Delete it first if this one replaces it.")`;
   - **gap:** `prev_end = max([live pulls' pulled < this pulled] + [ARCHIVE_DATE.date()])`. If `starts` is not None and `starts > prev_end`, raise
     `HistoryGap(f"Gap in the sector history: this pull starts {starts:%d %b %Y}, but the history before it ends {prev_end:%d %b %Y}. In the Bloomberg refresh workbook set Settings!B2 (look-back days) to {need} or more, refresh at the terminal, and save the values copy again.")`,
     where `need = (pulled - prev_end).days + 14`. That is the coworker's `run_all.check_no_gap`, reworded for an upload.
   
   Then insert, with `opens_window = verdict.opens_window` when the gate is enforced and `False` otherwise. Return `pulls_status(now)`.

**`delete_newest`:** the live pull with the latest `pulled` gets `deleted_by`/`deleted_at`. With no live pull, raise `NothingToDelete`. Never gated.

**`iter_live_pulls`:** query the live ids first, then load and yield **one row's `parsed` at a time**. Never `.all()` on the blobs.
If `parse_version != PARSE_VERSION`, re-parse that row from `content` with `sector_inputs.parse_pull` (this reader runs in the rebuild child and the CLI,
never in a request). Unpickle with `pickle.loads`: these blobs are written only by this app's own code into its own database.

### §3 `app/sector_ingest.py`

- **Child entry point:** `python -m app.sector_ingest <in.xlsx> <out.pkl>`.
  1. **Formulas:** load with `data_only=False`, and if any cell string starts with `"="`, fail with
     `"This weekly pull still contains formulas. At the Bloomberg terminal, refresh it, then save a values copy (File > Save As, then Paste Values on each tab) and upload that."`
  2. `parsed = sector_inputs.parse_pull(content)`. Its `SectorInputError` message passes through.
  3. **Refresh finished** (his `run_all.prepare_sector`). Each of these must hold, or fail with
     `f"The weekly pull's '{tab}' tab has no numbers: the Bloomberg refresh had not finished when it was saved. Refresh it at the terminal, wait until it finishes, and save the values copy again."`:
     - `"Price (BDH)" in parsed.bdh` and that frame is not empty (tab `Price (BDH)`);
     - `not parsed.hist.empty` (tab `Hist Y`);
     - `not parsed.total_return.empty` (tab `Total Return`).
  4. On success: write `pickle.dumps(parsed, protocol=pickle.HIGHEST_PROTOCOL)` to `out.pkl`, print one JSON line
     `{"pulled": "YYYY-MM-DD", "starts": "YYYY-MM-DD" | null}`, and exit 0.
  
  On a validation failure: print `{"error": "<message>"}` and exit 2. On any other exception, exit 1 (traceback to stderr).
- **Parent helper:**
  `parse_in_child(content: bytes, timeout_s: float = 180) -> tuple[bytes, date, date | None]`.
  - It writes `content` to a temp file and runs `[sys.executable, "-m", "app.sector_ingest", in, out]` with `cwd` = the backend dir.
  - It returns `(out.pkl bytes, pulled, starts)`. **The parent never unpickles.**
  - Exit 2 raises `SectorInputError(error)`. A timeout or any other exit raises `RuntimeError` with the child's last stderr lines.
  - The temp files are always removed.

### §4 `app/sector_archive_load.py` (developer CLI, run locally)

```bash
DATABASE_URL=<as in .env> .venv/bin/python -m app.sector_archive_load <archive_dir> --by "<name>" [--pulls <pulls_dir>]
```

- **Archive:** read the five `ARCHIVE_FILES` from `archive_dir`, run `parse_archive`, and call `store_archive(pickle, by, now)`.
- **Pulls (optional):** if `--pulls` is given, take every `*.xlsx` whose lower-cased name starts with `sector_theme_update_`, sorted by the date in the
  name (oldest first), and call `store_pull(name, bytes, by, now, enforce_gate=False)` on each. Print `stored <date>`, or the refusal message, and continue.
- Print a one-line summary: the archive size, and the pulls stored and refused.
- Put the logic in `main(argv: list[str]) -> int`, and have `if __name__ == "__main__": sys.exit(main(sys.argv[1:]))`.
  The planner calls `main` after pointing the app at a throwaway SQLite file, because `app/config.py`'s guard refuses a
  non-empty ambient `DATABASE_URL` that differs from `.env`.
- **Refuse to run when no database is configured.** Mirror 0220's CLI, which prints "no database" and exits 1.
- **The docstring must say this writes to whatever `DATABASE_URL` points at,** that migrations are manual (`alembic upgrade head` first), and that
  it is meant to be run once, locally, by a developer.

## Tests (`backend/tests/test_sector_store.py`)

Use a `db_mode`-style fixture (tmp SQLite, `Base.metadata.create_all`), copied from `test_macro_store.py`. Build pull workbooks with
`tests/sector_fixtures.pull(...)` (read it, but do not edit it), with typed literal Settings dates. Required cases:

1. **Happy path:** `store_pull` stores a pull. `pulls_status` lists it with the right `pulled`/`starts`, and the gate is now inside the window
   (`allowed`, not `opens_window`).
2. **Gate:** a second pull inside 1 h is allowed. At `T + 1 h + 1 s` it raises `UploadLocked`, **before parsing**: patch `sector_ingest.parse_in_child` to fail
   and show it is not called. At `T + 24 h` it is allowed and opens a new window.
3. **Duplicate:** the same `pulled` date raises `DuplicatePull` with the exact message. After `delete_newest`, the same date stores fine.
4. **Gap:** with no pulls, a pull with `starts` after `ARCHIVE_DATE` raises `HistoryGap`. Check the exact message and the computed days, e.g. a pull dated
   2027-01-15 starting 2026-12-01 needs `(2027-01-15 - 2026-11-11).days + 14 = 79`. A pull starting on or before the archive date stores.
5. **`delete_newest`:** it removes the latest `pulled`, not the latest upload. It is never gated, even while locked. With no live pulls it raises `NothingToDelete`.
6. **Child validation:**
   - a workbook with a formula cell is refused with the exact formula message;
   - a pull with an empty `Price (BDH)` tab is refused with the exact "no numbers" message naming `Price (BDH)`;
   - a pull with no `Settings` B3 date is refused with `parse_pull`'s message.
   
   Nothing is written in any of these cases.
7. **No parsing in the parent:** with `app.sector_inputs.parse_pull` monkeypatched in the test process to raise, `store_pull` still succeeds (the child
   has its own interpreter).
8. **Readers:**
   - `iter_live_pulls()` yields `ParsedPull`s oldest first and skips deleted pulls;
   - `live_pull_ids()` matches;
   - a row whose `parse_version` is set to 0 is re-parsed from `content` and still yields a correct `ParsedPull`.
9. **Archive:** `store_archive` then `load_archive` round-trips a fixture `ParsedArchive` (compare a frame or two). The newest archive row wins.
10. **Signature and size:** a blank signature raises `InvalidSignature`. A content of `MAX_UPLOAD_BYTES + 1` bytes raises `UploadTooLarge` without starting a child.

## Out of scope

- **Routes**, the rebuild job, the shared heavy-job queue, rebuild triggers and snapshot storage: 5b.
- The Data dialog section, the freshness warning and the template download: 5c.
- Any change to the model, `sector_snapshot.py` or `GET /macro/sectors`.
- Running the CLI against production. Gunnar does that after migrating, outside this contract.

## Acceptance criteria

1. `DATABASE_URL="" .venv/bin/pytest tests/test_sector_store.py -q` passes all 10 cases, and `DATABASE_URL="" .venv/bin/pytest -q` passes (baseline 1227). Paste the final line.
2. `grep -n "parse_pull(\|parse_archive(\|load_workbook(" app/sector_store.py` prints only lines inside `iter_live_pulls`'s re-parse path. State the line numbers. The upload path never parses in-process.
3. `grep -n "\.all()" app/sector_store.py`: no line selects the `parsed` or `content` blobs with `.all()`. Explain each hit.
4. The migration file exists with `revision = "0014"` and `down_revision = "0013"`.
5. **Planner-run:**
   - a throwaway SQLite database (`create_all`, set after import, as `db_mode` does);
   - the CLI loads the real archive plus the three real pulls from `/tmp/ms2_probe`;
   - `iter_live_pulls` yields three `ParsedPull`s that, fed with `load_archive()` to `build_from_parsed`, give snapshot sha `dae3b4e201a769cb`;
   - a re-upload of the 12-02 pull is refused as a duplicate.

## Verification to run and paste

> **Every ad-hoc `python -c` in this section must be prefixed `DATABASE_URL=""`.**
> `app/config.py` calls `load_dotenv()` at import, and `backend/.env` holds a live Render
> connection string — so any script run without that prefix talks to the **production database**.
> `tests/conftest.py` strips the variable for `pytest` only; it does not cover scripts.
>
> **Never run the CLI without `DATABASE_URL=""` or a throwaway target here.** In this contract it is exercised only by tests and by the planner.

From `backend/`:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_sector_store.py -q
DATABASE_URL="" .venv/bin/pytest -q
grep -n "parse_pull(\|parse_archive(\|load_workbook(" app/sector_store.py
grep -n "\.all()" app/sector_store.py
grep -n "^revision\|^down_revision" migrations/versions/0014_sector_storage.py
```

State which files you created or edited.

## Tooltips

None. This contract has no UI.

## Human verification — does Gunnar need to run anything?

**Nothing yet.** The production migration and the one-time archive load happen after 5b, when there is something to serve. The planner will give
the exact commands then.

## Open questions

None. If a rule here conflicts with `macro_store`'s behaviour you are told to reuse, report `BLOCKED` with both.
