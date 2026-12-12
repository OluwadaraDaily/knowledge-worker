import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import {
  ChevronRight,
  FileText,
  Folder,
  RefreshCw,
  Search,
  X,
} from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'

import { API_BASE, ApiError } from '../../shared/lib/api'
import {
  fetchOwnedDocuments,
  fetchPickedDocuments,
  fetchSelectedFolders,
} from './api'
import type { OwnedDocument, PickedDocument, SelectedFolder } from './api'

type FolderNode = { id: string; name: string; children: FolderNode[] }
type FolderMeta = { node: FolderNode; parentId: string | null; path: string[] }
type Tab = 'folders' | 'docs'
export type SavedSources = {
  folders: SelectedFolder[]
  documents: PickedDocument[]
}

const RECONNECT_ERROR = 'Reconnect Google to see your folders.'
// shortcut: rows are rendered without virtualization; past this, ask to search instead.
const MAX_DOC_ROWS = 300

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

async function put<T>(path: string, body: object, what: string) {
  const response = await fetch(API_BASE + path, {
    method: 'PUT',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    throw new ApiError(
      response.status,
      response.status === 409
        ? `A sync is running. Change ${what} once it finishes.`
        : `Could not save your ${what}. Your selection is kept; try again.`,
    )
  }
  return (await response.json()) as T
}

/** Saves only what changed; each save makes the next sync a full one. */
async function saveSources({
  folders,
  documents,
}: {
  folders: SelectedFolder[] | null
  documents: PickedDocument[] | null
}) {
  const savedFolders =
    folders &&
    (await put<SelectedFolder[]>(
      '/drive/folders/selected',
      { folders },
      'folders',
    ))
  const savedDocuments =
    documents &&
    (await put<PickedDocument[]>(
      '/drive/documents/picked',
      { documents },
      'Docs',
    ))
  return { savedFolders, savedDocuments }
}

const selectionKey = (ids: Iterable<string>) => [...ids].sort().join('|')

const textLink =
  'cursor-pointer rounded-sm border-0 bg-transparent p-0 text-sm text-accent no-underline hover:text-accent-hover hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

const dateFormat = new Intl.DateTimeFormat(undefined, {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
})

export function FolderPicker({
  onSaved,
  saveLabel = 'Save folders',
}: {
  onSaved?: (saved: SavedSources) => void
  saveLabel?: string
}) {
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<Tab>('folders')
  const [localIds, setLocalIds] = useState<Set<string> | null>(null)
  const [localPicks, setLocalPicks] = useState<Map<string, string> | null>(null)
  const [search, setSearch] = useState('')
  // Set by Refresh and Try again, so only those bypass the server's caches.
  const refreshTreeNext = useRef(false)
  const refreshDocsNext = useRef(false)
  const tree = useQuery({
    queryKey: ['folder-tree'],
    queryFn: () => {
      const refresh = refreshTreeNext.current
      refreshTreeNext.current = false
      return fetchFolderTree(refresh)
    },
    // Listing Drive is slow; refresh only on request.
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  })
  const docs = useQuery({
    queryKey: ['owned-documents'],
    queryFn: () => {
      const refresh = refreshDocsNext.current
      refreshDocsNext.current = false
      return fetchOwnedDocuments(refresh)
    },
    // Only listed once the Docs tab is opened: it is the slowest Drive listing.
    enabled: tab === 'docs',
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  })
  const refreshTree = () => {
    refreshTreeNext.current = true
    void tree.refetch()
  }
  const refreshDocs = () => {
    refreshDocsNext.current = true
    void docs.refetch()
  }
  const saved = useQuery({
    queryKey: ['selected-folders'],
    queryFn: fetchSelectedFolders,
    enabled: tree.isSuccess,
    retry: false,
  })
  const savedPicks = useQuery({
    queryKey: ['picked-documents'],
    queryFn: fetchPickedDocuments,
    enabled: tree.isSuccess,
    retry: false,
  })
  const save = useMutation({
    mutationFn: saveSources,
    onSuccess: ({ savedFolders, savedDocuments }) => {
      const folders = savedFolders ?? saved.data ?? []
      const documents = savedDocuments ?? savedPicks.data ?? []
      queryClient.setQueryData(['selected-folders'], folders)
      queryClient.setQueryData(['picked-documents'], documents)
      setLocalIds(null)
      setLocalPicks(null)
      onSaved?.({ folders, documents })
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
  const savedPickMap = new Map(
    savedPicks.data?.map((pick) => [pick.id, pick.name]),
  )
  const picks = localPicks ?? savedPickMap
  const docsById = new Map(docs.data?.map((doc) => [doc.id, doc]))

  const coveredByFolder = (doc: OwnedDocument) =>
    doc.folder_ids.some((id) => selectedIds.has(id))
  // A pick inside a selected folder is redundant: the folder already includes it.
  const effectivePicks = [...picks].filter(([id]) => {
    const doc = docsById.get(id)
    return !doc || !coveredByFolder(doc)
  })

  const foldersChanged =
    saved.isSuccess && selectionKey(selectedIds) !== selectionKey(savedIds)
  const picksChanged =
    savedPicks.isSuccess &&
    selectionKey(effectivePicks.map(([id]) => id)) !==
      selectionKey(savedPickMap.keys())
  const unsaved = foldersChanged || picksChanged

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

  function togglePick(id: string, name: string) {
    const next = new Map(picks)
    if (next.has(id)) next.delete(id)
    else next.set(id, name)
    setLocalPicks(next)
  }

  const selected = [...selectedIds]
    .map((id) => meta.get(id))
    .filter((folder): folder is FolderMeta => folder !== undefined)
    .sort((a, b) => a.path.join('/').localeCompare(b.path.join('/')))
  const pickedChips = effectivePicks
    .map(([id, name]) => ({ id, name }))
    .sort((a, b) => a.name.localeCompare(b.name))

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

  const onDocsTab = tab === 'docs'
  const refreshing = onDocsTab ? docs.isFetching : tree.isFetching
  const folderCount =
    selectedIds.size === 1
      ? '1 folder selected'
      : `${selectedIds.size} folders selected`
  const docCount =
    pickedChips.length === 0
      ? ''
      : pickedChips.length === 1
        ? ' · 1 Doc'
        : ` · ${pickedChips.length} Docs`
  const anySelected = selectedIds.size > 0 || pickedChips.length > 0

  return (
    <div className="flex flex-col gap-4">
      <section
        aria-labelledby="drive-heading"
        className="overflow-hidden rounded-xl border border-border bg-surface"
      >
        <div className="flex items-center justify-between gap-3 border-b border-border px-2 py-1.5">
          <h2 id="drive-heading" className="sr-only">
            Your Google Drive
          </h2>
          <Tabs tab={tab} onChange={setTab} />
          <button
            type="button"
            onClick={onDocsTab ? refreshDocs : refreshTree}
            disabled={refreshing}
            aria-label={onDocsTab ? 'Refresh Docs' : 'Refresh folders'}
            title={onDocsTab ? 'Refresh Docs' : 'Refresh folders'}
            className="inline-flex size-8 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent text-muted transition-colors duration-150 hover:bg-hover hover:text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-wait"
          >
            <RefreshCw
              className={`size-4 ${refreshing ? 'animate-spin motion-reduce:animate-none' : ''}`}
              aria-hidden="true"
            />
          </button>
        </div>
        <div
          role="tabpanel"
          id="picker-panel-folders"
          aria-labelledby="picker-tab-folders"
          hidden={onDocsTab}
        >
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
              onSearch={setSearch}
              picks={picks}
              isCovered={coveredByFolder}
              onToggle={togglePick}
              onRetry={refreshDocs}
            />
          )}
        </div>
      </section>

      {(selected.length > 0 || pickedChips.length > 0) && (
        <div className="flex flex-col gap-2">
          {selected.length > 0 && (
            <ul
              aria-label="Selected folders"
              className="m-0 flex list-none flex-wrap gap-2 p-0"
            >
              {selected.map(({ node, path }) => (
                <Chip
                  key={node.id}
                  name={node.name}
                  title={path.join(' / ')}
                  icon="folder"
                  onRemove={() => toggle(node.id)}
                />
              ))}
            </ul>
          )}
          {pickedChips.length > 0 && (
            <ul
              aria-label="Picked Docs"
              className="m-0 flex list-none flex-wrap gap-2 p-0"
            >
              {pickedChips.map(({ id, name }) => (
                <Chip
                  key={id}
                  name={name}
                  title={name}
                  icon="doc"
                  onRemove={() => togglePick(id, name)}
                />
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="m-0 text-sm text-muted" aria-live="polite">
          {folderCount}
          {docCount}
          {saved.isSuccess && !unsaved && anySelected && ' · Saved'}
        </p>
        <button
          type="button"
          onClick={() =>
            save.mutate({
              folders: foldersChanged
                ? selected.map(({ node }) => ({
                    id: node.id,
                    name: node.name,
                  }))
                : null,
              documents: picksChanged ? pickedChips : null,
            })
          }
          disabled={!unsaved || save.isPending}
          className="inline-flex h-9 cursor-pointer items-center rounded-lg border-0 bg-accent px-3.5 text-sm font-medium text-accent-fg transition-[background-color,transform] duration-150 hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:scale-[0.97] disabled:cursor-not-allowed disabled:bg-hover disabled:text-subtle"
        >
          {save.isPending ? 'Saving…' : saveLabel}
        </button>
      </div>

      {(save.isError || saved.isError || savedPicks.isError) && (
        <p role="alert" className="m-0 text-sm text-muted">
          {save.isError
            ? save.error.message
            : 'Could not load your saved folders.'}
        </p>
      )}
    </div>
  )
}

function Tabs({ tab, onChange }: { tab: Tab; onChange: (tab: Tab) => void }) {
  const tabs: { id: Tab; label: string }[] = [
    { id: 'folders', label: 'Folders' },
    { id: 'docs', label: 'Docs' },
  ]
  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
    event.preventDefault()
    const next = tab === 'folders' ? 'docs' : 'folders'
    onChange(next)
    document.getElementById(`picker-tab-${next}`)?.focus()
  }
  return (
    <div
      role="tablist"
      aria-label="Choose by"
      className="flex items-center gap-1"
    >
      {tabs.map(({ id, label }) => (
        <button
          key={id}
          id={`picker-tab-${id}`}
          type="button"
          role="tab"
          aria-selected={tab === id}
          aria-controls={`picker-panel-${id}`}
          tabIndex={tab === id ? 0 : -1}
          onClick={() => onChange(id)}
          onKeyDown={onKeyDown}
          className={`inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border-0 px-2.5 text-sm transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${tab === id ? 'bg-hover font-medium text-text' : 'bg-transparent text-muted hover:text-text'}`}
        >
          {id === 'folders' ? (
            <Folder className="size-4" aria-hidden="true" />
          ) : (
            <FileText className="size-4" aria-hidden="true" />
          )}
          {label}
        </button>
      ))}
    </div>
  )
}

function DocsPanel({
  docs,
  search,
  onSearch,
  picks,
  isCovered,
  onToggle,
  onRetry,
}: {
  docs: {
    data?: OwnedDocument[]
    isPending: boolean
    isError: boolean
    error: Error | null
  }
  search: string
  onSearch: (value: string) => void
  picks: Map<string, string>
  isCovered: (doc: OwnedDocument) => boolean
  onToggle: (id: string, name: string) => void
  onRetry: () => void
}) {
  if (docs.isPending) {
    return (
      <p role="status" className="m-0 px-4 py-6 text-sm text-muted">
        Loading your Docs… this can take a few seconds.
      </p>
    )
  }
  if (docs.isError || !docs.data) {
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-6 text-sm text-muted"
      >
        <span>
          {docs.error?.message === RECONNECT_ERROR
            ? RECONNECT_ERROR
            : 'Could not load your Docs.'}
        </span>
        <button type="button" className={textLink} onClick={onRetry}>
          Try again
        </button>
      </div>
    )
  }

  const query = search.trim().toLocaleLowerCase()
  const matches = query
    ? docs.data.filter((doc) =>
        [doc.name, ...doc.path].some((text) =>
          text.toLocaleLowerCase().includes(query),
        ),
      )
    : docs.data
  const shown = matches.slice(0, MAX_DOC_ROWS)

  return (
    <div className="flex flex-col">
      <div className="relative border-b border-border p-1.5">
        <Search
          className="pointer-events-none absolute top-1/2 left-4 size-4 -translate-y-1/2 text-subtle"
          aria-hidden="true"
        />
        <input
          type="search"
          value={search}
          onChange={(event) => onSearch(event.target.value)}
          aria-label="Search Docs"
          placeholder="Search by title or folder"
          className="h-9 w-full rounded-md border-0 bg-transparent pr-3 pl-9 text-sm text-text placeholder:text-subtle focus-visible:outline-2 focus-visible:outline-accent"
        />
      </div>
      {shown.length === 0 ? (
        <p className="m-0 px-4 py-6 text-sm text-muted">
          {docs.data.length === 0
            ? 'No Google Docs you own were found.'
            : 'No Docs match your search.'}
        </p>
      ) : (
        <ul
          aria-label="Google Docs"
          className="m-0 max-h-[50vh] list-none overflow-y-auto p-1.5"
        >
          {shown.map((doc) => (
            <DocRow
              key={doc.id}
              doc={doc}
              picked={picks.has(doc.id)}
              covered={isCovered(doc)}
              onToggle={onToggle}
            />
          ))}
        </ul>
      )}
      {matches.length > shown.length && (
        <p className="m-0 border-t border-border px-4 py-2 text-xs text-subtle">
          Showing {shown.length} of {matches.length} Docs. Search to find the
          rest.
        </p>
      )}
    </div>
  )
}

function DocRow({
  doc,
  picked,
  covered,
  onToggle,
}: {
  doc: OwnedDocument
  picked: boolean
  covered: boolean
  onToggle: (id: string, name: string) => void
}) {
  const where = doc.in_my_drive
    ? 'My Drive'
    : doc.path.length > 0
      ? doc.path.join(' / ')
      : 'A folder you don’t own'
  return (
    <li>
      <label
        className={`flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm hover:bg-hover ${covered ? 'cursor-default text-subtle' : 'cursor-pointer text-text'}`}
      >
        <input
          type="checkbox"
          aria-label={doc.name}
          checked={picked || covered}
          disabled={covered}
          onChange={() => onToggle(doc.id, doc.name)}
          className="size-4 shrink-0 cursor-pointer accent-accent disabled:cursor-default"
        />
        <FileText className="size-4 shrink-0 text-subtle" aria-hidden="true" />
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="truncate">{doc.name}</span>
          <span className="truncate text-xs text-subtle">{where}</span>
        </span>
        {covered ? (
          <span className="ml-auto shrink-0 text-xs text-subtle">Included</span>
        ) : (
          doc.modified_at && (
            <time
              dateTime={doc.modified_at}
              className="ml-auto shrink-0 text-xs text-subtle tabular-nums"
            >
              {dateFormat.format(new Date(doc.modified_at))}
            </time>
          )
        )}
      </label>
    </li>
  )
}

function Chip({
  name,
  title,
  icon,
  onRemove,
}: {
  name: string
  title: string
  icon: 'folder' | 'doc'
  onRemove: () => void
}) {
  const Icon = icon === 'folder' ? Folder : FileText
  return (
    <li
      title={title}
      className="flex max-w-full items-center gap-1 rounded-md border border-border bg-surface py-1 pr-1 pl-2 text-sm text-text"
    >
      <Icon className="size-3.5 shrink-0 text-subtle" aria-hidden="true" />
      <span className="truncate">{name}</span>
      <button
        type="button"
        onClick={onRemove}
        aria-label={`Remove ${name}`}
        className="inline-flex size-6 shrink-0 cursor-pointer items-center justify-center rounded border-0 bg-transparent text-subtle transition-colors duration-150 hover:bg-hover hover:text-text focus-visible:outline-2 focus-visible:outline-accent"
      >
        <X className="size-3.5" aria-hidden="true" />
      </button>
    </li>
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
