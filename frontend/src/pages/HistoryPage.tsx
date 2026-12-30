import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  ArrowRight,
  FileText,
  History,
  Info,
  Loader2,
  Plus,
  Search,
  Trash2,
} from 'lucide-react'
import { apiRequest } from '../lib/api'
import type { ResearchStatus } from '../types/research'

interface ProjectHistoryItem {
  id: string
  title: string
  query: string
  status: ResearchStatus | string
  created_at: string
  completed_at?: string | null
}

type ProjectsApiResponse =
  | ProjectHistoryItem[]
  | {
      projects?: ProjectHistoryItem[]
      items?: ProjectHistoryItem[]
    }

type StatusFilter = 'All' | 'Completed' | 'In Progress' | 'Cancelled' | 'Failed'

const STATUS_FILTERS: StatusFilter[] = [
  'All',
  'Completed',
  'In Progress',
  'Cancelled',
  'Failed',
]

function isInProgressStatus(status: string): boolean {
  const normalized = status.toLowerCase()
  return (
    normalized === 'pending' ||
    normalized === 'planning' ||
    normalized === 'researching' ||
    normalized === 'analyzing' ||
    normalized === 'reviewing' ||
    normalized === 'in_progress'
  )
}

function getStatusPillClasses(status: string): string {
  const normalized = status.toLowerCase()
  if (normalized === 'completed') {
    return 'bg-[#00E5FF]/35 text-[#111827]'
  }
  if (normalized === 'failed') {
    return 'bg-[#FF2A85] text-white'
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
    return 'bg-[#C4B5FD] text-[#111827]'
  }
  return 'bg-[#FFD600]/45 text-[#111827]'
}

export function HistoryPage() {
  const [projects, setProjects] = useState<ProjectHistoryItem[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('All')
  const [isLoading, setIsLoading] = useState(true)
  const [backendDisconnected, setBackendDisconnected] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    async function load() {
      setIsLoading(true)
      setBackendDisconnected(false)
      try {
        const data = await apiRequest<ProjectsApiResponse>('/api/v1/projects')
        if (!active) return
        const list = Array.isArray(data)
          ? data
          : (data.projects ?? data.items ?? [])
        setProjects(list)
      } catch {
        if (!active) return
        setProjects([])
        setBackendDisconnected(true)
      } finally {
        if (active) setIsLoading(false)
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [])

  const handleDeleteProject = async (projectId: string) => {
    setActionError(null)
    setDeletingId(projectId)
    try {
      await apiRequest<void>(
        `/api/v1/projects/${encodeURIComponent(projectId)}`,
        { method: 'DELETE' },
      )
      setProjects((prev) => prev.filter((p) => p.id !== projectId))
    } catch (err) {
      setActionError(
        err instanceof Error
          ? err.message
          : 'Failed to delete project from backend.',
      )
    } finally {
      setDeletingId(null)
    }
  }

  const filteredProjects = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    return projects.filter((project) => {
      const matchesSearch =
        !q ||
        project.title.toLowerCase().includes(q) ||
        project.query.toLowerCase().includes(q)

      if (!matchesSearch) return false

      const status = project.status.toLowerCase()
      if (statusFilter === 'Completed') return status === 'completed'
      if (statusFilter === 'Failed') return status === 'failed'
      if (statusFilter === 'Cancelled') return status === 'cancelled'
      if (statusFilter === 'In Progress') return isInProgressStatus(status)
      return true
    })
  }, [projects, searchQuery, statusFilter])

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <span className="clay-pill bg-white font-mono text-[11px] uppercase tracking-wider text-[#5B21B6]">
            Archive
          </span>
          <h1 className="mt-2.5 text-2xl font-extrabold tracking-tight text-[#111827] sm:text-3xl">
            Research History
          </h1>
          <p className="mt-1 text-sm text-[#4B5563]">
            Browse past investigations, open live workspaces, or review verified
            reports.
          </p>
        </div>

        <Link to="/workspace" className="clay-button-primary shrink-0">
          <Plus className="h-4 w-4" />
          Start New Research
        </Link>
      </div>

      {backendDisconnected && (
        <div
          role="status"
          className="clay-card flex items-center gap-3 px-5 py-3.5 text-xs font-semibold text-[#4B5563] sm:text-sm"
        >
          <Info className="h-4 w-4 shrink-0 text-[#5B21B6]" />
          <span>
            Backend API is currently unreachable. Showing empty research history.
          </span>
        </div>
      )}

      {/* Search & Filter Strip */}
      <section className="clay-card flex flex-col gap-4 p-4 sm:p-5 md:flex-row md:items-center md:justify-between">
        <div className="relative w-full md:max-w-sm">
          <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-[#9CA3AF]" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Filter by title or query..."
            aria-label="Filter research history by title or query"
            className="clay-input py-2.5 pr-3 pl-9 text-xs placeholder:text-[#9CA3AF]"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {STATUS_FILTERS.map((filter) => {
            const active = statusFilter === filter
            return (
              <button
                key={filter}
                type="button"
                onClick={() => setStatusFilter(filter)}
                className={`clay-interactive rounded-full px-4 py-1.5 text-xs font-bold cursor-pointer ${
                  active
                    ? 'bg-[#5B21B6] text-white shadow-[0_8px_18px_-6px_rgba(91,33,182,0.45)]'
                    : 'bg-[#F3F0FF] text-[#4B5563] hover:text-[#111827]'
                }`}
              >
                {filter}
              </button>
            )
          })}
        </div>
      </section>

      {actionError && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-2xl bg-[#FF2A85]/12 px-4 py-3 text-xs font-semibold text-[#9D174D]"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#D91468]" />
          <span>{actionError}</span>
        </div>
      )}

      {/* History List */}
      {isLoading ? (
        <div className="clay-card flex items-center justify-center gap-2.5 p-12 text-sm font-semibold text-[#4B5563]">
          <Loader2 className="h-4 w-4 animate-spin text-[#5B21B6]" />
          <span>Loading research history...</span>
        </div>
      ) : filteredProjects.length === 0 ? (
        <div className="clay-card p-10 text-center">
          <div className="mx-auto mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-[#C4B5FD] text-[#111827] shadow-sm">
            <History className="h-6 w-6" />
          </div>
          <h2 className="text-lg font-extrabold text-[#111827]">
            {projects.length === 0
              ? 'No research history yet'
              : 'No matching investigations'}
          </h2>
          <p className="mx-auto mt-1.5 max-w-md text-xs leading-relaxed text-[#4B5563]">
            {projects.length === 0
              ? 'Launch an autonomous investigation to build your verified research archive.'
              : 'Adjust your search terms or status filter to view other projects.'}
          </p>
          <div className="mt-6">
            <Link to="/workspace" className="clay-button-primary">
              Start New Research
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          {filteredProjects.map((project) => {
            const isCompleted = project.status.toLowerCase() === 'completed'
            const showDistinctQuery =
              project.query.trim() !== project.title.trim()
            return (
              <article
                key={project.id}
                className="clay-card clay-interactive flex flex-col justify-between gap-4 p-6 lg:flex-row lg:items-center"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span
                      className={`clay-pill !py-0.5 !px-3 font-mono text-[11px] capitalize ${getStatusPillClasses(project.status)}`}
                    >
                      {project.status}
                    </span>
                    <span className="font-mono text-xs font-semibold text-[#4B5563]">
                      {new Date(project.created_at).toLocaleDateString()}
                    </span>
                  </div>

                  <h2 className="mt-2.5 truncate text-base font-extrabold text-[#111827]">
                    {project.title}
                  </h2>
                  {showDistinctQuery && (
                    <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-[#4B5563]">
                      {project.query}
                    </p>
                  )}
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2.5">
                  {isCompleted && (
                    <Link
                      to={`/reports/${encodeURIComponent(project.id)}`}
                      className="clay-button-primary !py-2 !px-4 text-xs"
                    >
                      <FileText className="h-3.5 w-3.5" />
                      View Report
                    </Link>
                  )}

                  <Link
                    to={`/workspace?projectId=${encodeURIComponent(project.id)}`}
                    className="clay-button-secondary !py-2 !px-4 text-xs"
                  >
                    Open Workspace
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>

                  <button
                    type="button"
                    disabled={deletingId === project.id}
                    onClick={() => void handleDeleteProject(project.id)}
                    aria-label={`Delete ${project.title}`}
                    className="clay-interactive inline-flex h-9 w-9 items-center justify-center rounded-full bg-white text-[#D91468] shadow-[0_6px_14px_-4px_rgba(255,42,133,0.22),inset_2px_2px_4px_rgba(255,255,255,0.9)] hover:bg-[#FF2A85] hover:text-white disabled:opacity-50 cursor-pointer"
                  >
                    {deletingId === project.id ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Trash2 className="h-3.5 w-3.5" />
                    )}
                  </button>
                </div>
              </article>
            )
          })}
        </div>
      )}
    </div>
  )
}
