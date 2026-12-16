import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import {
  Activity,
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Database,
  ExternalLink,
  FileSearch,
  Filter,
  Globe,
  Loader2,
  Play,
  ShieldCheck,
  Sparkles,
  StopCircle,
  XCircle,
} from 'lucide-react'
import { AgentMonitor } from '../components/AgentMonitor'
import { API_BASE_URL, TOKEN_STORAGE_KEY, apiRequest } from '../lib/api'
import type {
  AgentExecution,
  ResearchFinding,
  ResearchMode,
  ResearchSource,
  ResearchStatus,
  SourceEvaluationItem,
  SourceEvaluationsSummary,
  VerifiedClaimItem,
} from '../types/research'

type WorkspaceTab = 'activity' | 'sources' | 'evidence' | 'findings'
type SourceFilter = 'all' | 'accepted' | 'rejected'

interface ActivityEvent {
  id: string
  timestamp: string
  agent_name: string
  message: string
}

interface ProjectPayloadResponse {
  id: string
  title?: string
  query?: string
  status: ResearchStatus
  error_message?: string | null
  executions?: AgentExecution[]
  sources?: ResearchSource[]
  findings?: ResearchFinding[]
}

const SOURCE_CATEGORY_OPTIONS = [
  { id: 'academic', label: 'Academic' },
  { id: 'government', label: 'Government' },
  { id: 'news', label: 'News' },
  { id: 'research', label: 'Research Labs' },
  { id: 'international_org', label: 'Intl Orgs' },
  { id: 'documentation', label: 'Docs' },
] as const

export function WorkspacePage() {
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const locationState = (location.state as { initialQuery?: string } | null) ?? null
  const urlProjectId = searchParams.get('projectId')

  const [query, setQuery] = useState(
    () => locationState?.initialQuery?.trim() || '',
  )
  const [mode, setMode] = useState<ResearchMode>('standard')
  const [maxReviewLoops, setMaxReviewLoops] = useState<1 | 2 | 3>(1)
  const [maxExecutionSeconds, setMaxExecutionSeconds] = useState<number>(180)
  const [language, setLanguage] = useState<'en' | 'hi'>('en')
  const [includeRag, setIncludeRag] = useState<boolean>(true)
  const [sourcePreferences, setSourcePreferences] = useState<string[]>([
    'academic',
    'government',
    'news',
    'research',
  ])

  const [activeProjectId, setActiveProjectId] = useState<string | null>(
    urlProjectId,
  )
  const [projectStatus, setProjectStatus] = useState<ResearchStatus | null>(null)
  const [executions, setExecutions] = useState<AgentExecution[]>([])
  const [sources, setSources] = useState<ResearchSource[]>([])
  const [evaluations, setEvaluations] = useState<SourceEvaluationItem[]>([])
  const [claims, setClaims] = useState<VerifiedClaimItem[]>([])
  const [findings, setFindings] = useState<ResearchFinding[]>([])
  const [activityLog, setActivityLog] = useState<ActivityEvent[]>([])
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('activity')
  const [sourceFilter, setSourceFilter] = useState<SourceFilter>('all')

  const [liveCounters, setLiveCounters] = useState({
    sourcesDiscovered: 0,
    sourcesAccepted: 0,
    sourcesRejected: 0,
    claimsExtracted: 0,
    claimsVerified: 0,
    iterations: 0,
  })
  const [elapsedSeconds, setElapsedSeconds] = useState<number>(0)
  const runStartedAtRef = useRef<number | null>(null)

  const [isLaunching, setIsLaunching] = useState(false)
  const [isCancelling, setIsCancelling] = useState(false)
  const [isStreamConnected, setIsStreamConnected] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const streamRef = useRef<EventSource | null>(null)
  const seenExecutionKeysRef = useRef<Set<string>>(new Set())

  const closeStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.close()
      streamRef.current = null
    }
    setIsStreamConnected(false)
  }, [])

  const fetchSourceEvaluationsAndClaims = useCallback(async (projectId: string) => {
    const [evalSummary, claimList] = await Promise.all([
      apiRequest<SourceEvaluationsSummary>(
        `/api/v1/projects/${encodeURIComponent(projectId)}/sources/evaluations`,
      ).catch(() => null),
      apiRequest<VerifiedClaimItem[]>(
        `/api/v1/projects/${encodeURIComponent(projectId)}/claims`,
      ).catch(() => []),
    ])
    if (evalSummary) {
      setEvaluations(evalSummary.evaluations)
      setLiveCounters((prev) => ({
        ...prev,
        sourcesDiscovered: evalSummary.discovered_count,
        sourcesAccepted: evalSummary.accepted_count,
        sourcesRejected: evalSummary.rejected_count,
      }))
    }
    if (Array.isArray(claimList) && claimList.length > 0) {
      setClaims(claimList)
      setLiveCounters((prev) => ({
        ...prev,
        claimsExtracted: claimList.length,
        claimsVerified: claimList.filter((c) =>
          ['verified', 'partially_verified', 'supported', 'partially_supported'].includes(
            (c.verification_label || c.verification_status).toLowerCase(),
          ),
        ).length,
      }))
    }
  }, [])

  useEffect(() => {
    const isRunning =
      projectStatus !== null &&
      !['completed', 'failed', 'cancelled', 'pending'].includes(projectStatus)
    if (!isRunning) {
      return
    }
    if (runStartedAtRef.current === null) {
      runStartedAtRef.current = Date.now()
    }
    const timer = window.setInterval(() => {
      if (runStartedAtRef.current !== null) {
        setElapsedSeconds(Math.floor((Date.now() - runStartedAtRef.current) / 1000))
      }
    }, 1000)
    return () => window.clearInterval(timer)
  }, [projectStatus])

  const connectToProjectStream = useCallback(
    (projectId: string) => {
      closeStream()

      const token = localStorage.getItem(TOKEN_STORAGE_KEY) || ''
      const streamUrl = `${API_BASE_URL}/api/v1/projects/${encodeURIComponent(projectId)}/stream?token=${encodeURIComponent(token)}`
      const eventSource = new EventSource(streamUrl)
      streamRef.current = eventSource

      eventSource.onopen = () => {
        setIsStreamConnected(true)
      }

      eventSource.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data) as {
            type?: string
            status?: ResearchStatus
            error_message?: string | null
            executions?: AgentExecution[]
            execution?: AgentExecution
            sources?: ResearchSource[]
            source?: ResearchSource
            findings?: ResearchFinding[]
            finding?: ResearchFinding
            claims?: VerifiedClaimItem[]
            sources_discovered?: number
            sources_accepted?: number
            sources_rejected?: number
            claims_extracted?: number
            claims_verified?: number
            iterations?: number
            count?: number
            message?: string
            agent_name?: string
          }

          if (parsed.type === 'heartbeat') {
            return
          }

          if (parsed.status) {
            setProjectStatus(parsed.status)
          }

          if (parsed.status === 'failed' && parsed.error_message) {
            setError(parsed.error_message)
          }

          if (parsed.type === 'sources_discovered' && parsed.count !== undefined) {
            setLiveCounters((prev) => ({ ...prev, sourcesDiscovered: parsed.count! }))
          } else if (parsed.type === 'sources_accepted' && parsed.count !== undefined) {
            setLiveCounters((prev) => ({ ...prev, sourcesAccepted: parsed.count! }))
          } else if (parsed.type === 'sources_rejected' && parsed.count !== undefined) {
            setLiveCounters((prev) => ({ ...prev, sourcesRejected: parsed.count! }))
          }

          if (parsed.type === 'snapshot') {
            setLiveCounters((prev) => ({
              sourcesDiscovered: parsed.sources_discovered ?? prev.sourcesDiscovered,
              sourcesAccepted: parsed.sources_accepted ?? prev.sourcesAccepted,
              sourcesRejected: parsed.sources_rejected ?? prev.sourcesRejected,
              claimsExtracted: parsed.claims_extracted ?? prev.claimsExtracted,
              claimsVerified: parsed.claims_verified ?? prev.claimsVerified,
              iterations: parsed.iterations ?? prev.iterations,
            }))
          }

          if (Array.isArray(parsed.claims)) {
            setClaims(parsed.claims)
          }

          if (Array.isArray(parsed.executions)) {
            setExecutions(parsed.executions)
            const newEvents: ActivityEvent[] = []
            for (const exec of parsed.executions) {
              const key = `${exec.id}:${exec.status}:${exec.tasks_completed}`
              if (!seenExecutionKeysRef.current.has(key)) {
                seenExecutionKeysRef.current.add(key)
                newEvents.push({
                  id: `${exec.id}-${exec.status}-${Date.now()}`,
                  timestamp: exec.completed_at || exec.started_at || new Date().toISOString(),
                  agent_name: exec.agent_name,
                  message: `Status: ${exec.status} (${exec.tasks_completed} tasks${exec.duration_ms != null ? `, ${exec.duration_ms} ms` : ''})`,
                })
              }
            }
            if (newEvents.length > 0) {
              setActivityLog((prev) => [...newEvents.reverse(), ...prev])
            }
          } else if (parsed.execution) {
            const incoming = parsed.execution
            setExecutions((prev) => {
              const idx = prev.findIndex((item) => item.id === incoming.id)
              if (idx >= 0) {
                const copy = [...prev]
                copy[idx] = incoming
                return copy
              }
              return [...prev, incoming]
            })
          }

          if (Array.isArray(parsed.sources)) {
            setSources(parsed.sources)
            void fetchSourceEvaluationsAndClaims(projectId)
          } else if (parsed.source) {
            const incomingSource = parsed.source
            setSources((prev) =>
              prev.some((s) => s.id === incomingSource.id)
                ? prev
                : [...prev, incomingSource],
            )
          }

          if (Array.isArray(parsed.findings)) {
            setFindings(parsed.findings)
          } else if (parsed.finding) {
            const incomingFinding = parsed.finding
            setFindings((prev) =>
              prev.some((f) => f.id === incomingFinding.id)
                ? prev
                : [...prev, incomingFinding],
            )
          }

          if (parsed.message) {
            setActivityLog((prev) => [
              {
                id: `${Date.now()}-${prev.length}`,
                timestamp: new Date().toISOString(),
                agent_name: parsed.agent_name || 'orchestrator',
                message: parsed.message as string,
              },
              ...prev,
            ])
          }

          if (
            parsed.status === 'completed' ||
            parsed.status === 'failed' ||
            parsed.status === 'cancelled'
          ) {
            void fetchSourceEvaluationsAndClaims(projectId)
            closeStream()
          }
        } catch {
          // Ignore malformed keep-alive or non-JSON SSE frames
        }
      }

      eventSource.onerror = () => {
        closeStream()
      }

      return () => {
        closeStream()
      }
    },
    [closeStream, fetchSourceEvaluationsAndClaims],
  )

  useEffect(() => {
    return () => {
      closeStream()
    }
  }, [closeStream])

  useEffect(() => {
    if (!urlProjectId) return

    let active = true
    async function loadProject(projectId: string) {
      setError(null)
      seenExecutionKeysRef.current.clear()
      try {
        const [project, execList, sourceList] = await Promise.all([
          apiRequest<ProjectPayloadResponse>(
            `/api/v1/projects/${encodeURIComponent(projectId)}`,
          ),
          apiRequest<AgentExecution[]>(
            `/api/v1/projects/${encodeURIComponent(projectId)}/executions`,
          ).catch(() => []),
          apiRequest<ResearchSource[]>(
            `/api/v1/projects/${encodeURIComponent(projectId)}/sources`,
          ).catch(() => []),
        ])
        if (!active) return
        setActiveProjectId(project.id)
        setProjectStatus(project.status)
        if (project.error_message) setError(project.error_message)
        if (project.query) setQuery(project.query)
        setExecutions(execList)
        setSources(sourceList)
        if (project.findings) setFindings(project.findings)

        await fetchSourceEvaluationsAndClaims(project.id)

        if (
          project.status !== 'completed' &&
          project.status !== 'failed' &&
          project.status !== 'cancelled'
        ) {
          connectToProjectStream(project.id)
        }
      } catch (err) {
        if (!active) return
        setError(
          err instanceof Error
            ? err.message
            : 'Unable to load project details from the backend.',
        )
      }
    }

    void loadProject(urlProjectId)

    return () => {
      active = false
    }
  }, [urlProjectId, connectToProjectStream, fetchSourceEvaluationsAndClaims])

  const handleModeSelect = (selected: ResearchMode) => {
    setMode(selected)
    if (selected === 'quick') {
      setMaxReviewLoops(1)
      setMaxExecutionSeconds(90)
    } else if (selected === 'standard') {
      setMaxReviewLoops(1)
      setMaxExecutionSeconds(180)
    } else {
      setMaxReviewLoops(2)
      setMaxExecutionSeconds(300)
    }
  }

  const toggleSourcePreference = (catId: string) => {
    setSourcePreferences((prev) =>
      prev.includes(catId) ? prev.filter((id) => id !== catId) : [...prev, catId],
    )
  }

  const handleLaunch = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setError(null)
    seenExecutionKeysRef.current.clear()

    const trimmedQuery = query.trim()
    if (!trimmedQuery) {
      setError('Please enter a research topic or question before launching.')
      return
    }

    setIsLaunching(true)
    try {
      const created = await apiRequest<ProjectPayloadResponse>(
        '/api/v1/projects',
        {
          method: 'POST',
          body: JSON.stringify({
            title: trimmedQuery.slice(0, 120),
            query: trimmedQuery,
            config: {
              mode,
              depth: mode === 'deep' ? 'deep' : 'standard',
              max_review_loops: maxReviewLoops,
              max_execution_seconds: maxExecutionSeconds,
              include_rag: includeRag,
              source_preferences: sourcePreferences,
              language,
            },
          }),
        },
      )

      runStartedAtRef.current = Date.now()
      setElapsedSeconds(0)
      setActiveProjectId(created.id)
      setProjectStatus(created.status)
      setExecutions([])
      setSources([])
      setEvaluations([])
      setClaims([])
      setFindings([])
      setLiveCounters({
        sourcesDiscovered: 0,
        sourcesAccepted: 0,
        sourcesRejected: 0,
        claimsExtracted: 0,
        claimsVerified: 0,
        iterations: 0,
      })
      setActivityLog([
        {
          id: `init-${Date.now()}`,
          timestamp: new Date().toISOString(),
          agent_name: 'orchestrator',
          message: `Investigation created (${created.id}) in ${mode.toUpperCase()} mode. Starting 11-role LangGraph pipeline...`,
        },
      ])

      await apiRequest<{ project_id: string; status: string }>(
        `/api/v1/projects/${encodeURIComponent(created.id)}/run`,
        { method: 'POST' },
      )

      connectToProjectStream(created.id)
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to reach Synaphex backend API. Start the FastAPI server to run investigations.',
      )
    } finally {
      setIsLaunching(false)
    }
  }

  const handleCancelRun = async () => {
    if (!activeProjectId) return
    setIsCancelling(true)
    try {
      await apiRequest<{ project_id: string; status: string }>(
        `/api/v1/projects/${encodeURIComponent(activeProjectId)}/cancel`,
        { method: 'POST' },
      )
      setProjectStatus('cancelled')
      closeStream()
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Unable to cancel active run.',
      )
    } finally {
      setIsCancelling(false)
    }
  }

  const displayedSources = useMemo(() => {
    if (evaluations.length > 0) {
      if (sourceFilter === 'accepted') {
        return evaluations.filter((e) => e.status === 'accepted')
      }
      if (sourceFilter === 'rejected') {
        return evaluations.filter((e) => e.status === 'rejected')
      }
      return evaluations
    }
    return sources.map((s) => ({
      id: s.id,
      url: s.url,
      canonical_url: s.canonical_url || s.url,
      title: s.title,
      domain: s.domain,
      snippet: s.snippet,
      source_category: s.source_category || s.source_type,
      provider: s.provider || 'web',
      status: 'accepted' as const,
      relevance_score: s.relevance_score ?? 1.0,
      credibility_score: s.credibility_score ?? null,
      decision_reason:
        s.decision_reason || 'Accepted by SourceRelevanceEngine.',
    }))
  }, [evaluations, sources, sourceFilter])

  const isActiveRun =
    projectStatus !== null &&
    !['completed', 'failed', 'cancelled', 'pending'].includes(projectStatus)

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#3B5BDB]">
            Workspace
          </p>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-[#1A202C] sm:text-3xl">
            Research Workspace
          </h1>
          <p className="mt-1 text-sm text-[#4A5568]">
            Configure multi-agent investigation modes, guardrails, and inspect live source & claim verification.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {activeProjectId && isActiveRun && (
            <button
              type="button"
              onClick={() => void handleCancelRun()}
              disabled={isCancelling}
              className="clay-button-secondary !border-[#FA5252]/30 !text-[#B91C1C]"
            >
              <StopCircle className="h-4 w-4" />
              {isCancelling ? 'Cancelling...' : 'Cancel Run'}
            </button>
          )}
          {activeProjectId && projectStatus === 'completed' && (
            <Link
              to={`/reports/${encodeURIComponent(activeProjectId)}`}
              className="clay-button-primary shrink-0"
            >
              View Full Report
              <ArrowRight className="h-4 w-4" />
            </Link>
          )}
        </div>
      </div>

      {/* Prominent Completion Banner */}
      {activeProjectId && projectStatus === 'completed' && (
        <div className="glass-panel flex flex-col items-start justify-between gap-4 border border-[#0CA678]/30 bg-[#0CA678]/[0.06] p-5 sm:flex-row sm:items-center">
          <div>
            <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#0CA678]">
              Investigation Complete
            </p>
            <p className="mt-1 text-sm font-medium text-[#1A202C]">
              All agents finished, validated citations, and generated your scored research report.
            </p>
          </div>
          <Link
            to={`/reports/${encodeURIComponent(activeProjectId)}`}
            className="clay-button-primary shrink-0"
          >
            View Full Report
            <ArrowRight className="h-4 w-4" />
          </Link>
        </div>
      )}

      {/* Research Launcher */}
      <section className="clay-card p-6 sm:p-7">
        <div className="mb-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#3B5BDB]/10 text-[#3B5BDB]">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-base font-bold text-[#1A202C]">
                Research Launcher
              </h2>
              <p className="text-xs text-[#4A5568]">
                Select mode, iteration limits, source preferences, language, and private RAG scope.
              </p>
            </div>
          </div>

          {projectStatus && (
            <span className="rounded-full border border-[#3B5BDB]/20 bg-[#3B5BDB]/10 px-3 py-1 font-mono text-xs font-medium capitalize text-[#3B5BDB]">
              Stage: {projectStatus}
            </span>
          )}
        </div>

        {error && (
          <div
            role="alert"
            className="mb-5 flex items-start gap-2.5 rounded-2xl border border-[#FA5252]/30 bg-[#FA5252]/10 px-4 py-3 text-xs leading-relaxed text-[#B91C1C]"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#FA5252]" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleLaunch} className="space-y-5">
          <div>
            <label
              htmlFor="workspace-query"
              className="mb-1.5 block font-mono text-xs font-semibold uppercase tracking-wide text-[#4A5568]"
            >
              Investigation Topic
            </label>
            <textarea
              id="workspace-query"
              rows={3}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g., Analyse enterprise adoption, regulatory milestones, and compute bottlenecks for AI in India by 2030..."
              className="w-full resize-none rounded-2xl border border-[#CBD5E1]/90 bg-white px-4 py-3.5 text-sm leading-relaxed text-[#1A202C] placeholder:text-[#94A3B8] focus:border-[#4C6EF5] focus:ring-4 focus:ring-[#4C6EF5]/10 focus:outline-none"
            />
          </div>

          {/* Controls Strip */}
          <div className="glass-panel grid gap-4 !rounded-2xl p-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <span className="mb-1.5 block font-mono text-[11px] font-semibold uppercase tracking-wide text-[#4A5568]">
                Research Mode
              </span>
              <div className="inline-flex w-full rounded-xl border border-[#CBD5E1]/80 bg-white/85 p-1">
                {(['quick', 'standard', 'deep'] as const).map((option) => (
                  <button
                    key={option}
                    type="button"
                    onClick={() => handleModeSelect(option)}
                    className={`flex-1 rounded-lg px-2.5 py-1.5 text-xs font-semibold capitalize transition-all ${
                      mode === option
                        ? 'bg-[#3B5BDB] text-white shadow-sm'
                        : 'text-[#4A5568] hover:text-[#1A202C]'
                    }`}
                  >
                    {option}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <span className="mb-1.5 block font-mono text-[11px] font-semibold uppercase tracking-wide text-[#4A5568]">
                Max Review Loops
              </span>
              <div className="inline-flex w-full rounded-xl border border-[#CBD5E1]/80 bg-white/85 p-1">
                {([1, 2, 3] as const).map((count) => (
                  <button
                    key={count}
                    type="button"
                    onClick={() => setMaxReviewLoops(count)}
                    className={`flex-1 rounded-lg px-2 py-1.5 font-mono text-xs font-semibold transition-all ${
                      maxReviewLoops === count
                        ? 'bg-[#3B5BDB] text-white shadow-sm'
                        : 'text-[#4A5568] hover:text-[#1A202C]'
                    }`}
                  >
                    {count}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label
                htmlFor="time-limit-select"
                className="mb-1.5 block font-mono text-[11px] font-semibold uppercase tracking-wide text-[#4A5568]"
              >
                Time Limit &amp; Language
              </label>
              <div className="flex gap-2">
                <select
                  id="time-limit-select"
                  value={maxExecutionSeconds}
                  onChange={(e) => setMaxExecutionSeconds(Number(e.target.value))}
                  className="flex-1 rounded-xl border border-[#CBD5E1]/80 bg-white/90 px-2.5 py-1.5 font-mono text-xs text-[#1A202C]"
                >
                  <option value={90}>90s</option>
                  <option value={180}>180s</option>
                  <option value={300}>300s</option>
                </select>
                <select
                  aria-label="Report output language"
                  value={language}
                  onChange={(e) => setLanguage(e.target.value as 'en' | 'hi')}
                  className="rounded-xl border border-[#CBD5E1]/80 bg-white/90 px-2.5 py-1.5 font-mono text-xs text-[#1A202C]"
                >
                  <option value="en">EN</option>
                  <option value="hi">HI (हिन्दी)</option>
                </select>
              </div>
            </div>

            <div className="flex items-center justify-between gap-3 rounded-xl border border-white/80 bg-white/75 px-3.5 py-2.5">
              <div className="flex items-center gap-2">
                <Database className="h-4 w-4 text-[#3B5BDB]" />
                <span className="text-xs font-semibold text-[#1A202C]">
                  Private Docs (RAG)
                </span>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={includeRag}
                aria-label="Include Uploaded Documents (RAG)"
                onClick={() => setIncludeRag((prev) => !prev)}
                className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors ${
                  includeRag
                    ? 'border-[#3B5BDB] bg-[#3B5BDB]'
                    : 'border-[#CBD5E1] bg-[#E2E8F0]'
                }`}
              >
                <span
                  className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform ${
                    includeRag ? 'translate-x-6' : 'translate-x-1'
                  }`}
                />
              </button>
            </div>
          </div>

          {/* Source Category Preferences */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-[11px] font-semibold uppercase tracking-wide text-[#4A5568]">
              Source Focus:
            </span>
            {SOURCE_CATEGORY_OPTIONS.map((cat) => {
              const active = sourcePreferences.includes(cat.id)
              return (
                <button
                  key={cat.id}
                  type="button"
                  onClick={() => toggleSourcePreference(cat.id)}
                  className={`rounded-full px-3 py-1 text-[11px] font-semibold transition-all ${
                    active
                      ? 'border border-[#3B5BDB]/30 bg-[#3B5BDB]/10 text-[#3B5BDB]'
                      : 'border border-[#CBD5E1]/80 bg-white text-[#4A5568]'
                  }`}
                >
                  {cat.label}
                </button>
              )
            })}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <p className="font-mono text-xs text-[#4A5568]">
              Pipeline: <span className="text-[#1A202C]">11-Role LangGraph + SSE /stream</span>
            </p>
            <button
              type="submit"
              disabled={isLaunching}
              className="clay-button-primary disabled:cursor-not-allowed disabled:opacity-70"
            >
              {isLaunching ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Launching...
                </>
              ) : (
                <>
                  <Play className="h-4 w-4" />
                  Launch Investigation
                </>
              )}
            </button>
          </div>
        </form>
      </section>

      {/* Live Execution Telemetry Counters */}
      <section aria-label="Live telemetry counters" className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {[
          { label: 'Sources Discovered', value: liveCounters.sourcesDiscovered },
          { label: 'Sources Accepted', value: liveCounters.sourcesAccepted },
          { label: 'Claims Extracted', value: liveCounters.claimsExtracted },
          { label: 'Claims Verified', value: liveCounters.claimsVerified },
          { label: 'Iterations', value: liveCounters.iterations },
          { label: 'Elapsed Time', value: `${elapsedSeconds}s` },
        ].map((metric) => (
          <div key={metric.label} className="clay-card px-4 py-3">
            <p className="font-mono text-[10px] font-semibold uppercase tracking-wide text-[#4A5568]">
              {metric.label}
            </p>
            <p className="mt-1 flex items-center gap-1.5 font-mono text-lg font-bold text-[#1A202C]">
              {metric.label === 'Elapsed Time' && <Clock className="h-4 w-4 text-[#3B5BDB]" />}
              {metric.value}
            </p>
          </div>
        ))}
      </section>

      {/* Live 11-Role Multi-Agent Monitor */}
      <AgentMonitor
        executions={executions}
        isConnected={isStreamConnected}
        projectStatus={projectStatus}
      />

      {/* Explorer Views Tabs */}
      <section className="clay-card p-6 sm:p-7">
        <div className="mb-5 flex flex-wrap items-center gap-2 border-b border-[#E2E8F0] pb-4">
          {(
            [
              {
                id: 'activity',
                label: 'Live Activity Feed',
                count: activityLog.length,
                icon: Activity,
              },
              {
                id: 'sources',
                label: 'Source Explorer',
                count: displayedSources.length,
                icon: Globe,
              },
              {
                id: 'evidence',
                label: 'Evidence Explorer',
                count: claims.length,
                icon: ShieldCheck,
              },
              {
                id: 'findings',
                label: 'Findings',
                count: findings.length,
                icon: FileSearch,
              },
            ] as const
          ).map((tab) => {
            const Icon = tab.icon
            const isActive = activeTab === tab.id
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition-all ${
                  isActive
                    ? 'bg-[#3B5BDB] text-white shadow-sm'
                    : 'bg-[#F8FAFC] text-[#4A5568] hover:bg-white hover:text-[#1A202C]'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{tab.label}</span>
                <span
                  className={`rounded-full px-2 py-0.5 font-mono text-[10px] ${
                    isActive
                      ? 'bg-white/20 text-white'
                      : 'bg-[#E2E8F0] text-[#4A5568]'
                  }`}
                >
                  {tab.count}
                </span>
              </button>
            )
          })}
        </div>

        {activeTab === 'activity' &&
          (activityLog.length === 0 ? (
            <EmptyTabState />
          ) : (
            <ul className="space-y-3">
              {activityLog.map((item) => (
                <li
                  key={item.id}
                  className="rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-[#3B5BDB]">
                      {item.agent_name}
                    </span>
                    <span className="font-mono text-[11px] text-[#4A5568]">
                      {new Date(item.timestamp).toLocaleTimeString()}
                    </span>
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-[#1A202C]">
                    {item.message}
                  </p>
                </li>
              ))}
            </ul>
          ))}

        {activeTab === 'sources' && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs text-[#4A5568]">
                <Filter className="h-3.5 w-3.5" />
                <span>Filter evaluation status:</span>
              </div>
              <div className="flex gap-2">
                {(['all', 'accepted', 'rejected'] as const).map((f) => (
                  <button
                    key={f}
                    type="button"
                    onClick={() => setSourceFilter(f)}
                    className={`rounded-full px-3 py-1 font-mono text-[11px] font-semibold capitalize ${
                      sourceFilter === f
                        ? 'bg-[#3B5BDB] text-white'
                        : 'border border-[#CBD5E1] bg-white text-[#4A5568]'
                    }`}
                  >
                    {f}
                  </button>
                ))}
              </div>
            </div>

            {displayedSources.length === 0 ? (
              <EmptyTabState />
            ) : (
              <div className="grid gap-4 md:grid-cols-2">
                {displayedSources.map((src) => {
                  const isAccepted = src.status === 'accepted'
                  return (
                    <article
                      key={`${src.id}-${src.status}`}
                      className={`rounded-2xl border p-4 ${
                        isAccepted
                          ? 'border-[#0CA678]/25 bg-[#F8FAFC]'
                          : 'border-[#FA5252]/25 bg-[#FFF5F5]/60'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono text-[11px] font-medium text-[#3B5BDB]">
                          {src.domain} · {src.provider}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <span className="rounded-full border border-[#CBD5E1] bg-white px-2 py-0.5 font-mono text-[10px] uppercase text-[#4A5568]">
                            {src.source_category}
                          </span>
                          <span
                            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                              isAccepted
                                ? 'bg-[#0CA678]/15 text-[#0CA678]'
                                : 'bg-[#FA5252]/15 text-[#B91C1C]'
                            }`}
                          >
                            {isAccepted ? (
                              <CheckCircle2 className="h-3 w-3" />
                            ) : (
                              <XCircle className="h-3 w-3" />
                            )}
                            {src.status}
                          </span>
                        </div>
                      </div>
                      <a
                        href={src.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-1.5 inline-flex items-center gap-1.5 text-sm font-semibold text-[#1A202C] hover:text-[#3B5BDB] hover:underline"
                      >
                        <span>{src.title || src.url}</span>
                        <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                      </a>
                      <p className="mt-2 line-clamp-2 text-xs leading-relaxed text-[#4A5568]">
                        {src.snippet}
                      </p>
                      <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-[#E2E8F0] pt-2 font-mono text-[10px] text-[#4A5568]">
                        <span>Relevance: {(src.relevance_score ?? 0).toFixed(2)}</span>
                        {src.credibility_score != null && (
                          <span>Credibility: {src.credibility_score.toFixed(2)}</span>
                        )}
                      </div>
                      <p className="mt-1.5 text-[11px] text-[#4A5568]">
                        <strong>Reason:</strong> {src.decision_reason}
                      </p>
                    </article>
                  )
                })}
              </div>
            )}
          </div>
        )}

        {activeTab === 'evidence' &&
          (claims.length === 0 ? (
            <EmptyTabState />
          ) : (
            <div className="space-y-3">
              {claims.map((claim) => {
                const label = claim.verification_label || claim.verification_status
                return (
                  <article
                    key={claim.id}
                    className="rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded-full bg-[#3B5BDB]/10 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-[#3B5BDB]">
                          {label}
                        </span>
                        {claim.entity && (
                          <span className="rounded-full border border-[#CBD5E1] bg-white px-2 py-0.5 font-mono text-[10px] text-[#4A5568]">
                            {claim.entity}
                          </span>
                        )}
                        {claim.metric_value && (
                          <span className="rounded-full border border-[#CBD5E1] bg-white px-2 py-0.5 font-mono text-[10px] text-[#1A202C]">
                            {claim.metric_value}
                          </span>
                        )}
                        {claim.timeframe && (
                          <span className="font-mono text-[10px] text-[#4A5568]">
                            {claim.timeframe}
                          </span>
                        )}
                      </div>
                      <span className="font-mono text-[11px] font-semibold text-[#0CA678]">
                        Confidence: {(claim.confidence_score * 100).toFixed(0)}%
                      </span>
                    </div>
                    <p className="mt-2 text-xs font-medium leading-relaxed text-[#1A202C]">
                      {claim.claim_text}
                    </p>
                    {claim.supporting_passage && (
                      <blockquote className="mt-2 border-l-2 border-[#3B5BDB]/40 pl-3 text-[11px] italic text-[#4A5568]">
                        “{claim.supporting_passage}”
                      </blockquote>
                    )}
                    {claim.contradiction_notes && (
                      <p className="mt-2 text-[11px] text-[#4A5568]">
                        {claim.contradiction_notes}
                      </p>
                    )}
                  </article>
                )
              })}
            </div>
          ))}

        {activeTab === 'findings' &&
          (findings.length === 0 ? (
            <EmptyTabState />
          ) : (
            <div className="space-y-3">
              {findings.map((finding) => (
                <article
                  key={finding.id}
                  className="rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-[#3B5BDB]">
                        {finding.agent_name}
                      </span>
                      <span className="rounded-full bg-white px-2.5 py-0.5 font-mono text-[10px] text-[#4A5568]">
                        {finding.category}
                      </span>
                    </div>
                    <span className="rounded-full border border-[#0CA678]/25 bg-[#0CA678]/10 px-2.5 py-0.5 font-mono text-[10px] font-medium capitalize text-[#0CA678]">
                      {finding.confidence_level}
                    </span>
                  </div>
                  <p className="mt-2 text-xs leading-relaxed text-[#1A202C]">
                    {finding.finding_text}
                  </p>
                </article>
              ))}
            </div>
          ))}
      </section>
    </div>
  )
}

function EmptyTabState() {
  return (
    <div className="rounded-2xl border border-dashed border-[#CBD5E1] bg-[#F8FAFC]/80 px-6 py-10 text-center">
      <p className="text-sm text-[#4A5568]">
        Start an investigation to view real-time agent events, evaluated sources, and verified claims.
      </p>
    </div>
  )
}
