import { ChevronRight, Folder } from 'lucide-react'
import { useState } from 'react'

import type { FolderNode } from './types'

export function TreeNode({
  node,
  depth,
  selectedIds,
  isIncluded,
  onToggle,
}: {
  node: FolderNode
  depth: number
  selectedIds: Set<string>
  isIncluded: (id: string) => boolean
  onToggle: (id: string) => void
}) {
  const [expanded, setExpanded] = useState(depth < 1)
  const hasChildren = node.children.length > 0
  const included = isIncluded(node.id)

  return (
    <li>
      <div
        className="flex items-center gap-1 rounded-md py-0.5 pr-2 hover:bg-hover"
        style={{ paddingLeft: `${depth * 1.25}rem` }}
      >
        {hasChildren ? (
          <button
            type="button"
            aria-label={`${expanded ? 'Collapse' : 'Expand'} ${node.name}`}
            aria-expanded={expanded}
            onClick={() => setExpanded((value) => !value)}
            className="inline-flex size-7 shrink-0 cursor-pointer items-center justify-center rounded border-0 bg-transparent text-subtle hover:text-text focus-visible:outline-2 focus-visible:outline-accent"
          >
            <ChevronRight
              className={`size-4 transition-transform duration-150 ease-out motion-reduce:transition-none ${expanded ? 'rotate-90' : ''}`}
              aria-hidden="true"
            />
          </button>
        ) : (
          <span className="size-7 shrink-0" aria-hidden="true" />
        )}
        <label
          className={`flex min-w-0 flex-1 items-center gap-2.5 py-1.5 text-sm ${included ? 'cursor-default text-subtle' : 'cursor-pointer text-text'}`}
        >
          <input
            type="checkbox"
            aria-label={node.name}
            checked={selectedIds.has(node.id) || included}
            disabled={included}
            onChange={() => onToggle(node.id)}
            className="size-4 shrink-0 cursor-pointer accent-accent disabled:cursor-default"
          />
          <Folder className="size-4 shrink-0 text-subtle" aria-hidden="true" />
          <span className="truncate">{node.name}</span>
          {included && (
            <span className="ml-auto shrink-0 text-xs text-subtle">
              Included
            </span>
          )}
        </label>
      </div>
      {hasChildren && expanded && (
        <ul className="m-0 list-none p-0">
          {node.children.map((child) => (
            <TreeNode
              key={child.id}
              node={child}
              depth={depth + 1}
              selectedIds={selectedIds}
              isIncluded={isIncluded}
              onToggle={onToggle}
            />
          ))}
        </ul>
      )}
    </li>
  )
}
