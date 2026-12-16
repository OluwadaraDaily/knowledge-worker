import {
  Outlet,
  createRootRoute,
  createRoute,
  createRouter,
} from '@tanstack/react-router'

import { AppShell } from '../shared/layout/AppShell'
import { AskPage } from '../features/chat'
import { DocumentPage, DocumentsPage } from '../features/demo-documents'
import { EvalsPage } from '../features/evals'
import { FoldersPage, SourcesPage } from '../features/sources'
import { HomeRedirect } from '../features/connection'
import { SettingsPage } from '../features/settings'
import { SetupPage } from '../features/setup'

const rootRoute = createRootRoute({
  component: () => <Outlet />,
})

const homeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: HomeRedirect,
})

const setupRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/setup',
  // The OAuth callback returns here with ?google=denied when the user cancels,
  // or ?google=not_allowed when the account is not on the allowlist.
  validateSearch: (
    search: Record<string, unknown>,
  ): { google?: 'denied' | 'not_allowed' } =>
    search.google === 'denied' || search.google === 'not_allowed'
      ? { google: search.google }
      : {},
  component: SetupPage,
})

const appShellRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: 'app',
  component: AppShell,
})

const askRoute = createRoute({
  getParentRoute: () => appShellRoute,
  path: '/ask',
  // ?chat=<id> is the saved chat on screen, so a reload or a link reopens it.
  validateSearch: (search: Record<string, unknown>): { chat?: string } =>
    typeof search.chat === 'string' && search.chat ? { chat: search.chat } : {},
  component: AskPage,
})

const sourcesRoute = createRoute({
  getParentRoute: () => appShellRoute,
  path: '/sources',
  component: SourcesPage,
})

const foldersRoute = createRoute({
  getParentRoute: () => appShellRoute,
  path: '/sources/folders',
  component: FoldersPage,
})

const evalsRoute = createRoute({
  getParentRoute: () => appShellRoute,
  path: '/evals',
  component: EvalsPage,
})

const demoDocumentsRoute = createRoute({
  getParentRoute: () => appShellRoute,
  path: '/demo/documents',
  component: DocumentsPage,
})

const demoDocumentRoute = createRoute({
  getParentRoute: () => appShellRoute,
  path: '/demo/documents/$slug',
  component: DocumentPage,
})

const settingsRoute = createRoute({
  getParentRoute: () => appShellRoute,
  path: '/settings',
  component: SettingsPage,
})

const routeTree = rootRoute.addChildren([
  homeRoute,
  setupRoute,
  appShellRoute.addChildren([
    askRoute,
    sourcesRoute,
    foldersRoute,
    evalsRoute,
    demoDocumentsRoute,
    demoDocumentRoute,
    settingsRoute,
  ]),
])

export function createAppRouter() {
  return createRouter({
    routeTree,
    defaultPreload: 'intent',
    scrollRestoration: true,
  })
}

export const router = createAppRouter()

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
