import { DocsPanel } from './DocsPanel'
import { FolderTree } from './FolderTree'
import { RefreshButton } from './RefreshButton'
import { Tabs } from './Tabs'
import type { FolderNode, Tab } from './types'
import type { useDriveListings } from './useDriveListings'
import type { useSourceSelection } from './useSourceSelection'

/** The Folders and Docs tabs over the user's Drive, with a refresh for the open one. */
export function DriveBrowser({
  tab,
  onTabChange,
  search,
  onSearch,
  folders,
  listings: { docs, tree, refreshDocs, refreshTree },
  selection,
}: {
  tab: Tab
  onTabChange: (tab: Tab) => void
  search: string
  onSearch: (value: string) => void
  folders: FolderNode[]
  listings: ReturnType<typeof useDriveListings>
  selection: ReturnType<typeof useSourceSelection>
}) {
  const onDocsTab = tab === 'docs'
  return (
    <section
      aria-labelledby="drive-heading"
      className="overflow-hidden rounded-xl border border-border bg-surface"
    >
      <div className="flex items-center justify-between gap-3 border-b border-border px-2 py-1.5">
        <h2 id="drive-heading" className="sr-only">
          Your Google Drive
        </h2>
        <Tabs tab={tab} onChange={onTabChange} />
        <RefreshButton
          label={onDocsTab ? 'Refresh Docs' : 'Refresh folders'}
          refreshing={onDocsTab ? docs.isFetching : tree.isFetching}
          onRefresh={onDocsTab ? refreshDocs : refreshTree}
        />
      </div>
      <div
        role="tabpanel"
        id="picker-panel-folders"
        aria-labelledby="picker-tab-folders"
        hidden={onDocsTab}
      >
        <FolderTree
          nodes={folders}
          selectedIds={selection.selectedIds}
          isIncluded={selection.isIncluded}
          onToggle={selection.toggleFolder}
        />
      </div>
      <div
        role="tabpanel"
        id="picker-panel-docs"
        aria-labelledby="picker-tab-docs"
        hidden={!onDocsTab}
      >
        {onDocsTab && (
          <DocsPanel
            docs={docs}
            search={search}
            onSearch={onSearch}
            picks={selection.picks}
            isCovered={selection.isCovered}
            onToggle={selection.toggleDoc}
            onRetry={refreshDocs}
          />
        )}
      </div>
    </section>
  )
}
