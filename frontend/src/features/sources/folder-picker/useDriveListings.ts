import { useQuery } from '@tanstack/react-query'
import { useRef } from 'react'

import { fetchOwnedDocuments } from '../api'
import { fetchFolderTree } from './api'
import type { Tab } from './types'

/** The Drive folder tree and owned Docs, each with a refresh that skips the server's cache. */
export function useDriveListings(tab: Tab) {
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
  return { tree, docs, refreshTree, refreshDocs }
}
