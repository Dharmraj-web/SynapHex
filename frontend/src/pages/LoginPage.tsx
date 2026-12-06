import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  ArrowRight,
  Eye,
  EyeOff,
  Loader2,
  Sparkles,
  Waypoints,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

interface AuthLocationState {
  initialQuery?: string
}

export function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const locationState = (location.state as AuthLocationState | null) ?? null
  const initialQuery = locationState?.initialQuery?.trim()

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setError(null)

    const trimmedEmail = email.trim()
    if (!EMAIL_REGEX.test(trimmedEmail)) {
      setError('Please enter a valid email address.')
      return
    }
    if (!password) {
      setError('Please enter your password.')
      return
    }

    setIsSubmitting(true)
    try {
      await login(trimmedEmail, password)
      navigate('/dashboard', { state: location.state, replace: true })
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to sign in. Please check your credentials and try again.',
      )
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-6 py-12 text-[#1A202C]">
      <div className="w-full max-w-md">
        {/* Subtle Glass Frame around Centered Clay Card */}
        <div className="glass-panel p-3 sm:p-4">
          <div className="clay-card p-7 sm:p-8">
            {/* Brand Mark Linking Home */}
            <div className="mb-6 flex flex-col items-center text-center">
              <Link
                to="/"
                className="group inline-flex items-center gap-3 focus:outline-none"
              >
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br from-[#4C6EF5] to-[#3B5BDB] text-white shadow-[0_8px_18px_-4px_rgba(59,91,219,0.42),inset_0_2px_3px_rgba(255,255,255,0.3)] transition-transform group-hover:scale-105">
                  <Waypoints className="h-5 w-5" />
                </div>
                <div className="text-left">
                  <span className="font-[var(--font-display)] text-xl font-bold tracking-tight text-[#1A202C]">
                    Synaphex
                  </span>
                  <p className="text-[11px] font-medium text-[#4A5568]">
                    Research Intelligence
                  </p>
                </div>
              </Link>

              <h1 className="mt-6 text-2xl font-bold text-[#1A202C]">
                Welcome back
              </h1>
              <p className="mt-1.5 text-sm text-[#4A5568]">
                Sign in to launch and monitor autonomous research runs.
              </p>
            </div>

            {/* Optional Initial Query Banner */}
            {initialQuery && (
              <div className="glass-panel mb-5 !rounded-2xl border border-[#3B5BDB]/20 bg-[#3B5BDB]/[0.05] px-4 py-3">
                <div className="flex items-start gap-2.5">
                  <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-[#3B5BDB]" />
                  <p className="text-xs leading-relaxed text-[#1A202C]">
                    Sign in to start researching:{' '}
                    <span className="font-medium text-[#3B5BDB]">
                      &ldquo;{initialQuery}&rdquo;
                    </span>
                  </p>
                </div>
              </div>
            )}

            {/* Honest API / Validation Error Banner */}
            {error && (
              <div
                role="alert"
                className="mb-5 flex items-start gap-2.5 rounded-2xl border border-[#FA5252]/30 bg-[#FA5252]/10 px-4 py-3 text-xs leading-relaxed text-[#B91C1C]"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#FA5252]" />
                <span>{error}</span>
              </div>
            )}

            <form onSubmit={handleSubmit} noValidate className="space-y-4">
              <div>
                <label
                  htmlFor="login-email"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-[#4A5568]"
                >
                  Email Address
                </label>
                <input
                  id="login-email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="researcher@synaphex.ai"
                  className="w-full rounded-2xl border border-[#CBD5E1]/90 bg-white px-4 py-3 text-sm text-[#1A202C] placeholder:text-[#94A3B8] focus:border-[#4C6EF5] focus:ring-4 focus:ring-[#4C6EF5]/10 focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="login-password"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-[#4A5568]"
                >
                  Password
                </label>
                <div className="relative">
                  <input
                    id="login-password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    className="w-full rounded-2xl border border-[#CBD5E1]/90 bg-white py-3 pr-11 pl-4 text-sm text-[#1A202C] placeholder:text-[#94A3B8] focus:border-[#4C6EF5] focus:ring-4 focus:ring-[#4C6EF5]/10 focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    className="absolute inset-y-0 right-0 flex items-center px-3.5 text-[#4A5568] transition-colors hover:text-[#1A202C]"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" />
                    ) : (
                      <Eye className="h-4 w-4" />
                    )}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={isSubmitting}
                className="clay-button-primary mt-2 w-full justify-center !py-3 disabled:cursor-not-allowed disabled:opacity-70"
              >
                {isSubmitting ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Signing in...
                  </>
                ) : (
                  <>
                    Sign In
                    <ArrowRight className="h-4 w-4" />
                  </>
                )}
              </button>
            </form>

            <div className="mt-6 border-t border-[#E2E8F0] pt-5 text-center text-xs text-[#4A5568]">
              Don&apos;t have an account?{' '}
              <Link
                to="/register"
                state={location.state}
                className="font-semibold text-[#3B5BDB] hover:underline"
              >
                Create an account
              </Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
