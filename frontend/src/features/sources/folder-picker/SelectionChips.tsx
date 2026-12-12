import { Chip } from './Chip'
import type { FolderMeta } from './types'

export function SelectionChips({
  folders,
  docs,
  onRemoveFolder,
  onRemoveDoc,
}: {
  folders: FolderMeta[]
  docs: { id: string; name: string }[]
  onRemoveFolder: (id: string) => void
  onRemoveDoc: (id: string, name: string) => void
}) {
  if (folders.length === 0 && docs.length === 0) return null
  return (
    <div className="flex flex-col gap-2">
      {folders.length > 0 && (
        <ul
          aria-label="Selected folders"
          className="m-0 flex list-none flex-wrap gap-2 p-0"
        >
          {folders.map(({ node, path }) => (
            <Chip
              key={node.id}
              name={node.name}
              title={path.join(' / ')}
              icon="folder"
              onRemove={() => onRemoveFolder(node.id)}
            />
          ))}
        </ul>
      )}
      {docs.length > 0 && (
        <ul
          aria-label="Picked Docs"
          className="m-0 flex list-none flex-wrap gap-2 p-0"
        >
          {docs.map(({ id, name }) => (
            <Chip
              key={id}
              name={name}
              title={name}
              icon="doc"
              onRemove={() => onRemoveDoc(id, name)}
            />
          ))}
        </ul>
      )}
    </div>
  )
}
