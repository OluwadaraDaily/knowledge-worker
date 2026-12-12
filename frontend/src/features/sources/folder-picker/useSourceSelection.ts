import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'

import { fetchPickedDocuments, fetchSelectedFolders } from '../api'
import type { OwnedDocument } from '../types'
import { saveSources } from './api'
import { ancestorIds, folderMetaById, selectionKey } from './folderMeta'
import type { FolderMeta, FolderNode, SavedSources } from './types'

/** Picked folders and Docs: the saved ones, local edits on top, and saving them. */
export function useSourceSelection({
  tree,
  docs,
  onSaved,
}: {
  tree: FolderNode[] | undefined
  docs: OwnedDocument[] | undefined
  onSaved?: (saved: SavedSources) => void
}) {
  const queryClient = useQueryClient()
  const [localIds, setLocalIds] = useState<Set<string> | null>(null)
  const [localPicks, setLocalPicks] = useState<Map<string, string> | null>(null)
  const saved = useQuery({
    queryKey: ['selected-folders'],
    queryFn: fetchSelectedFolders,
    enabled: tree !== undefined,
    retry: false,
  })
  const savedPicks = useQuery({
    queryKey: ['picked-documents'],
    queryFn: fetchPickedDocuments,
    enabled: tree !== undefined,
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
  const meta = useMemo(() => folderMetaById(tree ?? []), [tree])

  const savedIds = new Set(saved.data?.map((folder) => folder.id))
  const selectedIds = localIds ?? savedIds
  const savedPickMap = new Map(
    savedPicks.data?.map((pick) => [pick.id, pick.name]),
  )
  const picks = localPicks ?? savedPickMap
  const docsById = new Map(docs?.map((doc) => [doc.id, doc]))

  const isCovered = (doc: OwnedDocument) =>
    doc.folder_ids.some((id) => selectedIds.has(id))
  // A pick inside a selected folder is redundant: the folder already includes it.
  const effectivePicks = [...picks].filter(([id]) => {
    const doc = docsById.get(id)
    return !doc || !isCovered(doc)
  })

  const foldersChanged =
    saved.isSuccess && selectionKey(selectedIds) !== selectionKey(savedIds)
  const picksChanged =
    savedPicks.isSuccess &&
    selectionKey(effectivePicks.map(([id]) => id)) !==
      selectionKey(savedPickMap.keys())

  const isIncluded = (folderId: string) =>
    ancestorIds(meta, folderId).some((id) => selectedIds.has(id))

  function toggleFolder(folderId: string) {
    if (isIncluded(folderId)) return
    const next = new Set(selectedIds)
    if (next.has(folderId)) {
      next.delete(folderId)
    } else {
      // Selecting a parent replaces any selected descendants.
      for (const id of selectedIds) {
        if (ancestorIds(meta, id).includes(folderId)) next.delete(id)
      }
      next.add(folderId)
    }
    setLocalIds(next)
  }

  function toggleDoc(id: string, name: string) {
    const next = new Map(picks)
    if (next.has(id)) next.delete(id)
    else next.set(id, name)
    setLocalPicks(next)
  }

  const selectedFolders = [...selectedIds]
    .map((id) => meta.get(id))
    .filter((folder): folder is FolderMeta => folder !== undefined)
    .sort((a, b) => a.path.join('/').localeCompare(b.path.join('/')))
  const pickedDocs = effectivePicks
    .map(([id, name]) => ({ id, name }))
    .sort((a, b) => a.name.localeCompare(b.name))

  return {
    selectedIds,
    picks,
    selectedFolders,
    pickedDocs,
    isIncluded,
    isCovered,
    toggleFolder,
    toggleDoc,
    loaded: saved.isSuccess,
    loadFailed: saved.isError || savedPicks.isError,
    unsaved: foldersChanged || picksChanged,
    saving: save.isPending,
    saveError: save.isError ? save.error.message : null,
    save: () =>
      save.mutate({
        folders: foldersChanged
          ? selectedFolders.map(({ node }) => ({
              id: node.id,
              name: node.name,
            }))
          : null,
        documents: picksChanged ? pickedDocs : null,
      }),
  }
}
