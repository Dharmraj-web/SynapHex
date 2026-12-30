import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  Activity,
  AlertCircle,
  ArrowRight,
  BarChart3,
  Bot,
  Compass,
  Database,
  Eye,
  FileDown,
  FileText,
  GitBranch,
  Layers,
  Microscope,
  Network,
  SearchCheck,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react'
import { ClayProgressRing, ClaySparkline } from '../components/ClayPrimitives'
import { Navbar } from '../components/Navbar'
import { SynaphexLogo } from '../components/SynaphexLogo'
import { useAuth } from '../context/auth-context'

const SAMPLE_TOPICS = [
  'Future of Artificial Intelligence in India by 2030: compute, talent, and policy',
  'Comparative economics of Solid-State vs LFP EV batteries (2025–2032)',
  'Enterprise RAG architectures: hybrid pgvector + BM25 accuracy benchmarks',
] as const

const CAPABILITIES = [
  {
    icon: Network,
    title: 'Multi-Agent Swarm',
    metric: '11 Roles',
    description:
      'LangGraph orchestrates parallel Web, Academic, News, and Domain investigators with bounded critique.',
    tag: 'LangGraph StateGraph',
    clayClass: 'clay-magenta',
    isDarkText: false,
    sparkline: [2, 4, 3.5, 6.2, 7.8, 11],
  },
  {
    icon: ShieldCheck,
    title: 'Verified Citations',
    metric: '0 Fake URLs',
    description:
      'Every claim is cross-checked against accepted web and private evidence with explicit confidence scoring.',
    tag: 'Claim Ledger',
    clayClass: 'clay-cyan',
    isDarkText: true,
    sparkline: [4, 5, 6.4, 7.5, 9.1, 10],
  },
  {
    icon: Database,
    title: 'Hybrid Doc RAG',
    metric: '768-dim',
    description:
      'Upload PDFs, DOCX, or TXT files and fuse pgvector cosine retrieval with PostgreSQL lexical matching.',
    tag: 'pgvector + TSVECTOR',
    clayClass: 'clay-yellow',
    isDarkText: true,
    sparkline: [3, 4.5, 5.2, 7.0, 8.4, 9.6],
  },
  {
    icon: FileDown,
    title: 'Executive Exports',
    metric: 'PDF + DOCX',
    description:
      'Synthesizes verified findings into structured taxonomy reports, interactive Q&A, and instant exports.',
    tag: 'Quality Gated',
    clayClass: 'clay-lilac',
    isDarkText: true,
    sparkline: [2.5, 3.8, 5.6, 6.8, 8.5, 9.8],
  },
] as const

const WORKFLOW_STEPS = [
  {
    step: '01',
    title: 'Plan & Decompose',
    description:
      'The Planner dissects your prompt into scoped sub-tasks, search queries, and document retrieval priorities.',
    icon: Compass,
    badgeBg: 'bg-[#5B21B6]/12 text-[#5B21B6]',
  },
  {
    step: '02',
    title: 'Parallel Evidence Gathering',
    description:
      'Worker agents collect deduplicated web sources and query your private pgvector knowledge chunks simultaneously.',
    icon: Layers,
    badgeBg: 'bg-[#00E5FF]/25 text-[#111827]',
  },
  {
    step: '03',
    title: 'Fact-Check & Critical Review',
    description:
      'Extracted claims are verified against raw evidence, with a bounded critic loop flagging gaps or contradictions.',
    icon: SearchCheck,
    badgeBg: 'bg-[#FFD600]/35 text-[#111827]',
  },
  {
    step: '04',
    title: 'Cited Report & Export',
    description:
      'The Writer compiles an executive summary, structured analysis, verified citations, and PDF/DOCX deliverables.',
    icon: FileText,
    badgeBg: 'bg-[#FF2A85]/15 text-[#D91468]',
  },
] as const

const SPECIALIZED_AGENTS = [
  {
    icon: Compass,
    name: 'Research Planner Agent',
    badge: 'Orchestration',
    description:
      'Translates open-ended research prompts into prioritized tasks, domain search strategies, and execution guardrails.',
  },
  {
    icon: Microscope,
    name: 'Specialized Research Agents',
    badge: 'Web · Academic · News · Domain',
    description:
      'Parallel investigators gather and normalize evidence across web, peer-reviewed, news, and private RAG tracks.',
  },
  {
    icon: BarChart3,
    name: 'Data Analyst Agent',
    badge: 'Synthesis',
    description:
      'Extracts quantitative metrics, timelines, and comparative benchmarks from retrieved sources and structured tables.',
  },
  {
    icon: SearchCheck,
    name: 'Fact Checker & Contradiction',
    badge: 'Verification',
    description:
      'Audits atomic claims against source passages and preserves cross-source disagreements without guessing.',
  },
  {
    icon: GitBranch,
    name: 'Critical Reviewer Agent',
    badge: 'Bounded Review Loop',
    description:
      'Evaluates coverage, logical coherence, and citation completeness—triggering targeted follow-up passes within bounds.',
  },
  {
    icon: FileText,
    name: 'Report Writer & Quality Gate',
    badge: '8-Criterion Scoring',
    description:
      'Authors structured reports with traceable inline citations and enforces hard-fail quality gates before export.',
  },
] as const

const ARCHITECTURE_PILLARS = [
  {
    icon: Bot,
    label: 'Backend Runtime',
    value: 'FastAPI + LangGraph',
    detail: 'Typed async orchestration with clean repository-layer isolation.',
  },
  {
    icon: Database,
    label: 'Persistence & Vectors',
    value: 'PostgreSQL 16 + pgvector',
    detail: 'HNSW vector(768) + GIN full-text hybrid search with UUID scoping.',
  },
  {
    icon: ShieldCheck,
    label: 'Citation Integrity',
    value: 'Zero Hallucinated URLs',
    detail: 'Canonicalized source registry bound strictly to retrieved evidence.',
  },
  {
    icon: Activity,
    label: 'Live Observability',
    value: 'Real-Time SSE Streaming',
    detail: 'Live node execution telemetry, token metering, and latency logs.',
  },
] as const

export function LandingPage() {
  const [query, setQuery] = useState('')
  const [promptError, setPromptError] = useState<string | null>(null)
  const [sampleOpen, setSampleOpen] = useState(false)
  const navigate = useNavigate()
  const { isAuthenticated } = useAuth()

  useEffect(() => {
    if (!sampleOpen) return
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setSampleOpen(false)
      }
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [sampleOpen])

  const handleSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const trimmed = query.trim()
    if (!trimmed) {
      setPromptError('Enter a research question or pick one of the examples below.')
      return
    }
    setPromptError(null)
    navigate(isAuthenticated ? '/workspace' : '/login', {
      state: { initialQuery: trimmed },
    })
  }

  return (
    <div className="min-h-screen text-[#111827]">
      <Navbar />

      <main>
        {/* Hero Section */}
        <section className="mx-auto max-w-6xl px-4 pt-12 pb-16 sm:px-6 sm:pt-18 sm:pb-20">
          <div className="grid items-center gap-8 lg:grid-cols-12">
            <motion.div
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.45, ease: 'easeOut' }}
              className="lg:col-span-7"
            >
              <div className="clay-pill mb-5 bg-white text-xs text-[#5B21B6]">
                <Sparkles className="h-3.5 w-3.5 text-[#FF2A85]" />
                Autonomous 11-Role Research Intelligence
              </div>

              <h1 className="text-4xl font-extrabold leading-[1.08] tracking-tight text-[#111827] sm:text-5xl lg:text-[3.35rem]">
                Research like a full analyst team—verified, cited, and tactile.
              </h1>

              <p className="mt-5 max-w-2xl text-base leading-relaxed text-[#4B5563] sm:text-lg">
                Synaphex plans multi-track investigations, retrieves live web and
                private document evidence, fact-checks every claim, and compiles
                citation-backed PDF and DOCX reports.
              </p>

              {/* Interactive Prompt Composer */}
              <form
                onSubmit={handleSubmit}
                className="clay-card mt-8 p-5 sm:p-6"
              >
                <label
                  htmlFor="research-query-input"
                  className="mb-2.5 flex items-center justify-between text-xs font-bold text-[#4B5563]"
                >
                  <span className="font-mono uppercase tracking-wider text-[#5B21B6]">
                    Research Prompt
                  </span>
                  <span className="hidden font-mono sm:inline">
                    {isAuthenticated
                      ? 'Launches directly in Studio'
                      : 'Sign in required to run live agents'}
                  </span>
                </label>

                <textarea
                  id="research-query-input"
                  rows={3}
                  value={query}
                  onChange={(e) => {
                    setQuery(e.target.value)
                    if (promptError) setPromptError(null)
                  }}
                  placeholder="Analyse the future of Artificial Intelligence in India by 2030..."
                  className="clay-input resize-none px-4 py-3.5 text-sm leading-relaxed placeholder:text-[#9CA3AF] sm:text-base"
                />

                {promptError && (
                  <p
                    role="alert"
                    className="mt-2.5 flex items-center gap-2 text-xs font-semibold text-[#D91468]"
                  >
                    <AlertCircle className="h-4 w-4 shrink-0" />
                    {promptError}
                  </p>
                )}

                <div className="mt-4 flex flex-wrap items-center gap-2">
                  <span className="mr-1 font-mono text-[11px] font-bold text-[#4B5563]">
                    Examples:
                  </span>
                  {SAMPLE_TOPICS.map((topic) => (
                    <button
                      key={topic}
                      type="button"
                      onClick={() => {
                        setQuery(topic)
                        setPromptError(null)
                      }}
                      className="clay-interactive rounded-full bg-[#F3F0FF] px-3.5 py-1.5 text-left text-xs font-semibold text-[#5B21B6] shadow-[0_6px_12px_-6px_rgba(91,33,182,0.18),inset_2px_2px_4px_rgba(255,255,255,0.9)] hover:bg-[#EDE9FE] cursor-pointer"
                    >
                      {topic.length > 46 ? `${topic.slice(0, 46)}…` : topic}
                    </button>
                  ))}
                </div>

                <div className="mt-5 flex flex-col items-stretch justify-between gap-3 border-t border-[#EDE9FE] pt-4 sm:flex-row sm:items-center">
                  <button
                    type="button"
                    onClick={() => setSampleOpen(true)}
                    className="clay-button-secondary shrink-0 !py-2.5 !px-4 text-xs"
                  >
                    <Eye className="h-4 w-4 text-[#5B21B6]" />
                    Preview Sample Investigation
                  </button>
                  <button type="submit" className="clay-button-primary shrink-0">
                    Start Investigation
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </div>
              </form>
            </motion.div>

            {/* Right: Signature 3D Hero Clay Card Preview */}
            <motion.div
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5, delay: 0.1, ease: 'easeOut' }}
              className="lg:col-span-5"
            >
              <div className="clay-hero p-6 sm:p-7">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <span className="clay-pill bg-white/20 text-[11px] text-white">
                      LIVE QUALITY GATE
                    </span>
                    <p className="mt-3 font-[var(--font-display)] text-4xl font-extrabold tracking-tight text-white">
                      94.2%
                    </p>
                    <p className="mt-1 text-xs font-semibold text-white/85">
                      Average Verification Score
                    </p>
                  </div>
                  <ClayProgressRing
                    percent={94}
                    size={96}
                    strokeWidth={10}
                    label="94%"
                    sublabel="PASS"
                  />
                </div>

                <div className="mt-5">
                  <ClaySparkline
                    points={[48, 56, 62, 74, 83, 94.2]}
                    stroke="#FFFFFF"
                    glowColor="rgba(0, 229, 255, 0.65)"
                    height={54}
                  />
                </div>

                <div className="mt-5 grid grid-cols-2 gap-3">
                  <div className="rounded-2xl bg-white/15 p-3.5 backdrop-blur-xs shadow-[inset_2px_2px_6px_rgba(255,255,255,0.25)]">
                    <p className="font-mono text-[10px] font-bold uppercase text-white/80">
                      Active Pipeline
                    </p>
                    <p className="mt-1 text-sm font-extrabold text-white">
                      11 Agents
                    </p>
                  </div>
                  <div className="rounded-2xl bg-white/15 p-3.5 backdrop-blur-xs shadow-[inset_2px_2px_6px_rgba(255,255,255,0.25)]">
                    <p className="font-mono text-[10px] font-bold uppercase text-white/80">
                      Grounding Mode
                    </p>
                    <p className="mt-1 text-sm font-extrabold text-white">
                      Web + RAG
                    </p>
                  </div>
                </div>
              </div>
            </motion.div>
          </div>
        </section>

        {/* Modular 4-Column Bento Capabilities Grid */}
        <section className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
          <div className="mb-8 max-w-2xl">
            <span className="clay-pill bg-white font-mono text-[11px] uppercase tracking-wider text-[#5B21B6]">
              Core Capabilities
            </span>
            <h2 className="mt-3 text-2xl font-extrabold text-[#111827] sm:text-3xl">
              Built for verifiable depth, not generic chat summaries
            </h2>
          </div>

          <div className="grid grid-cols-2 gap-4 sm:gap-5 lg:grid-cols-4">
            {CAPABILITIES.map((cap) => {
              const Icon = cap.icon
              return (
                <article
                  key={cap.title}
                  className={`${cap.clayClass} clay-interactive flex flex-col justify-between p-5 sm:p-6`}
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <div
                        className={`flex h-11 w-11 items-center justify-center rounded-2xl shadow-[inset_3px_3px_6px_rgba(255,255,255,0.55)] ${
                          cap.isDarkText
                            ? 'bg-white/65 text-[#111827]'
                            : 'bg-white/20 text-white'
                        }`}
                      >
                        <Icon className="h-5 w-5" />
                      </div>
                      <span
                        className={`rounded-full px-2.5 py-1 font-mono text-[10px] font-bold ${
                          cap.isDarkText
                            ? 'bg-white/65 text-[#111827]'
                            : 'bg-white/20 text-white'
                        }`}
                      >
                        {cap.metric}
                      </span>
                    </div>

                    <h3
                      className={`mt-4 text-base font-extrabold sm:text-lg ${
                        cap.isDarkText ? 'text-[#111827]' : 'text-white'
                      }`}
                    >
                      {cap.title}
                    </h3>
                    <p
                      className={`mt-2 text-xs leading-relaxed sm:text-sm ${
                        cap.isDarkText ? 'text-[#111827]/85' : 'text-white/95'
                      }`}
                    >
                      {cap.description}
                    </p>
                  </div>

                  <div className="mt-4">
                    <ClaySparkline
                      points={[...cap.sparkline]}
                      stroke={cap.isDarkText ? '#111827' : '#FFFFFF'}
                      glowColor={
                        cap.isDarkText
                          ? 'rgba(17, 24, 39, 0.25)'
                          : 'rgba(255, 255, 255, 0.5)'
                      }
                      height={30}
                    />
                    <span
                      className={`mt-2 inline-block font-mono text-[10px] font-bold uppercase tracking-wide ${
                        cap.isDarkText ? 'text-[#111827]/80' : 'text-white/90'
                      }`}
                    >
                      {cap.tag}
                    </span>
                  </div>
                </article>
              )
            })}
          </div>
        </section>

        {/* How It Works Section */}
        <section id="how-it-works" className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
          <div className="mb-8 max-w-2xl">
            <span className="clay-pill bg-white font-mono text-[11px] uppercase tracking-wider text-[#5B21B6]">
              Execution Pipeline
            </span>
            <h2 className="mt-3 text-2xl font-extrabold text-[#111827] sm:text-3xl">
              How a Synaphex investigation runs
            </h2>
            <p className="mt-2.5 text-sm leading-relaxed text-[#4B5563] sm:text-base">
              Every query progresses through a deterministic, observable four-stage
              research pipeline before producing a deliverable.
            </p>
          </div>

          <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-4">
            {WORKFLOW_STEPS.map((item) => {
              const Icon = item.icon
              return (
                <div key={item.step} className="clay-card clay-interactive p-6">
                  <div className="mb-4 flex items-center justify-between">
                    <span className="clay-pill bg-[#F3F0FF] font-mono text-xs text-[#5B21B6]">
                      STEP {item.step}
                    </span>
                    <div
                      className={`flex h-10 w-10 items-center justify-center rounded-2xl shadow-[inset_2px_2px_5px_rgba(255,255,255,0.6)] ${item.badgeBg}`}
                    >
                      <Icon className="h-5 w-5" />
                    </div>
                  </div>
                  <h3 className="text-base font-extrabold text-[#111827]">
                    {item.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-[#4B5563]">
                    {item.description}
                  </p>
                </div>
              )
            })}
          </div>
        </section>

        {/* Specialized Agent Roster */}
        <section id="agents" className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
          <div className="mb-8 max-w-2xl">
            <span className="clay-pill bg-white font-mono text-[11px] uppercase tracking-wider text-[#5B21B6]">
              Agent Roster
            </span>
            <h2 className="mt-3 text-2xl font-extrabold text-[#111827] sm:text-3xl">
              Specialized agent tracks with distinct guardrails
            </h2>
            <p className="mt-2.5 text-sm leading-relaxed text-[#4B5563] sm:text-base">
              Separation of planning, evidence gathering, claim verification, and
              critique prevents single-prompt drift and unsupported assertions.
            </p>
          </div>

          <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
            {SPECIALIZED_AGENTS.map((agent) => {
              const Icon = agent.icon
              return (
                <article key={agent.name} className="clay-card clay-interactive p-6">
                  <div className="mb-4 flex items-start justify-between gap-3">
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-[#F3F0FF] text-[#5B21B6] shadow-[inset_3px_3px_6px_rgba(255,255,255,0.9)]">
                      <Icon className="h-5 w-5" />
                    </div>
                    <span className="clay-pill bg-[#F8FAFC] font-mono text-[10px] text-[#4B5563]">
                      {agent.badge}
                    </span>
                  </div>
                  <h3 className="text-lg font-extrabold text-[#111827]">
                    {agent.name}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-[#4B5563]">
                    {agent.description}
                  </p>
                </article>
              )
            })}
          </div>
        </section>

        {/* Architecture Pillars */}
        <section id="architecture" className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
          <div className="clay-card p-7 sm:p-10">
            <div className="grid gap-8 lg:grid-cols-12 lg:items-center">
              <div className="lg:col-span-5">
                <span className="clay-pill bg-[#00E5FF]/25 font-mono text-[11px] uppercase tracking-wider text-[#111827]">
                  Open Architecture
                </span>
                <h2 className="mt-3 text-2xl font-extrabold text-[#111827] sm:text-3xl">
                  Transparent stack. Zero fabricated citations.
                </h2>
                <p className="mt-3 text-sm leading-relaxed text-[#4B5563] sm:text-base">
                  Synaphex runs on FastAPI, LangGraph, and PostgreSQL + pgvector
                  with strict user-level data isolation, bounded agent loops,
                  and full execution telemetry.
                </p>
                <div className="mt-6 flex flex-wrap gap-3">
                  <Link
                    to={isAuthenticated ? '/dashboard' : '/register'}
                    className="clay-button-primary"
                  >
                    {isAuthenticated ? 'Open Studio' : 'Create Workspace'}
                    <ArrowRight className="h-4 w-4" />
                  </Link>
                  {!isAuthenticated && (
                    <Link to="/login" className="clay-button-secondary">
                      Sign In
                    </Link>
                  )}
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2 lg:col-span-7">
                {ARCHITECTURE_PILLARS.map((pillar) => {
                  const Icon = pillar.icon
                  return (
                    <div
                      key={pillar.label}
                      className="rounded-3xl bg-[#F3F0FF]/80 p-5 shadow-[inset_4px_4px_8px_rgba(255,255,255,0.9),inset_-4px_-4px_8px_rgba(91,33,182,0.08)]"
                    >
                      <div className="flex items-center gap-2.5">
                        <Icon className="h-4 w-4 text-[#5B21B6]" />
                        <span className="font-mono text-[11px] font-bold uppercase tracking-wide text-[#5B21B6]">
                          {pillar.label}
                        </span>
                      </div>
                      <p className="mt-2 font-[var(--font-display)] text-base font-extrabold text-[#111827]">
                        {pillar.value}
                      </p>
                      <p className="mt-1 text-xs leading-relaxed text-[#4B5563]">
                        {pillar.detail}
                      </p>
                    </div>
                  )
                })}
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="border-t border-white/80 bg-white/55 backdrop-blur-sm">
        <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-6 px-4 py-10 sm:flex-row sm:items-center sm:px-6">
          <SynaphexLogo
            size="sm"
            showSubtitle
            subtitle="Autonomous Multi-Agent Research Intelligence Platform"
          />

          <div className="flex flex-wrap items-center gap-5 text-xs font-bold text-[#4B5563]">
            <a href="#how-it-works" className="hover:text-[#5B21B6]">
              How It Works
            </a>
            <a href="#agents" className="hover:text-[#5B21B6]">
              Agents
            </a>
            <a href="#architecture" className="hover:text-[#5B21B6]">
              Architecture
            </a>
            <Link to="/login" className="hover:text-[#5B21B6]">
              Sign In
            </Link>
            <Link to="/register" className="hover:text-[#5B21B6]">
              Register
            </Link>
          </div>
        </div>
      </footer>

      {/* Read-Only Sample Investigation Modal (P2-1) */}
      {sampleOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Sample Synaphex Investigation Report"
          onClick={() => setSampleOpen(false)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#111827]/45 p-4 backdrop-blur-xs"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="clay-card max-h-[85vh] w-full max-w-2xl overflow-y-auto p-6 sm:p-8"
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <span className="clay-pill bg-[#00E5FF]/35 font-mono text-[10px] uppercase text-[#111827]">
                  Sample Output · Publish (94.2 / 100)
                </span>
                <h2 className="mt-2.5 text-xl font-extrabold text-[#111827]">
                  Solid-State vs LFP EV Battery Economics (2025–2032)
                </h2>
              </div>
              <button
                type="button"
                aria-label="Close sample investigation preview"
                onClick={() => setSampleOpen(false)}
                className="clay-button-secondary !h-9 !w-9 shrink-0 !p-0"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-5 space-y-4">
              <div className="rounded-3xl bg-[#F3F0FF]/80 p-4 shadow-[inset_3px_3px_6px_rgba(91,33,182,0.06)]">
                <p className="font-mono text-[10px] font-bold uppercase text-[#5B21B6]">
                  Executive Summary
                </p>
                <p className="mt-1.5 text-xs leading-relaxed text-[#111827]">
                  LFP pack costs dropped below $80/kWh in 2025 while high-volume solid-state manufacturing targets 2027–2029 with an initial 25–40% pack premium offset by higher energy density [1][2].
                </p>
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <div className="clay-cyan p-4">
                  <p className="font-mono text-[10px] font-bold uppercase">Sources Verified</p>
                  <p className="mt-1 text-2xl font-extrabold">12</p>
                </div>
                <div className="clay-yellow p-4">
                  <p className="font-mono text-[10px] font-bold uppercase">Atomic Claims</p>
                  <p className="mt-1 text-2xl font-extrabold">18</p>
                </div>
                <div className="clay-lilac p-4">
                  <p className="font-mono text-[10px] font-bold uppercase">Contradictions</p>
                  <p className="mt-1 text-2xl font-extrabold">2 Noted</p>
                </div>
              </div>

              <div className="rounded-3xl bg-[#F8F7FF] p-4">
                <p className="font-mono text-[10px] font-bold uppercase text-[#4B5563]">
                  Verified Citations Sample
                </p>
                <ul className="mt-2 space-y-1.5 text-xs text-[#111827]">
                  <li>
                    <strong className="text-[#5B21B6]">[1]</strong> IEA Global EV Outlook — Battery Cost Benchmarks (96% credibility)
                  </li>
                  <li>
                    <strong className="text-[#5B21B6]">[2]</strong> Nature Energy — Solid-State Electrolyte Scalability Review (98% credibility)
                  </li>
                </ul>
              </div>
            </div>

            <div className="mt-6 flex flex-wrap justify-end gap-3">
              <button
                type="button"
                onClick={() => setSampleOpen(false)}
                className="clay-button-secondary text-xs"
              >
                Close Preview
              </button>
              <Link
                to={isAuthenticated ? '/workspace' : '/register'}
                className="clay-button-primary text-xs"
              >
                {isAuthenticated ? 'Run in Studio' : 'Create Free Workspace'}
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
