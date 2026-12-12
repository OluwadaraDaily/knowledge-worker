import { useQuery } from '@tanstack/react-query'
import { Link, useSearch } from '@tanstack/react-router'
import { Check } from 'lucide-react'
import { useState } from 'react'

import { Wordmark } from '../components/layout/Wordmark'
import { FolderPicker } from '../components/sources/FolderPicker'
import { SyncPanel } from '../components/sources/SyncPanel'
import {
  fetchPickedDocuments,
  fetchSelectedFolders,
  isIndexed,
} from '../components/sources/api'
import { useSync } from '../components/sources/useSync'
import {
  CONNECTION_QUERY_KEY,
  GOOGLE_START_URL,
  fetchConnection,
} from '../lib/connection'
import { timeAgo } from '../lib/time'
import { ThemeToggle } from '../theme/ThemeToggle'

type Step = 1 | 2 | 3
const STEPS: { step: Step; label: string }[] = [
  { step: 1, label: 'Connect Google' },
  { step: 2, label: 'Choose folders and Docs' },
  { step: 3, label: 'Index documents' },
]

const primaryButton =
  'inline-flex h-10 cursor-pointer items-center justify-center rounded-lg border-0 bg-accent px-4 text-sm font-medium text-accent-fg no-underline transition-[background-color,transform] duration-150 hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:scale-[0.97]'

const secondaryButton =
  'inline-flex h-10 cursor-pointer items-center justify-center rounded-lg border border-border bg-surface px-4 text-sm font-medium text-text no-underline transition-[background-color,transform] duration-150 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:scale-[0.97]'

function Stepper({
  current,
  completed,
  onSelect,
}: {
  current: Step
  completed: (step: Step) => boolean
  onSelect: (step: Step) => void
}) {
  return (
    <ol className="m-0 flex list-none flex-col gap-2 p-0 sm:flex-row sm:gap-6">
      {STEPS.map(({ step, label }) => {
        const done = completed(step) && step !== current
        const content = (
          <>
            <span
              className={`inline-flex size-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                step === current
                  ? 'bg-accent text-accent-fg'
                  : done
                    ? 'bg-accent-soft text-accent'
                    : 'bg-hover text-subtle'
              }`}
            >
              {done ? <Check className="size-3.5" aria-hidden="true" /> : step}
            </span>
            <span
              className={
                step === current ? 'font-medium text-text' : 'text-muted'
              }
            >
              {label}
            </span>
          </>
        )
        return (
          <li key={step} aria-current={step === current ? 'step' : undefined}>
            {done && step === 2 ? (
              // Folders can be revisited; connecting and indexing have their own pages.
              <button
                type="button"
                onClick={() => onSelect(step)}
                className="flex cursor-pointer items-center gap-2 rounded-md border-0 bg-transparent p-0 text-sm hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              >
                {content}
              </button>
            ) : (
              <span className="flex items-center gap-2 text-sm">{content}</span>
            )}
          </li>
        )
      })}
    </ol>
  )
}

function StepHeading({ title, children }: { title: string; children: string }) {
  return (
    <header>
      <h1 className="m-0 text-2xl font-semibold tracking-tight text-text">
        {title}
      </h1>
      <p className="m-0 mt-1.5 max-w-prose text-base leading-relaxed text-muted">
        {children}
      </p>
    </header>
  )
}

export function SetupPage() {
  const googleDenied = useSearch({ from: '/setup' }).google === 'denied'
  const [editingFolders, setEditingFolders] = useState(false)
  // False when the user arrived already set up (e.g. reconnecting a known account).
  const [progressedThisVisit, setProgressedThisVisit] = useState(false)
  const connection = useQuery({
    queryKey: CONNECTION_QUERY_KEY,
    queryFn: fetchConnection,
    retry: false,
  })
  const connected = connection.data?.connected === true
  const folders = useQuery({
    queryKey: ['selected-folders'],
    queryFn: fetchSelectedFolders,
    enabled: connected,
    retry: false,
  })
  const picks = useQuery({
    queryKey: ['picked-documents'],
    queryFn: fetchPickedDocuments,
    enabled: connected,
    retry: false,
  })
  const { latestRun, sync, syncError } = useSync({ enabled: connected })

  // Folders or individually picked Docs: either is enough to sync.
  const hasFolders =
    (folders.data?.length ?? 0) > 0 || (picks.data?.length ?? 0) > 0
  const loading =
    connection.isPending ||
    (connected && (folders.isPending || picks.isPending || latestRun.isPending))
  const current: Step = !connected ? 1 : !hasFolders || editingFolders ? 2 : 3
  const completed = (step: Step) =>
    step === 1 ? connected : step === 2 ? hasFolders : isIndexed(latestRun.data)
  const finished = current === 3 && isIndexed(latestRun.data)

  let body
  if (loading) {
    body = (
      <p role="status" className="m-0 text-sm text-muted">
        Checking your workspace…
      </p>
    )
  } else if (connection.isError) {
    body = (
      <p role="alert" className="m-0 text-sm text-muted">
        Could not reach the workspace service. Make sure the backend is running,
        then reload.
      </p>
    )
  } else if (current === 1) {
    body = (
      <>
        <StepHeading title="Connect your Google account">
          Knowledge Worker reads the Google Docs in folders you choose, with
          read-only access. Nothing is changed in your Drive.
        </StepHeading>
        <div>
          <a href={GOOGLE_START_URL} className={primaryButton}>
            Connect Google
          </a>
        </div>
      </>
    )
  } else if (current === 2) {
    body = (
      <>
        <StepHeading title="Choose folders and Docs">
          Pick the folders to search. Everything inside a selected folder is
          included.
        </StepHeading>
        <FolderPicker
          saveLabel="Save and continue"
          onSaved={(saved) => {
            setProgressedThisVisit(true)
            if (saved.folders.length > 0 || saved.documents.length > 0) {
              setEditingFolders(false)
            }
          }}
        />
      </>
    )
  } else if (finished) {
    const run = latestRun.data
    // Unchanged documents are skipped by a sync but stay indexed, so they count too.
    const documents = run ? run.documents_indexed + run.documents_skipped : 0
    const folderCount = folders.data?.length ?? 0
    const documentText =
      documents === 1 ? '1 document' : `${documents} documents`
    body = progressedThisVisit ? (
      <>
        <StepHeading title="You're all set">
          {`${documentText} indexed and ready. Ask anything about them.`}
        </StepHeading>
        <div>
          <Link to="/ask" className={primaryButton}>
            Start asking
          </Link>
        </div>
      </>
    ) : (
      <>
        <StepHeading title="Welcome back">
          {`Your ${folderCount === 1 ? 'folder' : `${folderCount} folders`} and ${documentText} are still here${
            run?.completed_at
              ? `, last synced ${timeAgo(run.completed_at)}`
              : ''
          }. Sync again to pick up recent changes in Google Drive.`}
        </StepHeading>
        <div className="flex flex-wrap gap-2">
          <Link to="/ask" className={primaryButton}>
            Start asking
          </Link>
          <button
            type="button"
            onClick={() => setEditingFolders(true)}
            className={secondaryButton}
          >
            Review folders
          </button>
          <button
            type="button"
            onClick={() => {
              setProgressedThisVisit(true)
              sync.mutate()
            }}
            className={secondaryButton}
          >
            Sync now
          </button>
        </div>
        {syncError && (
          <p role="alert" className="m-0 text-sm text-muted">
            {syncError}
          </p>
        )}
      </>
    )
  } else {
    body = (
      <>
        <StepHeading title="Index your documents">
          Your Google Docs are read and made searchable. This can take a few
          minutes; you can leave this page while it runs.
        </StepHeading>
        <SyncPanel
          run={latestRun.data ?? null}
          onSync={() => {
            setProgressedThisVisit(true)
            sync.mutate()
          }}
          starting={sync.isPending}
          canSync={hasFolders}
          error={syncError}
        />
      </>
    )
  }

  return (
    <div className="min-h-dvh bg-bg font-sans text-text antialiased">
      <header className="flex h-14 items-center justify-between px-4 md:px-6">
        <Wordmark />
        <ThemeToggle />
      </header>
      <main className="mx-auto flex w-full max-w-2xl flex-col gap-8 px-4 pt-6 pb-16 md:pt-12">
        {!loading && !connection.isError && (
          <nav aria-label="Setup progress">
            <Stepper
              current={current}
              completed={completed}
              onSelect={() => setEditingFolders(true)}
            />
          </nav>
        )}
        {googleDenied && !loading && !connection.isError && (
          <p
            role="alert"
            className="m-0 rounded-lg border border-border bg-surface px-3 py-2.5 text-sm text-muted"
          >
            {connected
              ? 'Google sign-in was cancelled. Your existing connection was not changed.'
              : 'Google sign-in was cancelled. Connect again when you\u2019re ready.'}
          </p>
        )}
        {body}
      </main>
    </div>
  )
}
