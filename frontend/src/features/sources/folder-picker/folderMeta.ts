import type { FolderMeta, FolderNode } from './types'

/** Every folder in the tree by id, with its parent and name path. */
export function folderMetaById(nodes: FolderNode[]) {
  const map = new Map<string, FolderMeta>()
  const collect = (
    level: FolderNode[],
    parentId: string | null,
    path: string[],
  ) => {
    for (const node of level) {
      const nodePath = [...path, node.name]
      map.set(node.id, { node, parentId, path: nodePath })
      collect(node.children, node.id, nodePath)
    }
  }
  collect(nodes, null, [])
  return map
}

export function ancestorIds(meta: Map<string, FolderMeta>, folderId: string) {
  const result: string[] = []
  let parentId = meta.get(folderId)?.parentId ?? null
  while (parentId) {
    result.push(parentId)
    parentId = meta.get(parentId)?.parentId ?? null
  }
  return result
}

/** Order-independent key, to compare a selection with the saved one. */
export const selectionKey = (ids: Iterable<string>) => [...ids].sort().join('|')
