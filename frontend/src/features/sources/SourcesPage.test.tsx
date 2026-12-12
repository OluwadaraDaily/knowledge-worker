import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from '../../app/App'
import { createAppRouter } from '../../app/router'

type Reply = { status: number; body: unknown }

function run(overrides: object = {}) {
  return {
    id: 'run-1',
    status: 'completed',
    documents_discovered: 4,
    documents_indexed: 3,
    documents_skipped: 1,
    documents_failed: 0,
    started_at: new Date(Date.now() - 120_000).toISOString(),
    completed_at: new Date(Date.now() - 60_000).toISOString(),
    error_message: null,
    ...overrides,
  }
}

/** Routes fetches by "METHOD path"; each key holds replies used in order (last repeats). */
function stubApi(routes: Record<string, Reply[]>) {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url.replace(/^.*\/api\/v1/, '')}`
    const replies = routes[key]
    if (!replies) throw new Error(`Unexpected request: ${key}`)
    const reply = replies.length > 1 ? replies.shift()! : replies[0]
    return Promise.resolve({
      ok: reply.status < 400,
      status: reply.status,
      json: async () => reply.body,
    })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const folders = (body: unknown = [{ id: 'f1', name: 'Writing' }]) => ({
  'GET /drive/folders/selected': [{ status: 200, body }],
})

function renderSources() {
  window.history.replaceState({}, '', '/sources')
  render(<App router={createAppRouter()} />)
}

describe('SourcesPage', () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('shows the last sync and the selected folders', async () => {
    stubApi({
      ...folders(),
      'GET /drive/sync/runs/latest': [{ status: 200, body: run() }],
    })
    renderSources()

    expect(await screen.findByText('Last synced 1 minute ago')).toBeVisible()
    expect(screen.getByText('Writing')).toBeVisible()
    expect(screen.getByText('Indexed').nextSibling).toHaveTextContent('3')
    expect(screen.queryByText(/skipped because/)).not.toBeInTheDocument()
    expect(
      screen.getByRole('link', { name: 'Change folders' }),
    ).toHaveAttribute('href', '/sources/folders')
  })

  it('says how many files were skipped for not being Google Docs', async () => {
    stubApi({
      ...folders(),
      'GET /drive/sync/runs/latest': [
        { status: 200, body: run({ files_unsupported: 2 }) },
      ],
    })
    renderSources()

    expect(
      await screen.findByText(
        /2 files were skipped because they are not Google Docs/,
      ),
    ).toBeVisible()
    expect(screen.getByText(/File → Save as Google Docs/)).toBeVisible()
  })

  it('lists failed documents with a plain-language reason', async () => {
    stubApi({
      ...folders(),
      'GET /drive/sync/runs/latest': [
        {
          status: 200,
          body: run({
            status: 'partially_failed',
            sync_type: 'incremental',
            documents_failed: 1,
            failures: [
              {
                google_file_id: 'doc-9',
                title: 'Budget 2026',
                web_url: 'https://docs.google.com/document/d/doc-9/edit',
                stage: 'ingestion',
                reason: 'rate_limit',
              },
            ],
          }),
        },
      ],
    })
    renderSources()

    expect(
      await screen.findByText('Last synced 1 minute ago · checked for changes'),
    ).toBeVisible()
    fireEvent.click(
      screen.getByRole('button', { name: 'Show 1 failed document' }),
    )

    expect(screen.getByRole('link', { name: 'Budget 2026' })).toHaveAttribute(
      'href',
      'https://docs.google.com/document/d/doc-9/edit',
    )
    expect(
      screen.getByText(
        'Google is limiting requests. Sync again in a few minutes.',
      ),
    ).toBeVisible()
  })

  it('starts a sync and follows its progress until it completes', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const fetchMock = stubApi({
      ...folders(),
      'GET /drive/sync/runs/latest': [
        { status: 404, body: {} },
        {
          status: 200,
          body: run({
            status: 'running',
            documents_indexed: 3,
            documents_skipped: 0,
          }),
        },
        { status: 200, body: run() },
      ],
      'POST /drive/sync': [
        {
          status: 202,
          body: run({
            status: 'running',
            documents_indexed: 1,
            documents_skipped: 0,
            completed_at: null,
          }),
        },
      ],
    })
    renderSources()

    fireEvent.click(await screen.findByRole('button', { name: 'Sync now' }))

    expect(
      await screen.findByText('Processing 1 of 4 documents…'),
    ).toBeVisible()
    expect(screen.getByRole('button', { name: 'Syncing…' })).toBeDisabled()
    expect(screen.getByRole('progressbar')).toHaveAttribute(
      'aria-valuenow',
      '1',
    )

    await act(() => vi.advanceTimersByTimeAsync(1600))
    expect(
      await screen.findByText('Processing 3 of 4 documents…'),
    ).toBeVisible()

    await act(() => vi.advanceTimersByTimeAsync(1600))
    expect(await screen.findByText(/^Last synced/)).toBeVisible()
    expect(screen.getByRole('button', { name: 'Sync now' })).toBeEnabled()

    // Polling stops once the run is finished.
    const calls = fetchMock.mock.calls.length
    await act(() => vi.advanceTimersByTimeAsync(5000))
    expect(fetchMock.mock.calls.length).toBe(calls)
  })

  it('cannot sync before any folder is chosen', async () => {
    stubApi({
      ...folders([]),
      'GET /drive/sync/runs/latest': [{ status: 404, body: {} }],
    })
    renderSources()

    expect(await screen.findByText('Not synced yet')).toBeVisible()
    expect(
      await screen.findByRole('link', { name: 'Choose folders and Docs' }),
    ).toBeVisible()
    expect(screen.getByRole('button', { name: 'Sync now' })).toBeDisabled()
  })

  it('shows the running sync when one was already started elsewhere', async () => {
    stubApi({
      ...folders(),
      'GET /drive/sync/runs/latest': [
        { status: 200, body: run() },
        {
          status: 200,
          body: run({
            status: 'running',
            documents_indexed: 2,
            documents_skipped: 0,
          }),
        },
      ],
      'POST /drive/sync': [{ status: 409, body: {} }],
    })
    renderSources()

    fireEvent.click(await screen.findByRole('button', { name: 'Sync now' }))

    expect(
      await screen.findByText('Processing 2 of 4 documents…'),
    ).toBeVisible()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('reports why a sync could not start', async () => {
    stubApi({
      ...folders(),
      'GET /drive/sync/runs/latest': [{ status: 200, body: run() }],
      'POST /drive/sync': [{ status: 503, body: {} }],
    })
    renderSources()

    fireEvent.click(await screen.findByRole('button', { name: 'Sync now' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Syncing is unavailable: the embedding provider is not configured.',
    )
  })

  it('retries loading folders after a failed request', async () => {
    stubApi({
      'GET /drive/folders/selected': [
        { status: 500, body: {} },
        { status: 200, body: [{ id: 'f1', name: 'Writing' }] },
      ],
      'GET /drive/sync/runs/latest': [{ status: 200, body: run() }],
    })
    renderSources()

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not load your folders.',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await screen.findByText('Writing')).toBeVisible()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('asks to reconnect when Google access is gone', async () => {
    stubApi({
      'GET /drive/folders/selected': [{ status: 401, body: {} }],
      'GET /drive/sync/runs/latest': [{ status: 401, body: {} }],
    })
    renderSources()

    expect(
      await screen.findByRole('link', { name: 'Reconnect Google' }),
    ).toHaveAttribute('href', '/settings')
  })
})
