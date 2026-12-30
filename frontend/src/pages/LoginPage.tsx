import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
  Sparkles,
} from 'lucide-react'
import { AuthShowcaseLayout } from '../components/AuthShowcaseLayout'
import { useAuth } from '../context/auth-context'
import { prefetchStudioRoutes } from '../lib/prefetch'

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
  const [shakeKey, setShakeKey] = useState(0)
  const [submitState, setSubmitState] = useState<'idle' | 'loading' | 'success'>('idle')

  useEffect(() => {
    prefetchStudioRoutes()
  }, [])

  const triggerError = (message: string) => {
    setError(message)
    setShakeKey((prev) => prev + 1)
  }

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (submitState !== 'idle') return
    setError(null)

    const trimmedEmail = email.trim()
    if (!EMAIL_REGEX.test(trimmedEmail)) {
      triggerError('Please enter a valid email address.')
      return
    }
    if (!password) {
      triggerError('Please enter your password.')
      return
    }

    setSubmitState('loading')
    try {
      await login(trimmedEmail, password)
      setSubmitState('success')
      setTimeout(() => {
        navigate('/dashboard', { state: location.state, replace: true })
      }, 360)
    } catch (err) {
      setSubmitState('idle')
      triggerError(
        err instanceof Error
          ? err.message
          : 'Unable to sign in. Please check your credentials and try again.',
      )
    }
  }

  return (
    <AuthShowcaseLayout
      mode="login"
      title="Welcome back"
      subtitle="Sign in to launch and monitor autonomous research runs."
      shakeKey={shakeKey}
    >
      {initialQuery && (
        <div className="mb-4 rounded-2xl bg-[#EDE9FE] px-4 py-3 shadow-[inset_3px_3px_6px_rgba(255,255,255,0.8)]">
          <div className="flex items-start gap-2.5">
            <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-[#5B21B6]" />
            <p className="text-xs leading-relaxed text-[#111827]">
              Sign in to start researching:{' '}
              <span className="font-bold text-[#5B21B6]">
                &ldquo;{initialQuery}&rdquo;
              </span>
            </p>
          </div>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="mb-4 flex items-start gap-2.5 rounded-2xl bg-[#FF2A85]/12 px-4 py-3 text-xs font-semibold leading-relaxed text-[#9D174D]"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#D91468]" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <div>
          <label
            htmlFor="login-email"
            className="mb-1.5 block font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
          >
            Email Address
          </label>
          <input
            id="login-email"
            type="email"
            autoComplete="email"
            value={email}
            onFocus={prefetchStudioRoutes}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="researcher@synaphex.ai"
            className="clay-input clay-input-auth px-4 py-3 text-sm placeholder:text-[#9CA3AF]"
          />
        </div>

        <div>
          <label
            htmlFor="login-password"
            className="mb-1.5 block font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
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
              className="clay-input clay-input-auth py-3 pr-11 pl-4 text-sm placeholder:text-[#9CA3AF]"
            />
            <button
              type="button"
              onClick={() => setShowPassword((prev) => !prev)}
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              className="clay-interactive absolute inset-y-0 right-0 flex items-center px-3.5 text-[#4B5563] hover:text-[#111827] cursor-pointer"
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
          disabled={submitState !== 'idle'}
          className={`mt-2 w-full justify-center !py-3.5 disabled:cursor-not-allowed ${
            submitState === 'success'
              ? 'clay-cyan animate-clay-pop inline-flex items-center gap-2 !rounded-full font-extrabold text-[#111827] shadow-[0_14px_30px_-8px_rgba(0,229,255,0.55)]'
              : 'clay-button-primary disabled:opacity-75'
          }`}
        >
          {submitState === 'loading' ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Signing in...
            </>
          ) : submitState === 'success' ? (
            <>
              <CheckCircle2 className="h-4.5 w-4.5 text-[#065F46]" />
              Workspace Ready!
            </>
          ) : (
            <>
              Sign In
              <ArrowRight className="h-4 w-4" />
            </>
          )}
        </button>
      </form>

      <div className="mt-6 border-t border-[#EDE9FE] pt-5 text-center text-xs text-[#4B5563]">
        Don&apos;t have an account?{' '}
        <Link
          to="/register"
          state={location.state}
          className="font-bold text-[#5B21B6] transition-colors hover:text-[#FF2A85]"
        >
          Create a workspace account
        </Link>
      </div>
    </AuthShowcaseLayout>
  )
}
