import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from '../../App'
import { createAppRouter } from '../../router'

const folderTree = [
  {
    id: 'research',
    name: 'Research',
    children: [
      { id: 'interviews', name: 'Interviews', children: [] },
      { id: 'notes', name: 'Notes', children: [] },
    ],
  },
  { id: 'projects', name: 'Projects', children: [] },
]

type Reply = { status: number; body?: unknown }

function stubApi({
  tree = { status: 200, body: folderTree },
  selected = { status: 200, body: [] },
  save = { status: 200, body: [] },
}: {
  tree?: Reply
  selected?: Reply
  save?: Reply | ((body: string) => Reply)
}) {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    const path = url.replace(/^.*\/api\/v1/, '')
    const reply: Reply =
      init?.method === 'PUT'
        ? typeof save === 'function'
          ? save(String(init.body))
          : save
        : init?.method === 'POST' && path === '/drive/sync'
          ? {
              status: 202,
              body: {
                id: 'run-1',
                status: 'pending',
                documents_discovered: 0,
                documents_indexed: 0,
                documents_skipped: 0,
                documents_failed: 0,
                started_at: null,
                completed_at: null,
                error_message: null,
              },
            }
          : path === '/drive/sync/runs/latest'
            ? { status: 404 }
            : path.startsWith('/drive/folders/tree')
              ? tree
              : selected
    return Promise.resolve({
      ok: reply.status < 400,
      status: reply.status,
      json: async () => reply.body,
    })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function renderFolders() {
  window.history.replaceState({}, '', '/sources/folders')
  render(<App router={createAppRouter()} />)
}

const checkbox = (name: string) => screen.getByRole('checkbox', { name })

describe('FoldersPage', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('uses the cached folder list on open and asks Drive again on Refresh', async () => {
    const fetchMock = stubApi({})
    renderFolders()
    await screen.findByRole('checkbox', { name: 'Research' })

    fireEvent.click(screen.getByRole('button', { name: 'Refresh folders' }))

    await waitFor(() => {
      const treeCalls = fetchMock.mock.calls
        .map(([url]) => String(url).replace(/^.*\/api\/v1/, ''))
        .filter((path) => path.startsWith('/drive/folders/tree'))
      expect(treeCalls).toEqual([
        '/drive/folders/tree',
        '/drive/folders/tree?refresh=true',
      ])
    })
  })

  it('selecting a parent includes its descendants', async () => {
    stubApi({})
    renderFolders()

    fireEvent.click(await screen.findByRole('checkbox', { name: 'Research' }))

    expect(checkbox('Research')).toBeChecked()
    expect(checkbox('Interviews')).toBeChecked()
    expect(checkbox('Interviews')).toBeDisabled()
    expect(screen.getByText('1 folder selected')).toBeVisible()
  })

  it('replaces selected descendants when their parent is selected', async () => {
    stubApi({})
    renderFolders()

    fireEvent.click(await screen.findByRole('checkbox', { name: 'Interviews' }))
    fireEvent.click(checkbox('Research'))

    const chips = screen.getByRole('list', { name: 'Selected folders' })
    expect(within(chips).getAllByRole('listitem')).toHaveLength(1)
    expect(within(chips).getByText('Research')).toBeVisible()
  })

  it('saves a changed selection, starts a sync, and shows its progress', async () => {
    const fetchMock = stubApi({
      selected: { status: 200, body: [{ id: 'projects', name: 'Projects' }] },
      save: (body) => ({ status: 200, body: JSON.parse(body).folders }),
    })
    renderFolders()

    await screen.findByText('1 folder selected · Saved')
    expect(checkbox('Projects')).toBeChecked()
    expect(screen.getByRole('button', { name: 'Save and sync' })).toBeDisabled()

    fireEvent.click(checkbox('Notes'))
    fireEvent.click(screen.getByRole('button', { name: 'Save and sync' }))

    expect(
      await screen.findByRole('heading', { name: 'Sources' }),
    ).toBeVisible()
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) =>
            init?.method === 'POST' && String(url).endsWith('/drive/sync'),
        ),
      ).toBe(true),
    )
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === 'PUT')
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({
      folders: [
        { id: 'projects', name: 'Projects' },
        { id: 'notes', name: 'Notes' },
      ],
    })
  })

  it('keeps the selection when saving fails', async () => {
    stubApi({ save: { status: 500 } })
    renderFolders()

    fireEvent.click(await screen.findByRole('checkbox', { name: 'Projects' }))
    fireEvent.click(screen.getByRole('button', { name: 'Save and sync' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not save your folders.',
    )
    expect(checkbox('Projects')).toBeChecked()
  })

  it('asks to wait when a sync is already running', async () => {
    stubApi({ save: { status: 409 } })
    renderFolders()

    fireEvent.click(await screen.findByRole('checkbox', { name: 'Projects' }))
    fireEvent.click(screen.getByRole('button', { name: 'Save and sync' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'A sync is running. Change folders once it finishes.',
    )
    expect(checkbox('Projects')).toBeChecked()
  })

  it('removes a folder from the selection chips', async () => {
    stubApi({})
    renderFolders()

    fireEvent.click(await screen.findByRole('checkbox', { name: 'Projects' }))
    fireEvent.click(screen.getByRole('button', { name: 'Remove Projects' }))

    expect(checkbox('Projects')).not.toBeChecked()
    expect(screen.getByText('0 folders selected')).toBeVisible()
  })

  it('offers a retry when loading fails', async () => {
    stubApi({ tree: { status: 500 } })
    renderFolders()
    expect(
      await screen.findByRole('button', { name: 'Try again' }),
    ).toBeVisible()

    stubApi({ tree: { status: 200, body: folderTree } })
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(
      await screen.findByRole('checkbox', { name: 'Research' }),
    ).toBeVisible()
  })

  it('links to Settings when Google access is gone', async () => {
    stubApi({ tree: { status: 401 } })
    renderFolders()

    expect(
      await screen.findByRole('link', { name: 'Reconnect Google' }),
    ).toHaveAttribute('href', '/settings')
  })
})
