import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import {
  ApiError,
  TOKEN_STORAGE_KEY,
  apiRequest,
  registerUnauthorizedHandler,
} from '../lib/api'
import {
  AuthContext,
  type AuthContextValue,
  type AuthUser,
} from './auth-context'

const USER_CACHE_STORAGE_KEY = 'synaphex_user_cache'

interface AuthResponse {
  access_token?: string
  token?: string
  token_type?: string
  user?: AuthUser
}

function readCachedUser(): AuthUser | null {
  try {
    const raw = localStorage.getItem(USER_CACHE_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as AuthUser
    if (parsed && typeof parsed.email === 'string') {
      return parsed
    }
  } catch {
    // Ignore corrupted cache
  }
  return null
}

function writeCachedUser(nextUser: AuthUser | null): void {
  try {
    if (nextUser) {
      localStorage.setItem(USER_CACHE_STORAGE_KEY, JSON.stringify(nextUser))
    } else {
      localStorage.removeItem(USER_CACHE_STORAGE_KEY)
    }
  } catch {
    // Ignore storage quota errors
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem(TOKEN_STORAGE_KEY),
  )
  const [user, setUser] = useState<AuthUser | null>(() => {
    const hasToken = Boolean(localStorage.getItem(TOKEN_STORAGE_KEY))
    return hasToken ? readCachedUser() : null
  })
  // Never block initial paint on network when no token OR when cached user profile is present
  const [isLoading, setIsLoading] = useState<boolean>(() => {
    const hasToken = Boolean(localStorage.getItem(TOKEN_STORAGE_KEY))
    if (!hasToken) return false
    return readCachedUser() === null
  })

  const clearSession = useCallback(() => {
    localStorage.removeItem(TOKEN_STORAGE_KEY)
    writeCachedUser(null)
    setToken(null)
    setUser(null)
  }, [])

  useEffect(() => {
    return registerUnauthorizedHandler(clearSession)
  }, [clearSession])

  useEffect(() => {
    let active = true

    async function revalidateSession() {
      if (!token) {
        if (active) setIsLoading(false)
        return
      }

      try {
        const profile = await apiRequest<AuthUser>('/api/v1/auth/me')
        if (active) {
          setUser(profile)
          writeCachedUser(profile)
        }
      } catch (err) {
        if (active && err instanceof ApiError && err.status === 401) {
          clearSession()
        }
      } finally {
        if (active) {
          setIsLoading(false)
        }
      }
    }

    void revalidateSession()

    return () => {
      active = false
    }
  }, [token, clearSession])

  const applyAuthResponse = useCallback(
    async (data: AuthResponse, fallbackEmail: string, fallbackName?: string) => {
      const nextToken = data.access_token ?? data.token
      if (!nextToken) {
        throw new ApiError(
          'Authentication succeeded, but the server did not return an access token.',
        )
      }

      localStorage.setItem(TOKEN_STORAGE_KEY, nextToken)
      setToken(nextToken)

      if (data.user) {
        setUser(data.user)
        writeCachedUser(data.user)
        return
      }

      try {
        const profile = await apiRequest<AuthUser>('/api/v1/auth/me')
        setUser(profile)
        writeCachedUser(profile)
      } catch {
        const fallbackUser: AuthUser = {
          id: '',
          email: fallbackEmail,
          full_name: fallbackName,
        }
        setUser(fallbackUser)
        writeCachedUser(fallbackUser)
      }
    },
    [],
  )

  const login = useCallback(
    async (email: string, password: string) => {
      const normalizedEmail = email.trim().toLowerCase()
      const data = await apiRequest<AuthResponse>('/api/v1/auth/login', {
        method: 'POST',
        body: JSON.stringify({
          email: normalizedEmail,
          password,
        }),
      })
      await applyAuthResponse(data, normalizedEmail)
    },
    [applyAuthResponse],
  )

  const register = useCallback(
    async (fullName: string, email: string, password: string) => {
      const normalizedEmail = email.trim().toLowerCase()
      const trimmedName = fullName.trim()
      const data = await apiRequest<AuthResponse>('/api/v1/auth/register', {
        method: 'POST',
        body: JSON.stringify({
          full_name: trimmedName,
          email: normalizedEmail,
          password,
        }),
      })
      await applyAuthResponse(data, normalizedEmail, trimmedName)
    },
    [applyAuthResponse],
  )

  const logout = useCallback(() => {
    clearSession()
  }, [clearSession])

  const updateUser = useCallback((patch: Partial<AuthUser>) => {
    setUser((prev) => {
      if (!prev) return prev
      const next: AuthUser = { ...prev, ...patch }
      writeCachedUser(next)
      return next
    })
  }, [])

  const refreshUser = useCallback(async () => {
    if (!token) return
    try {
      const profile = await apiRequest<AuthUser>('/api/v1/auth/me')
      setUser(profile)
      writeCachedUser(profile)
    } catch {
      // Ignore transient refresh failure
    }
  }, [token])

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      token,
      isLoading,
      isAuthenticated: Boolean(token),
      login,
      register,
      logout,
      updateUser,
      refreshUser,
    }),
    [user, token, isLoading, login, register, logout, updateUser, refreshUser],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
