import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { useAuth } from '../context/auth-context'
import { SynaphexHexIcon } from './SynaphexLogo'

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, isLoading } = useAuth()
  const location = useLocation()

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center px-6">
        <div className="clay-card flex items-center gap-3.5 px-7 py-5">
          <SynaphexHexIcon size={34} />
          <Loader2 className="h-5 w-5 animate-spin text-[#5B21B6]" />
          <span className="text-sm font-bold text-[#111827]">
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
