import { useRef, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Database, FileCheck2, Layers, ShieldCheck } from 'lucide-react'
import { SynaphexHexIcon, SynaphexLogo } from './SynaphexLogo'

interface AuthShowcaseLayoutProps {
  mode: 'login' | 'register'
  title: string
  subtitle: string
  shakeKey: number
  children: ReactNode
}

const SHOWCASE_HIGHLIGHTS = [
  {
    icon: Layers,
    title: '12-Role LangGraph Agents',
    detail: 'Parallel discovery, atomic claim extraction, and contradiction checks.',
    pillClass: 'clay-cyan',
  },
  {
    icon: Database,
    title: '1 GB Hybrid pgvector RAG',
    detail: 'Streamed ingestion with strict document-only executive citations.',
    pillClass: 'clay-yellow',
  },
  {
    icon: FileCheck2,
    title: 'Cited PDF & DOCX Briefings',
    detail: 'Unicode-ready exports scored by automated quality gates.',
    pillClass: 'clay-lilac',
  },
] as const

export function AuthShowcaseLayout({
  mode,
  title,
  subtitle,
  shakeKey,
  children,
}: AuthShowcaseLayoutProps) {
  const parallaxRef = useRef<HTMLDivElement | null>(null)

  const handlePointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    if (event.pointerType !== 'mouse') return
    const el = parallaxRef.current
    if (!el) return
    const rect = el.getBoundingClientRect()
    const nx = (event.clientX - rect.left) / rect.width - 0.5
    const ny = (event.clientY - rect.top) / rect.height - 0.5
    el.style.setProperty('--px', `${(nx * 14).toFixed(1)}px`)
    el.style.setProperty('--py', `${(ny * 14).toFixed(1)}px`)
  }

  const handlePointerLeave = () => {
    const el = parallaxRef.current
    if (!el) return
    el.style.setProperty('--px', '0px')
    el.style.setProperty('--py', '0px')
  }

  return (
    <div
      ref={parallaxRef}
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
      className="relative flex min-h-screen items-center justify-center overflow-x-hidden px-4 py-8 text-[#111827] sm:px-6 lg:px-10"
      style={{ '--px': '0px', '--py': '0px' } as React.CSSProperties}
    >
      {/* Subtle 60fps ambient floating clay hexagon accents (GPU transform only) */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 overflow-hidden"
      >
        <div
          className="animate-clay-float absolute -top-12 -left-10 hidden opacity-35 lg:block"
          style={{
            transform: 'translate3d(calc(var(--px) * -0.8), calc(var(--py) * -0.8), 0)',
          }}
        >
          <div className="clay-lilac h-36 w-36 rounded-[2.2rem] rotate-12" />
        </div>
        <div
          className="animate-clay-float-alt absolute right-8 bottom-8 hidden opacity-40 lg:block"
          style={{
            transform: 'translate3d(var(--px), var(--py), 0)',
          }}
        >
          <div className="clay-cyan h-28 w-28 rounded-[2rem] -rotate-12" />
        </div>
      </div>

      <div className="relative z-10 grid w-full max-w-6xl items-center gap-7 lg:grid-cols-12 lg:gap-10">
        {/* Left Split-Screen 3D Clay Showcase Panel (Desktop) */}
        <aside className="animate-clay-entrance hidden lg:col-span-6 lg:block">
          <div className="clay-hero relative overflow-hidden p-9">
            {/* Tactile ambient clay orbs inside hero */}
            <div
              aria-hidden="true"
              className="animate-clay-float-alt pointer-events-none absolute -top-10 -right-10 h-44 w-44 rounded-full bg-white/15 blur-xl"
            />
            <div
              aria-hidden="true"
              className="animate-clay-float pointer-events-none absolute -bottom-12 -left-12 h-48 w-48 rounded-full bg-[#FFD600]/20 blur-2xl"
            />

            <div className="relative z-10">
              <div className="flex items-center justify-between gap-4">
                <Link
                  to="/"
                  className="clay-interactive inline-flex items-center gap-3 rounded-2xl bg-white/95 px-4 py-2.5 text-[#111827] shadow-[0_14px_28px_-10px_rgba(17,24,39,0.28),inset_3px_3px_8px_rgba(255,255,255,0.95)]"
                >
                  <img
                    src="/icons/icon-192x192.png"
                    alt="Synaphex"
                    width={34}
                    height={34}
                    fetchPriority="high"
                    className="h-8.5 w-8.5 rounded-xl object-contain"
                  />
                  <div className="flex flex-col leading-none">
                    <span className="font-[var(--font-display)] text-base font-extrabold tracking-[0.04em]">
                      SYNAPHEX
                    </span>
                    <span className="mt-0.5 text-[10px] font-semibold text-[#5B21B6]">
                      Research Studio
                    </span>
                  </div>
                </Link>

                <div
                  className="animate-clay-float flex h-16 w-16 items-center justify-center rounded-3xl bg-white/95 shadow-[0_18px_34px_-10px_rgba(17,24,39,0.35),inset_4px_4px_10px_rgba(255,255,255,0.95)]"
                  style={{
                    transform: 'translate3d(calc(var(--px) * 0.6), calc(var(--py) * 0.6), 0)',
                  }}
                >
                  <SynaphexHexIcon size={44} />
                </div>
              </div>

              <div className="mt-8">
                <span className="clay-pill bg-white/95 text-[11px] font-extrabold tracking-wide text-[#5B21B6]">
                  <ShieldCheck className="h-3.5 w-3.5 text-[#FF2A85]" />
                  Multi-Worker Redis &amp; pgvector Ready
                </span>
                <h2 className="mt-4 text-3xl font-extrabold leading-tight tracking-tight text-white">
                  Autonomous intelligence built for zero-guesswork decisions.
                </h2>
                <p className="mt-2.5 max-w-lg text-sm leading-relaxed text-white/90">
                  Orchestrate verified multi-agent research, interrogate private 1 GB
                  documents, and ship executive briefings in seconds.
                </p>
              </div>

              <div className="mt-7 space-y-3">
                {SHOWCASE_HIGHLIGHTS.map((item) => {
                  const Icon = item.icon
                  return (
                    <div
                      key={item.title}
                      className="flex items-start gap-3.5 rounded-3xl bg-white/14 p-3.5 backdrop-blur-sm border border-white/25 shadow-[inset_3px_3px_8px_rgba(255,255,255,0.18)]"
                    >
                      <div
                        className={`${item.pillClass} flex h-10 w-10 shrink-0 items-center justify-center !rounded-2xl`}
                      >
                        <Icon className="h-4.5 w-4.5" />
                      </div>
                      <div className="min-w-0">
                        <p className="text-sm font-extrabold text-white">
                          {item.title}
                        </p>
                        <p className="mt-0.5 text-xs leading-relaxed text-white/85">
                          {item.detail}
                        </p>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          </div>
        </aside>

        {/* Right Tactile Clay Auth Card */}
        <main className="mx-auto w-full max-w-md lg:col-span-6">
          <div className="glass-panel animate-clay-entrance p-2.5 sm:p-4">
            <div
              key={shakeKey > 0 ? `shake-${shakeKey}` : 'steady'}
              className={`clay-card p-6 sm:p-8 ${shakeKey > 0 ? 'animate-clay-shake' : ''}`}
            >
              {/* Mobile Compact Brand Header */}
              <div className="mb-5 flex flex-col items-center text-center">
                <Link
                  to="/"
                  className="clay-interactive rounded-2xl focus:outline-none lg:hidden"
                >
                  <SynaphexLogo
                    size="md"
                    showSubtitle
                    subtitle="Research Intelligence"
                  />
                </Link>

                {/* Mode Switcher Pills */}
                <div className="mt-3 flex w-full max-w-[260px] items-center gap-1.5 rounded-full bg-[#F3F0FF] p-1.5 shadow-[inset_3px_3px_6px_rgba(17,24,39,0.06),inset_-3px_-3px_6px_rgba(255,255,255,0.9)] lg:mt-0">
                  <Link
                    to="/login"
                    className={`flex-1 rounded-full py-2 text-center text-xs font-extrabold transition-all ${
                      mode === 'login'
                        ? 'clay-button-primary !py-2 !px-3 text-xs'
                        : 'text-[#4B5563] hover:text-[#111827]'
                    }`}
                  >
                    Sign In
                  </Link>
                  <Link
                    to="/register"
                    className={`flex-1 rounded-full py-2 text-center text-xs font-extrabold transition-all ${
                      mode === 'register'
                        ? 'clay-button-primary !py-2 !px-3 text-xs'
                        : 'text-[#4B5563] hover:text-[#111827]'
                    }`}
                  >
                    Sign Up
                  </Link>
                </div>

                <h1 className="mt-5 text-2xl font-extrabold text-[#111827]">
                  {title}
                </h1>
                <p className="mt-1 text-sm text-[#4B5563]">{subtitle}</p>
              </div>

              {children}
            </div>
          </div>
        </main>
      </div>
    </div>
  )
}
