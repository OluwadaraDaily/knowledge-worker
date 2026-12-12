import { button } from '../../../shared/ui/styles'
import { GOOGLE_START_URL } from '../../connection'
import { ConnectedAccount } from './ConnectedAccount'
import { useGoogleAccount } from './useGoogleAccount'

export function GoogleAccount() {
  const account = useGoogleAccount()
  const { connection } = account

  if (connection.isPending) {
    return <p className="m-0 text-sm text-muted">Checking connection…</p>
  }
  if (connection.isError) {
    return (
      <p role="alert" className="m-0 text-sm text-muted">
        Could not reach the workspace service. Try again in a moment.
      </p>
    )
  }
  if (!account.connected) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="m-0 text-sm text-muted">
          Not connected. Connect Google to choose folders and sync documents.
        </p>
        <a href={GOOGLE_START_URL} className={button()}>
          Connect Google
        </a>
      </div>
    )
  }
  return <ConnectedAccount email={connection.data.email} account={account} />
}
