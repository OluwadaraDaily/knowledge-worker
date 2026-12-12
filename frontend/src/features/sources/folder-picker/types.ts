import type { PickedDocument, SelectedFolder } from '../types'

export type FolderNode = { id: string; name: string; children: FolderNode[] }
export type FolderMeta = {
  node: FolderNode
  parentId: string | null
  path: string[]
}
export type Tab = 'folders' | 'docs'
export type SavedSources = {
  folders: SelectedFolder[]
  documents: PickedDocument[]
}
