import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  ArrowRight,
  Check,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
} from 'lucide-react'
import { AuthShowcaseLayout } from '../components/AuthShowcaseLayout'
import { useAuth } from '../context/auth-context'
import { prefetchStudioRoutes } from '../lib/prefetch'

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

interface PasswordMetrics {
  score: number
  label: string
  barColor: string
  hasLength: boolean
  hasMixedCase: boolean
  hasNumberOrSymbol: boolean
}

function evaluatePassword(password: string): PasswordMetrics {
  const hasLength = password.length >= 8
  const hasMixedCase = /[a-z]/.test(password) && /[A-Z]/.test(password)
  const hasNumberOrSymbol = /[0-9!@#$%^&*()_+\-=[\]{};':"\\|,.<>/?]/.test(
    password,
  )
  const extraLength = password.length >= 12

  const points =
    (hasLength ? 1 : 0) +
    (hasMixedCase ? 1 : 0) +
    (hasNumberOrSymbol ? 1 : 0) +
    (extraLength ? 1 : 0)

  if (!password) {
    return {
      score: 0,
      label: 'Enter password',
      barColor: '#E5E7EB',
      hasLength,
      hasMixedCase,
      hasNumberOrSymbol,
    }
  }
  if (points <= 1) {
    return {
      score: 28,
      label: 'Weak',
      barColor: '#FF2A85',
      hasLength,
      hasMixedCase,
      hasNumberOrSymbol,
    }
  }
  if (points === 2) {
    return {
      score: 55,
      label: 'Fair',
      barColor: '#FFD600',
      hasLength,
      hasMixedCase,
      hasNumberOrSymbol,
    }
  }
  if (points === 3) {
    return {
      score: 82,
      label: 'Strong',
      barColor: '#00E5FF',
      hasLength,
      hasMixedCase,
      hasNumberOrSymbol,
    }
  }
  return {
    score: 100,
    label: 'Enterprise',
    barColor: '#5B21B6',
    hasLength,
    hasMixedCase,
    hasNumberOrSymbol,
  }
}

export function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()

  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [shakeKey, setShakeKey] = useState(0)
  const [submitState, setSubmitState] = useState<'idle' | 'loading' | 'success'>(
    'idle',
  )

  useEffect(() => {
    prefetchStudioRoutes()
  }, [])

  const strength = useMemo(() => evaluatePassword(password), [password])
  const passwordsMatch =
    confirmPassword.length > 0 && password === confirmPassword

  const triggerError = (message: string) => {
    setError(message)
    setShakeKey((prev) => prev + 1)
  }

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (submitState !== 'idle') return
    setError(null)

    const trimmedName = fullName.trim()
    const trimmedEmail = email.trim()

    if (!trimmedName) {
      triggerError('Please enter your full name.')
      return
    }
    if (!EMAIL_REGEX.test(trimmedEmail)) {
      triggerError('Please enter a valid email address.')
      return
    }
    if (password.length < 8) {
      triggerError('Password must be at least 8 characters long.')
      return
    }
    if (password !== confirmPassword) {
      triggerError('Passwords do not match.')
      return
    }

    setSubmitState('loading')
    try {
      await register(trimmedName, trimmedEmail, password)
      setSubmitState('success')
      setTimeout(() => {
        navigate('/dashboard', { state: location.state, replace: true })
      }, 360)
    } catch (err) {
      setSubmitState('idle')
      triggerError(
        err instanceof Error
          ? err.message
          : 'Unable to create account. Please try again.',
      )
    }
  }

  return (
    <AuthShowcaseLayout
      mode="register"
      title="Create your workspace"
      subtitle="Set up a private account for multi-agent research & RAG."
      shakeKey={shakeKey}
    >
      {error && (
        <div
          role="alert"
          className="mb-4 flex items-start gap-2.5 rounded-2xl bg-[#FF2A85]/12 px-4 py-3 text-xs font-semibold leading-relaxed text-[#9D174D]"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#D91468]" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleSubmit} noValidate className="space-y-3.5">
        <div>
          <label
            htmlFor="register-full-name"
            className="mb-1.5 block font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
          >
            Full Name
          </label>
          <input
            id="register-full-name"
            type="text"
            autoComplete="name"
            value={fullName}
            onFocus={prefetchStudioRoutes}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="Dr. Aanya Sharma"
            className="clay-input clay-input-auth px-4 py-2.5 text-sm placeholder:text-[#9CA3AF]"
          />
        </div>

        <div>
          <label
            htmlFor="register-email"
            className="mb-1.5 block font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
          >
            Email Address
          </label>
          <input
            id="register-email"
            type="email"
            autoComplete="email"
            value={email}
            onFocus={prefetchStudioRoutes}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="researcher@synaphex.ai"
            className="clay-input clay-input-auth px-4 py-2.5 text-sm placeholder:text-[#9CA3AF]"
          />
        </div>

        <div>
          <label
            htmlFor="register-password"
            className="mb-1.5 block font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
          >
            Password
          </label>
          <div className="relative">
            <input
              id="register-password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Minimum 8 characters"
              className="clay-input clay-input-auth py-2.5 pr-11 pl-4 text-sm placeholder:text-[#9CA3AF]"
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

          {/* Animated Clay Password Strength Meter + Live Ticks */}
          <div className="mt-2.5 rounded-2xl bg-[#F3F0FF] px-3 py-2.5 shadow-[inset_2px_2px_5px_rgba(17,24,39,0.05),inset_-2px_-2px_5px_rgba(255,255,255,0.9)]">
            <div className="flex items-center justify-between text-[11px] font-bold">
              <span className="text-[#4B5563]">Password strength</span>
              <span className="text-[#111827]">{strength.label}</span>
            </div>
            <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-white p-0.5">
              <div
                className="h-full rounded-full transition-all duration-300 ease-out"
                style={{
                  width: `${strength.score}%`,
                  backgroundColor: strength.barColor,
                }}
              />
            </div>
            <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[10px] font-semibold">
              <span
                className={`inline-flex items-center gap-1 transition-colors ${
                  strength.hasLength ? 'text-[#047857]' : 'text-[#6B7280]'
                }`}
              >
                <Check className="h-3 w-3" />
                8+ chars
              </span>
              <span
                className={`inline-flex items-center gap-1 transition-colors ${
                  strength.hasMixedCase ? 'text-[#047857]' : 'text-[#6B7280]'
                }`}
              >
                <Check className="h-3 w-3" />
                Upper &amp; lower
              </span>
              <span
                className={`inline-flex items-center gap-1 transition-colors ${
                  strength.hasNumberOrSymbol ? 'text-[#047857]' : 'text-[#6B7280]'
                }`}
              >
                <Check className="h-3 w-3" />
                Number / symbol
              </span>
            </div>
          </div>
        </div>

        <div>
          <label
            htmlFor="register-confirm-password"
            className="mb-1.5 flex items-center justify-between font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
          >
            <span>Confirm Password</span>
            {passwordsMatch && (
              <span className="inline-flex items-center gap-1 font-sans text-[11px] font-bold text-[#047857]">
                <Check className="h-3 w-3" />
                Matched
              </span>
            )}
          </label>
          <div className="relative">
            <input
              id="register-confirm-password"
              type={showConfirmPassword ? 'text' : 'password'}
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Re-enter your password"
              className="clay-input clay-input-auth py-2.5 pr-11 pl-4 text-sm placeholder:text-[#9CA3AF]"
            />
            <button
              type="button"
              onClick={() => setShowConfirmPassword((prev) => !prev)}
              aria-label={
                showConfirmPassword
                  ? 'Hide confirm password'
                  : 'Show confirm password'
              }
              className="clay-interactive absolute inset-y-0 right-0 flex items-center px-3.5 text-[#4B5563] hover:text-[#111827] cursor-pointer"
            >
              {showConfirmPassword ? (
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
              Creating account...
            </>
          ) : submitState === 'success' ? (
            <>
              <CheckCircle2 className="h-4.5 w-4.5 text-[#065F46]" />
              Account Created!
            </>
          ) : (
            <>
              Create Account
              <ArrowRight className="h-4 w-4" />
            </>
          )}
        </button>
      </form>

      <div className="mt-5 border-t border-[#EDE9FE] pt-4 text-center text-xs text-[#4B5563]">
        Already have an account?{' '}
        <Link
          to="/login"
          state={location.state}
          className="font-bold text-[#5B21B6] transition-colors hover:text-[#FF2A85]"
        >
          Sign in instead
        </Link>
      </div>
    </AuthShowcaseLayout>
  )
}
