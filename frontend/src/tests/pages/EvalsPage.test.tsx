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

function plan(id: string, chunking: string, indexed: number, active = false) {
  return {
    id,
    name: `${chunking}--text-embedding-3-small-1536`,
    is_active: active,
    chunking_name: chunking,
    chunking_method: 'heading_aware',
    chunk_size: 800,
    chunk_overlap: null,
    embedding_model: 'text-embedding-3-small',
    embedding_dimensions: 1536,
    indexed_documents: indexed,
    total_documents: 42,
  }
}

/** What the New run form loads; tests override these keys when they matter. */
const FORM_DEFAULTS: Record<string, Reply[]> = {
  'GET /evals/datasets': [
    {
      status: 200,
      body: [
        { name: 'my-docs', questions: 28, sha256: 'v1', error: null },
        {
          name: 'broken',
          questions: null,
          sha256: null,
          error: 'broken.jsonl line 1: invalid JSON',
        },
      ],
    },
  ],
  'GET /evals/plans': [
    {
      status: 200,
      body: [
        plan('plan-f500', 'fixed-500-50', 30),
        plan('plan-ha', 'heading-aware-800', 42, true),
      ],
    },
  ],
  'GET /evals/jobs/active': [{ status: 404 }],
}

function job(overrides: object = {}) {
  return {
    id: 'job-1',
    status: 'running',
    dataset_name: 'my-docs',
    questions: 28,
    answered: 0,
    run_id: null,
    error: null,
    ...overrides,
  }
}

/** Routes fetches by "METHOD path"; each key holds replies used in order (last repeats). */
function stubApi(overrides: Record<string, Reply[]>) {
  const routes = { ...FORM_DEFAULTS, ...overrides }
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
      'Start one above',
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

  it('starts a run with the chosen setup and adds it to the comparison when saved', async () => {
    const newRun = summary('new-run', 'heading-aware-800', 'keyword', 0.7)
    const fetchMock = stubApi({
      'GET /evals/runs': [
        { status: 200, body: RUNS.slice(2, 4) },
        { status: 200, body: [newRun, ...RUNS.slice(2, 4)] },
      ],
      ...DETAILS,
      'GET /evals/runs/new-run': [
        {
          status: 200,
          body: { ...detail('vector-ha', 3), ...newRun },
        },
      ],
      'POST /evals/runs': [{ status: 202, body: job() }],
      'GET /evals/jobs/job-1': [
        { status: 200, body: job({ answered: 14 }) },
        {
          status: 200,
          body: job({ status: 'completed', answered: 28, run_id: 'new-run' }),
        },
      ],
    })
    renderEvals()

    // The active plan is chosen by default and fully indexed.
    expect(await screen.findByRole('combobox', { name: /Plan/ })).toHaveValue(
      'plan-ha',
    )
    expect(
      screen.getByText('All 42 documents are indexed with this plan.'),
    ).toBeVisible()
    fireEvent.click(screen.getByRole('radio', { name: 'Keyword' }))
    expect(
      screen.getByText('Keyword search makes no OpenAI calls.'),
    ).toBeVisible()
    fireEvent.change(
      screen.getByRole('spinbutton', { name: 'Results per question' }),
      { target: { value: '5' } },
    )
    fireEvent.click(screen.getByRole('button', { name: 'Run evaluation' }))

    expect(await screen.findByRole('progressbar')).toHaveAttribute(
      'aria-valuenow',
      '14',
    )
    expect(screen.getByRole('button', { name: 'Running…' })).toBeDisabled()
    const post = fetchMock.mock.calls.find(
      ([, init]) => init?.method === 'POST',
    )
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({
      dataset: 'my-docs',
      plan_id: 'plan-ha',
      strategy: 'keyword',
      top_k: 5,
    })

    expect(
      await screen.findByText(
        'Saved. The new run is added to the comparison below.',
        {},
        { timeout: 3000 },
      ),
    ).toBeVisible()
    expect(
      await screen.findByRole('columnheader', { name: /Keyword/ }),
    ).toBeVisible()
    expect(columnTitles()[0]).toContain('heading-aware-800Keyword')
  })

  it('warns when the chosen plan has not indexed every document', async () => {
    stubApi({ 'GET /evals/runs': [{ status: 200, body: [] }] })
    renderEvals()

    fireEvent.change(await screen.findByRole('combobox', { name: /Plan/ }), {
      target: { value: 'plan-f500' },
    })

    expect(
      screen.getByText(
        'Only 30 of 42 documents are indexed with this plan, so the rest cannot be found.',
      ),
    ).toBeVisible()
    // Unusable question sets are not offered.
    expect(
      screen.getByRole('combobox', { name: 'Question set' }),
    ).not.toHaveTextContent('broken')
  })

  it('shows the running evaluation instead of starting a second one', async () => {
    stubApi({
      'GET /evals/runs': [{ status: 200, body: [] }],
      'POST /evals/runs': [{ status: 409 }],
      'GET /evals/jobs/active': [
        { status: 404 },
        { status: 200, body: job({ id: 'job-9', answered: 3 }) },
      ],
      'GET /evals/jobs/job-9': [{ status: 200, body: job({ answered: 3 }) }],
    })
    renderEvals()

    fireEvent.click(
      await screen.findByRole('button', { name: 'Run evaluation' }),
    )

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'An evaluation is already running. Wait for it to finish.',
    )
    expect(await screen.findByRole('progressbar')).toHaveAttribute(
      'aria-valuenow',
      '3',
    )
  })

  it('picks up a run that was already going when the page opened', async () => {
    stubApi({
      'GET /evals/runs': [{ status: 200, body: [] }],
      'GET /evals/jobs/active': [{ status: 200, body: job({ answered: 7 }) }],
      'GET /evals/jobs/job-1': [{ status: 200, body: job({ answered: 7 }) }],
    })
    renderEvals()

    expect(
      await screen.findByText('Answered 7 of 28 questions from my-docs…'),
    ).toBeVisible()
    expect(screen.getByRole('button', { name: 'Running…' })).toBeDisabled()
  })

  it('says how to fix a missing OpenAI key and a run that failed', async () => {
    stubApi({
      'GET /evals/runs': [{ status: 200, body: [] }],
      'POST /evals/runs': [{ status: 503 }, { status: 202, body: job() }],
      'GET /evals/jobs/job-1': [
        {
          status: 200,
          body: job({
            status: 'failed',
            error:
              'The evaluation could not be completed. Check the backend log.',
          }),
        },
      ],
    })
    renderEvals()

    const run = await screen.findByRole('button', { name: 'Run evaluation' })
    fireEvent.click(run)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Add an OpenAI API key to the backend to run vector or hybrid evaluations.',
    )

    fireEvent.click(run)
    expect(
      await screen.findByText(
        'The evaluation could not be completed. Check the backend log.',
      ),
    ).toBeVisible()
    expect(screen.getByRole('button', { name: 'Run evaluation' })).toBeEnabled()
  })

  it('explains how to add a question set when there is none', async () => {
    stubApi({
      'GET /evals/runs': [{ status: 200, body: [] }],
      'GET /evals/datasets': [{ status: 200, body: [] }],
    })
    renderEvals()

    expect(
      await screen.findByText(/Add a question set to backend\/evals/),
    ).toBeVisible()
  })
})
