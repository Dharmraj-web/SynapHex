import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  Activity,
  ArrowRight,
  BarChart3,
  Bot,
  Compass,
  Database,
  FileDown,
  FileText,
  GitBranch,
  Layers,
  Microscope,
  Network,
  SearchCheck,
  ShieldCheck,
  Sparkles,
  Waypoints,
} from 'lucide-react'
import { Navbar } from '../components/Navbar'

const SAMPLE_TOPICS = [
  'Future of Artificial Intelligence in India by 2030: compute, talent, and policy',
  'Comparative economics of Solid-State vs LFP EV batteries (2025–2032)',
  'Enterprise RAG architectures: hybrid pgvector + BM25 accuracy benchmarks',
] as const

const CAPABILITIES = [
  {
    icon: Network,
    title: 'Multi-Agent Collaboration',
    description:
      'A structured LangGraph orchestrator decomposes broad research questions into parallel investigation tracks across domain-specific workers.',
    tag: 'LangGraph StateGraph',
  },
  {
    icon: ShieldCheck,
    title: 'Evidence-Grounded Citations',
    description:
      'Every claim is cross-checked against retrieved web sources and indexed documents with explicit confidence scoring and contradiction notes.',
    tag: 'Zero Hallucinated URLs',
  },
  {
    icon: Database,
    title: 'Hybrid Document RAG (pgvector)',
    description:
      'Upload PDFs, DOCX, or TXT files and combine 768-dim cosine semantic search with PostgreSQL TSVECTOR lexical matching.',
    tag: 'PostgreSQL + pgvector',
  },
  {
    icon: FileDown,
    title: 'Exportable PDF Reports',
    description:
      'Synthesizes verified findings into structured Markdown sections, inline bibliography references, and print-ready PDF deliverables.',
    tag: 'Versioned Deliverables',
  },
] as const

const WORKFLOW_STEPS = [
  {
    step: '01',
    title: 'Plan & Decompose',
    description:
      'The Planner dissects your prompt into scoped sub-tasks, search queries, and document retrieval priorities.',
    icon: Compass,
  },
  {
    step: '02',
    title: 'Parallel Evidence Gathering',
    description:
      'Worker agents collect deduplicated web sources and query your private pgvector knowledge chunks simultaneously.',
    icon: Layers,
  },
  {
    step: '03',
    title: 'Fact-Check & Critical Review',
    description:
      'Extracted claims are verified against raw evidence, with a bounded critic loop flagging gaps or contradictions.',
    icon: SearchCheck,
  },
  {
    step: '04',
    title: 'Cited Report & PDF Export',
    description:
      'The Writer compiles an executive summary, structured analysis, verified citations, and an exportable PDF artifact.',
    icon: FileText,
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
    badge: 'Market · Tech · Policy · Scientific',
    description:
      'Domain-focused investigators gather and normalize evidence across market, technical, policy, industry, and scientific tracks.',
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
    name: 'Fact Checker Agent',
    badge: 'Verification',
    description:
      'Audits atomic claims against source passages, classifying each as supported, partially supported, unsupported, or contradicted.',
  },
  {
    icon: GitBranch,
    name: 'Critical Reviewer Agent',
    badge: 'Bounded Review Loop',
    description:
      'Evaluates coverage, logical coherence, and citation completeness—triggering targeted follow-up passes within strict iteration bounds.',
  },
  {
    icon: FileText,
    name: 'Report Writer Agent',
    badge: 'Deliverable Generation',
    description:
      'Authors polished Markdown reports with executive summaries, structured sections, and traceable inline citations ready for PDF export.',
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
  const navigate = useNavigate()

  const handleSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    navigate('/login', {
      state: { initialQuery: query.trim() },
    })
  }

  return (
    <div className="min-h-screen text-[#1A202C]">
      <Navbar />

      <main>
        {/* Hero Section */}
        <section className="mx-auto max-w-6xl px-6 pt-16 pb-20 sm:pt-24 sm:pb-24">
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45, ease: 'easeOut' }}
            className="mx-auto max-w-3xl text-center"
          >
            <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-[#3B5BDB]/20 bg-white/85 px-4 py-1.5 font-mono text-xs font-medium text-[#3B5BDB] shadow-sm">
              <Sparkles className="h-3.5 w-3.5" />
              Autonomous Multi-Agent Research Intelligence
            </div>

            <h1 className="text-4xl font-extrabold leading-[1.12] tracking-tight text-[#1A202C] sm:text-5xl lg:text-[3.35rem]">
              Research like a full analyst team—verified, cited, and autonomous.
            </h1>

            <p className="mx-auto mt-5 max-w-2xl text-base leading-relaxed text-[#4A5568] sm:text-lg">
              Synaphex plans multi-track investigations, retrieves live web and
              private document evidence, fact-checks every claim, and compiles
              citation-backed PDF reports.
            </p>
          </motion.div>

          {/* Interactive Research Input inside Glass Panel */}
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, delay: 0.08, ease: 'easeOut' }}
            className="mx-auto mt-10 max-w-3xl"
          >
            <form onSubmit={handleSubmit} className="glass-panel p-4 sm:p-6">
              <label
                htmlFor="research-query-input"
                className="mb-2.5 flex items-center justify-between text-xs font-medium text-[#4A5568]"
              >
                <span className="font-mono uppercase tracking-wider text-[#3B5BDB]">
                  Research Prompt
                </span>
                <span className="hidden font-mono sm:inline">
                  Sign in required to run live agents
                </span>
              </label>

              <textarea
                id="research-query-input"
                rows={3}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Analyse the future of Artificial Intelligence in India by 2030..."
                className="w-full resize-none rounded-2xl border border-[#E2E8F0] bg-white/90 px-4 py-3.5 text-sm leading-relaxed text-[#1A202C] placeholder:text-[#94A3B8] focus:border-[#4C6EF5] focus:ring-4 focus:ring-[#4C6EF5]/10 focus:outline-none sm:text-base"
              />

              {/* Sample Topic Chips */}
              <div className="mt-4 flex flex-wrap items-center gap-2">
                <span className="mr-1 font-mono text-[11px] font-medium text-[#4A5568]">
                  Examples:
                </span>
                {SAMPLE_TOPICS.map((topic) => (
                  <button
                    key={topic}
                    type="button"
                    onClick={() => setQuery(topic)}
                    className="rounded-full border border-[#CBD5E1]/80 bg-white/85 px-3 py-1.5 text-left text-xs font-medium text-[#4A5568] transition-all hover:border-[#3B5BDB]/40 hover:bg-white hover:text-[#3B5BDB]"
                  >
                    {topic.length > 52 ? `${topic.slice(0, 52)}…` : topic}
                  </button>
                ))}
              </div>

              <div className="mt-5 flex flex-col items-stretch justify-between gap-3 border-t border-white/80 pt-4 sm:flex-row sm:items-center">
                <p className="text-xs text-[#4A5568]">
                  Supports web synthesis + uploaded PDF, DOCX, and TXT corpora.
                </p>
                <button type="submit" className="clay-button-primary shrink-0">
                  Start Investigation
                  <ArrowRight className="h-4 w-4" />
                </button>
              </div>
            </form>
          </motion.div>
        </section>

        {/* Core Capabilities Section */}
        <section className="mx-auto max-w-6xl px-6 py-14">
          <div className="mb-10 max-w-2xl">
            <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#3B5BDB]">
              Core Capabilities
            </p>
            <h2 className="mt-2 text-2xl font-bold text-[#1A202C] sm:text-3xl">
              Built for verifiable depth, not generic chat summaries
            </h2>
          </div>

          <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
            {CAPABILITIES.map((cap) => {
              const Icon = cap.icon
              return (
                <article
                  key={cap.title}
                  className="clay-card flex flex-col justify-between p-6"
                >
                  <div>
                    <div className="mb-4 flex h-11 w-11 items-center justify-center rounded-2xl bg-[#3B5BDB]/10 text-[#3B5BDB]">
                      <Icon className="h-5 w-5" />
                    </div>
                    <h3 className="text-lg font-bold text-[#1A202C]">
                      {cap.title}
                    </h3>
                    <p className="mt-2.5 text-sm leading-relaxed text-[#4A5568]">
                      {cap.description}
                    </p>
                  </div>

                  <div className="mt-5 border-t border-[#E2E8F0]/80 pt-3">
                    <span className="font-mono text-[11px] font-medium text-[#0CA678]">
                      {cap.tag}
                    </span>
                  </div>
                </article>
              )
            })}
          </div>
        </section>

        {/* How It Works Section */}
        <section id="how-it-works" className="mx-auto max-w-6xl px-6 py-16">
          <div className="mb-10 max-w-2xl">
            <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#3B5BDB]">
              Execution Pipeline
            </p>
            <h2 className="mt-2 text-2xl font-bold text-[#1A202C] sm:text-3xl">
              How a Synaphex investigation runs
            </h2>
            <p className="mt-2.5 text-sm leading-relaxed text-[#4A5568] sm:text-base">
              Every query progresses through a deterministic, observable four-stage
              research pipeline before producing a deliverable.
            </p>
          </div>

          <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-4">
            {WORKFLOW_STEPS.map((item) => {
              const Icon = item.icon
              return (
                <div key={item.step} className="glass-panel relative p-6">
                  <div className="mb-4 flex items-center justify-between">
                    <span className="font-mono text-xs font-semibold text-[#3B5BDB]">
                      STEP {item.step}
                    </span>
                    <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-white/90 text-[#3B5BDB] shadow-sm">
                      <Icon className="h-4 w-4" />
                    </div>
                  </div>
                  <h3 className="text-base font-bold text-[#1A202C]">
                    {item.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-[#4A5568]">
                    {item.description}
                  </p>
                </div>
              )
            })}
          </div>
        </section>

        {/* 6 Specialized Agents Section */}
        <section id="agents" className="mx-auto max-w-6xl px-6 py-16">
          <div className="mb-10 max-w-2xl">
            <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#3B5BDB]">
              Agent Roster
            </p>
            <h2 className="mt-2 text-2xl font-bold text-[#1A202C] sm:text-3xl">
              Six specialized agents with distinct responsibilities
            </h2>
            <p className="mt-2.5 text-sm leading-relaxed text-[#4A5568] sm:text-base">
              Separation of planning, evidence gathering, claim verification, and
              critique prevents single-prompt drift and unsupported assertions.
            </p>
          </div>

          <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
            {SPECIALIZED_AGENTS.map((agent) => {
              const Icon = agent.icon
              return (
                <article key={agent.name} className="clay-card p-6">
                  <div className="mb-4 flex items-start justify-between gap-3">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-[#3B5BDB]/10 text-[#3B5BDB]">
                      <Icon className="h-5 w-5" />
                    </div>
                    <span className="rounded-full border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1 font-mono text-[11px] font-medium text-[#4A5568]">
                      {agent.badge}
                    </span>
                  </div>
                  <h3 className="text-lg font-bold text-[#1A202C]">
                    {agent.name}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-[#4A5568]">
                    {agent.description}
                  </p>
                </article>
              )
            })}
          </div>
        </section>

        {/* Open Architecture & Usage Section */}
        <section id="architecture" className="mx-auto max-w-6xl px-6 py-16">
          <div className="glass-panel p-8 sm:p-10">
            <div className="grid gap-8 lg:grid-cols-12 lg:items-center">
              <div className="lg:col-span-5">
                <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#0CA678]">
                  Open Architecture
                </p>
                <h2 className="mt-2 text-2xl font-bold text-[#1A202C] sm:text-3xl">
                  Transparent stack. Zero fabricated citations.
                </h2>
                <p className="mt-3 text-sm leading-relaxed text-[#4A5568] sm:text-base">
                  Synaphex is engineered on open-source infrastructure and
                  free-tier-friendly components—with strict user-level data
                  isolation, bounded agent loops, and full execution telemetry.
                </p>
                <div className="mt-6 flex flex-wrap gap-3">
                  <Link to="/register" className="clay-button-primary">
                    Create Workspace
                    <ArrowRight className="h-4 w-4" />
                  </Link>
                  <Link to="/login" className="clay-button-secondary">
                    Sign In
                  </Link>
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2 lg:col-span-7">
                {ARCHITECTURE_PILLARS.map((pillar) => {
                  const Icon = pillar.icon
                  return (
                    <div
                      key={pillar.label}
                      className="rounded-2xl border border-white/90 bg-white/80 p-5 shadow-sm"
                    >
                      <div className="flex items-center gap-2.5">
                        <Icon className="h-4 w-4 text-[#3B5BDB]" />
                        <span className="font-mono text-[11px] font-medium uppercase tracking-wide text-[#4A5568]">
                          {pillar.label}
                        </span>
                      </div>
                      <p className="mt-2 font-[var(--font-display)] text-base font-bold text-[#1A202C]">
                        {pillar.value}
                      </p>
                      <p className="mt-1 text-xs leading-relaxed text-[#4A5568]">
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

      {/* Minimal Footer */}
      <footer className="border-t border-[#E2E8F0]/80 bg-white/40 backdrop-blur-sm">
        <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-6 px-6 py-10 sm:flex-row sm:items-center">
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#3B5BDB] text-white">
              <Waypoints className="h-4 w-4" />
            </div>
            <div>
              <p className="font-[var(--font-display)] text-sm font-bold text-[#1A202C]">
                Synaphex
              </p>
              <p className="text-xs text-[#4A5568]">
                Autonomous Multi-Agent Research Intelligence Platform — Open-Architecture Engineering Build
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-5 text-xs font-medium text-[#4A5568]">
            <a href="#how-it-works" className="hover:text-[#3B5BDB]">
              How It Works
            </a>
            <a href="#agents" className="hover:text-[#3B5BDB]">
              Agents
            </a>
            <a href="#architecture" className="hover:text-[#3B5BDB]">
              Architecture
            </a>
            <Link to="/login" className="hover:text-[#3B5BDB]">
              Sign In
            </Link>
            <Link to="/register" className="hover:text-[#3B5BDB]">
              Register
            </Link>
          </div>
        </div>
      </footer>
    </div>
  )
}
