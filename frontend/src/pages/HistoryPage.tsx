import { useCallback, useEffect, useMemo, useState } from 'react'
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

type StatusFilter = 'All' | 'Completed' | 'In Progress' | 'Failed'

const STATUS_FILTERS: StatusFilter[] = [
  'All',
  'Completed',
  'In Progress',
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

export function HistoryPage() {
  const [projects, setProjects] = useState<ProjectHistoryItem[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('All')
  const [isLoading, setIsLoading] = useState(true)
  const [backendDisconnected, setBackendDisconnected] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  const loadProjects = useCallback(async () => {
    setIsLoading(true)
    setBackendDisconnected(false)
    try {
      const data = await apiRequest<ProjectsApiResponse>('/api/v1/projects')
      const list = Array.isArray(data)
        ? data
        : (data.projects ?? data.items ?? [])
      setProjects(list)
    } catch {
      setProjects([])
      setBackendDisconnected(true)
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadProjects()
  }, [loadProjects])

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
      if (statusFilter === 'In Progress') return isInProgressStatus(status)
      return true
    })
  }, [projects, searchQuery, statusFilter])

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#3B5BDB]">
            Archive
          </p>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-[#1A202C] sm:text-3xl">
            Research History
          </h1>
          <p className="mt-1 text-sm text-[#4A5568]">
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
          className="glass-panel flex items-center gap-3 !rounded-2xl border border-[#3B5BDB]/20 px-4 py-3 text-xs text-[#4A5568] sm:text-sm"
        >
          <Info className="h-4 w-4 shrink-0 text-[#3B5BDB]" />
          <span>
            Backend API not connected yet (Phase 3). Showing empty research
            history.
          </span>
        </div>
      )}

      {/* Search & Filter Strip */}
      <section className="glass-panel flex flex-col gap-4 !rounded-2xl p-4 md:flex-row md:items-center md:justify-between">
        <div className="relative w-full md:max-w-sm">
          <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-[#94A3B8]" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Filter by title or query..."
            aria-label="Filter research history by title or query"
            className="w-full rounded-xl border border-[#CBD5E1]/90 bg-white/95 py-2.5 pr-3 pl-9 text-xs text-[#1A202C] placeholder:text-[#94A3B8] focus:border-[#4C6EF5] focus:ring-3 focus:ring-[#4C6EF5]/10 focus:outline-none"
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
                className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition-all ${
                  active
                    ? 'bg-[#3B5BDB] text-white shadow-sm'
                    : 'border border-[#CBD5E1]/80 bg-white/80 text-[#4A5568] hover:bg-white hover:text-[#1A202C]'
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
          className="flex items-start gap-2.5 rounded-2xl border border-[#FA5252]/30 bg-[#FA5252]/10 px-4 py-3 text-xs text-[#B91C1C]"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#FA5252]" />
          <span>{actionError}</span>
        </div>
      )}

      {/* History List */}
      {isLoading ? (
        <div className="clay-card flex items-center justify-center gap-2.5 p-12 text-sm text-[#4A5568]">
          <Loader2 className="h-4 w-4 animate-spin text-[#3B5BDB]" />
          <span>Loading research history...</span>
        </div>
      ) : filteredProjects.length === 0 ? (
        <div className="clay-card p-10 text-center">
          <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-[#3B5BDB]/10 text-[#3B5BDB]">
            <History className="h-6 w-6" />
          </div>
          <h2 className="text-lg font-bold text-[#1A202C]">
            {projects.length === 0
              ? 'No research history yet'
              : 'No matching investigations'}
          </h2>
          <p className="mx-auto mt-1.5 max-w-md text-xs leading-relaxed text-[#4A5568]">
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
            return (
              <article
                key={project.id}
                className="clay-card flex flex-col justify-between gap-4 p-6 lg:flex-row lg:items-center"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span
                      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-medium capitalize ${getStatusPillClasses(project.status)}`}
                    >
                      {project.status}
                    </span>
                    <span className="font-mono text-xs text-[#4A5568]">
                      {new Date(project.created_at).toLocaleDateString()}
                    </span>
                  </div>

                  <h2 className="mt-2 truncate text-base font-bold text-[#1A202C]">
                    {project.title}
                  </h2>
                  <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-[#4A5568]">
                    {project.query}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2.5 shrink-0">
                  {isCompleted && (
                    <Link
                      to={`/reports/${encodeURIComponent(project.id)}`}
                      className="clay-button-primary !py-2 !px-3.5 text-xs"
                    >
                      <FileText className="h-3.5 w-3.5" />
                      View Report
                    </Link>
                  )}

                  <Link
                    to={`/workspace?projectId=${encodeURIComponent(project.id)}`}
                    className="clay-button-secondary !py-2 !px-3.5 text-xs"
                  >
                    Open Workspace
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>

                  <button
                    type="button"
                    disabled={deletingId === project.id}
                    onClick={() => void handleDeleteProject(project.id)}
                    aria-label={`Delete ${project.title}`}
                    className="inline-flex items-center justify-center rounded-xl border border-[#FA5252]/25 bg-white p-2 text-[#FA5252] transition-colors hover:bg-[#FA5252]/10 disabled:opacity-50"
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
