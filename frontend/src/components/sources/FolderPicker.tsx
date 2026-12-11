import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { ChevronRight, Folder, RefreshCw, X } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'

import { API_BASE, ApiError } from '../../lib/api'
import { fetchSelectedFolders } from './api'
import type { SelectedFolder } from './api'

type FolderNode = { id: string; name: string; children: FolderNode[] }
type FolderMeta = { node: FolderNode; parentId: string | null; path: string[] }

const RECONNECT_ERROR = 'Reconnect Google to see your folders.'

async function fetchFolderTree(refresh: boolean) {
  // The server keeps the folder list for a few minutes; refresh asks Drive again.
  const query = refresh ? '?refresh=true' : ''
  const response = await fetch(API_BASE + '/drive/folders/tree' + query, {
    credentials: 'include',
  })
  if (!response.ok) {
    throw new ApiError(
      response.status,
      response.status === 401
        ? RECONNECT_ERROR
        : 'Could not load your folders. Try again.',
    )
  }
  return (await response.json()) as FolderNode[]
}

async function saveSelectedFolders(folders: SelectedFolder[]) {
  const response = await fetch(API_BASE + '/drive/folders/selected', {
    method: 'PUT',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ folders }),
  })
  if (!response.ok) {
    throw new ApiError(
      response.status,
      response.status === 409
        ? 'A sync is running. Change folders once it finishes.'
        : 'Could not save your folders. Your selection is kept; try again.',
    )
  }
  return (await response.json()) as SelectedFolder[]
}

const selectionKey = (ids: Iterable<string>) => [...ids].sort().join('|')

const textLink =
  'cursor-pointer rounded-sm border-0 bg-transparent p-0 text-sm text-accent no-underline hover:text-accent-hover hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

export function FolderPicker({
  onSaved,
  saveLabel = 'Save folders',
}: {
  onSaved?: (folders: SelectedFolder[]) => void
  saveLabel?: string
}) {
  const queryClient = useQueryClient()
  const [localIds, setLocalIds] = useState<Set<string> | null>(null)
  // Set by Refresh and Try again, so only those bypass the server's folder cache.
  const refreshNext = useRef(false)
  const tree = useQuery({
    queryKey: ['folder-tree'],
    queryFn: () => {
      const refresh = refreshNext.current
      refreshNext.current = false
      return fetchFolderTree(refresh)
    },
    // Listing Drive is slow; refresh only on request.
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  })
  const refreshTree = () => {
    refreshNext.current = true
    void tree.refetch()
  }
  const saved = useQuery({
    queryKey: ['selected-folders'],
    queryFn: fetchSelectedFolders,
    enabled: tree.isSuccess,
    retry: false,
  })
  const save = useMutation({
    mutationFn: saveSelectedFolders,
    onSuccess: (folders) => {
      queryClient.setQueryData(['selected-folders'], folders)
      setLocalIds(null)
      onSaved?.(folders)
    },
  })

  const meta = useMemo(() => {
    const map = new Map<string, FolderMeta>()
    const collect = (
      nodes: FolderNode[],
      parentId: string | null,
      path: string[],
    ) => {
      for (const node of nodes) {
        const nodePath = [...path, node.name]
        map.set(node.id, { node, parentId, path: nodePath })
        collect(node.children, node.id, nodePath)
      }
    }
    collect(tree.data ?? [], null, [])
    return map
  }, [tree.data])

  const savedIds = new Set(saved.data?.map((folder) => folder.id))
  const selectedIds = localIds ?? savedIds
  const unsaved =
    saved.isSuccess && selectionKey(selectedIds) !== selectionKey(savedIds)

  function ancestors(folderId: string) {
    const result: string[] = []
    let parentId = meta.get(folderId)?.parentId ?? null
    while (parentId) {
      result.push(parentId)
      parentId = meta.get(parentId)?.parentId ?? null
    }
    return result
  }

  const isIncluded = (folderId: string) =>
    ancestors(folderId).some((id) => selectedIds.has(id))

  function toggle(folderId: string) {
    if (isIncluded(folderId)) return
    const next = new Set(selectedIds)
    if (next.has(folderId)) {
      next.delete(folderId)
    } else {
      // Selecting a parent replaces any selected descendants.
      for (const id of selectedIds) {
        if (ancestors(id).includes(folderId)) next.delete(id)
      }
      next.add(folderId)
    }
    setLocalIds(next)
  }

  const selected = [...selectedIds]
    .map((id) => meta.get(id))
    .filter((folder): folder is FolderMeta => folder !== undefined)
    .sort((a, b) => a.path.join('/').localeCompare(b.path.join('/')))

  if (tree.isPending) {
    return (
      <p role="status" className="m-0 text-sm text-muted">
        Loading your Google Drive folders…
      </p>
    )
  }

  if (tree.isError) {
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted"
      >
        <span>{tree.error.message}</span>
        {tree.error.message === RECONNECT_ERROR ? (
          <Link to="/settings" className={textLink}>
            Reconnect Google
          </Link>
        ) : (
          <button type="button" className={textLink} onClick={refreshTree}>
            Try again
          </button>
        )}
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-4">
      <section
        aria-labelledby="drive-heading"
        className="overflow-hidden rounded-xl border border-border bg-surface"
      >
        <div className="flex items-center justify-between gap-3 border-b border-border px-4 py-2.5">
          <h2 id="drive-heading" className="m-0 text-sm font-medium text-muted">
            Your Google Drive
          </h2>
          <button
            type="button"
            onClick={refreshTree}
            disabled={tree.isFetching}
            aria-label="Refresh folders"
            title="Refresh folders"
            className="inline-flex size-8 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent text-muted transition-colors duration-150 hover:bg-hover hover:text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-wait"
          >
            <RefreshCw
              className={`size-4 ${tree.isFetching ? 'animate-spin motion-reduce:animate-none' : ''}`}
              aria-hidden="true"
            />
          </button>
        </div>
        {tree.data.length === 0 ? (
          <p className="m-0 px-4 py-6 text-sm text-muted">
            No folders you own were found. Create one in Google Drive, then
            refresh.
          </p>
        ) : (
          <ul
            aria-label="Google Drive folders"
            className="m-0 max-h-[50vh] list-none overflow-y-auto p-1.5"
          >
            {tree.data.map((node) => (
              <TreeNode
                key={node.id}
                node={node}
                depth={0}
                selectedIds={selectedIds}
                isIncluded={isIncluded}
                onToggle={toggle}
              />
            ))}
          </ul>
        )}
      </section>

      {selected.length > 0 && (
        <ul
          aria-label="Selected folders"
          className="m-0 flex list-none flex-wrap gap-2 p-0"
        >
          {selected.map(({ node, path }) => (
            <li
              key={node.id}
              title={path.join(' / ')}
              className="flex max-w-full items-center gap-1 rounded-md border border-border bg-surface py-1 pr-1 pl-2.5 text-sm text-text"
            >
              <span className="truncate">{node.name}</span>
              <button
                type="button"
                onClick={() => toggle(node.id)}
                aria-label={`Remove ${node.name}`}
                className="inline-flex size-6 shrink-0 cursor-pointer items-center justify-center rounded border-0 bg-transparent text-subtle transition-colors duration-150 hover:bg-hover hover:text-text focus-visible:outline-2 focus-visible:outline-accent"
              >
                <X className="size-3.5" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="m-0 text-sm text-muted" aria-live="polite">
          {selectedIds.size === 1
            ? '1 folder selected'
            : `${selectedIds.size} folders selected`}
          {saved.isSuccess && !unsaved && selectedIds.size > 0 && ' · Saved'}
        </p>
        <button
          type="button"
          onClick={() =>
            save.mutate(
              selected.map(({ node }) => ({ id: node.id, name: node.name })),
            )
          }
          disabled={!unsaved || save.isPending}
          className="inline-flex h-9 cursor-pointer items-center rounded-lg border-0 bg-accent px-3.5 text-sm font-medium text-accent-fg transition-[background-color,transform] duration-150 hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:scale-[0.97] disabled:cursor-not-allowed disabled:bg-hover disabled:text-subtle"
        >
          {save.isPending ? 'Saving…' : saveLabel}
        </button>
      </div>

      {(save.isError || saved.isError) && (
        <p role="alert" className="m-0 text-sm text-muted">
          {save.isError
            ? save.error.message
            : 'Could not load your saved folders.'}
        </p>
      )}
    </div>
  )
}

function TreeNode({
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
