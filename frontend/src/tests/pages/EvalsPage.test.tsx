import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from '../../App'
import { createAppRouter } from '../../router'

type Reply = { status: number; body?: unknown }

function summary(
  id: string,
  chunking: string,
  strategy: 'vector' | 'keyword' | 'hybrid',
  mrr: number,
  overrides: object = {},
) {
  return {
    id,
    dataset_name: 'my-docs',
    dataset_sha256: 'v1',
    plan: {
      id: `plan-${chunking}`,
      name: `${chunking}--text-embedding-3-small-1536`,
      chunking_name: chunking,
      chunking_method: 'heading_aware',
      chunk_size: 800,
      chunk_overlap: null,
      embedding_model: 'text-embedding-3-small',
      embedding_dimensions: 1536,
    },
    strategy,
    top_k: 10,
    started_at: new Date(Date.now() - 3_600_000).toISOString(),
    finished_at: new Date(Date.now() - 3_590_000).toISOString(),
    metrics: {
      questions: 2,
      hit_at: { '1': mrr, '3': 1, '5': 1, '10': 1 },
      mrr,
      not_found: [],
      failed: {},
    },
    ...overrides,
  }
}

// Newest first, as the API returns them. The last run repeats an earlier setup.
const RUNS = [
  summary('hybrid-ha', 'heading-aware-800', 'hybrid', 0.75),
  summary('keyword-ha', 'heading-aware-800', 'keyword', 0.5),
  summary('vector-ha', 'heading-aware-800', 'vector', 1),
  summary('vector-f500', 'fixed-500-50', 'vector', 0.75),
  summary('vector-f1000', 'fixed-1000-100', 'vector', 0.6),
  summary('vector-ha-old', 'heading-aware-800', 'vector', 0.9),
]

/** q-01 is ranked first by every run; q-02 is where they disagree. */
function detail(id: string, secondRank: number | null) {
  const run = RUNS.find((candidate) => candidate.id === id)!
  return {
    ...run,
    document_titles: {},
    questions: [
      {
        id: 'q-01',
        question: 'What do coral reefs shelter?',
        category: 'direct_fact',
        expected_file_ids: ['doc-1'],
        rank: 1,
        error: null,
        retrieved: [],
      },
      {
        id: 'q-02',
        question: 'Which storms cover Mars?',
        category: 'direct_fact',
        expected_file_ids: ['doc-2'],
        rank: secondRank,
        error: null,
        retrieved: [],
      },
    ],
  }
}

const DETAILS: Record<string, Reply[]> = {
  'GET /evals/runs/hybrid-ha': [{ status: 200, body: detail('hybrid-ha', 2) }],
  'GET /evals/runs/keyword-ha': [
    { status: 200, body: detail('keyword-ha', null) },
  ],
  'GET /evals/runs/vector-ha': [{ status: 200, body: detail('vector-ha', 1) }],
  'GET /evals/runs/vector-f500': [
    { status: 200, body: detail('vector-f500', 2) },
  ],
  'GET /evals/runs/vector-f1000': [
    { status: 200, body: detail('vector-f1000', 5) },
  ],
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

function renderEvals() {
  window.history.replaceState({}, '', '/evals')
  render(<App router={createAppRouter()} />)
}

const columnTitles = () =>
  screen
    .getAllByRole('columnheader')
    .slice(1)
    .map((header) => header.textContent)

const questionRows = () =>
  screen
    .getAllByRole('rowheader')
    .map((header) => header.textContent)
    .filter((text) => text?.startsWith('q-'))

describe('EvalsPage', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('compares the newest run of each setup and marks the best values', async () => {
    stubApi({ 'GET /evals/runs': [{ status: 200, body: RUNS }], ...DETAILS })
    renderEvals()

    expect(await screen.findByRole('table')).toBeVisible()
    // Four distinct setups by default; the repeat of vector-ha is left out.
    expect(columnTitles()).toEqual([
      expect.stringContaining('heading-aware-800Hybrid'),
      expect.stringContaining('heading-aware-800Keyword'),
      expect.stringContaining('heading-aware-800Vector'),
      expect.stringContaining('fixed-500-50Vector'),
    ])
    const mrrRow = screen.getByRole('row', { name: /^MRR/ })
    expect(within(mrrRow).getByText('1.000')).toHaveTextContent('(best)')
    expect(within(mrrRow).getByText('0.500')).not.toHaveTextContent('(best)')

    // Only the question the runs disagree on is shown until asked for all.
    expect(questionRows()).toEqual(['q-02Which storms cover Mars?'])
    const disagreement = screen.getByRole('row', { name: /^q-02/ })
    expect(within(disagreement).getByText('Not in the top 10')).toBeVisible()

    fireEvent.click(screen.getByRole('button', { name: 'All questions' }))
    expect(questionRows()).toEqual([
      'q-01What do coral reefs shelter?',
      'q-02Which storms cover Mars?',
    ])
  })

  it('lets you swap runs but compares at most four', async () => {
    stubApi({ 'GET /evals/runs': [{ status: 200, body: RUNS }], ...DETAILS })
    renderEvals()
    await screen.findByRole('table')

    const runChoice = (name: RegExp) => screen.getByRole('checkbox', { name })
    expect(runChoice(/^fixed-1000-100 · Vector/)).toBeDisabled()

    fireEvent.click(runChoice(/^heading-aware-800 · Keyword/))
    fireEvent.click(runChoice(/^fixed-1000-100 · Vector/))

    expect(await screen.findByText('fixed-1000-100')).toBeVisible()
    expect(columnTitles()).not.toContainEqual(
      expect.stringContaining('Keyword'),
    )
    expect(columnTitles()).toHaveLength(4)
  })

  it('explains how to make a run when there are none', async () => {
    stubApi({ 'GET /evals/runs': [{ status: 200, body: [] }] })
    renderEvals()

    expect(await screen.findByText(/No saved runs yet/)).toHaveTextContent(
      'make run-evaluation',
    )
  })

  it('asks to reconnect when Google is disconnected', async () => {
    stubApi({ 'GET /evals/runs': [{ status: 401 }] })
    renderEvals()

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Reconnect Google to see your evaluations.',
    )
  })

  it('keeps the other columns when one run fails to load, and retries it', async () => {
    stubApi({
      'GET /evals/runs': [{ status: 200, body: RUNS.slice(2, 4) }],
      'GET /evals/runs/vector-ha': DETAILS['GET /evals/runs/vector-ha'],
      'GET /evals/runs/vector-f500': [
        { status: 500 },
        { status: 200, body: detail('vector-f500', 2) },
      ],
    })
    renderEvals()

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not load the questions for some runs.',
    )
    fireEvent.click(screen.getByRole('button', { name: 'All questions' }))
    expect(screen.getAllByText('Not loaded')).toHaveLength(2)

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    expect(
      await screen.findByRole('row', { name: /^q-02/ }),
    ).not.toHaveTextContent('Not loaded')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('warns when the runs used different versions of the questions', async () => {
    stubApi({
      'GET /evals/runs': [
        {
          status: 200,
          body: [RUNS[2], { ...RUNS[3], dataset_sha256: 'v2' }],
        },
      ],
      ...DETAILS,
    })
    renderEvals()

    expect(await screen.findByRole('note')).toHaveTextContent(
      'different versions of my-docs',
    )
  })
})
