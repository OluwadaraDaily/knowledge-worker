import { Link } from '@tanstack/react-router'

import { timeAgo } from '../../../shared/lib/time'
import { button } from '../../../shared/ui/styles'
import { StepHeading } from '../StepHeading'

export function WelcomeBackStep({
  folderCount,
  documentText,
  completedAt,
  syncError,
  onReviewFolders,
  onSync,
}: {
  folderCount: number
  documentText: string
  completedAt: string | null
  syncError: string | null
  onReviewFolders: () => void
  onSync: () => void
}) {
  const folders = folderCount === 1 ? 'folder' : `${folderCount} folders`
  const lastSynced = completedAt ? `, last synced ${timeAgo(completedAt)}` : ''
  return (
    <>
      <StepHeading title="Welcome back">
        {`Your ${folders} and ${documentText} are still here${lastSynced}. Sync again to pick up recent changes in Google Drive.`}
      </StepHeading>
      <div className="flex flex-wrap gap-2">
        <Link to="/ask" className={button('primary', 'lg')}>
          Start asking
        </Link>
        <button
          type="button"
          onClick={onReviewFolders}
          className={button('secondary', 'lg')}
        >
          Review folders
        </button>
        <button
          type="button"
          onClick={onSync}
          className={button('secondary', 'lg')}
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
}
