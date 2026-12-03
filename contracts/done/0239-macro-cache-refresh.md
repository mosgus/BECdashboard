# Contract 0239 — Macro: an update's reload also refreshes the load-once cache

**Status:** accepted <!-- open | in-progress | reported | accepted | rejected | abandoned -->
**Assigned to:** haiku <!-- haiku | sonnet -->
**Author:** planner (opus)

## Goal

When a background update finishes, the Macro page and the Sectors & Themes view put the fresh snapshot **into** the load-once cache, not only
on screen. A later remount then shows the new data instead of the pre-update snapshot.

## Why

Found in the 0237 audit. `cachedLoader` (`frontend/src/lib/macroStore.ts`) caches the first snapshot for the whole page load and is never
refreshed. Both reload paths fetch fresh data with the raw client function, which bypasses the cache:
- `SectorsThemes`'s `onEnded` handler calls `getSectorSnapshot()`. The view toggle unmounts SectorsThemes, so after a weekly upload,
  toggling **Markets → Sectors & Themes** shows the old snapshot again until the browser is reloaded.
- `MacroPage`'s `reloadScorecard` calls `getMacroScorecard()`. The same thing happens after navigating away from Macro and back.

## Files

Modify only:
- `frontend/src/lib/macroStore.ts`
- `frontend/src/lib/macroStore.test.ts`
- `frontend/src/pages/MacroPage.tsx`
- `frontend/src/components/SectorsThemes.tsx`

**Touch nothing else.** If the work appears to require editing a file not on this list, stop and report `BLOCKED` instead of editing it. The one
exception is this contract's own `Status:` line, which you set as your prompt instructs.

**`BLOCKED` is the right answer to a contract that cannot be satisfied**, not just to an undecided question. If two criteria
contradict each other, or a criterion would fail on correct work, stop and say which. Do not find a clever way to pass it.

## Interface

Replace `cachedLoader` in `macroStore.ts` with exactly this. The existing doc comment stays, with the one sentence added as shown:

```ts
export interface CachedLoader<T> {
  (): Promise<T>
  /** Loads again and, on success, makes the fresh result the cached one. A failure leaves the cache as it was. */
  refresh: () => Promise<T>
}

/** Wraps a loader so it runs at most once per page load. Every caller shares the same promise, both
 * while it's in flight and after it resolves. A rejection clears the cache, so the next call
 * retries instead of returning the old failure. `refresh` replaces the cached result after a background update. */
export function cachedLoader<T>(load: () => Promise<T>): CachedLoader<T> {
  let cached: Promise<T> | null = null

  const loader = (() => {
    if (cached === null) {
      cached = load().catch((err) => {
        cached = null
        throw err
      })
    }
    return cached
  }) as CachedLoader<T>

  loader.refresh = () =>
    load().then((value) => {
      cached = Promise.resolve(value)
      return value
    })

  return loader
}
```

## Changes

1. `MacroPage.tsx`, in `reloadScorecard`: `getMacroScorecard()` → `loadMacroScorecard.refresh()`. Nothing else in that callback changes.
2. `SectorsThemes.tsx`, in the `onEnded` handler: `getSectorSnapshot()` → `loadSectorSnapshot.refresh()`. Replace the comment above that
   `useEffect` with:
   `// An update this page was watching has finished: take the new page and status, and refresh the load-once cache so a later`
   `// remount (the Markets | Sectors & Themes toggle) shows the new page too. A failure keeps what is shown.`
3. Keep the imports of `getMacroScorecard` and `getSectorSnapshot`: each is still passed to `cachedLoader`.

## Tests (`macroStore.test.ts`: add two cases, change none)

4. **refresh replaces the cache:** `load` resolves 1, then 2. `await loader()` → 1, `await loader.refresh()` → 2, then `await loader()` → 2, and
   `load` was called **2** times.
5. **a failed refresh keeps the cache:** `load` resolves 1, then rejects `new Error('x')`. `await loader()` → 1,
   `loader.refresh()` rejects with `'x'`, then `await loader()` → 1, and `load` was called **2** times.

## Acceptance criteria

1. From `frontend/`: `npx tsc -p tsconfig.app.json --noEmit` exits 0. `npm run test` passes with **665** tests (baseline 663, plus 2). `npm run build`
   passes. `npx oxlint` on the four files reports nothing.
2. `grep -c "getMacroScorecard()" src/pages/MacroPage.tsx` and `grep -c "getSectorSnapshot()" src/components/SectorsThemes.tsx` each print `0`.
3. `git diff src/lib/macroStore.test.ts` has no removed lines.
4. **Planner-run:** the Macro page renders both views with no exception.

## Verification to run and paste

From `frontend/`:

```bash
npx tsc -p tsconfig.app.json --noEmit
npm run test
npm run build
npx oxlint src/lib/macroStore.ts src/lib/macroStore.test.ts src/pages/MacroPage.tsx src/components/SectorsThemes.tsx
grep -c "getMacroScorecard()" src/pages/MacroPage.tsx
grep -c "getSectorSnapshot()" src/components/SectorsThemes.tsx
git diff src/lib/macroStore.test.ts | grep "^-[^-]"
```

State which files you changed. Coders never launch a browser.

## Tooltips

None.

## Human verification — does Gunnar need to run anything?

No. Commit it together with 0237.

## Open questions

None.

---

## Report (coder, haiku): COMPLETE

refresh() was added and both reload paths use it; 2 tests were added. tsc OK, 665 tests passed, the build and oxlint were clean, both greps printed 0, and the test diff is additions only.

## Planner audit (2026-12-03): ACCEPTED

- The diff matches the Interface text exactly; the reload paths call `loadMacroScorecard.refresh()` and `loadSectorSnapshot.refresh()`, and the SectorsThemes comment was replaced.
- Re-ran tsc (OK), the tests (665 passed) and the build (OK). Both greps printed 0, and the test diff has no removed lines.
- The planner fixed the now-stale MacroPage comment ("Bypasses the load-once cache" → "Refreshes the load-once cache"), a comment-only change.
- Render: isolated stub on :8767 plus Vite on :5180. /macro, toggled Sectors & Themes → Markets → Sectors & Themes: no EXCEPTION, and the view rendered
  (with no data status it shows the fixed-snapshot line, as designed).
