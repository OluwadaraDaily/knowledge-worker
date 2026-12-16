import { Link } from '@tanstack/react-router'

import { useViewer } from '../lib/viewer'
import { link } from '../ui/styles'

const SAMPLE_DOCS_URL =
  'https://github.com/OluwadaraDaily/knowledge-worker/tree/main/docs/examples/sample-docs'

/** Says what a demo visitor is looking at, and how to use their own Docs instead. */
export function DemoBanner() {
  if (useViewer()?.kind !== 'demo') return null
  return (
    <aside
      aria-label="Demo"
      className="mt-4 flex gap-3 rounded-lg border border-border bg-surface px-3.5 py-3 text-sm leading-relaxed text-muted"
    >
      <span
        className="mt-[7px] size-2 shrink-0 rounded-[2px] bg-accent"
        aria-hidden="true"
      />
      <div>
        <p className="m-0">
          <span className="font-medium text-text">You’re trying the demo.</span>{' '}
          Answers come from four sample documents about Larkspur, a made-up
          coffee roaster. Try “How long do customers have to return unopened
          bags?”
        </p>
        <p className="m-0 mt-1 flex flex-wrap gap-x-4">
          <a href={SAMPLE_DOCS_URL} className={link}>
            Read the documents
          </a>
          <Link to="/setup" className={link}>
            Use your own Google Docs
          </Link>
        </p>
      </div>
    </aside>
  )
}
