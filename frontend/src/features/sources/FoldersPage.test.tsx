import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from '../../app/App'
import { createAppRouter } from '../../app/router'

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

const ownedDocs = [
  {
    id: 'doc-plan',
    name: 'Launch plan',
    modified_at: '2026-12-01T10:00:00Z',
    path: ['Research', 'Notes'],
    folder_ids: ['notes', 'research'],
    in_my_drive: false,
  },
  {
    id: 'doc-loose',
    name: 'Loose ideas',
    modified_at: '2026-11-20T10:00:00Z',
    path: [],
    folder_ids: ['my-drive'],
    in_my_drive: true,
  },
]

type Reply = { status: number; body?: unknown }

function stubApi({
  tree = { status: 200, body: folderTree },
  selected = { status: 200, body: [] },
  save = { status: 200, body: [] },
  documents = { status: 200, body: ownedDocs },
  picks = { status: 200, body: [] },
}: {
  tree?: Reply
  selected?: Reply
  save?: Reply | ((body: string) => Reply)
  documents?: Reply
  picks?: Reply
}) {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    const path = url.replace(/^.*\/api\/v1/, '')
    const reply: Reply =
      init?.method === 'PUT' && path === '/drive/documents/picked'
        ? {
            status: 200,
            body: (JSON.parse(String(init.body)) as { documents: unknown[] })
              .documents,
          }
        : init?.method === 'PUT'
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
                : path === '/drive/documents/picked'
                  ? picks
                  : path.startsWith('/drive/documents')
                    ? documents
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

  it('picks a Doc from the Docs tab and saves only the picks', async () => {
    const fetchMock = stubApi({})
    renderFolders()
    await screen.findByRole('checkbox', { name: 'Research' })

    fireEvent.click(screen.getByRole('tab', { name: 'Docs' }))
    fireEvent.click(
      await screen.findByRole('checkbox', { name: 'Loose ideas' }),
    )

    expect(screen.getByText('0 folders selected · 1 Doc')).toBeVisible()
    const chips = screen.getByRole('list', { name: 'Picked Docs' })
    expect(within(chips).getByText('Loose ideas')).toBeVisible()

    fireEvent.click(screen.getByRole('button', { name: 'Save and sync' }))

    await waitFor(() => {
      const puts = fetchMock.mock.calls.filter(
        ([, init]) => init?.method === 'PUT',
      )
      // Folders did not change, so only the picks are saved.
      expect(
        puts.map(([url]) => String(url).replace(/^.*\/api\/v1/, '')),
      ).toEqual(['/drive/documents/picked'])
      expect(JSON.parse(String(puts[0]?.[1]?.body))).toEqual({
        documents: [{ id: 'doc-loose', name: 'Loose ideas' }],
      })
    })
  })

  it('marks Docs inside a selected folder as included and finds Docs by folder', async () => {
    stubApi({
      selected: { status: 200, body: [{ id: 'research', name: 'Research' }] },
    })
    renderFolders()
    await screen.findByText('1 folder selected · Saved')

    fireEvent.click(screen.getByRole('tab', { name: 'Docs' }))
    const plan = await screen.findByRole('checkbox', { name: 'Launch plan' })
    expect(plan).toBeChecked()
    expect(plan).toBeDisabled()

    fireEvent.change(screen.getByRole('searchbox', { name: 'Search Docs' }), {
      target: { value: 'notes' },
    })
    expect(screen.getByRole('checkbox', { name: 'Launch plan' })).toBeVisible()
    expect(
      screen.queryByRole('checkbox', { name: 'Loose ideas' }),
    ).not.toBeInTheDocument()
  })

  it('does not list Docs until the Docs tab is opened', async () => {
    const fetchMock = stubApi({})
    renderFolders()
    await screen.findByRole('checkbox', { name: 'Research' })

    const listedDocs = () =>
      fetchMock.mock.calls.some(
        ([url]) =>
          String(url)
            .replace(/^.*\/api\/v1/, '')
            .startsWith('/drive/documents?') ||
          String(url).endsWith('/drive/documents'),
      )
    expect(listedDocs()).toBe(false)

    fireEvent.click(screen.getByRole('tab', { name: 'Docs' }))
    await screen.findByRole('checkbox', { name: 'Loose ideas' })
    expect(listedDocs()).toBe(true)
  })

  it('shows a retry when the Docs cannot be loaded', async () => {
    stubApi({ documents: { status: 500 } })
    renderFolders()
    await screen.findByRole('checkbox', { name: 'Research' })

    fireEvent.click(screen.getByRole('tab', { name: 'Docs' }))

    expect(await screen.findByText('Could not load your Docs.')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeVisible()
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
