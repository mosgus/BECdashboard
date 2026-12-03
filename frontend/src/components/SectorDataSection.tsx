import { useCallback, useEffect, useRef, useState } from 'react'
import type { DragEvent, JSX } from 'react'
import {
  ApiError,
  deleteNewestSectorPull,
  getSectorData,
  MacroUploadError,
  sectorTemplateUrl,
  uploadSectorPull,
} from '../api/client'
import type { SectorDataStatus } from '../api/client'
import { macroActivityStore } from '../lib/macroActivity'
import { formatDateTime, formatShortDate, gateText } from '../lib/macroData'
import {
  historyLine,
  newestLivePull,
  pulledText,
  SECTOR_INSTRUCTIONS,
  statusLines,
} from '../lib/sectorData'
import { Tooltip } from './Tooltip'

interface SectorDataSectionProps {
  name: string
}

const POLL_MS = 15_000
const NAME_REQUIRED = 'Enter your name above first.'
const NO_ARCHIVE =
  'The sector archive has not been loaded yet. A developer must run the one-time archive load before weekly pulls can update the page.'

const SMALL_BUTTON =
  'text-xs font-medium px-3 py-1.5 rounded-[var(--radius-btn)] bg-brand-surface border border-brand-border text-[var(--color-muted)] hover:bg-brand-border hover:text-foreground disabled:opacity-50 disabled:cursor-not-allowed'

interface Message {
  kind: 'error' | 'saved'
  text: string
}

// The same icon and spinner the Markets rows use; they are private to MacroDataDialog, which imports this file.
function UploadIcon(): JSX.Element {
  return (
    <svg
      aria-hidden="true"
      width={18}
      height={18}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className="shrink-0"
    >
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="17 8 12 3 7 8" />
      <line x1="12" y1="3" x2="12" y2="15" />
    </svg>
  )
}

function Spinner(): JSX.Element {
  return (
    <span
      aria-hidden="true"
      className="inline-block h-3.5 w-3.5 shrink-0 rounded-full border-2 border-current border-t-transparent opacity-70 motion-safe:animate-spin"
    />
  )
}

/** The Sectors & Themes half of the Macro Data dialog: the weekly Bloomberg pull (upload, history, delete the newest) and
 * the status of the update that turns the pulls into the page. Mounted only while that section is shown. */
export function SectorDataSection({ name }: SectorDataSectionProps): JSX.Element {
  const [data, setData] = useState<SectorDataStatus | null>(null)
  const [loadError, setLoadError] = useState<{ unavailable: boolean; message: string } | null>(null)
  const [busy, setBusy] = useState<'upload' | 'delete' | null>(null)
  const [message, setMessage] = useState<Message | null>(null)
  const [dragOver, setDragOver] = useState(false)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [howOpen, setHowOpen] = useState(false)
  // The newest pull the first click was made against, so a change to the list cancels the confirmation.
  const [confirmingFor, setConfirmingFor] = useState<number | null>(null)

  const input = useRef<HTMLInputElement>(null)
  const requestSeq = useRef(0)
  const appliedSeq = useRef(0)
  const mounted = useRef(true)

  const refresh = useCallback(async (): Promise<void> => {
    const seq = ++requestSeq.current
    try {
      const next = await getSectorData()
      // A slower, older response must not overwrite a newer one.
      if (!mounted.current || seq < appliedSeq.current) return
      appliedSeq.current = seq
      setData(next)
      setLoadError(null)
    } catch (err: unknown) {
      if (!mounted.current) return
      setLoadError({
        unavailable: err instanceof ApiError && err.status === 503,
        message: err instanceof Error ? err.message : 'Failed to load the Sectors & Themes status.',
      })
    }
  }, [])

  useEffect(() => {
    mounted.current = true
    // The first fetch runs from a timer, not in the effect body, so no state is set while the effect runs.
    const first = window.setTimeout(() => void refresh(), 0)
    const interval = window.setInterval(() => void refresh(), POLL_MS)
    return () => {
      mounted.current = false
      window.clearTimeout(first)
      window.clearInterval(interval)
    }
  }, [refresh])

  async function handleFiles(files: File[]): Promise<void> {
    const signer = name.trim()
    if (signer === '') return setMessage({ kind: 'error', text: NAME_REQUIRED })
    if (files.length !== 1) return setMessage({ kind: 'error', text: 'Drop one file.' })
    const file = files[0]
    if (!file.name.toLowerCase().endsWith('.xlsx')) {
      return setMessage({ kind: 'error', text: 'Choose an .xlsx file.' })
    }
    setBusy('upload')
    setMessage(null)
    try {
      await uploadSectorPull(file, signer)
    } catch (err: unknown) {
      if (!mounted.current) return
      let text = 'The upload failed.'
      if (err instanceof MacroUploadError) {
        text = err.unlocksAt !== null ? `Locked until ${formatDateTime(err.unlocksAt)}` : err.message
      } else if (err instanceof Error) {
        text = err.message
      }
      setBusy(null)
      setMessage({ kind: 'error', text })
      if (err instanceof MacroUploadError && err.status === 429) void refresh()
      return
    }
    // The server starts the update at once; the header should show it without waiting for the next visit.
    macroActivityStore.check()
    if (!mounted.current) return
    setBusy(null)
    setMessage({ kind: 'saved', text: 'Uploaded. The page updates in a few minutes.' })
    await refresh()
  }

  async function handleDelete(): Promise<void> {
    const signer = name.trim()
    if (signer === '') return setMessage({ kind: 'error', text: NAME_REQUIRED })
    setBusy('delete')
    setMessage(null)
    try {
      await deleteNewestSectorPull(signer)
    } catch (err: unknown) {
      if (!mounted.current) return
      setBusy(null)
      setMessage({ kind: 'error', text: err instanceof Error ? err.message : 'The delete failed.' })
      void refresh()
      return
    }
    macroActivityStore.check()
    if (!mounted.current) return
    setBusy(null)
    await refresh()
  }

  if (data === null && loadError === null) return <p className="text-sm text-[var(--color-muted)]">Loading…</p>

  if (data === null && loadError !== null) {
    return (
      <div className="flex flex-col items-start gap-3">
        <p className="text-sm text-brand-negative">
          {loadError.unavailable ? 'Uploads are unavailable: the server has no database.' : loadError.message}
        </p>
        {!loadError.unavailable && (
          <Tooltip label="Try loading the Sectors & Themes status again">
            <button type="button" onClick={() => void refresh()} className={SMALL_BUTTON}>
              Retry
            </button>
          </Tooltip>
        )}
      </div>
    )
  }
  if (data === null) return <></>

  const lines = statusLines(data)
  const failed = !data.update_running && data.last_update?.status === 'failure'
  const newest = newestLivePull(data.pulls)
  const uploading = busy === 'upload'
  const locked = !data.gate.allowed
  const disabled = uploading || locked
  const inWindow = data.gate.allowed && !data.gate.opens_window
  const confirming = newest !== null && confirmingFor === newest.id

  function handleDrop(event: DragEvent<HTMLDivElement>): void {
    event.preventDefault()
    setDragOver(false)
    if (disabled) return
    void handleFiles(Array.from(event.dataTransfer.files))
  }

  function handleDeleteClick(): void {
    if (newest === null) return
    if (!confirming) {
      setConfirmingFor(newest.id)
      return
    }
    setConfirmingFor(null)
    void handleDelete()
  }

  const dropZone = (
    <div
      role="button"
      tabIndex={disabled ? -1 : 0}
      aria-disabled={disabled}
      aria-label="Upload the weekly Sectors & Themes pull"
      onClick={() => {
        if (!disabled) input.current?.click()
      }}
      onKeyDown={(event) => {
        if (!disabled && (event.key === 'Enter' || event.key === ' ')) {
          event.preventDefault()
          input.current?.click()
        }
      }}
      onDragOver={(event) => {
        event.preventDefault()
        if (!disabled) setDragOver(true)
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={handleDrop}
      className={`flex-1 flex items-center justify-center gap-2 text-center text-xs px-3 py-3 rounded-[var(--radius-btn)] border border-dashed ${
        disabled
          ? 'border-brand-border text-[var(--color-muted)] opacity-60 cursor-not-allowed'
          : dragOver
            ? 'border-brand-primary bg-brand-primary text-white cursor-pointer'
            : 'border-brand-primary bg-brand-primary/10 text-brand-primary hover:bg-brand-primary/20 cursor-pointer'
      }`}
    >
      {!locked && <UploadIcon />}
      <span>{locked ? 'Locked' : 'Drop .xlsx here'}</span>
      <input
        ref={input}
        type="file"
        accept=".xlsx"
        tabIndex={-1}
        className="sr-only"
        onClick={(event) => event.stopPropagation()}
        onChange={(event) => {
          const files = Array.from(event.target.files ?? [])
          event.target.value = ''
          void handleFiles(files)
        }}
      />
    </div>
  )

  const deleteButton = (
    <button
      type="button"
      disabled={newest === null || busy !== null}
      onClick={handleDeleteClick}
      onBlur={() => setConfirmingFor(null)}
      className={`${SMALL_BUTTON} ${confirming ? 'text-brand-negative' : ''}`}
    >
      {confirming && newest !== null ? `Confirm delete (${pulledText(newest.pulled)})` : 'Delete newest pull'}
    </button>
  )

  return (
    <div>
      <div className="mb-4 text-sm">
        {data.archive === null && <p className="text-brand-negative mb-1">{NO_ARCHIVE}</p>}
        <p className={`flex items-center gap-2 ${failed ? 'text-brand-negative' : 'text-foreground'}`}>
          {data.update_running && <Spinner />}
          {lines[0]}
        </p>
        {lines.slice(1).map((line) => (
          <p key={line} className="text-xs text-[var(--color-muted)] mt-0.5">
            {line}
          </p>
        ))}
      </div>

      <section className="mb-4">
        <div className="border-b border-brand-border py-3">
          <div className="flex flex-col md:flex-row md:items-start md:justify-between gap-3">
            <div className="min-w-0">
              <p className="text-sm text-foreground">Weekly pull · Bloomberg</p>
              <p className="text-xs text-[var(--color-muted)]">
                {newest === null
                  ? 'No weekly pull uploaded yet'
                  : `Newest pull: ${pulledText(newest.pulled)} · ${newest.uploaded_by} uploaded this on ${formatShortDate(newest.uploaded_at)}`}
              </p>
              <p className={`text-xs ${inWindow ? 'text-amber-600' : 'text-[var(--color-muted)]'}`}>
                {gateText(data.gate)}
              </p>
            </div>

            <div className="flex items-center gap-2 md:w-80 flex-shrink-0">
              {locked ? (
                <Tooltip label="A pull was uploaded recently. New uploads open again at the time shown" block>
                  {dropZone}
                </Tooltip>
              ) : (
                <Tooltip
                  label="Upload this week's Sectors & Themes pull (the values copy). The page updates a few minutes after it is accepted"
                  block
                >
                  {dropZone}
                </Tooltip>
              )}
              <Tooltip label="Download the Bloomberg refresh workbook (formulas only) to pull new data at the terminal">
                <a
                  href={sectorTemplateUrl()}
                  download
                  className="text-xs font-medium underline text-[var(--color-muted)] hover:text-foreground"
                >
                  Refresh workbook
                </a>
              </Tooltip>
            </div>
          </div>

          {uploading && (
            <p role="status" className="flex items-center gap-2 text-xs text-[var(--color-muted)] mt-2">
              <Spinner />
              Uploading and checking… this takes up to a minute
            </p>
          )}
          {message !== null && (
            <p
              role={message.kind === 'error' ? 'alert' : 'status'}
              className={`text-xs mt-2 ${message.kind === 'error' ? 'text-brand-negative' : 'text-[var(--color-muted)]'}`}
            >
              {message.text}
            </p>
          )}

          <div className="flex flex-wrap items-center gap-2 mt-2">
            {confirming ? (
              <Tooltip label="Click again to delete it. The page then updates without it">{deleteButton}</Tooltip>
            ) : (
              <Tooltip label="Delete the most recent weekly pull, for example if the wrong file was uploaded. Signed with your name">
                {deleteButton}
              </Tooltip>
            )}
            <Tooltip label="Show step-by-step instructions for getting the weekly pull">
              <button
                type="button"
                aria-expanded={howOpen}
                onClick={() => setHowOpen((value) => !value)}
                className={SMALL_BUTTON}
              >
                How to get it
              </button>
            </Tooltip>
            <Tooltip label="Show every weekly pull, including deleted ones">
              <button
                type="button"
                aria-expanded={historyOpen}
                onClick={() => setHistoryOpen((value) => !value)}
                className={SMALL_BUTTON}
              >
                History ({data.pulls.length})
              </button>
            </Tooltip>
          </div>

          {historyOpen && (
            <ul className="mt-2 flex flex-col gap-1 text-xs text-[var(--color-muted)]">
              {data.pulls.map((pull) => (
                <li key={pull.id} className={pull.deleted_at !== null ? 'line-through' : undefined}>
                  {historyLine(pull)}
                </li>
              ))}
            </ul>
          )}
          {howOpen && (
            <div className="mt-2 text-xs text-[var(--color-muted)]">
              <p className="font-semibold text-foreground">{SECTOR_INSTRUCTIONS.where}</p>
              <ol className="list-decimal ml-5 mt-1 flex flex-col gap-0.5">
                {SECTOR_INSTRUCTIONS.steps.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
              <p className="mt-1">{SECTOR_INSTRUCTIONS.note}</p>
            </div>
          )}
        </div>
      </section>
    </div>
  )
}
