import {
  Outlet,
  createRootRoute,
  createRoute,
  createRouter,
} from '@tanstack/react-router'

import { AppShell } from './components/layout/AppShell'
import { AskPage } from './pages/AskPage'
import { EvalsPage } from './pages/EvalsPage'
import { FoldersPage } from './pages/FoldersPage'
import { HomeRedirect } from './pages/HomeRedirect'
import { SettingsPage } from './pages/SettingsPage'
import { SetupPage } from './pages/SetupPage'
import { SourcesPage } from './pages/SourcesPage'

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
  // The OAuth callback returns here with ?google=denied when the user cancels.
  validateSearch: (search: Record<string, unknown>): { google?: 'denied' } =>
    search.google === 'denied' ? { google: 'denied' } : {},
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
