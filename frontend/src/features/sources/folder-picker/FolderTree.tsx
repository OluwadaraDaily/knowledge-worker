import { TreeNode } from './TreeNode'
import type { FolderNode } from './types'

export function FolderTree({
  nodes,
  selectedIds,
  isIncluded,
  onToggle,
}: {
  nodes: FolderNode[]
  selectedIds: Set<string>
  isIncluded: (id: string) => boolean
  onToggle: (id: string) => void
}) {
  if (nodes.length === 0) {
    return (
      <p className="m-0 px-4 py-6 text-sm text-muted">
        No folders you own were found. Create one in Google Drive, then refresh.
      </p>
    )
  }
  return (
    <ul
      aria-label="Google Drive folders"
      className="m-0 max-h-[50vh] list-none overflow-y-auto p-1.5"
    >
      {nodes.map((node) => (
        <TreeNode
          key={node.id}
          node={node}
          depth={0}
          selectedIds={selectedIds}
          isIncluded={isIncluded}
          onToggle={onToggle}
        />
      ))}
    </ul>
  )
}
