import { createContext, useContext } from 'react'

export interface AuthUser {
  id: string
  email: string
  full_name?: string | null
  avatar_url?: string | null
  role_title?: string | null
  organization?: string | null
  location?: string | null
  bio?: string | null
  website_url?: string | null
  avatar_updated_at?: string | null
  created_at?: string | null
}

export interface AuthContextValue {
  user: AuthUser | null
  token: string | null
  isLoading: boolean
  isAuthenticated: boolean
  login: (email: string, password: string) => Promise<void>
  register: (fullName: string, email: string, password: string) => Promise<void>
  logout: () => void
  updateUser: (patch: Partial<AuthUser>) => void
  refreshUser: () => Promise<void>
}

export const AuthContext = createContext<AuthContextValue | undefined>(undefined)

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return ctx
}
