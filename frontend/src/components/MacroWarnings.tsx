import type { JSX } from 'react'

/** The Macro page's data-freshness warnings (lib/macroWarnings). Renders nothing when there are none. */
export function MacroWarnings({ warnings }: { warnings: string[] }): JSX.Element | null {
  if (warnings.length === 0) return null
  return (
    <div role="status" className="mb-6 rounded-[var(--radius-btn)] border border-brand-border px-4 py-3">
      <p className="text-sm font-medium text-foreground">Check the data</p>
      <ul className="mt-1 space-y-1">
        {warnings.map((warning) => (
          <li key={warning} className="text-sm text-[var(--color-muted)]">
            {warning}
          </li>
        ))}
      </ul>
    </div>
  )
}
