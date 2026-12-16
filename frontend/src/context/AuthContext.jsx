import { useCallback, useEffect, useState } from 'react'
import { subscribeAuthEvents } from '../services/apiClient'
import {
  fetchCurrentReviewer,
  initializeCsrf,
  loginReviewer,
  logoutReviewer,
} from '../services/authService'
import { clearSessionCaseData } from '../services/uploadService'
import { AuthContext } from './authContextObject'

export function AuthProvider({ children }) {
  const [reviewer, setReviewer] = useState(null)
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    return subscribeAuthEvents({
      onRefreshed: (profile) => {
        if (profile) {
          setReviewer(profile)
        }
      },
      onSessionExpired: () => {
        clearSessionCaseData()
        setReviewer(null)
      },
    })
  }, [])

  const refreshProfile = useCallback(async () => {
    try {
      const profile = await fetchCurrentReviewer()
      setReviewer(profile)
      return profile
    } catch {
      setReviewer(null)
      return null
    }
  }, [])

  useEffect(() => {
    let active = true

    async function bootstrap() {
      await initializeCsrf().catch(() => null)
      try {
        const profile = await fetchCurrentReviewer()
        if (active) {
          setReviewer(profile)
        }
      } catch {
        if (active) {
          setReviewer(null)
        }
      } finally {
        if (active) {
          setIsLoading(false)
        }
      }
    }

    bootstrap()
    return () => {
      active = false
    }
  }, [])

  const login = useCallback(async (credentials) => {
    const profile = await loginReviewer(credentials)
    setReviewer(profile)
    return profile
  }, [])

  const logout = useCallback(async () => {
    try {
      await logoutReviewer()
    } finally {
      clearSessionCaseData()
      setReviewer(null)
    }
  }, [])

  const value = {
    reviewer,
    isLoading,
    isAuthenticated: Boolean(reviewer && reviewer.account_status === 'ACTIVE'),
    isAdmin: Boolean(reviewer && reviewer.role === 'ADMIN' && reviewer.account_status === 'ACTIVE'),
    login,
    logout,
    refreshProfile,
  }

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
