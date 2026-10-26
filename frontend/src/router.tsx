import {
  Outlet,
  createRootRoute,
  createRoute,
  createRouter,
} from '@tanstack/react-router'

import { AppShell } from './components/layout/AppShell'
import { GoogleConnectionPage } from './pages/GoogleConnectionPage'
import { FolderSelectionPage } from './pages/FolderSelectionPage'
import { LandingPage } from './pages/LandingPage'
import { AskPage } from './pages/AskPage'
import { PlaceholderPage } from './pages/PlaceholderPage'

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

const folderSelectionRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/folders',
  component: FolderSelectionPage,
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
  component: () => (
    <PlaceholderPage
      title="Sources"
      description="Your indexed folders and sync status will live here."
    />
  ),
})

const settingsRoute = createRoute({
  getParentRoute: () => appShellRoute,
  path: '/settings',
  component: () => (
    <PlaceholderPage
      title="Settings"
      description="Your Google connection will be managed here."
    />
  ),
})

const routeTree = rootRoute.addChildren([
  homeRoute,
  connectRoute,
  folderSelectionRoute,
  appShellRoute.addChildren([askRoute, sourcesRoute, settingsRoute]),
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
