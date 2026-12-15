import { useSearch } from '@tanstack/react-router'

import { Wordmark } from '../../shared/layout/Wordmark'
import { ThemeToggle } from '../../shared/theme/ThemeToggle'
import { SetupStep } from './SetupStep'
import { Stepper } from './Stepper'
import { useSetupState } from './useSetupState'

export function SetupPage() {
  const google = useSearch({ from: '/setup' }).google
  const state = useSetupState()
  const ready = !state.loading && !state.connectionFailed

  return (
    <div className="min-h-dvh bg-bg font-sans text-text antialiased">
      <header className="flex h-14 items-center justify-between px-4 md:px-6">
        <Wordmark />
        <ThemeToggle />
      </header>
      <main className="mx-auto flex w-full max-w-2xl flex-col gap-8 px-4 pt-6 pb-16 md:pt-12">
        {ready && (
          <nav aria-label="Setup progress">
            <Stepper
              current={state.current}
              completed={state.completed}
              onSelect={() => state.setEditingFolders(true)}
            />
          </nav>
        )}
        {google === 'not_allowed' && ready && (
          <p
            role="alert"
            className="m-0 rounded-lg border border-border bg-surface px-3 py-2.5 text-sm text-muted"
          >
            That Google account doesn’t have access to this workspace. Sign in
            with an allowed account.
          </p>
        )}
        {google === 'denied' && ready && (
          <p
            role="alert"
            className="m-0 rounded-lg border border-border bg-surface px-3 py-2.5 text-sm text-muted"
          >
            {state.connected
              ? 'Google sign-in was cancelled. Your existing connection was not changed.'
              : 'Google sign-in was cancelled. Connect again when you’re ready.'}
          </p>
        )}
        {state.loading ? (
          <p role="status" className="m-0 text-sm text-muted">
            Checking your workspace…
          </p>
        ) : state.connectionFailed ? (
          <p role="alert" className="m-0 text-sm text-muted">
            Could not reach the workspace service. Make sure the backend is
            running, then reload.
          </p>
        ) : (
          <SetupStep state={state} />
        )}
      </main>
    </div>
  )
}
