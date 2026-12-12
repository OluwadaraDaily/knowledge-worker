import { useQuery } from '@tanstack/react-query'

import { CONNECTION_QUERY_KEY, fetchConnection } from '../connection'
import { DangerZone } from './danger-zone/DangerZone'
import { GoogleAccount } from './google-account/GoogleAccount'

export function SettingsPage() {
  // Shares the cache with GoogleAccount; deletion needs a live connection.
  const connection = useQuery({
    queryKey: CONNECTION_QUERY_KEY,
    queryFn: fetchConnection,
    retry: false,
  })

  return (
    <div className="flex flex-col gap-8 pt-6 md:pt-10">
      <header>
        <h1 className="m-0 text-2xl font-semibold tracking-tight text-text">
          Settings
        </h1>
      </header>
      <section
        aria-labelledby="google-heading"
        className="rounded-xl border border-border bg-surface p-4 md:p-5"
      >
        <h2
          id="google-heading"
          className="m-0 mb-3 text-base font-semibold text-text"
        >
          Google account
        </h2>
        <GoogleAccount />
      </section>
      {connection.data?.connected && <DangerZone />}
    </div>
  )
}
