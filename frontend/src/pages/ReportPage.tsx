import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  AlertCircle,
  ArrowLeft,
  Download,
  ExternalLink,
  FileText,
  GitCompare,
  Loader2,
  MessageSquare,
  Network,
  Send,
  ShieldCheck,
  X,
} from 'lucide-react'
import { KnowledgeGraphView, type GraphEdge, type GraphNode } from '../components/KnowledgeGraphView'
import { API_BASE_URL, ApiError, TOKEN_STORAGE_KEY, apiRequest } from '../lib/api'
import type { GeneratedReport, ReportCitation } from '../types/research'

const SECTION_CONFIG = [
  { key: 'metadata', title: 'Report Metadata' },
  { key: 'objectives', title: 'Research Objectives' },
  { key: 'questions', title: 'Research Questions' },
  { key: 'introduction', title: 'Introduction' },
  { key: 'background', title: 'Background & Context' },
  { key: 'methodology', title: 'Methodology' },
  { key: 'findings', title: 'Detailed Findings' },
  { key: 'data_analysis', title: 'Statistical & Data Analysis' },
  { key: 'comparative_analysis', title: 'Comparative Analysis' },
  { key: 'contradictory_evidence', title: 'Contradictory Evidence' },
  { key: 'stakeholder_perspectives', title: 'Stakeholder Perspectives' },
  { key: 'opportunities', title: 'Opportunities' },
  { key: 'challenges', title: 'Risks & Challenges' },
  { key: 'implications', title: 'Strategic Implications' },
  { key: 'conclusion', title: 'Key Conclusions' },
  { key: 'limitations', title: 'Limitations' },
  { key: 'research_gaps', title: 'Research Gaps' },
  { key: 'appendix', title: 'Appendix' },
] as const

export function ReportPage() {
  const { id } = useParams<{ id: string }>()

  const [report, setReport] = useState<GeneratedReport | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isNotFound, setIsNotFound] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [exportError, setExportError] = useState<string | null>(null)
  const [exportingFormat, setExportingFormat] = useState<'pdf' | 'docx' | null>(null)
  const [selectedCitation, setSelectedCitation] = useState<ReportCitation | null>(null)
  const [graphNodes, setGraphNodes] = useState<GraphNode[]>([])
  const [graphEdges, setGraphEdges] = useState<GraphEdge[]>([])
  const [qaQuestion, setQaQuestion] = useState('')
  const [qaHistory, setQaHistory] = useState<
    Array<{ id: string; role: 'user' | 'assistant'; text: string }>
  >([])
  const [isAskingReport, setIsAskingReport] = useState(false)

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
        const [data, kgData] = await Promise.all([
          apiRequest<GeneratedReport>(
            `/api/v1/projects/${encodeURIComponent(projectId)}/report`,
          ),
          apiRequest<{ nodes: GraphNode[]; edges: GraphEdge[] }>(
            `/api/v1/projects/${encodeURIComponent(projectId)}/knowledge-graph`,
          ).catch(() => ({ nodes: [], edges: [] })),
        ])
        if (!active) return
        setReport(data)
        setGraphNodes(kgData.nodes)
        setGraphEdges(kgData.edges)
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

  const handleExport = async (format: 'pdf' | 'docx') => {
    if (!id) return
    setExportError(null)
    setExportingFormat(format)

    try {
      const token = localStorage.getItem(TOKEN_STORAGE_KEY)
      const response = await fetch(
        `${API_BASE_URL}/api/v1/projects/${encodeURIComponent(id)}/report/${format}`,
        {
          headers: token ? { Authorization: `Bearer ${token}` } : undefined,
        },
      )

      if (!response.ok) {
        throw new Error(`${format.toUpperCase()} export failed with status ${response.status}.`)
      }

      const blob = await response.blob()
      const objectUrl = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = objectUrl
      anchor.download = `synaphex-report-${id}.${format}`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(objectUrl)
    } catch (err) {
      setExportError(
        err instanceof Error
          ? err.message
          : `Unable to download ${format.toUpperCase()} report. Ensure the FastAPI backend is running.`,
      )
    } finally {
      setExportingFormat(null)
    }
  }

  const handleAskReport = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (!id || !qaQuestion.trim()) return
    const q = qaQuestion.trim()
    setQaQuestion('')
    setQaHistory((prev) => [...prev, { id: `u-${Date.now()}`, role: 'user', text: q }])
    setIsAskingReport(true)
    try {
      const resp = await apiRequest<{ answer: string }>(
        `/api/v1/projects/${encodeURIComponent(id)}/report/ask`,
        {
          method: 'POST',
          body: JSON.stringify({ question: q }),
        },
      )
      setQaHistory((prev) => [
        ...prev,
        { id: `a-${Date.now()}`, role: 'assistant', text: resp.answer },
      ])
    } catch (err) {
      setQaHistory((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          role: 'assistant',
          text: err instanceof Error ? err.message : 'Unable to answer question.',
        },
      ])
    } finally {
      setIsAskingReport(false)
    }
  }

  if (isLoading) {
    return (
      <div className="mx-auto max-w-4xl space-y-5 py-6" aria-label="Loading report">
        <div className="clay-card h-36 animate-pulse bg-[#F8FAFC]" />
        <div className="clay-card h-28 animate-pulse bg-[#F8FAFC]" />
        <div className="clay-card h-48 animate-pulse bg-[#F8FAFC]" />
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
              'Unable to reach Synaphex backend API. Start the FastAPI server to view reports.'}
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

  const quality = report.quality_evaluation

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

          <div className="flex shrink-0 flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={() => void handleExport('pdf')}
              disabled={exportingFormat !== null}
              className="clay-button-primary disabled:cursor-not-allowed disabled:opacity-70"
            >
              {exportingFormat === 'pdf' ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Exporting PDF...
                </>
              ) : (
                <>
                  <Download className="h-4 w-4" />
                  Export PDF
                </>
              )}
            </button>
            <button
              type="button"
              onClick={() => void handleExport('docx')}
              disabled={exportingFormat !== null}
              className="clay-button-secondary disabled:cursor-not-allowed disabled:opacity-70"
            >
              {exportingFormat === 'docx' ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Exporting DOCX...
                </>
              ) : (
                <>
                  <FileText className="h-4 w-4" />
                  Export DOCX
                </>
              )}
            </button>
            <Link to="/compare" className="clay-button-secondary">
              <GitCompare className="h-4 w-4" />
              Compare
            </Link>
          </div>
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

      {/* Quality Gate Breakdown */}
      {quality && (
        <section className="glass-panel p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <ShieldCheck className="h-5 w-5 text-[#0CA678]" />
              <div>
                <p className="font-mono text-xs font-semibold uppercase tracking-wide text-[#3B5BDB]">
                  Quality Evaluation Gate
                </p>
                <p className="text-sm font-bold text-[#1A202C]">
                  {quality.quality_gate} — {quality.overall_score.toFixed(1)} / 100
                </p>
              </div>
            </div>
            <span
              className={`rounded-full px-3 py-1 font-mono text-xs font-semibold ${
                quality.passed
                  ? 'bg-[#0CA678]/15 text-[#0CA678]'
                  : 'bg-[#F59F00]/15 text-[#B45309]'
              }`}
            >
              {quality.passed ? 'Gate Passed' : 'Review Recommended'}
            </span>
          </div>

          <div className="mt-4 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
            {quality.criteria_breakdown.map((item) => (
              <div
                key={item.criterion}
                className="rounded-xl border border-white/80 bg-white/80 p-3"
              >
                <div className="flex items-center justify-between font-mono text-[11px]">
                  <span className="font-semibold text-[#1A202C]">{item.criterion}</span>
                  <span className="text-[#3B5BDB]">{item.score.toFixed(0)}%</span>
                </div>
                <p className="mt-1 text-[11px] text-[#4A5568]">{item.rationale}</p>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Executive Summary */}
      <section className="clay-card p-6 sm:p-7">
        <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#3B5BDB]">
          Executive Summary
        </p>
        <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-[#1A202C]">
          {report.executive_summary}
        </p>
      </section>

      {/* Dynamic 20-Section Taxonomy */}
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

      {/* Clickable Interactive Citations */}
      <section className="clay-card p-6 sm:p-7">
        <h2 className="text-lg font-bold text-[#1A202C]">
          References &amp; Supporting Passages
        </h2>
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
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-[#3B5BDB]">
                      [{index + 1}] {citation.domain}
                    </span>
                    {citation.source_category && (
                      <span className="rounded-full border border-[#CBD5E1] bg-white px-2 py-0.5 font-mono text-[10px] uppercase text-[#4A5568]">
                        {citation.source_category}
                      </span>
                    )}
                    {citation.credibility_score != null && (
                      <span className="rounded-full bg-[#0CA678]/12 px-2 py-0.5 font-mono text-[10px] font-semibold text-[#0CA678]">
                        Credibility {(citation.credibility_score * 100).toFixed(0)}%
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 truncate text-sm font-medium text-[#1A202C]">
                    {citation.title}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setSelectedCitation(citation)}
                    className="clay-button-secondary !py-1.5 !px-3 text-xs"
                  >
                    Inspect Evidence
                  </button>
                  <a
                    href={citation.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="clay-button-secondary !py-1.5 !px-3 text-xs"
                  >
                    Open Source
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </div>
              </li>
            ))}
          </ol>
        )}
      </section>

      {/* Knowledge Graph View */}
      <section className="clay-card p-6 sm:p-7">
        <div className="mb-4 flex items-center gap-2">
          <Network className="h-5 w-5 text-[#3B5BDB]" />
          <h2 className="text-lg font-bold text-[#1A202C]">
            Research Knowledge Graph
          </h2>
        </div>
        <KnowledgeGraphView nodes={graphNodes} edges={graphEdges} />
      </section>

      {/* Interactive Report Q&A */}
      <section className="glass-panel p-6 sm:p-7">
        <div className="mb-3 flex items-center gap-2">
          <MessageSquare className="h-5 w-5 text-[#3B5BDB]" />
          <h2 className="text-lg font-bold text-[#1A202C]">
            Interactive Report Q&amp;A
          </h2>
        </div>
        <p className="text-xs text-[#4A5568]">
          Ask follow-up questions grounded strictly in this report and its verified claims.
        </p>

        {qaHistory.length > 0 && (
          <div className="mt-4 max-h-72 space-y-2.5 overflow-y-auto">
            {qaHistory.map((item) => (
              <div
                key={item.id}
                className={`rounded-2xl p-3 text-xs leading-relaxed ${
                  item.role === 'user'
                    ? 'ml-8 bg-[#3B5BDB] text-white'
                    : 'mr-8 border border-[#E2E8F0] bg-white text-[#1A202C]'
                }`}
              >
                {item.text}
              </div>
            ))}
          </div>
        )}

        <form onSubmit={handleAskReport} className="mt-4 flex gap-2.5">
          <input
            type="text"
            value={qaQuestion}
            onChange={(e) => setQaQuestion(e.target.value)}
            placeholder="Ask a follow-up question about this report..."
            className="flex-1 rounded-xl border border-[#CBD5E1] bg-white px-3.5 py-2.5 text-xs text-[#1A202C] focus:border-[#4C6EF5] focus:outline-none"
          />
          <button
            type="submit"
            disabled={isAskingReport || !qaQuestion.trim()}
            className="clay-button-primary !py-2 !px-4 text-xs disabled:opacity-60"
          >
            {isAskingReport ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Send className="h-3.5 w-3.5" />
            )}
            Ask
          </button>
        </form>
      </section>

      {/* Supporting Passage Modal/Drawer */}
      {selectedCitation && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Citation supporting evidence"
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#1A202C]/40 p-4 backdrop-blur-xs"
        >
          <div className="clay-card w-full max-w-lg p-6">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="font-mono text-xs font-semibold text-[#3B5BDB]">
                  {selectedCitation.domain} · {selectedCitation.provider || 'web'}
                </p>
                <h3 className="mt-1 text-base font-bold text-[#1A202C]">
                  {selectedCitation.title}
                </h3>
              </div>
              <button
                type="button"
                aria-label="Close citation inspector"
                onClick={() => setSelectedCitation(null)}
                className="rounded-xl p-1.5 text-[#4A5568] hover:bg-[#F1F5F9]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-4 rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-4">
              <p className="font-mono text-[10px] font-semibold uppercase text-[#4A5568]">
                Supporting Passage
              </p>
              <p className="mt-1.5 text-xs leading-relaxed text-[#1A202C]">
                {selectedCitation.supporting_passage ||
                  'No excerpt recorded; open the original source link below to inspect full text.'}
              </p>
            </div>
            <div className="mt-4 flex justify-end gap-2">
              <a
                href={selectedCitation.url}
                target="_blank"
                rel="noopener noreferrer"
                className="clay-button-primary !py-2 !px-3.5 text-xs"
              >
                Open Source URL
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
