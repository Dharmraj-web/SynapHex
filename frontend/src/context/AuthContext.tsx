import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { ApiError, TOKEN_STORAGE_KEY, apiRequest } from '../lib/api'

export interface AuthUser {
  id: string
  email: string
  full_name?: string
}

interface AuthResponse {
  access_token?: string
  token?: string
  token_type?: string
  user?: AuthUser
}

interface AuthContextValue {
  user: AuthUser | null
  token: string | null
  isLoading: boolean
  isAuthenticated: boolean
  login: (email: string, password: string) => Promise<void>
  register: (fullName: string, email: string, password: string) => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem(TOKEN_STORAGE_KEY),
  )
  const [user, setUser] = useState<AuthUser | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(() =>
    Boolean(localStorage.getItem(TOKEN_STORAGE_KEY)),
  )

  const clearSession = useCallback(() => {
    localStorage.removeItem(TOKEN_STORAGE_KEY)
    setToken(null)
    setUser(null)
  }, [])

  useEffect(() => {
    let active = true

    async function hydrateSession() {
      if (!token) {
        if (active) setIsLoading(false)
        return
      }

      if (user) {
        if (active) setIsLoading(false)
        return
      }

      try {
        const profile = await apiRequest<AuthUser>('/api/v1/auth/me')
        if (active) {
          setUser(profile)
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

    void hydrateSession()

    return () => {
      active = false
    }
  }, [token, user, clearSession])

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
        return
      }

      try {
        const profile = await apiRequest<AuthUser>('/api/v1/auth/me')
        setUser(profile)
      } catch {
        setUser({
          id: '',
          email: fallbackEmail,
          full_name: fallbackName,
        })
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

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      token,
      isLoading,
      isAuthenticated: Boolean(token),
      login,
      register,
      logout,
    }),
    [user, token, isLoading, login, register, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return ctx
}
