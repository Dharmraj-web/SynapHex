import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  AlertCircle,
  ArrowLeft,
  Download,
  ExternalLink,
  FileText,
  Loader2,
} from 'lucide-react'
import { API_BASE_URL, ApiError, TOKEN_STORAGE_KEY, apiRequest } from '../lib/api'
import type { GeneratedReport } from '../types/research'

const SECTION_CONFIG = [
  { key: 'introduction', title: 'Introduction' },
  { key: 'methodology', title: 'Methodology' },
  { key: 'findings', title: 'Research Findings' },
  { key: 'data_analysis', title: 'Data Analysis' },
  { key: 'opportunities', title: 'Opportunities' },
  { key: 'challenges', title: 'Challenges' },
  { key: 'conclusion', title: 'Conclusion' },
] as const

export function ReportPage() {
  const { id } = useParams<{ id: string }>()

  const [report, setReport] = useState<GeneratedReport | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isNotFound, setIsNotFound] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [exportError, setExportError] = useState<string | null>(null)
  const [isExporting, setIsExporting] = useState(false)

  useEffect(() => {
    if (!id) {
      setIsNotFound(true)
      setIsLoading(false)
      return
    }

    let active = true
    async function loadReport(projectId: string) {
      setIsLoading(true)
      setIsNotFound(false)
      setError(null)

      try {
        const data = await apiRequest<GeneratedReport>(
          `/api/v1/projects/${encodeURIComponent(projectId)}/report`,
        )
        if (!active) return
        setReport(data)
      } catch (err) {
        if (!active) return
        if (err instanceof ApiError && err.status === 404) {
          setIsNotFound(true)
        } else {
          setError(
            err instanceof Error
              ? err.message
              : 'Unable to fetch report from Synaphex backend.',
          )
        }
      } finally {
        if (active) {
          setIsLoading(false)
        }
      }
    }

    void loadReport(id)

    return () => {
      active = false
    }
  }, [id])

  const handleExportPdf = async () => {
    if (!id) return
    setExportError(null)
    setIsExporting(true)

    try {
      const token = localStorage.getItem(TOKEN_STORAGE_KEY)
      const response = await fetch(
        `${API_BASE_URL}/api/v1/projects/${encodeURIComponent(id)}/report/pdf`,
        {
          headers: token ? { Authorization: `Bearer ${token}` } : undefined,
        },
      )

      if (!response.ok) {
        throw new Error(`PDF export failed with status ${response.status}.`)
      }

      const blob = await response.blob()
      const objectUrl = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = objectUrl
      anchor.download = `synaphex-report-${id}.pdf`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(objectUrl)
    } catch (err) {
      setExportError(
        err instanceof Error
          ? err.message
          : 'Unable to download PDF report. Ensure the FastAPI backend is running.',
      )
    } finally {
      setIsExporting(false)
    }
  }

  if (isLoading) {
    return (
      <div className="mx-auto max-w-4xl py-16">
        <div className="clay-card flex items-center justify-center gap-3 p-10">
          <Loader2 className="h-5 w-5 animate-spin text-[#3B5BDB]" />
          <span className="text-sm font-medium text-[#4A5568]">
            Loading verified research report...
          </span>
        </div>
      </div>
    )
  }

  if (isNotFound) {
    return (
      <div className="mx-auto max-w-2xl py-12">
        <div className="clay-card p-8 text-center">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-[#F59F00]/15 text-[#B45309]">
            <FileText className="h-6 w-6" />
          </div>
          <h1 className="text-2xl font-bold text-[#1A202C]">
            Report Not Found
          </h1>
          <p className="mt-2.5 text-sm leading-relaxed text-[#4A5568]">
            No generated report exists yet for project{' '}
            <code className="rounded bg-[#F1F5F9] px-1.5 py-0.5 text-xs">
              {id}
            </code>
            .
          </p>
          <div className="mt-6 flex justify-center gap-3">
            <Link to="/dashboard" className="clay-button-primary">
              <ArrowLeft className="h-4 w-4" />
              Back to Dashboard
            </Link>
          </div>
        </div>
      </div>
    )
  }

  if (error || !report) {
    return (
      <div className="mx-auto max-w-2xl py-12">
        <div className="clay-card p-8 text-center">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-[#FA5252]/12 text-[#FA5252]">
            <AlertCircle className="h-6 w-6" />
          </div>
          <h1 className="text-2xl font-bold text-[#1A202C]">
            Unable to Load Report
          </h1>
          <p className="mt-2.5 text-sm leading-relaxed text-[#4A5568]">
            {error ||
              'Unable to reach Synaphex backend API. Start the FastAPI server (Phase 3) to view reports.'}
          </p>
          <div className="mt-6 flex justify-center gap-3">
            <Link to="/dashboard" className="clay-button-secondary">
              <ArrowLeft className="h-4 w-4" />
              Back to Dashboard
            </Link>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {/* Header */}
      <header className="clay-card p-6 sm:p-8">
        <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <Link
                to="/dashboard"
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#4A5568] hover:text-[#3B5BDB]"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Dashboard
              </Link>
              <span className="rounded-full border border-[#3B5BDB]/20 bg-[#3B5BDB]/10 px-2.5 py-0.5 font-mono text-xs font-semibold text-[#3B5BDB]">
                Version {report.version}
              </span>
              <span className="font-mono text-xs text-[#4A5568]">
                {new Date(report.created_at).toLocaleDateString()}
              </span>
            </div>

            <h1 className="mt-3 text-2xl font-bold text-[#1A202C] sm:text-3xl">
              {report.title || 'Synaphex Research Report'}
            </h1>
          </div>

          <button
            type="button"
            onClick={handleExportPdf}
            disabled={isExporting}
            className="clay-button-primary shrink-0 disabled:cursor-not-allowed disabled:opacity-70"
          >
            {isExporting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Exporting...
              </>
            ) : (
              <>
                <Download className="h-4 w-4" />
                Export PDF
              </>
            )}
          </button>
        </div>

        {exportError && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2.5 rounded-2xl border border-[#FA5252]/30 bg-[#FA5252]/10 px-4 py-3 text-xs text-[#B91C1C]"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#FA5252]" />
            <span>{exportError}</span>
          </div>
        )}
      </header>

      {/* Executive Summary */}
      <section className="clay-card p-6 sm:p-7">
        <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#3B5BDB]">
          Executive Summary
        </p>
        <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-[#1A202C]">
          {report.executive_summary}
        </p>
      </section>

      {/* Structured Sections */}
      {SECTION_CONFIG.map(({ key, title }) => {
        const content = report.structured_sections?.[key]
        if (!content) return null
        return (
          <section key={key} className="clay-card p-6 sm:p-7">
            <h2 className="text-lg font-bold text-[#1A202C]">{title}</h2>
            <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-[#4A5568]">
              {content}
            </p>
          </section>
        )
      })}

      {/* Clickable References */}
      <section className="clay-card p-6 sm:p-7">
        <h2 className="text-lg font-bold text-[#1A202C]">References</h2>
        {report.citations.length === 0 ? (
          <p className="mt-3 text-sm text-[#4A5568]">
            No external citations attached to this report version.
          </p>
        ) : (
          <ol className="mt-4 space-y-3">
            {report.citations.map((citation, index) => (
              <li
                key={citation.id}
                className="flex flex-col justify-between gap-2 rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-4 sm:flex-row sm:items-center"
              >
                <div className="min-w-0">
                  <span className="font-mono text-xs font-semibold text-[#3B5BDB]">
                    [{index + 1}] {citation.domain}
                  </span>
                  <p className="mt-0.5 truncate text-sm font-medium text-[#1A202C]">
                    {citation.title}
                  </p>
                </div>
                <a
                  href={citation.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="clay-button-secondary shrink-0 !py-1.5 !px-3 text-xs"
                >
                  Open Source
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  )
}
