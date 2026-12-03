# Contract 0238 — Sectors & Themes: compress stored blobs (fixes the archive load)

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** haiku <!-- haiku | sonnet -->
**Author:** planner (opus)

> ## REVISION 1 (planner, 2026-12-03): read this first; it overrides the sections below where they differ
>
> The first attempt was correctly reported `BLOCKED`, and the contract was at fault. Its work is **already in the working tree. Keep it and
> change only what this revision lists.**
>
> **Why it changes.** (a) Two existing tests unpickle stored blobs directly, so they can't read compressed ones. (b) The planner's
> pipeline check showed that the whole-buffer helpers raised the compute steps' peaks to 230/236/233 MB. The old code streamed with
> `pickle.load(f)` and `pickle.dump(obj, f)`; the new code holds the full ~25 MB decompressed buffer *and* the objects. A planner prototype of
> streaming **gzip** got the peaks to 186/191/213 MB, below even the pre-0238 numbers. Same 4.0 MB archive, same sha `dae3b4e201a769cb`.
>
> **R1. Replace the whole of `backend/app/sector_blob.py` with exactly this** (it supersedes the Interface section):
>
> ```python
> """Sectors & Themes blobs: gzip-compressed pickles, streamed so neither side holds the whole uncompressed pickle in memory.
>
> Written only by this app's own code, into its own database and the pipeline's temp files. Reads also accept an uncompressed pickle
> (it starts with b"\x80", a gzip stream with b"\x1f\x8b"), so blobs and test fixtures written before compression still load.
> """
> import gzip
> import io
> import pickle
>
> LEVEL = 6
>
>
> def dump(obj, f) -> None:
>     with gzip.GzipFile(fileobj=f, mode="wb", compresslevel=LEVEL, mtime=0) as z:
>         pickle.dump(obj, z, protocol=pickle.HIGHEST_PROTOCOL)
>
>
> def load(f):
>     legacy = f.read(1) == b"\x80"
>     f.seek(0)
>     return pickle.load(f if legacy else gzip.GzipFile(fileobj=f, mode="rb"))
>
>
> def dumps(obj) -> bytes:
>     out = io.BytesIO()
>     dump(obj, out)
>     return out.getvalue()
>
>
> def loads(blob: bytes | memoryview):
>     return load(io.BytesIO(blob))
> ```
>
> **R2. `backend/app/sector_pipeline_compute.py`:**
> - `_load` imports `load` (not `loads`) and returns `load(f)` inside its `with open(path, "rb") as f:`.
> - `_dump_atomically` imports `dump` (not `dumps`) and calls `dump(obj, f)` inside its `with open(temp, "wb") as f:`.
> - Delete the two stray lines after `sys.exit(main(sys.argv[1:]))` at the end of the file (`from app.sector_blob import dumps` and the blank
>   line after it). The file must end with the `sys.exit(...)` line.
>
> **R3. Two test edits are now allowed, and only these:**
> - `backend/tests/test_sector_store.py` line 247: `pickle.loads(bytes(blob))` → `sector_blob.loads(blob)`.
> - `backend/tests/test_sector_pipeline.py` line 312: `pickle.loads((tmp_path / "state.pkl").read_bytes())` →
>   `sector_blob.loads((tmp_path / "state.pkl").read_bytes())`.
> - In each file add `from app import sector_blob` beside the other `from app import ...` lines. Keep `import pickle`: both files still use
>   `pickle.dumps` for legacy-format fixtures, which must keep working.
>
> **R4. `backend/tests/test_sector_blob.py`:**
> - In test 1, assert `blob[:2] == b"\x1f\x8b"` (the gzip header) instead of `b"\x78"`.
> - Add a **4th test** that streams through files: `dump(obj, buf)` into an `io.BytesIO()`, `buf.seek(0)`, then `load(buf) == obj`. Then
>   `load(io.BytesIO(pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL))) == obj` (a legacy file).
>
> **R5. The changed criteria:**
> - Criterion 1: `tests/test_sector_blob.py` passes **4**. The full suite has **0 failed** and at least 1335 passed. Paste the final line of a
>   full run made **after** your last edit; a run from before it is not evidence.
> - Criterion 4: `RESULT: PASS`, the sha `dae3b4e201a769cb`, and **every step ≤ 225 MB**. That is stricter than the tool's own 240 line; the
>   prototype measured ≤ 213.
> - New criterion 5: `grep -nE "pickle\.(loads|dumps)\(" tests/test_sector_store.py tests/test_sector_pipeline.py` shows no `pickle.loads(`.
>   `pickle.dumps(` lines remain and are expected.
>
> The files list is the original one plus the two test files in R3. Anything else is `BLOCKED`.

## Goal

Every pickled Sectors & Themes blob, in the database and in the pipeline's temp files, is stored **zlib-compressed**, through one pair of
helpers. Reads still accept an uncompressed pickle.

## Why

Gunnar's one-time production load failed on 2026-12-03. The migrations succeeded, but `INSERT INTO sector_archive` with the 23 MB archive pickle died with
`psycopg.OperationalError: SSL connection has been closed unexpectedly`: one very large value sent from a home connection to Render's external
database endpoint. The planner measured zlib level 6 on the real data:

| Blob | Raw | Compressed | Time |
|---|---|---|---|
| Archive | 23.0 MB | **4.0 MB** (17%) | compress 0.2 s, decompress 0.02 s |
| A year-old state (52 pulls) | 26.0 MB | **5.6 MB** | — |

That shrinks the upload about 6×. It also cuts database growth, which Gunnar asked for, and the Render-internal pipeline transfers. Decompressing adds about the
blob's raw size to a compute step's peak; the largest step measured 196 MB, so it stays under the 240 MB budget.

## Files

Create:
- `backend/app/sector_blob.py`
- `backend/tests/test_sector_blob.py`

Modify. Replace **exactly** these calls, and nothing else in each file:

| File | Line(s) today | Change |
|---|---|---|
| `backend/app/sector_archive_load.py` | 68 `pickle.dumps(archive, …)` | `sector_blob.dumps(archive)` |
| `backend/app/sector_ingest.py` | 82 `pickle.dumps(parsed, …)` | `sector_blob.dumps(parsed)` |
| `backend/app/sector_pipeline_compute.py` | 36 `pickle.load(f)`, 43 `pickle.dump(obj, f, …)` | read the bytes and `sector_blob.loads(...)`; write `sector_blob.dumps(obj)` |
| `backend/app/sector_store.py` | 216 and 229 `pickle.loads(...)` | `sector_blob.loads(...)` |
| `backend/app/sector_state.py` | 118 and 145 `pickle.loads(...)`, 192 `pickle.dumps(state, …)` | `sector_blob.loads(...)` / `sector_blob.dumps(state)` |

Remove an `import pickle` that becomes unused. `sector_pipeline_db.py` copies blob bytes without unpickling, so it is **not** changed.

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and report `BLOCKED` instead of editing it. The one
exception is this contract's own `Status:` line, which you set as your prompt instructs.

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## Interface

```python
# backend/app/sector_blob.py: no pandas, numpy or app imports (only pickle and zlib)
LEVEL = 6

def dumps(obj) -> bytes:
    """zlib-compressed pickle (protocol HIGHEST_PROTOCOL, zlib level LEVEL)."""
    return zlib.compress(pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL), LEVEL)

def loads(blob: bytes | memoryview):
    """Inverse of dumps. Also accepts an uncompressed pickle (it starts with b"\\x80"), so blobs and test fixtures written before
    this contract still load. These blobs are written only by this app's own code into its own database."""
    data = bytes(blob)
    return pickle.loads(data if data[:1] == b"\x80" else zlib.decompress(data))
```

A zlib stream starts with `0x78`, and a protocol-2+ pickle with `0x80`, so the test on the first byte is unambiguous.

## Tests (`backend/tests/test_sector_blob.py`)

1. **Round trip:** `loads(dumps({"a": [1, 2.5, "x"], "b": None}))` returns an equal object. `dumps(...)[:1] == b"\x78"`.
2. **Legacy:** `loads(pickle.dumps({"k": 1}, protocol=pickle.HIGHEST_PROTOCOL))` returns `{"k": 1}`. `loads` also accepts a `memoryview`.
3. **Compression:** for a 200,000-element list of repeated floats, `len(dumps(obj)) < len(pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)) / 3`.

## Acceptance criteria

1. `DATABASE_URL="" .venv/bin/pytest tests/test_sector_blob.py -q` passes 3, and `DATABASE_URL="" .venv/bin/pytest -q` passes with **0 failed** (baseline 1332). Paste the final line.
2. `grep -nE "pickle\.(loads|dumps|load|dump)\(" app/sector_archive_load.py app/sector_ingest.py app/sector_pipeline_compute.py app/sector_store.py app/sector_state.py`
   prints nothing.
3. `grep -nE "^\s*(from|import) .*(pandas|numpy|app\.)" app/sector_blob.py` prints nothing.
4. **Planner-run:** `contracts/tools/sector_pipeline_check.py` still prints `RESULT: PASS`, with the served sha `dae3b4e201a769cb` and every step ≤ 240 MB.
   You may run it yourself; it touches only `/tmp`.

## Verification to run and paste

From `backend/`:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_sector_blob.py -q
DATABASE_URL="" .venv/bin/pytest -q
grep -nE "pickle\.(loads|dumps|load|dump)\(" app/sector_archive_load.py app/sector_ingest.py app/sector_pipeline_compute.py app/sector_store.py app/sector_state.py
grep -nE "^\s*(from|import) .*(pandas|numpy|app\.)" app/sector_blob.py
DATABASE_URL="" .venv/bin/python ../contracts/tools/sector_pipeline_check.py
```

State which files you changed.

## Tooltips

None.

## Human verification — does Gunnar need to run anything?

**Yes, after this is accepted:**
1. Commit and deploy, so production can read compressed blobs.
2. Re-run **only** the archive-load command. The migrations are already done.

## Open questions

None.

---

## Report (coder, Rev 1): COMPLETE

Gzip streaming per R1–R4. Test runs: `test_sector_blob.py` 4 passed; full suite 1336 passed. All four greps were clean; `pickle.dumps` fixtures remain in the tests, as expected.
The pipeline check gave PASS, sha dae3b4e201a769cb, max step 210 MB. Files: sector_blob.py, sector_pipeline_compute.py, test_sector_blob.py,
test_sector_store.py, test_sector_pipeline.py (plus the Rev-0 changes to archive_load, ingest, store and state).

## Planner audit (2026-12-03): ACCEPTED

- The `sector_blob.py` text matches R1. `_load` and `_dump_atomically` stream through `load(f)` and `dump(obj, f)`, and the stray lines after `sys.exit` are gone. The planner
  stripped one trailing blank line left at the end of the file.
- The test diff is exactly the two R3 lines plus the imports. Test 4 is present.
- The full suite, re-run by the planner, gave **1336 passed, 0 failed**. The app-module grep and the test `pickle.loads` grep were both clean.
- The planner re-ran `sector_pipeline_check.py`: PASS, sha `dae3b4e201a769cb` IDENTICAL, 4.0 MB archive. Steps: export 62, initial 186,
  folds 184/182/191, rebuild 211, import 67; run 3 fold 182, rebuild 210. Every step is ≤ 225 MB and below the pre-0238 numbers.
- Gunnar must commit and deploy, then re-run only the CLI archive load.
