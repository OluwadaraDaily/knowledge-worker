import { useQuery, useQueryClient } from '@tanstack/react-query'

import { renewingDemo, VIEWER_QUERY_KEY } from '../../shared/lib/viewer'

/** A sample-documents request that renews an expired demo session once, like Ask does. */
export function useDemoQuery<T>(
  queryKey: unknown[],
  request: () => Promise<T>,
) {
  const queryClient = useQueryClient()
  return useQuery({
    queryKey,
    queryFn: () =>
      renewingDemo(request, () => {
        void queryClient.invalidateQueries({ queryKey: VIEWER_QUERY_KEY })
      }),
    retry: false,
  })
}
