# Contract 0221 — Macro: in-app constituent-price download job (auto after FactSet upload, manual with 24 h cooldown) + activity status

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** sonnet <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

The backend runs contract 0220's price download (`python -m app.macro_price_download`) as a **background job**:
- **Automatically** after each new FactSet pull upload or revert.
- **On request** from a signed `POST /macro/prices/download`. It is refused while a download runs, and for 24 h after a successful one.
- **Afterwards** it requests a Macro rebuild.

A new lightweight `GET /macro/activity` reports what is running: the download with its chunk progress, and the rebuild. The frontend's
global indicator (contract 0222) polls it.

## Why

`REBUILD.md`, "Constituent prices: a CLI downloader first" and its new decision paragraph (Gunnar, 2026-12-02):
- **Auto + button.** Holdings change with each weekly FactSet upload, so prices refresh with them. A button allows a manual refresh.
- **Interrupted run → failed, retry allowed.** There is no resume. Prices are written once at the end, as in 0220, so a killed run never
  leaves half the prices behind. Render restarts on deploy and sleeps after 15 minutes without visitors.
- **24 h cooldown after a *successful* manual or automatic run, for the manual trigger only.** A failed or interrupted run never locks.

Gunnar also asked that users can keep navigating while this runs and see a spinner on every page, like the universe sweep. That needs a
cheap status endpoint and rebuild visibility, which today lives only in `macro_build`'s in-process `_running` flag.

## Files

Create:
- `backend/app/macro_price_job.py`: the job runner, state and activity.
- `backend/tests/test_macro_price_job.py`.

Modify:
- `backend/app/macro_build.py`: add one public function, `rebuild_running() -> bool`. Nothing else.
- `backend/app/routers/macro.py`:
  - `GET /macro/activity`;
  - `POST /macro/prices/download`;
  - the auto trigger in `_store_and_rebuild` and `revert_slot`;
  - `price_job` in `GET /macro/data`.
- `backend/app/schemas.py`: `MacroPriceJob`, `MacroActivity`, and `MacroDataStatus.price_job`.
- `backend/tests/test_api_macro_data.py`: only if an existing assertion compares the **whole** `/macro/data` body and so needs `price_job`.
  Name each one you change.
- `backend/tests/conftest.py`: **add exactly one autouse fixture.** This is mandatory. Existing tests (`test_api_macro_data.py:77,130`,
  `test_api_macro.py:166`) upload every slot, including `factset`, and the auto trigger would start a **real subprocess** that conftest's
  socket block cannot reach, downloading from Yahoo against the test database. Add:
  ```python
  @pytest.fixture(autouse=True)
  def no_macro_price_job(monkeypatch):
      """No test may start the real price-download job (a subprocess that would reach Yahoo). Tests that
      exercise the job override _spawn themselves."""
      spawned: list = []
      monkeypatch.setattr("app.macro_price_job._spawn", lambda target: spawned.append(target))
      return spawned
  ```
  `test_macro_price_job.py` overrides `_spawn` per test, so that runs happen inline with the fake `Popen`.

**Touch nothing else.** In particular, `macro_price_download.py`, `macro_prices.py`, `macro_store.py`, the frontend and the migrations are untouched,
and no new table is added. If the work appears to require editing a file not on this list, stop and report `BLOCKED` instead of editing it.
The one exception is this contract's own `Status:` line, which you set as your prompt instructs.

## Interface

### `app/macro_price_job.py`

```python
JOB_NAME = "macro_prices"                # job_runs.job_name
STATE_KEY = "macro_prices_started"       # app_state key: started_at of the newest run that began
COOLDOWN = timedelta(hours=24)
WORKER_TIMEOUT_S = 25 * 60               # 0220's 12-minute retry budget plus about 8 minutes of download, with margin
_CHUNK_LINE = re.compile(r"^\s*chunk (\d+)/(\d+):")

class PriceJobRunning(Exception): ...
class PriceJobCooldown(Exception):
    def __init__(self, unlocks_at: datetime): ...   # str(): "Prices were downloaded recently. The next manual download is allowed at <iso>."

def request_download(requested_by: str, *, manual: bool, now: datetime | None = None) -> None:
    """manual=True (the button):
         - running: raise PriceJobRunning;
         - last *successful* run finished less than COOLDOWN ago: raise PriceJobCooldown(finished_at + COOLDOWN);
         - otherwise: start.
       manual=False (after a FactSet upload or revert):
         - never refused;
         - running: remember ONE follow-up run (like macro_build's _pending);
         - otherwise: start."""

def activity(now: datetime | None = None) -> dict:
    """{"prices": price_job_status(now), "rebuild_running": macro_build.rebuild_running()}"""

def price_job_status(now: datetime | None = None) -> dict:
    """{"state", "phase", "chunk", "chunks", "started_at", "finished_at", "error", "requested_by", "next_manual_at"}"""

_spawn = lambda target: threading.Thread(target=target, name="macro-prices", daemon=True).start()   # tests monkeypatch to run inline
```

**In-process state:** `_STATE_LOCK`, `_running`, `_pending`, `_progress` and `_requested_by`, kept under the lock. A single web process
(`WEB_CONCURRENCY=1`) makes this sound, exactly as for `macro_build` and the universe sweep.

**The runner loop** keeps going while `_pending` is set. Each run:
1. Set `_pending = False`. Set `started_at = now (UTC)`. Write the `app_state` row `STATE_KEY = started_at`, with a private `_get_state`/`_set_state`
   pair copied from `app/ff3.py`.
2. `with record_run(JOB_NAME, started_at) as detail:`
   - `detail["requested_by"] = …` and `detail["trigger"] = "manual" | "upload"`.
   - Start `subprocess.Popen([sys.executable, "-u", "-m", "app.macro_price_download"], cwd=<backend dir>, stdout=PIPE, stderr=STDOUT, text=True)`.
   - **Read the output line by line:**
     - Until the first line containing `retry ` or `secondary board`, every line matching `_CHUNK_LINE` sets the progress to `(i, n)`, with phase `"downloading"`.
     - From that line on, the phase is `"retrying"`, and `chunk` lines no longer move the progress.
     - Keep the last 20 lines.
   - **Enforce `WORKER_TIMEOUT_S`** with a deadline; on expiry, kill the process and raise `RuntimeError("the download did not finish within 1500 s")`.
   - **Non-zero exit code:** raise `RuntimeError` with the kept lines joined, at most 2,000 characters.
   - **Success:** set `detail["result"]` to the last non-empty line, e.g. `requested 1796 tickers, wrote 1796 rows`.
3. **After a successful run only,** request a rebuild exactly as the router's `_rebuild_if_complete` does: `key = current_inputs_key()`, and if `key`,
   `request_rebuild(key)`. Import from `app.macro_build`.
4. **Exceptions:** an exception from a run is already recorded by `record_run`. Log it, and continue the loop. One failed run must not kill the runner.
5. **Clear the progress** when a run ends.

**`price_job_status` reads the newest `job_runs` row for `JOB_NAME` (call it `last`) and the `STATE_KEY` marker (call it `marker`):**

| state | when |
|---|---|
| `"running"` | the in-process `_running` flag is set |
| `"interrupted"` | not running, `marker` is set, and there is either no `last` or `last.started_at < marker` |
| `"failed"` | not running and `last.status == "failure"` |
| `"idle"` | otherwise, including no runs ever |

- **`phase`, `chunk`, `chunks`:** taken from the progress while running, otherwise `None`.
- **`started_at`:**
  - while running: the current run's start;
  - when interrupted: `marker`;
  - otherwise: `last.started_at`, or `None`.
- **`finished_at`:** `last.finished_at`, or `None`.
- **`error`:** the failure message's last non-empty line when the state is failed.
  - When interrupted: `"The last download stopped before it finished (the server restarted). Start it again."`
  - Otherwise: `None`.
- **`requested_by`:** while running, the current requester; otherwise `last.detail.get("requested_by")`.
- **`next_manual_at`:** the newest **successful** run's `finished_at + COOLDOWN`, if that is still in the future; otherwise `None`.
- **All datetimes are UTC-aware.** Use an `_as_utc` like `macro_prices._as_utc`, because SQLite returns naive datetimes.

### `macro_build.py`

```python
def rebuild_running() -> bool:
    with _STATE_LOCK:
        return _running
```

### Routes (`routers/macro.py`)

- **`GET /macro/activity`** returns the `MacroActivity` response model.
  - It does **not** 503 without a database. It returns `{"prices": {"state": "idle", … all None}, "rebuild_running": False}`,
    so the global indicator never errors on a local backend with no database.
- **`POST /macro/prices/download?requested_by=<name>`:**
  - `_require_database()`.
  - Clean the name with `macro_store._clean_signature`. Importing that private helper is fine. It raises `InvalidSignature`, which becomes 400.
  - `request_download(name, manual=True)`. Success is **202** with `MacroActivity`.
  - `PriceJobRunning` becomes **409** with `{"message": "A price download is already running."}` as `detail`.
  - `PriceJobCooldown` becomes **429** with `{"message": str(exc), "unlocks_at": iso}` as `detail`. That is the same shape as the upload 429,
    so the frontend's `MacroUploadError` handling applies.
- **Auto trigger.**
  - In `_store_and_rebuild`, after `store_upload` succeeds and **only when `slot_id == "factset"`**, call `macro_price_job.request_download(uploaded_by, manual=False)`.
  - In `revert_slot`, likewise, after a successful revert of `"factset"`, use the reverter's name.
  - Keep `_rebuild_if_complete()` where it is. The rebuild after the upload runs on the old prices, and a second one follows when the download completes.
    That second rebuild is intended.
- **`GET /macro/data`** gains `price_job=MacroPriceJob(**macro_price_job.price_job_status())`.

### `schemas.py`

- **`MacroPriceJob`** has these fields:
  - `state: Literal["idle", "running", "interrupted", "failed"]`;
  - `phase: Literal["downloading", "retrying"] | None`;
  - `chunk: int | None` and `chunks: int | None`;
  - `started_at`, `finished_at` and `next_manual_at`: `datetime | None`;
  - `error: str | None` and `requested_by: str | None`.
- **`MacroActivity`:** `prices: MacroPriceJob` and `rebuild_running: bool`.
- **`MacroDataStatus`** gains `price_job: MacroPriceJob`.

## Out of scope

- Resuming a download, a staging table, any migration, or any new table.
- Changing 0220's CLI module.
- The frontend, which is contract 0222.
- Pruning old tickers.
- Any change to the upload lock or the rebuild's failure memo.

## Acceptance criteria

All in `test_macro_price_job.py` unless stated, against SQLite `db_mode` following the pattern in `tests/test_macro_prices.py`.
- **Inline runs.** Monkeypatch `macro_price_job._spawn` to run inline.
- **Fake subprocess.** Monkeypatch `macro_price_job.subprocess.Popen` with a fake whose `stdout` yields given lines, and whose `wait()`/`returncode` give a set code.
- **Rebuild spy.** Monkeypatch `request_rebuild` and `current_inputs_key` as imported in `macro_price_job` with spies.

Fake outputs are literal lists, for example:

```python
OK = ["Downloading 250 constituent price histories...\n", "  chunk 1/3: 100 tickers\n", "  chunk 2/3: 100 tickers\n",
      "  chunk 3/3: 50 tickers\n", "  retry 1: 2 tickers came back empty\n", "  chunk 1/1: 2 tickers\n",
      "250 of 250 tickers have prices\n", "requested 250 tickers, wrote 250 rows\n"]
```

1. **A successful auto run:**
   - one `job_runs` row with `job_name == "macro_prices"`, `status == "success"` and `detail["result"] == "requested 250 tickers, wrote 250 rows"`;
   - `detail["trigger"] == "upload"`;
   - `request_rebuild` was called once, with the spy key;
   - `price_job_status()["state"] == "idle"`, and `next_manual_at == finished_at + 24 h`.
2. **Progress parsing.** A fake that, at the moment `"  chunk 2/3"` is read, records `price_job_status()` shows `state == "running"`, `phase == "downloading"`, `chunk == 2` and `chunks == 3`.
   At the retry's `"  chunk 1/1"`, it shows `phase == "retrying"` with `chunk == 3` and `chunks == 3`, unchanged.
   Capture this from inside the fake's line iterator.
3. **A failed run, exit code 1** with last line `No live FactSet pull uploaded: upload FactSet_CY_Pull.xlsx in the Macro Data dialog first.`:
   - a `failure` row;
   - `state == "failed"`;
   - `error` equal to that line;
   - `request_rebuild` **not** called;
   - `next_manual_at is None`.
4. **Interrupted.** Write the `STATE_KEY` marker with no `job_runs` row and nothing running in-process.
   The state is `"interrupted"`, with the exact error text above, and `started_at == marker`.
5. **Manual cooldown.**
   - After a success at `T`, `request_download("Ada", manual=True, now=T + 1 h)` raises `PriceJobCooldown`, with `unlocks_at == finished_at + 24 h`.
   - At `finished_at + 24 h + 1 s` it starts.
   - After a **failed** run, a manual request starts immediately.
6. **Auto ignores the cooldown, and running causes one follow-up.**
   - Within the cooldown, `request_download("Ada", manual=False)` starts.
   - With `_running` set, two auto requests followed by the runner finishing produce exactly **one** further run.
     You may test this by driving `_run_loop`-style internals; name them in the report.
7. **Running refuses manual.** With `_running` set, a manual request raises `PriceJobRunning`.
8. **Timeout.** With `WORKER_TIMEOUT_S` monkeypatched small and a fake whose lines block or keep coming past the deadline:
   - the fake's `kill()` is called;
   - a failure row is recorded, with the message containing `did not finish within`.

**API** (`test_macro_price_job.py`, using the existing client fixtures pattern):

9. **`GET /macro/activity`:**
   - with no database it returns 200, `prices.state == "idle"` and `rebuild_running is False`;
   - with `db_mode` it returns the same shape.
10. **`POST /macro/prices/download`:**
    - `requested_by=Ada` returns 202;
    - `requested_by=%20` returns 400;
    - while running, 409 with `detail.message`;
    - inside the cooldown, 429 with `detail.unlocks_at`.
11. **The upload hook.** Uploading the factset template through `POST /macro/slots/factset` calls `request_download(<name>, manual=False)` once; spy on it.
    Uploading the `pmis` template does not call it. A factset revert calls it.
12. `GET /macro/data` includes `price_job.state`.
13. **No test starts a real download.** `grep -n "no_macro_price_job" tests/conftest.py` prints the fixture line. While the suite runs, nothing
    may reach `subprocess.Popen` for `app.macro_price_download` except the fakes.
14. `DATABASE_URL="" .venv/bin/pytest -q` passes. The planner-measured baseline is 1122.
    Change existing assertions **only** as the Files section allows, and name each one. Any other change means you stop and report `BLOCKED`.
    **The planner grepped** the old values this contract touches. `MacroDataStatus` gains a field. Any test comparing a full `/macro/data` dict would break,
    and none was found by `grep -n "== {" tests/test_api_macro_data.py`. If one does break, it is covered by the Files allowance.

**Planner-run:**

15. The planner runs one real job locally: the real subprocess against a throwaway SQLite database seeded with the template factset upload, with network.
    He confirms progress moves through the chunks and that the run ends in success with a rebuild requested.

**`BLOCKED` is the right answer to a criterion that cannot be satisfied.** Do not find a way to make it pass.

## Verification to run and paste

Run from `backend/`. `DATABASE_URL=""` is mandatory:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_macro_price_job.py -q
DATABASE_URL="" .venv/bin/pytest -q
grep -n "def rebuild_running" app/macro_build.py
grep -n "macro_price_job.request_download" app/routers/macro.py
grep -n "no_macro_price_job" tests/conftest.py
```

## Human verification — does Gunnar need to run anything?

**After 0222 also ships, and after deploying:**
1. Upload a FactSet pull. Within seconds, every page shows a spinner reading "Downloading Macro prices (1/18 …)". Navigate around: it stays.
   After about 8 minutes it changes to "Rebuilding Macro scorecard", then disappears, and `/macro` shows fresh Price Breadth.
2. In the Data dialog, "Download prices" is disabled for 24 h after a successful run, with the time it unlocks.

## Open questions

None. If one arises, report `BLOCKED`.
