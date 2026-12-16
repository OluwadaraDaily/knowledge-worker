import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'

import { startDemoSession, VIEWER_QUERY_KEY } from '../../../shared/lib/viewer'
import { button } from '../../../shared/ui/styles'

/** The way in for visitors without a Google account: the sample documents. */
export function TryDemo() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const start = useMutation({
    mutationFn: startDemoSession,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: VIEWER_QUERY_KEY })
      await navigate({ to: '/ask' })
    },
  })

  return (
    <section
      aria-labelledby="try-demo"
      className="flex flex-col gap-3 border-t border-border pt-6"
    >
      <div>
        <h2 id="try-demo" className="m-0 text-base font-semibold text-text">
          No Google account handy?
        </h2>
        <p className="m-0 mt-1 max-w-prose text-sm leading-relaxed text-muted">
          Ask questions about four sample documents from a made-up coffee
          roaster. Nothing is connected or saved.
        </p>
      </div>
      <div>
        <button
          type="button"
          className={button('secondary', 'lg')}
          disabled={start.isPending}
          onClick={() => start.mutate()}
        >
          {start.isPending ? 'Starting the demo…' : 'Try the demo'}
        </button>
      </div>
      {start.isError && (
        <p role="alert" className="m-0 text-sm text-muted">
          {start.error.message}
        </p>
      )}
    </section>
  )
}
