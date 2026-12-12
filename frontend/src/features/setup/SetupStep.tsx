import { AllSetStep } from './steps/AllSetStep'
import { ChooseSourcesStep } from './steps/ChooseSourcesStep'
import { ConnectStep } from './steps/ConnectStep'
import { IndexStep } from './steps/IndexStep'
import { WelcomeBackStep } from './steps/WelcomeBackStep'
import type { useSetupState } from './useSetupState'

/** The body for the current step, including the finished states. */
export function SetupStep({
  state,
}: {
  state: ReturnType<typeof useSetupState>
}) {
  const { sync, markProgressed, setEditingFolders } = state
  const startSync = () => {
    markProgressed()
    sync.sync.mutate()
  }

  if (state.current === 1) return <ConnectStep />
  if (state.current === 2) {
    return (
      <ChooseSourcesStep
        onSaved={(anySelected) => {
          markProgressed()
          if (anySelected) setEditingFolders(false)
        }}
      />
    )
  }
  if (!state.finished) {
    return (
      <IndexStep sync={sync} canSync={state.hasFolders} onSync={startSync} />
    )
  }

  const run = sync.latestRun.data
  // Unchanged documents are skipped by a sync but stay indexed, so they count too.
  const documents = run ? run.documents_indexed + run.documents_skipped : 0
  const documentText = documents === 1 ? '1 document' : `${documents} documents`
  if (state.progressedThisVisit)
    return <AllSetStep documentText={documentText} />
  return (
    <WelcomeBackStep
      folderCount={state.folderCount}
      documentText={documentText}
      completedAt={run?.completed_at ?? null}
      syncError={sync.syncError}
      onReviewFolders={() => setEditingFolders(true)}
      onSync={startSync}
    />
  )
}
