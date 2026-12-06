import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { useAuth } from '../context/AuthContext'

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, isLoading } = useAuth()
  const location = useLocation()

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center px-6">
        <div className="clay-card flex items-center gap-3 px-6 py-4">
          <Loader2 className="h-5 w-5 animate-spin text-[#3B5BDB]" />
          <span className="text-sm font-medium text-[#4A5568]">
            Verifying session...
          </span>
        </div>
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={location.state} replace />
  }

  return <>{children}</>
}
