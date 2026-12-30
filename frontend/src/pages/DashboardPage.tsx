import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  CheckCircle2,
  FileCheck2,
  FolderKanban,
  FolderOpen,
  History,
  Info,
  Plus,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import {
  ClayProgressRing,
  ClayProgressStrip,
  ClaySparkline,
  ClayToggle,
} from '../components/ClayPrimitives'
import { UserAvatar } from '../components/UserAvatar'
import { useAuth } from '../context/auth-context'
import { apiRequest } from '../lib/api'

interface ResearchProject {
  id: string
  title: string
  query?: string
  status: string
  created_at: string
  completed_at?: string | null
  verified_claims_count?: number
}

interface DashboardStats {
  total_projects?: number
  completed_reports?: number
  saved_documents?: number
  verified_claims?: number
}

type ProjectsApiResponse =
  | ResearchProject[]
  | {
      projects?: ResearchProject[]
      items?: ResearchProject[]
      stats?: DashboardStats
    }

interface DocumentSummary {
  id: string
  processing_status: string
}

function getStatusPillClasses(status: string): string {
  const normalized = status.toLowerCase()
  if (normalized === 'completed') {
    return 'bg-[#00E5FF]/25 text-[#111827]'
  }
  if (normalized === 'failed') {
    return 'bg-[#FF2A85]/15 text-[#9D174D]'
  }
  if (normalized === 'cancelled') {
    return 'bg-[#E5E7EB] text-[#374151]'
  }
  if (
    normalized === 'planning' ||
    normalized === 'researching' ||
    normalized === 'analyzing' ||
    normalized === 'reviewing'
  ) {
    return 'bg-[#C4B5FD]/55 text-[#111827]'
  }
  return 'bg-[#FFD600]/45 text-[#111827]'
}

function formatDate(dateString: string): string {
  const parsed = new Date(dateString)
  if (Number.isNaN(parsed.getTime())) {
    return dateString
  }
  return parsed.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

export function DashboardPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const locationState = (location.state as { initialQuery?: string } | null) ?? null

  const [projects, setProjects] = useState<ResearchProject[]>([])
  const [stats, setStats] = useState({
    totalProjects: 0,
    completedReports: 0,
    savedDocuments: 0,
    verifiedClaims: 0,
  })
  const [autoGroundRag, setAutoGroundRag] = useState(true)
  const [isLoading, setIsLoading] = useState(true)
  const [backendDisconnected, setBackendDisconnected] = useState(false)

  useEffect(() => {
    let active = true

    async function loadDashboard() {
      setIsLoading(true)
      setBackendDisconnected(false)

      try {
        const [data, apiStatsResp, docsData] = await Promise.all([
          apiRequest<ProjectsApiResponse>('/api/v1/projects'),
          apiRequest<DashboardStats>('/api/v1/projects/stats').catch(() => null),
          apiRequest<DocumentSummary[] | { documents?: DocumentSummary[]; items?: DocumentSummary[] }>(
            '/api/v1/documents',
          ).catch(() => []),
        ])
        if (!active) return

        const list = Array.isArray(data)
          ? data
          : (data.projects ?? data.items ?? [])
        const docsList = Array.isArray(docsData)
          ? docsData
          : (docsData.documents ?? docsData.items ?? [])

        const embeddedStats = !Array.isArray(data) ? data.stats : undefined
        const resolvedStats = apiStatsResp ?? embeddedStats
        const completedCount =
          resolvedStats?.completed_reports ??
          list.filter((p) => p.status.toLowerCase() === 'completed').length
        const verifiedCount =
          resolvedStats?.verified_claims ??
          list.reduce((sum, p) => sum + (p.verified_claims_count ?? 0), 0)

        setProjects(list)
        setStats({
          totalProjects: resolvedStats?.total_projects ?? list.length,
          completedReports: completedCount,
          savedDocuments: resolvedStats?.saved_documents ?? docsList.length,
          verifiedClaims: verifiedCount,
        })
      } catch {
        if (!active) return
        setProjects([])
        setStats({
          totalProjects: 0,
          completedReports: 0,
          savedDocuments: 0,
          verifiedClaims: 0,
        })
        setBackendDisconnected(true)
      } finally {
        if (active) {
          setIsLoading(false)
        }
      }
    }

    void loadDashboard()

    return () => {
      active = false
    }
  }, [])

  const greetingName = user?.full_name?.trim() || user?.email || 'Researcher'
  const completionPct =
    stats.totalProjects > 0
      ? Math.round((stats.completedReports / stats.totalProjects) * 100)
      : 0

  const latestProject = projects[0] ?? null
  const latestProgress = latestProject
    ? latestProject.status.toLowerCase() === 'completed'
      ? 100
      : latestProject.status.toLowerCase() === 'reviewing'
        ? 85
        : latestProject.status.toLowerCase() === 'analyzing'
          ? 65
          : latestProject.status.toLowerCase() === 'researching'
            ? 42
            : 18
    : 0

  const statTiles = [
    {
      label: 'Total Projects',
      value: stats.totalProjects,
      icon: FolderKanban,
      cardClass: 'clay-magenta',
      isDarkText: false,
      pillText: 'Tracks',
      sparkline: [1, 2, 2, 3, Math.max(2, stats.totalProjects)],
    },
    {
      label: 'Completed Reports',
      value: stats.completedReports,
      icon: FileCheck2,
      cardClass: 'clay-cyan',
      isDarkText: true,
      pillText: `${completionPct}% Rate`,
      sparkline: [1, 1, 2, 3, Math.max(1, stats.completedReports)],
    },
    {
      label: 'Saved Documents',
      value: stats.savedDocuments,
      icon: FolderOpen,
      cardClass: 'clay-yellow',
      isDarkText: true,
      pillText: 'pgvector',
      sparkline: [1, 2, 3, 2, Math.max(1, stats.savedDocuments)],
    },
    {
      label: 'Verified Claims',
      value: stats.verifiedClaims,
      icon: ShieldCheck,
      cardClass: 'clay-lilac',
      isDarkText: true,
      pillText: 'Audited',
      sparkline: [2, 3, 5, 4, Math.max(2, stats.verifiedClaims)],
    },
  ] as const

  return (
    <div className="space-y-6">
      {/* Header Row */}
      <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
        <div className="flex items-center gap-3.5">
          <Link
            to="/profile"
            aria-label="View profile"
            className="clay-interactive shrink-0 rounded-full focus:outline-none"
          >
            <UserAvatar
              fullName={user?.full_name}
              email={user?.email}
              avatarUrl={user?.avatar_url}
              size="lg"
            />
          </Link>
          <div>
            <span className="clay-pill bg-white font-mono text-[11px] uppercase tracking-wider text-[#5B21B6]">
              Research Studio
            </span>
            <h1 className="mt-2 text-2xl font-extrabold tracking-tight text-[#111827] sm:text-3xl">
              Welcome, {greetingName}
            </h1>
            <p className="mt-1 text-sm text-[#4B5563]">
              Manage autonomous investigations, evidence corpora, and verified reports.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() =>
            navigate('/workspace', {
              state: locationState?.initialQuery
                ? { initialQuery: locationState.initialQuery }
                : undefined,
            })
          }
          className="clay-button-primary shrink-0"
        >
          <Plus className="h-4 w-4" />
          Create New Research
        </button>
      </div>

      {/* Non-intrusive Backend Info Banner */}
      {backendDisconnected && (
        <div
          role="status"
          className="clay-card flex items-center gap-3 px-5 py-3.5 text-xs font-semibold text-[#4B5563] sm:text-sm"
        >
          <Info className="h-4 w-4 shrink-0 text-[#5B21B6]" />
          <span>
            Backend API is currently unreachable. Showing empty workspace state.
          </span>
        </div>
      )}

      {/* Hero Summary Clay Card (Ultraviolet -> Electric Cyan) */}
      <section aria-label="Primary research intelligence summary" className="clay-hero p-6 sm:p-8">
        <div className="grid items-center gap-6 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="clay-pill bg-white/20 text-xs text-white">
                <Sparkles className="h-3.5 w-3.5" />
                Workspace Intelligence
              </span>
              <span className="rounded-full bg-[#00E5FF] px-3 py-1 font-mono text-[11px] font-extrabold text-[#111827] shadow-sm">
                +{stats.completedReports} Completed
              </span>
            </div>

            <div className="mt-4 flex items-baseline gap-3">
              <p className="font-[var(--font-display)] text-4xl font-extrabold tracking-tight text-white sm:text-5xl">
                {stats.totalProjects}
              </p>
              <span className="text-sm font-semibold text-white/85">
                Active &amp; Archived Investigations
              </span>
            </div>

            <p className="mt-2 max-w-md text-xs leading-relaxed text-white/85 sm:text-sm">
              Multi-agent orchestration across Web, Academic, News, and your{' '}
              <strong className="text-white">{stats.savedDocuments}</strong>{' '}
              private RAG documents.
            </p>
          </div>

          <div className="lg:col-span-4">
            <div className="rounded-3xl bg-white/12 p-4 backdrop-blur-xs shadow-[inset_3px_3px_8px_rgba(255,255,255,0.2)]">
              <div className="mb-1 flex items-center justify-between font-mono text-[10px] font-bold uppercase text-white/80">
                <span>Report Velocity</span>
                <span>{completionPct}% Complete</span>
              </div>
              <ClaySparkline
                points={[2, 4, 3, 6, 5, Math.max(4, stats.totalProjects + 2)]}
                stroke="#FFFFFF"
                glowColor="rgba(0, 229, 255, 0.75)"
                height={58}
              />
            </div>
          </div>

          <div className="flex items-center justify-between gap-4 lg:col-span-3 lg:justify-end">
            <div className="lg:hidden">
              <p className="font-mono text-[10px] font-bold uppercase text-white/80">
                Completion Rate
              </p>
              <p className="text-lg font-extrabold text-white">
                {stats.completedReports}/{stats.totalProjects} Done
              </p>
            </div>
            <ClayProgressRing
              percent={completionPct}
              size={104}
              strokeWidth={11}
              label={`${completionPct}%`}
              sublabel="READY"
            />
          </div>
        </div>
      </section>

      {/* Modular 4-Column Bento Grid (2-col mobile, 4-col desktop) */}
      <section
        aria-label="Workspace statistics"
        className="grid grid-cols-2 gap-4 sm:gap-5 lg:grid-cols-4"
      >
        {statTiles.map((tile) => {
          const Icon = tile.icon
          return (
            <article
              key={tile.label}
              className={`${tile.cardClass} clay-interactive flex flex-col justify-between p-5 sm:p-6`}
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div
                    className={`flex h-10 w-10 items-center justify-center rounded-2xl shadow-[inset_3px_3px_6px_rgba(255,255,255,0.55)] ${
                      tile.isDarkText
                        ? 'bg-white/65 text-[#111827]'
                        : 'bg-white/20 text-white'
                    }`}
                  >
                    <Icon className="h-5 w-5" />
                  </div>
                  <span
                    className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                      tile.isDarkText
                        ? 'bg-white/65 text-[#111827]'
                        : 'bg-white/20 text-white'
                    }`}
                  >
                    {tile.pillText}
                  </span>
                </div>

                <p
                  className={`mt-4 text-xs font-bold uppercase tracking-wide ${
                    tile.isDarkText ? 'text-[#111827]/80' : 'text-white/90'
                  }`}
                >
                  {tile.label}
                </p>
                <p
                  className={`mt-1 font-[var(--font-display)] text-3xl font-extrabold sm:text-4xl ${
                    tile.isDarkText ? 'text-[#111827]' : 'text-white'
                  }`}
                >
                  {tile.value}
                </p>
              </div>

              <div className="mt-3">
                <ClaySparkline
                  points={[...tile.sparkline]}
                  stroke={tile.isDarkText ? '#111827' : '#FFFFFF'}
                  glowColor={
                    tile.isDarkText
                      ? 'rgba(17, 24, 39, 0.25)'
                      : 'rgba(255, 255, 255, 0.55)'
                  }
                  height={28}
                />
              </div>
            </article>
          )
        })}
      </section>

      {/* Progress / Activity Strip + Tactile RAG Preference Card */}
      <div className="grid gap-5 lg:grid-cols-12">
        <div className="lg:col-span-8">
          <ClayProgressStrip
            title={
              latestProject
                ? `Latest Run: ${latestProject.title}`
                : 'Pipeline Ready for Next Investigation'
            }
            subtitle={
              latestProject
                ? `Created ${formatDate(latestProject.created_at)} · Click Open below to inspect telemetry or report`
                : 'Configure a quick, standard, or deep research investigation in Studio.'
            }
            percent={latestProgress}
            badgeText={
              latestProject ? latestProject.status.toUpperCase() : 'IDLE'
            }
          />
        </div>

        <div className="clay-card flex items-center justify-between gap-4 p-5 sm:p-6 lg:col-span-4">
          <div className="min-w-0">
            <p className="text-sm font-extrabold text-[#111827]">
              Hybrid RAG Grounding
            </p>
            <p className="mt-0.5 text-xs text-[#4B5563]">
              Include private pgvector docs in new runs
            </p>
          </div>
          <ClayToggle
            checked={autoGroundRag}
            onChange={() => setAutoGroundRag((prev) => !prev)}
            ariaLabel="Toggle hybrid RAG grounding default"
          />
        </div>
      </div>

      {/* Recent Research Projects Section */}
      <section className="clay-card p-6 sm:p-7">
        <div className="mb-5 flex items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-extrabold text-[#111827]">
              Recent Research Projects
            </h2>
            <p className="mt-0.5 text-xs text-[#4B5563]">
              Latest multi-agent investigations owned by your workspace.
            </p>
          </div>
          {projects.length > 0 && (
            <Link
              to="/history"
              className="clay-pill bg-[#EDE9FE] text-xs text-[#5B21B6] hover:bg-[#DDD6FE]"
            >
              View all
            </Link>
          )}
        </div>

        {isLoading ? (
          <div className="space-y-3 py-4" aria-label="Loading research projects">
            {[1, 2, 3].map((row) => (
              <div
                key={row}
                className="h-16 animate-pulse rounded-3xl bg-[#F3F0FF]"
              />
            ))}
          </div>
        ) : projects.length === 0 ? (
          <div className="rounded-3xl bg-[#F3F0FF]/70 px-6 py-12 text-center shadow-[inset_4px_4px_10px_rgba(91,33,182,0.06),inset_-4px_-4px_10px_rgba(255,255,255,0.9)]">
            <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-white text-[#5B21B6] shadow-sm">
              <CheckCircle2 className="h-6 w-6" />
            </div>
            <h3 className="text-base font-extrabold text-[#111827]">
              No research projects yet
            </h3>
            <p className="mx-auto mt-1.5 max-w-md text-xs leading-relaxed text-[#4B5563]">
              Launch your first multi-agent investigation to gather web sources,
              query uploaded documents, and generate a cited report.
            </p>
            <div className="mt-5">
              <Link
                to="/workspace"
                state={
                  locationState?.initialQuery
                    ? { initialQuery: locationState.initialQuery }
                    : undefined
                }
                className="clay-button-primary"
              >
                Start Your First Research
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            {projects.map((project) => (
              <div
                key={project.id}
                className="clay-interactive flex flex-col items-start justify-between gap-3 rounded-3xl bg-[#F8F7FF] p-4 shadow-[inset_3px_3px_7px_rgba(255,255,255,0.95),inset_-3px_-3px_8px_rgba(91,33,182,0.06)] sm:flex-row sm:items-center"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate font-[var(--font-display)] text-sm font-bold text-[#111827]">
                    {project.title}
                  </p>
                  <div className="mt-1.5 flex flex-wrap items-center gap-2.5">
                    <span
                      className={`clay-pill font-mono text-[11px] capitalize ${getStatusPillClasses(project.status)}`}
                    >
                      {project.status}
                    </span>
                    <span className="font-mono text-xs text-[#4B5563]">
                      {formatDate(project.created_at)}
                    </span>
                  </div>
                </div>

                <Link
                  to={`/workspace?projectId=${encodeURIComponent(project.id)}`}
                  className="clay-button-secondary shrink-0 !py-2 !px-4 text-xs"
                >
                  Open
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Quick Access Row */}
      <section
        aria-label="Quick access"
        className="grid gap-5 md:grid-cols-2"
      >
        <Link
          to="/documents"
          className="clay-card clay-interactive group flex items-center justify-between p-6"
        >
          <div className="flex items-start gap-4">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-[#FFD600] text-[#111827] shadow-[inset_3px_3px_6px_rgba(255,255,255,0.65)]">
              <FolderOpen className="h-5 w-5" />
            </div>
            <div>
              <h3 className="text-base font-extrabold text-[#111827]">
                Document Library
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-[#4B5563]">
                Upload PDF, DOCX, and TXT references for hybrid pgvector RAG
                retrieval.
              </p>
            </div>
          </div>
          <ArrowRight className="h-4 w-4 shrink-0 text-[#4B5563] transition-transform group-hover:translate-x-1 group-hover:text-[#5B21B6]" />
        </Link>

        <Link
          to="/history"
          className="clay-card clay-interactive group flex items-center justify-between p-6"
        >
          <div className="flex items-start gap-4">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-[#00E5FF] text-[#111827] shadow-[inset_3px_3px_6px_rgba(255,255,255,0.65)]">
              <History className="h-5 w-5" />
            </div>
            <div>
              <h3 className="text-base font-extrabold text-[#111827]">
                Research History
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-[#4B5563]">
                Review past investigations, verified claim ledgers, and exported
                reports.
              </p>
            </div>
          </div>
          <ArrowRight className="h-4 w-4 shrink-0 text-[#4B5563] transition-transform group-hover:translate-x-1 group-hover:text-[#5B21B6]" />
        </Link>
      </section>
    </div>
  )
}
