# Contract 0213 — Presets API: accept leading `#` comment lines before the ticker header

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** haiku <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

`POST /presets` and `PUT /presets/{id}` accept a CSV whose ticker header comes after one or more lines that
start with `#`.

## Why

Since contract 0212, a shares-based portfolio with a realized gain serializes with `# realized_gain: …` (and
possibly `# realized_gain_incomplete: true`) **above** the `ticker,…` header. The frontend parser already skips
leading `#` lines. `PresetIn.validate_csv` in `backend/app/schemas.py` does not: it requires the *first line* to
start with `ticker,`, so saving the BEC preset with a realized gain returns 422. See
`contracts/done/0212-csv-cost-basis.report.md` and the REBUILD.md entry "Presets carry the basis too".

## Files

Modify:
- `backend/app/schemas.py`: `PresetIn.validate_csv` only.
- `backend/tests/test_api_presets.py`: the new test cases below.

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and
report `BLOCKED` instead of editing it. The one exception is this contract's own `Status:` line, which you set as your
prompt instructs.

**`reference files/` is read-only and never belongs on a file list.**

## Interface

In `validate_csv`, replace

```python
first_line = value.split("\n", 1)[0]
```

with

```python
first_line = next((line for line in value.split("\n") if not line.lstrip().startswith("#")), "")
```

Everything else in the validator stays exactly as it is: the `lstrip`, the empty and length checks, the
normalised `ticker,` check with the same error message, and the trailing-newline normalisation. The stored CSV
is the full text including the comment lines, so the comments survive a save.

## Out of scope

- Any other validator, route, model or migration.
- Validating the comment lines' content. The frontend parser owns that.
- Any frontend change.

## Acceptance criteria

1. Add these two cases to the existing `@pytest.mark.parametrize` list of
   `test_create_preset_rejects_invalid_payloads`, so they must return 422:
   - `_payload(csv="# realized_gain: 5\n")`: comments only, with no header line;
   - `_payload(csv="# note\nsymbol,weight\nAAPL,100\n")`: a comment, then a non-ticker header.
2. Add a new test `test_create_preset_accepts_leading_comment_lines`. It posts
   `_payload(csv="# realized_gain: -12.5\n# realized_gain_incomplete: true\nticker,shares,cost_basis\nAAPL,1,50\nCASH,0,")`
   and asserts:
   - status `201`;
   - `response.json()["csv"] == "# realized_gain: -12.5\n# realized_gain_incomplete: true\nticker,shares,cost_basis\nAAPL,1,50\nCASH,0,\n"`.
3. All existing tests in `tests/test_api_presets.py` pass unchanged. The planner measured 13 passing before this contract,
   so there should be 16 after (13 + 2 parametrized + 1 new). **If an existing assertion has to change, stop and report
   `BLOCKED`.**
4. The full backend suite passes. The planner measured 1105 passing before this contract, so there should be 1108 after.

**`BLOCKED` is the right answer to a criterion that cannot be satisfied.** Do not find a way to make it pass.

## Verification to run and paste

Run from `backend/`. `DATABASE_URL=""` keeps every command off the production database:

```bash
DATABASE_URL="" .venv/bin/pytest tests/test_api_presets.py -q
DATABASE_URL="" .venv/bin/pytest -q
grep -n "first_line" app/schemas.py
```

## Human verification — does Gunnar need to run anything?

**Yes, after deploying.** This is a backend change, so it only takes effect on Render after you commit and push
and the backend redeploys. Then:
1. Sell part of a holding that has an Avg cost on your BEC portfolio, so it has a realized gain.
2. Export the CSV. Its first line is `# realized_gain: …`.
3. In Ops → Admin → BEC preset → **Import CSV**, choose that file, then **Save**. It saves with no error.
   Before this contract it failed with a 422.

## Open questions

None.
