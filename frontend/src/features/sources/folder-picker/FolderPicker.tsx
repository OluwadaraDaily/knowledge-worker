import { useState } from 'react'

import { DriveBrowser } from './DriveBrowser'
import { SaveBar } from './SaveBar'
import { SelectionChips } from './SelectionChips'
import { TreeLoadError } from './TreeLoadError'
import type { SavedSources, Tab } from './types'
import { useDriveListings } from './useDriveListings'
import { useSourceSelection } from './useSourceSelection'

export function FolderPicker({
  onSaved,
  saveLabel = 'Save folders',
}: {
  onSaved?: (saved: SavedSources) => void
  saveLabel?: string
}) {
  const [tab, setTab] = useState<Tab>('folders')
  const [search, setSearch] = useState('')
  const listings = useDriveListings(tab)
  const { tree } = listings
  const selection = useSourceSelection({
    tree: tree.data,
    docs: listings.docs.data,
    onSaved,
  })

  if (tree.isPending) {
    return (
      <p role="status" className="m-0 text-sm text-muted">
        Loading your Google Drive folders…
      </p>
    )
  }
  if (tree.isError) {
    return (
      <TreeLoadError
        message={tree.error.message}
        onRetry={listings.refreshTree}
      />
    )
  }

  const { selectedIds, selectedFolders, pickedDocs } = selection
  const anySelected = selectedIds.size > 0 || pickedDocs.length > 0

  return (
    <div className="flex flex-col gap-4">
      <DriveBrowser
        tab={tab}
        onTabChange={setTab}
        search={search}
        onSearch={setSearch}
        folders={tree.data}
        listings={listings}
        selection={selection}
      />

      <SelectionChips
        folders={selectedFolders}
        docs={pickedDocs}
        onRemoveFolder={selection.toggleFolder}
        onRemoveDoc={selection.toggleDoc}
      />

      <SaveBar
        folderCount={selectedIds.size}
        docCount={pickedDocs.length}
        saved={selection.loaded && !selection.unsaved && anySelected}
        saving={selection.saving}
        canSave={selection.unsaved}
        label={saveLabel}
        onSave={selection.save}
      />

      {(selection.saveError || selection.loadFailed) && (
        <p role="alert" className="m-0 text-sm text-muted">
          {selection.saveError ?? 'Could not load your saved folders.'}
        </p>
      )}
    </div>
  )
}
