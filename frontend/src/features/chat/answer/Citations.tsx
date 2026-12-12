import { ChevronRight } from 'lucide-react'
import { useId, useState } from 'react'

import type { ChatCitation } from '../types'
import { CitationItem } from './CitationItem'

export function Citations({
  citations,
  numberOf,
}: {
  citations: ChatCitation[]
  numberOf: Map<string, number>
}) {
  const [open, setOpen] = useState(false)
  const panelId = useId()

  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
        className="inline-flex cursor-pointer items-center gap-1 rounded-sm border-0 bg-transparent p-0 text-sm text-muted transition-colors duration-150 hover:text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        <ChevronRight
          className={`size-4 transition-transform duration-200 ease-out motion-reduce:transition-none ${open ? 'rotate-90' : ''}`}
          aria-hidden="true"
        />
        {open ? 'Hide citations' : 'Show citations'}
      </button>
      {/* Animating grid rows from 0fr to 1fr reveals content of any height. */}
      <div
        id={panelId}
        inert={!open}
        className={`grid transition-[grid-template-rows] duration-200 ease-out motion-reduce:transition-none ${open ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'}`}
      >
        <ol className="m-0 min-h-0 list-none overflow-hidden p-0">
          {citations.map((citation) => (
            <CitationItem
              key={citation.claim}
              citation={citation}
              numberOf={numberOf}
            />
          ))}
        </ol>
      </div>
    </div>
  )
}
