# Contract 0228 — audit

**Status:** accepted (2026-12-02)

## Verdict

Accepted, first time. `build_from_parsed` on the real archive and 3 pulls matches, field for field, what the coworker's page functions received on pandas 2.2.3.

## What the planner re-ran

- `test_sector_snapshot.py`: 13 passed (6 cases, some parametrised). The full suite has 1211 passed (1198 + 13).
- Criteria 3 and 4: no output. Criterion 5: `2`, the definition plus one line that rounds both `scores` and `breadth`. The audit read it.
- **Criterion 6, exact, planner-run.** The reference was regenerated, then `sector_port_check.py page`, which checks:
  - the subtitles, row order, members, every cell's cls/pos/tip and the bar order and texts;
  - the rank-history dates, ranks and statuses;
  - the heatmap months, order, values and colours;
  - every line and P/E panel's t/v/lo/hi/ticks, mean, pe and spx_pe.
  
  Both universes (11 sectors and 10 themes, with 12 + 11 breadth panels and 11 + 10 P/E panels) are **IDENTICAL**.
- **The code, read against his `universe_panel`:** a transcription of the data parts only. There is no markup, and the tick filter keeps his pixel constants.

## The coder's decisions, judged

- **`reindex` instead of a per-point `asof` for `pe`/`spx_pe`: correct.** The panel series is the `dropna()`'d ratio, so both values exist at
  every `t`, and the real-file check confirms equality.
- **Line panels keyed by group, not short name: accepted.** His dict keyed by short name would silently merge a collision. The titles are
  unchanged and the panel set is identical.
- **An explicit skip of empty P/E panels, matching his `small_multiples`:** accepted.

## Carried forward to phase 5

- **A NaN pillar on the as-of date crashes the rebuild.** His `statuses()` calls `astype(int)` on ranks, and the coder kept that, correctly. A
  future weekly pull with a gap for one group on the latest date would make the whole sector rebuild raise. Phase 5's rebuild must keep the
  previous snapshot live on failure, as Markets does, and surface the error in the Data dialog. Whether the page should instead degrade
  per group is a later decision.
- **Memory:** the full chain from parsed inputs takes 3.5 s and peaks at **504 MB**. The JSON is about 0.7 MB.

**What is good here, concretely.** The coder ran the planner's page check before reporting and proved the rounding test can fail. The
`asof` → `reindex` change was justified by an invariant and verified, not just asserted.
