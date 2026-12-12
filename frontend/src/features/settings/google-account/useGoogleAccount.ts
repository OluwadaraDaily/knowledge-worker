import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { CONNECTION_QUERY_KEY, fetchConnection } from '../../connection'
import { disconnect, verifyDriveAccess } from '../api'

/** The Google connection, whether Drive access still works, and disconnecting. */
export function useGoogleAccount() {
  const queryClient = useQueryClient()
  const [confirming, setConfirming] = useState(false)
  const connection = useQuery({
    queryKey: CONNECTION_QUERY_KEY,
    queryFn: fetchConnection,
    retry: false,
  })
  const connected = connection.data?.connected === true
  const driveAccess = useQuery({
    queryKey: ['google-drive-access'],
    queryFn: verifyDriveAccess,
    enabled: connected,
    retry: false,
  })
  const disconnection = useMutation({
    mutationFn: disconnect,
    onSuccess: () => {
      setConfirming(false)
      queryClient.setQueryData(CONNECTION_QUERY_KEY, {
        connected: false,
        email: null,
      })
      queryClient.removeQueries({ queryKey: ['google-drive-access'] })
    },
  })
  return {
    connection,
    connected,
    driveAccess,
    accessLost: driveAccess.data === false || driveAccess.isError,
    disconnection,
    confirming,
    setConfirming,
  }
}
