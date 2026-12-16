import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from '../../app/App'
import { createAppRouter } from '../../app/router'

type Reply = { status: number; body?: unknown }
type Routes = Record<string, Reply | ((init?: RequestInit) => Reply)>

function stubApi(routes: Routes) {
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string, init?: RequestInit) => {
      const key = `${init?.method ?? 'GET'} ${url.replace(/^.*\/api\/v1/, '')}`
      const route = routes[key]
      if (!route) return Promise.reject(new TypeError(`Unexpected ${key}`))
      const reply = typeof route === 'function' ? route(init) : route
      return Promise.resolve({
        ok: reply.status < 400,
        status: reply.status,
        json: async () => reply.body,
      })
    }),
  )
}

const connected: Routes = {
  'GET /auth/google/status': {
    status: 200,
    body: { connected: true, email: 'me@example.com' },
  },
}
const run = (status: string) => ({
  id: 'run-1',
  status,
  documents_discovered: 3,
  documents_indexed: 3,
  documents_skipped: 0,
  documents_failed: 0,
  started_at: null,
  completed_at: new Date().toISOString(),
  error_message: null,
})

async function renderAt(path: string) {
  window.history.replaceState({}, '', path)
  const router = createAppRouter()
  render(<App router={router} />)
  return router
}

describe('SetupPage', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('starts by connecting Google', async () => {
    stubApi({
      'GET /auth/google/status': { status: 200, body: { connected: false } },
    })
    await renderAt('/setup')

    expect(
      await screen.findByRole('heading', {
        name: 'Connect your Google account',
      }),
    ).toBeVisible()
    expect(
      screen.getByRole('link', { name: 'Connect Google' }),
    ).toHaveAttribute('href', 'http://127.0.0.1:8000/api/v1/auth/google/start')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('starts the demo and opens Ask with the demo banner', async () => {
    let demo = false
    stubApi({
      'GET /auth/google/status': { status: 200, body: { connected: false } },
      'POST /demo/session': () => {
        demo = true
        return { status: 204 }
      },
      'GET /viewer': () => ({
        status: 200,
        body: { kind: demo ? 'demo' : 'none', is_owner: false },
      }),
      'GET /search/processing-plans/active': {
        status: 200,
        body: { id: 'plan-demo', name: 'heading-aware / 800' },
      },
    })
    const router = await renderAt('/setup')

    fireEvent.click(await screen.findByRole('button', { name: 'Try the demo' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/ask'))
    expect(
      await screen.findByRole('complementary', { name: 'Demo' }),
    ).toHaveTextContent('You’re trying the demo.')
    const read = screen.getByRole('link', { name: 'Read the documents' })
    expect(read).toHaveAttribute('href', '/demo/documents')
    expect(read).toHaveAttribute('target', '_blank')
    const nav = screen.getAllByRole('navigation', { name: 'Main' })[0]
    expect(nav).toHaveTextContent('Ask')
    expect(nav).not.toHaveTextContent('Sources')
    expect(nav).not.toHaveTextContent('Settings')
  })

  it('forgets an earlier demo once Google is connected', async () => {
    localStorage.setItem('knowledge-worker:demo', '1')
    stubApi({
      ...connected,
      'GET /drive/folders/selected': { status: 200, body: [] },
      'GET /drive/sync/runs/latest': { status: 404 },
      'GET /drive/folders/tree': { status: 200, body: { folders: [] } },
    })
    await renderAt('/setup')

    await waitFor(() =>
      expect(localStorage.getItem('knowledge-worker:demo')).toBeNull(),
    )
  })

  it('says when the demo is not available', async () => {
    stubApi({
      'GET /auth/google/status': { status: 200, body: { connected: false } },
      'POST /demo/session': { status: 503 },
    })
    await renderAt('/setup')

    fireEvent.click(await screen.findByRole('button', { name: 'Try the demo' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The demo isn’t available right now.',
    )
  })

  it('explains a cancelled Google sign-in', async () => {
    stubApi({
      'GET /auth/google/status': { status: 200, body: { connected: false } },
    })
    await renderAt('/setup?google=denied')

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Google sign-in was cancelled.',
    )
  })

  it('explains that the Google account is not allowed', async () => {
    stubApi({
      'GET /auth/google/status': { status: 200, body: { connected: false } },
    })
    await renderAt('/setup?google=not_allowed')

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'doesn’t have access to this workspace',
    )
    expect(screen.getByRole('link', { name: 'Connect Google' })).toBeVisible()
  })

  it('explains a cancelled reconnect and keeps the existing connection', async () => {
    stubApi({
      ...connected,
      'GET /drive/folders/selected': {
        status: 200,
        body: [{ id: 'f1', name: 'Writing' }],
      },
      'GET /drive/sync/runs/latest': { status: 200, body: run('completed') },
    })
    await renderAt('/setup?google=denied')

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Your existing connection was not changed.',
    )
    expect(screen.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  })

  it('moves from choosing folders to indexing to done', async () => {
    let savedFolders: unknown[] = []
    stubApi({
      ...connected,
      'GET /drive/folders/selected': () => ({
        status: 200,
        body: savedFolders,
      }),
      'GET /drive/folders/tree': {
        status: 200,
        body: [{ id: 'f1', name: 'Writing', children: [] }],
      },
      'PUT /drive/folders/selected': (init) => {
        savedFolders = JSON.parse(String(init?.body)).folders
        return { status: 200, body: savedFolders }
      },
      'GET /drive/sync/runs/latest': { status: 404 },
      'POST /drive/sync': { status: 202, body: run('completed') },
    })
    await renderAt('/setup')

    fireEvent.click(await screen.findByRole('checkbox', { name: 'Writing' }))
    fireEvent.click(screen.getByRole('button', { name: 'Save and continue' }))

    expect(
      await screen.findByRole('heading', { name: 'Index your documents' }),
    ).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: 'Sync now' }))

    expect(
      await screen.findByRole('heading', { name: "You're all set" }),
    ).toBeVisible()
    expect(screen.getByText(/3 documents indexed and ready/)).toBeVisible()
    expect(screen.getByRole('link', { name: 'Start asking' })).toHaveAttribute(
      'href',
      '/ask',
    )
  })

  it('welcomes a returning user and counts unchanged documents', async () => {
    stubApi({
      ...connected,
      'GET /drive/folders/selected': {
        status: 200,
        body: [{ id: 'f1', name: 'Writing' }],
      },
      'GET /drive/folders/tree': {
        status: 200,
        body: [{ id: 'f1', name: 'Writing', children: [] }],
      },
      // The last sync found every document unchanged: all skipped, none re-indexed.
      'GET /drive/sync/runs/latest': {
        status: 200,
        body: {
          ...run('completed'),
          documents_indexed: 0,
          documents_skipped: 3,
        },
      },
    })
    await renderAt('/setup')

    expect(
      await screen.findByRole('heading', { name: 'Welcome back' }),
    ).toBeVisible()
    expect(
      screen.getByText(/Your folder and 3 documents are still here/),
    ).toBeVisible()
    expect(screen.getByRole('link', { name: 'Start asking' })).toBeVisible()

    fireEvent.click(screen.getByRole('button', { name: 'Review folders' }))

    expect(
      await screen.findByRole('checkbox', { name: 'Writing' }),
    ).toBeChecked()
  })

  it('reports when the backend is unreachable', async () => {
    stubApi({})
    await renderAt('/setup')

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not reach the workspace service.',
    )
  })
})

describe('home route', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('sends a set-up user to Ask', async () => {
    stubApi({
      ...connected,
      'GET /drive/folders/selected': {
        status: 200,
        body: [{ id: 'f1', name: 'Writing' }],
      },
      'GET /drive/sync/runs/latest': { status: 200, body: run('completed') },
      'GET /search/processing-plans/active': {
        status: 200,
        body: { id: 'plan-1', name: 'plan' },
      },
    })
    const router = await renderAt('/')

    await waitFor(() => expect(router.state.location.pathname).toBe('/ask'))
  })

  it('sends everyone else to setup', async () => {
    stubApi({
      'GET /auth/google/status': { status: 200, body: { connected: false } },
    })
    const router = await renderAt('/')

    await waitFor(() => expect(router.state.location.pathname).toBe('/setup'))
  })
})
