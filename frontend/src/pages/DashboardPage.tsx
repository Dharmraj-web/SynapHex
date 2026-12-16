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
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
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

function getStatusPillClasses(status: string): string {
  const normalized = status.toLowerCase()
  if (normalized === 'completed') {
    return 'border-[#0CA678]/25 bg-[#0CA678]/10 text-[#0CA678]'
  }
  if (normalized === 'failed') {
    return 'border-[#FA5252]/25 bg-[#FA5252]/10 text-[#FA5252]'
  }
  if (
    normalized === 'planning' ||
    normalized === 'researching' ||
    normalized === 'analyzing' ||
    normalized === 'reviewing'
  ) {
    return 'border-[#3B5BDB]/25 bg-[#3B5BDB]/10 text-[#3B5BDB]'
  }
  return 'border-[#F59F00]/30 bg-[#F59F00]/12 text-[#B45309]'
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
  const [isLoading, setIsLoading] = useState(true)
  const [backendDisconnected, setBackendDisconnected] = useState(false)

  useEffect(() => {
    let active = true

    async function loadDashboard() {
      setIsLoading(true)
      setBackendDisconnected(false)

      try {
        const data = await apiRequest<ProjectsApiResponse>('/api/v1/projects')
        if (!active) return

        const list = Array.isArray(data)
          ? data
          : (data.projects ?? data.items ?? [])

        const apiStats = !Array.isArray(data) ? data.stats : undefined
        const completedCount =
          apiStats?.completed_reports ??
          list.filter((p) => p.status.toLowerCase() === 'completed').length
        const verifiedCount =
          apiStats?.verified_claims ??
          list.reduce((sum, p) => sum + (p.verified_claims_count ?? 0), 0)

        setProjects(list)
        setStats({
          totalProjects: apiStats?.total_projects ?? list.length,
          completedReports: completedCount,
          savedDocuments: apiStats?.saved_documents ?? 0,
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

  const statTiles = [
    {
      label: 'Total Projects',
      value: stats.totalProjects,
      icon: FolderKanban,
      accentClass: 'bg-[#3B5BDB]/10 text-[#3B5BDB]',
    },
    {
      label: 'Completed Reports',
      value: stats.completedReports,
      icon: FileCheck2,
      accentClass: 'bg-[#0CA678]/10 text-[#0CA678]',
    },
    {
      label: 'Saved Documents',
      value: stats.savedDocuments,
      icon: FolderOpen,
      accentClass: 'bg-[#4C6EF5]/10 text-[#4C6EF5]',
    },
    {
      label: 'Verified Claims',
      value: stats.verifiedClaims,
      icon: ShieldCheck,
      accentClass: 'bg-[#0CA678]/10 text-[#0CA678]',
    },
  ] as const

  return (
    <div className="space-y-8">
      {/* Header Row */}
      <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#3B5BDB]">
            Overview
          </p>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-[#1A202C] sm:text-3xl">
            Welcome, {greetingName}
          </h1>
          <p className="mt-1 text-sm text-[#4A5568]">
            Manage autonomous investigations, evidence corpora, and verified reports.
          </p>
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
          className="glass-panel flex items-center gap-3 !rounded-2xl border border-[#3B5BDB]/20 px-4 py-3 text-xs text-[#4A5568] sm:text-sm"
        >
          <Info className="h-4 w-4 shrink-0 text-[#3B5BDB]" />
          <span>
            Backend API is currently unreachable. Showing empty workspace state.
          </span>
        </div>
      )}

      {/* Stats Row (4 Clay Cards) */}
      <section
        aria-label="Workspace statistics"
        className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4"
      >
        {statTiles.map((tile) => {
          const Icon = tile.icon
          return (
            <article key={tile.label} className="clay-card p-6">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wide text-[#4A5568]">
                  {tile.label}
                </span>
                <div
                  className={`flex h-9 w-9 items-center justify-center rounded-xl ${tile.accentClass}`}
                >
                  <Icon className="h-4 w-4" />
                </div>
              </div>
              <p className="mt-4 font-[var(--font-display)] text-3xl font-bold text-[#1A202C]">
                {tile.value}
              </p>
            </article>
          )
        })}
      </section>

      {/* Recent Research Projects Section */}
      <section className="clay-card p-6 sm:p-7">
        <div className="mb-5 flex items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold text-[#1A202C]">
              Recent Research Projects
            </h2>
            <p className="mt-0.5 text-xs text-[#4A5568]">
              Latest multi-agent investigations owned by your workspace.
            </p>
          </div>
          {projects.length > 0 && (
            <Link
              to="/history"
              className="text-xs font-semibold text-[#3B5BDB] hover:underline"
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
                className="h-16 animate-pulse rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC]"
              />
            ))}
          </div>
        ) : projects.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-[#CBD5E1] bg-[#F8FAFC]/80 px-6 py-12 text-center">
            <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-[#3B5BDB]/10 text-[#3B5BDB]">
              <CheckCircle2 className="h-5 w-5" />
            </div>
            <h3 className="text-base font-bold text-[#1A202C]">
              No research projects yet
            </h3>
            <p className="mx-auto mt-1.5 max-w-md text-xs leading-relaxed text-[#4A5568]">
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
          <div className="divide-y divide-[#E2E8F0]">
            {projects.map((project) => (
              <div
                key={project.id}
                className="flex flex-col items-start justify-between gap-3 py-4 first:pt-1 last:pb-1 sm:flex-row sm:items-center"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate font-[var(--font-display)] text-sm font-semibold text-[#1A202C]">
                    {project.title}
                  </p>
                  <div className="mt-1.5 flex flex-wrap items-center gap-2.5">
                    <span
                      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-medium capitalize ${getStatusPillClasses(project.status)}`}
                    >
                      {project.status}
                    </span>
                    <span className="font-mono text-xs text-[#4A5568]">
                      {formatDate(project.created_at)}
                    </span>
                  </div>
                </div>

                <Link
                  to={`/workspace?projectId=${encodeURIComponent(project.id)}`}
                  className="clay-button-secondary shrink-0 !py-2 !px-3.5 text-xs"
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
          className="glass-panel group flex items-center justify-between p-6 transition-transform hover:-translate-y-0.5"
        >
          <div className="flex items-start gap-4">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-[#3B5BDB]/10 text-[#3B5BDB]">
              <FolderOpen className="h-5 w-5" />
            </div>
            <div>
              <h3 className="text-base font-bold text-[#1A202C]">
                Document Library
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-[#4A5568]">
                Upload PDF, DOCX, and TXT references for hybrid pgvector RAG
                retrieval.
              </p>
            </div>
          </div>
          <ArrowRight className="h-4 w-4 shrink-0 text-[#4A5568] transition-transform group-hover:translate-x-1 group-hover:text-[#3B5BDB]" />
        </Link>

        <Link
          to="/history"
          className="glass-panel group flex items-center justify-between p-6 transition-transform hover:-translate-y-0.5"
        >
          <div className="flex items-start gap-4">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-[#0CA678]/10 text-[#0CA678]">
              <History className="h-5 w-5" />
            </div>
            <div>
              <h3 className="text-base font-bold text-[#1A202C]">
                Research History
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-[#4A5568]">
                Review past investigations, verified claim ledgers, and exported
                reports.
              </p>
            </div>
          </div>
          <ArrowRight className="h-4 w-4 shrink-0 text-[#4A5568] transition-transform group-hover:translate-x-1 group-hover:text-[#3B5BDB]" />
        </Link>
      </section>
    </div>
  )
}
