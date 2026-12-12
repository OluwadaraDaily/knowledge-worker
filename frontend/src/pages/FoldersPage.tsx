import { Link, useNavigate } from '@tanstack/react-router'
import { ArrowLeft } from 'lucide-react'

import { FolderPicker } from '../components/sources/FolderPicker'
import { useSync } from '../components/sources/useSync'

export function FoldersPage() {
  const navigate = useNavigate()
  const { sync } = useSync({ enabled: false })

  return (
    <div className="flex flex-col gap-6 pt-6 md:pt-10">
      <header>
        <Link
          to="/sources"
          className="mb-4 inline-flex items-center gap-1.5 rounded-sm text-sm text-muted no-underline hover:text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        >
          <ArrowLeft className="size-4" aria-hidden="true" />
          Sources
        </Link>
        <h1 className="m-0 text-2xl font-semibold tracking-tight text-text">
          Choose folders and Docs
        </h1>
        <p className="m-0 mt-1 max-w-prose text-base text-muted">
          Everything inside a selected folder is included. Only folders you own
          are shown, and access is read-only.
        </p>
      </header>
      <FolderPicker
        saveLabel="Save and sync"
        onSaved={() => {
          // A changed selection needs a full sync to add or remove documents;
          // start it now and show its progress on Sources.
          sync.mutate()
          void navigate({ to: '/sources' })
        }}
      />
    </div>
  )
}
