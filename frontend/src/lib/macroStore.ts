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
