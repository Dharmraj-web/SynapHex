import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertCircle, ArrowLeft, GitCompare, Loader2, ShieldCheck } from 'lucide-react'
import { apiRequest } from '../lib/api'

interface ProjectSummary {
  id: string
  title: string
  query: string
  status: string
  created_at: string
}

interface ComparedReportItem {
  project_id: string
  title: string
  query: string
  version: number
  executive_summary: string
  quality_score?: number | null
  quality_gate?: string | null
  citations_count: number
  claims_count: number
  key_topics: string[]
}

interface ReportComparisonResponse {
  reports: ComparedReportItem[]
  overlapping_topics: string[]
  divergences: string[]
}

export function ComparePage() {
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [comparison, setComparison] = useState<ReportComparisonResponse | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isComparing, setIsComparing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    async function load() {
      setIsLoading(true)
      try {
        const data = await apiRequest<ProjectSummary[]>('/api/v1/projects')
        if (!active) return
        const completed = (Array.isArray(data) ? data : []).filter(
          (p) => p.status.toLowerCase() === 'completed',
        )
        setProjects(completed)
        if (completed.length >= 2) {
          setSelectedIds([completed[0].id, completed[1].id])
        }
      } catch (err) {
        if (!active) return
        setError(err instanceof Error ? err.message : 'Unable to load completed projects.')
      } finally {
        if (active) setIsLoading(false)
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [])

  const toggleProject = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id].slice(0, 4),
    )
  }

  const handleCompare = async () => {
    if (selectedIds.length < 2) {
      setError('Select at least two completed reports to compare.')
      return
    }
    setError(null)
    setIsComparing(true)
    try {
      const data = await apiRequest<ReportComparisonResponse>(
        `/api/v1/projects/compare?ids=${encodeURIComponent(selectedIds.join(','))}`,
      )
      setComparison(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to compare reports.')
    } finally {
      setIsComparing(false)
    }
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#3B5BDB]">
            Comparative Intelligence
          </p>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-[#1A202C] sm:text-3xl">
            Research Report Comparison
          </h1>
          <p className="mt-1 text-sm text-[#4A5568]">
            Compare completed reports side-by-side to inspect overlapping findings, quality scores, and divergences.
          </p>
        </div>
        <Link to="/history" className="clay-button-secondary text-xs">
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to History
        </Link>
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-2xl border border-[#FA5252]/30 bg-[#FA5252]/10 px-4 py-3 text-xs text-[#B91C1C]"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#FA5252]" />
          <span>{error}</span>
        </div>
      )}

      <section className="clay-card p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-bold text-[#1A202C]">
            Select Completed Investigations (2–4)
          </h2>
          <button
            type="button"
            disabled={isComparing || selectedIds.length < 2}
            onClick={() => void handleCompare()}
            className="clay-button-primary !py-2 !px-4 text-xs disabled:opacity-60"
          >
            {isComparing ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Comparing...
              </>
            ) : (
              <>
                <GitCompare className="h-3.5 w-3.5" />
                Compare Selected ({selectedIds.length})
              </>
            )}
          </button>
        </div>

        {isLoading ? (
          <div className="flex items-center gap-2 py-8 text-xs text-[#4A5568]">
            <Loader2 className="h-4 w-4 animate-spin text-[#3B5BDB]" />
            Loading completed projects...
          </div>
        ) : projects.length < 2 ? (
          <p className="text-xs text-[#4A5568]">
            At least two completed investigations are required for side-by-side comparison.
          </p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {projects.map((p) => {
              const selected = selectedIds.includes(p.id)
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => toggleProject(p.id)}
                  className={`rounded-2xl border p-4 text-left transition-all ${
                    selected
                      ? 'border-[#3B5BDB] bg-[#3B5BDB]/[0.05]'
                      : 'border-[#E2E8F0] bg-[#F8FAFC]'
                  }`}
                >
                  <p className="truncate text-sm font-semibold text-[#1A202C]">
                    {p.title}
                  </p>
                  <p className="mt-1 font-mono text-[11px] text-[#4A5568]">
                    {new Date(p.created_at).toLocaleDateString()}
                  </p>
                </button>
              )
            })}
          </div>
        )}
      </section>

      {comparison && (
        <div className="space-y-6">
          <section className="glass-panel p-6">
            <h2 className="text-base font-bold text-[#1A202C]">
              Cross-Report Synthesis
            </h2>
            <div className="mt-4 grid gap-4 md:grid-cols-2">
              <div>
                <p className="font-mono text-[11px] font-semibold uppercase text-[#3B5BDB]">
                  Overlapping Topics
                </p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {comparison.overlapping_topics.length === 0 ? (
                    <span className="text-xs text-[#4A5568]">None detected</span>
                  ) : (
                    comparison.overlapping_topics.map((topic) => (
                      <span
                        key={topic}
                        className="rounded-full bg-[#3B5BDB]/10 px-2.5 py-0.5 font-mono text-[11px] text-[#3B5BDB]"
                      >
                        {topic}
                      </span>
                    ))
                  )}
                </div>
              </div>
              <div>
                <p className="font-mono text-[11px] font-semibold uppercase text-[#B45309]">
                  Divergences
                </p>
                <ul className="mt-2 space-y-1 text-xs text-[#4A5568]">
                  {comparison.divergences.length === 0 ? (
                    <li>Consistent depth and quality across reports.</li>
                  ) : (
                    comparison.divergences.map((div, idx) => <li key={idx}>• {div}</li>)
                  )}
                </ul>
              </div>
            </div>
          </section>

          <section className="grid gap-5 md:grid-cols-2">
            {comparison.reports.map((item) => (
              <article key={item.project_id} className="clay-card p-6">
                <div className="flex items-start justify-between gap-2">
                  <h3 className="text-base font-bold text-[#1A202C]">{item.title}</h3>
                  {item.quality_score != null && (
                    <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[#0CA678]/15 px-2.5 py-0.5 font-mono text-xs font-semibold text-[#0CA678]">
                      <ShieldCheck className="h-3.5 w-3.5" />
                      {item.quality_score.toFixed(1)}
                    </span>
                  )}
                </div>
                <p className="mt-2 font-mono text-[11px] text-[#4A5568]">
                  v{item.version} · {item.citations_count} citations · {item.claims_count} claims
                </p>
                <p className="mt-3 text-xs leading-relaxed text-[#4A5568]">
                  {item.executive_summary}
                </p>
                <div className="mt-4">
                  <Link
                    to={`/reports/${encodeURIComponent(item.project_id)}`}
                    className="text-xs font-semibold text-[#3B5BDB] hover:underline"
                  >
                    Open Full Report →
                  </Link>
                </div>
              </article>
            ))}
          </section>
        </div>
      )}
    </div>
  )
}
