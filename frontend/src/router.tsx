import {
  Outlet,
  createRootRoute,
  createRoute,
  createRouter,
} from '@tanstack/react-router'

import { AppShell } from './components/layout/AppShell'
import { GoogleConnectionPage } from './pages/GoogleConnectionPage'
import { FoldersPage } from './pages/FoldersPage'
import { LandingPage } from './pages/LandingPage'
import { AskPage } from './pages/AskPage'
import { SettingsPage } from './pages/SettingsPage'
import { SourcesPage } from './pages/SourcesPage'

const rootRoute = createRootRoute({
  component: () => <Outlet />,
})

const homeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: LandingPage,
})

const connectRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/connect',
  component: GoogleConnectionPage,
})

// New app layout; its pages replace the standalone routes above chunk by chunk.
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

const settingsRoute = createRoute({
  getParentRoute: () => appShellRoute,
  path: '/settings',
  component: SettingsPage,
})

const routeTree = rootRoute.addChildren([
  homeRoute,
  connectRoute,
  appShellRoute.addChildren([
    askRoute,
    sourcesRoute,
    foldersRoute,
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
