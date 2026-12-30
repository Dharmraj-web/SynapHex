import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  AlertCircle,
  ArrowLeft,
  Download,
  ExternalLink,
  FileText,
  FolderOpen,
  GitCompare,
  Loader2,
  MessageSquare,
  Network,
  Send,
  ShieldCheck,
  X,
} from 'lucide-react'
import { ClayProgressRing } from '../components/ClayPrimitives'
import { KnowledgeGraphView, type GraphEdge, type GraphNode } from '../components/KnowledgeGraphView'
import { MarkdownRenderer } from '../components/MarkdownRenderer'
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
  { key: 'evidence_based_analysis', title: 'Evidence-Based Analysis' },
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

interface PersistedConversationItem {
  id: string
  role: 'user' | 'assistant'
  message: string
}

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
    if (!selectedCitation) return
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setSelectedCitation(null)
      }
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [selectedCitation])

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
        const [data, kgData, convData] = await Promise.all([
          apiRequest<GeneratedReport>(
            `/api/v1/projects/${encodeURIComponent(projectId)}/report`,
          ),
          apiRequest<{ nodes: GraphNode[]; edges: GraphEdge[] }>(
            `/api/v1/projects/${encodeURIComponent(projectId)}/knowledge-graph`,
          ).catch(() => ({ nodes: [], edges: [] })),
          apiRequest<PersistedConversationItem[]>(
            `/api/v1/projects/${encodeURIComponent(projectId)}/report/conversations`,
          ).catch(() => []),
        ])
        if (!active) return
        setReport(data)
        setGraphNodes(kgData.nodes)
        setGraphEdges(kgData.edges)
        if (Array.isArray(convData) && convData.length > 0) {
          setQaHistory(
            convData.map((c) => ({
              id: c.id,
              role: c.role === 'user' ? 'user' : 'assistant',
              text: c.message,
            })),
          )
        }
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
        <div className="clay-card h-36 animate-pulse" />
        <div className="clay-card h-28 animate-pulse" />
        <div className="clay-card h-48 animate-pulse" />
      </div>
    )
  }

  if (isNotFound) {
    return (
      <div className="mx-auto max-w-2xl py-12">
        <div className="clay-card p-8 text-center">
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-[#FFD600] text-[#111827] shadow-sm">
            <FileText className="h-6 w-6" />
          </div>
          <h1 className="text-2xl font-extrabold text-[#111827]">
            Report Not Found
          </h1>
          <p className="mt-2.5 text-sm leading-relaxed text-[#4B5563]">
            No generated report exists yet for project{' '}
            <code className="rounded-lg bg-[#F3F0FF] px-2 py-0.5 text-xs font-bold text-[#5B21B6]">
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
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-[#FF2A85]/15 text-[#D91468]">
            <AlertCircle className="h-6 w-6" />
          </div>
          <h1 className="text-2xl font-extrabold text-[#111827]">
            Unable to Load Report
          </h1>
          <p className="mt-2.5 text-sm leading-relaxed text-[#4B5563]">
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

  const handleCitationBadgeClick = (citationNumber: number) => {
    const target = report.citations[citationNumber - 1]
    if (target) {
      setSelectedCitation(target)
    }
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
                className="clay-pill bg-[#F3F0FF] text-xs text-[#5B21B6] hover:bg-[#EDE9FE]"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Dashboard
              </Link>
              <span className="clay-pill bg-[#00E5FF]/35 font-mono text-xs text-[#111827]">
                Version {report.version}
              </span>
              <span className="font-mono text-xs font-semibold text-[#4B5563]">
                {new Date(report.created_at).toLocaleDateString()}
              </span>
            </div>

            <h1 className="mt-3 text-2xl font-extrabold text-[#111827] sm:text-3xl">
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
            className="mt-4 flex items-start gap-2.5 rounded-2xl bg-[#FF2A85]/12 px-4 py-3 text-xs font-semibold text-[#9D174D]"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#D91468]" />
            <span>{exportError}</span>
          </div>
        )}
      </header>

      {/* Quality Gate Breakdown */}
      {quality && (
        <section className="clay-hero p-6 sm:p-7">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3.5">
              <ClayProgressRing
                percent={quality.overall_score}
                size={84}
                strokeWidth={9}
                label={`${quality.overall_score.toFixed(0)}`}
                sublabel="/100"
              />
              <div>
                <p className="font-mono text-xs font-bold uppercase tracking-wider text-white/80">
                  Quality Evaluation Gate
                </p>
                <p className="mt-1 text-lg font-extrabold text-white">
                  {quality.quality_gate} — {quality.overall_score.toFixed(1)} / 100
                </p>
              </div>
            </div>
            <span
              className={`clay-pill font-mono text-xs ${
                quality.passed
                  ? 'bg-[#00E5FF] text-[#111827]'
                  : 'bg-[#FFD600] text-[#111827]'
              }`}
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              {quality.passed ? 'Gate Passed' : 'Review Recommended'}
            </span>
          </div>

          {quality.quality_gate_checks && quality.quality_gate_checks.length > 0 && (
            <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {quality.quality_gate_checks.map((chk) => (
                <div
                  key={chk.metric}
                  className={`rounded-2xl px-3 py-2 font-mono text-[11px] ${
                    chk.passed
                      ? 'bg-[#00E5FF]/25 text-white'
                      : 'bg-[#FF2A85]/35 text-white'
                  }`}
                >
                  <div className="flex items-center justify-between font-bold">
                    <span>{chk.metric}</span>
                    <span>{chk.passed ? 'PASS' : 'UNMET'}</span>
                  </div>
                  <p className="mt-0.5 text-[10px] text-white/85">
                    Actual: {chk.actual} · Target: {chk.target}
                  </p>
                </div>
              ))}
            </div>
          )}

          <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {quality.criteria_breakdown.map((item) => (
              <div
                key={item.criterion}
                className="rounded-2xl bg-white/15 p-3.5 backdrop-blur-xs shadow-[inset_2px_2px_6px_rgba(255,255,255,0.25)]"
              >
                <div className="flex items-center justify-between font-mono text-[11px]">
                  <span className="font-bold text-white">{item.criterion}</span>
                  <span className="rounded-full bg-white/25 px-2 py-0.5 font-extrabold text-white">
                    {item.score.toFixed(0)}%
                  </span>
                </div>
                <p className="mt-1.5 text-[11px] leading-snug text-white/85">
                  {item.rationale}
                </p>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Executive Summary */}
      <section className="clay-card p-6 sm:p-7">
        <span className="clay-pill bg-[#EDE9FE] font-mono text-[11px] uppercase tracking-wider text-[#5B21B6]">
          Executive Summary
        </span>
        <div className="mt-4 text-[#111827]">
          <MarkdownRenderer
            content={report.executive_summary}
            onCitationClick={handleCitationBadgeClick}
          />
        </div>
      </section>

      {/* Dynamic 20-Section Taxonomy */}
      {SECTION_CONFIG.map(({ key, title }) => {
        const content = report.structured_sections?.[key]
        if (!content) return null
        return (
          <section key={key} className="clay-card p-6 sm:p-7">
            <h2 className="text-lg font-extrabold text-[#111827]">{title}</h2>
            <div className="mt-3 text-[#4B5563]">
              <MarkdownRenderer
                content={content}
                onCitationClick={handleCitationBadgeClick}
              />
            </div>
          </section>
        )
      })}

      {/* Clickable Interactive Citations */}
      <section className="clay-card p-6 sm:p-7">
        <h2 className="text-lg font-extrabold text-[#111827]">
          References &amp; Supporting Passages
        </h2>
        {report.citations.length === 0 ? (
          <p className="mt-3 text-sm text-[#4B5563]">
            No external citations attached to this report version.
          </p>
        ) : (
          <ol className="mt-4 space-y-3">
            {report.citations.map((citation, index) => {
              const isInternalDoc = citation.url.startsWith('doc://')
              return (
                <li
                  key={citation.id}
                  className="flex flex-col justify-between gap-3 rounded-3xl bg-[#F8F7FF] p-4 shadow-[inset_3px_3px_7px_rgba(255,255,255,0.9),inset_-3px_-3px_8px_rgba(91,33,182,0.06)] sm:flex-row sm:items-center"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-bold text-[#5B21B6]">
                        [{index + 1}] {citation.domain}
                      </span>
                      {citation.source_category && (
                        <span className="rounded-full bg-white px-2.5 py-0.5 font-mono text-[10px] font-bold uppercase text-[#4B5563]">
                          {citation.source_category}
                        </span>
                      )}
                      {(citation.credibility_score_100 != null || citation.credibility_score != null) && (
                        <span className="clay-pill !py-0.5 !px-2.5 bg-[#00E5FF]/35 font-mono text-[10px] text-[#111827]">
                          Credibility{' '}
                          {citation.credibility_score_100 != null
                            ? `${citation.credibility_score_100}/100`
                            : `${(citation.credibility_score! * 100).toFixed(0)}/100`}
                          {citation.credibility_tier ? ` (${citation.credibility_tier})` : ''}
                        </span>
                      )}
                      {citation.published_date && (
                        <span className="font-mono text-[10px] text-[#4B5563]">
                          {citation.published_date.slice(0, 10)}
                        </span>
                      )}
                    </div>
                    <p className="mt-1 truncate text-sm font-bold text-[#111827]">
                      {citation.title}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setSelectedCitation(citation)}
                      className="clay-button-secondary !py-1.5 !px-3.5 text-xs"
                    >
                      Inspect Evidence
                    </button>
                    {isInternalDoc ? (
                      <Link
                        to="/documents"
                        className="clay-button-secondary !py-1.5 !px-3.5 text-xs"
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                        Open Library
                      </Link>
                    ) : (
                      <a
                        href={citation.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="clay-button-secondary !py-1.5 !px-3.5 text-xs"
                      >
                        Open Source
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    )}
                  </div>
                </li>
              )
            })}
          </ol>
        )}
      </section>

      {/* Knowledge Graph View */}
      <section className="clay-card p-6 sm:p-7">
        <div className="mb-4 flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#C4B5FD] text-[#111827]">
            <Network className="h-4.5 w-4.5" />
          </div>
          <h2 className="text-lg font-extrabold text-[#111827]">
            Research Knowledge Graph
          </h2>
        </div>
        <KnowledgeGraphView nodes={graphNodes} edges={graphEdges} />
      </section>

      {/* Interactive Report Q&A */}
      <section className="clay-card p-6 sm:p-7">
        <div className="mb-2 flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#00E5FF] text-[#111827]">
            <MessageSquare className="h-4.5 w-4.5" />
          </div>
          <h2 className="text-lg font-extrabold text-[#111827]">
            Interactive Report Q&amp;A
          </h2>
        </div>
        <p className="text-xs text-[#4B5563]">
          Ask follow-up questions grounded strictly in this report and its verified claims.
        </p>

        {qaHistory.length > 0 && (
          <div className="mt-4 max-h-72 space-y-2.5 overflow-y-auto">
            {qaHistory.map((item) => (
              <div
                key={item.id}
                className={`rounded-3xl p-4 text-xs leading-relaxed ${
                  item.role === 'user'
                    ? 'ml-8 bg-gradient-to-br from-[#5B21B6] to-[#6D28D9] text-white shadow-md'
                    : 'mr-8 bg-[#F8F7FF] text-[#111827] shadow-[inset_3px_3px_6px_rgba(255,255,255,0.9),inset_-3px_-3px_6px_rgba(91,33,182,0.06)]'
                }`}
              >
                {item.role === 'assistant' ? (
                  <MarkdownRenderer
                    content={item.text}
                    className="!text-xs !space-y-1.5 text-[#111827]"
                    onCitationClick={handleCitationBadgeClick}
                  />
                ) : (
                  item.text
                )}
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
            className="clay-input flex-1 px-4 py-2.5 text-xs placeholder:text-[#9CA3AF]"
          />
          <button
            type="submit"
            disabled={isAskingReport || !qaQuestion.trim()}
            className="clay-button-primary !py-2.5 !px-5 text-xs disabled:opacity-60"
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
          onClick={() => setSelectedCitation(null)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#111827]/45 p-4 backdrop-blur-xs"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="clay-card w-full max-w-lg p-6 sm:p-7"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="font-mono text-xs font-bold text-[#5B21B6]">
                  {selectedCitation.domain} · {selectedCitation.provider || 'web'}
                </p>
                <h3 className="mt-1 text-base font-extrabold text-[#111827]">
                  {selectedCitation.title}
                </h3>
              </div>
              <button
                type="button"
                aria-label="Close citation inspector"
                onClick={() => setSelectedCitation(null)}
                className="clay-button-secondary !h-9 !w-9 !p-0"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-4 rounded-3xl bg-[#F3F0FF]/80 p-4 shadow-[inset_3px_3px_6px_rgba(91,33,182,0.06)]">
              <p className="font-mono text-[10px] font-bold uppercase text-[#5B21B6]">
                Supporting Passage
              </p>
              <p className="mt-1.5 text-xs leading-relaxed text-[#111827]">
                {selectedCitation.supporting_passage ||
                  'No excerpt recorded; open the original source link below to inspect full text.'}
              </p>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              {selectedCitation.url.startsWith('doc://') ? (
                <Link
                  to="/documents"
                  className="clay-button-primary !py-2 !px-4 text-xs"
                >
                  <FolderOpen className="h-3.5 w-3.5" />
                  Open Document Library
                </Link>
              ) : (
                <a
                  href={selectedCitation.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="clay-button-primary !py-2 !px-4 text-xs"
                >
                  Open Source URL
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
