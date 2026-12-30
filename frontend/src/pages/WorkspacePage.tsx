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
import { ClayProgressStrip, ClayToggle } from '../components/ClayPrimitives'
import { triggerNotificationRefresh } from '../lib/notifications'
import { API_BASE_URL, apiRequest } from '../lib/api'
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
  created_at?: string
  completed_at?: string | null
  config?: {
    mode?: ResearchMode
    max_review_loops?: 1 | 2 | 3
    max_execution_seconds?: number
    language?: 'en' | 'hi'
    include_rag?: boolean
    source_preferences?: string[]
  }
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
  const [searchParams, setSearchParams] = useSearchParams()
  const locationState = (location.state as { initialQuery?: string } | null) ?? null
  const urlProjectId = searchParams.get('projectId')

  const [query, setQuery] = useState(
    () => locationState?.initialQuery?.trim() || '',
  )
  const [mode, setMode] = useState<ResearchMode>('standard')
  const [maxReviewLoops, setMaxReviewLoops] = useState<1 | 2 | 3>(2)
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
    claimsRejected: 0,
    iterations: 0,
    qualityScore: null as number | null,
    qualityGate: null as string | null,
    activeAgent: null as string | null,
    activeTask: null as string | null,
    progressPercent: null as number | null,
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
        claimsRejected: claimList.filter((c) =>
          ['unsupported', 'unverified', 'conflicting', 'contradicted', 'outdated'].includes(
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
    async (projectId: string) => {
      closeStream()

      try {
        const { ticket } = await apiRequest<{ ticket: string }>(
          `/api/v1/projects/${encodeURIComponent(projectId)}/stream-ticket`,
          { method: 'POST' },
        )
        const streamUrl = `${API_BASE_URL}/api/v1/projects/${encodeURIComponent(projectId)}/stream?ticket=${encodeURIComponent(ticket)}`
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
            claims_rejected?: number
            active_agent?: string | null
            active_task?: string | null
            quality_gate?: string | null
            quality_score?: number | null
            progress_percent?: number | null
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
              claimsRejected: parsed.claims_rejected ?? prev.claimsRejected,
              iterations: parsed.iterations ?? prev.iterations,
              qualityScore: parsed.quality_score ?? prev.qualityScore,
              qualityGate: parsed.quality_gate ?? prev.qualityGate,
              activeAgent: parsed.active_agent ?? prev.activeAgent,
              activeTask: parsed.active_task ?? prev.activeTask,
              progressPercent: parsed.progress_percent ?? prev.progressPercent,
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
            triggerNotificationRefresh()
            closeStream()
          }
        } catch {
          // Ignore malformed keep-alive or non-JSON SSE frames
        }
      }

        eventSource.onerror = () => {
          closeStream()
        }
      } catch {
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
        if (project.config) {
          if (project.config.mode) setMode(project.config.mode)
          if (project.config.max_review_loops) setMaxReviewLoops(project.config.max_review_loops)
          if (project.config.max_execution_seconds) setMaxExecutionSeconds(project.config.max_execution_seconds)
          if (project.config.language) setLanguage(project.config.language)
          if (typeof project.config.include_rag === 'boolean') setIncludeRag(project.config.include_rag)
          if (Array.isArray(project.config.source_preferences)) {
            setSourcePreferences(project.config.source_preferences)
          }
        }
        setExecutions(execList)
        setSources(sourceList)
        if (project.findings) setFindings(project.findings)

        const startIso = execList[0]?.started_at || project.created_at
        if (startIso) {
          const startMs = new Date(startIso).getTime()
          if (!Number.isNaN(startMs)) {
            runStartedAtRef.current = startMs
            const endMs = project.completed_at
              ? new Date(project.completed_at).getTime()
              : Date.now()
            if (!Number.isNaN(endMs) && endMs >= startMs) {
              setElapsedSeconds(Math.floor((endMs - startMs) / 1000))
            }
          }
        }

        await fetchSourceEvaluationsAndClaims(project.id)

        if (
          project.status !== 'completed' &&
          project.status !== 'failed' &&
          project.status !== 'cancelled'
        ) {
          void connectToProjectStream(project.id)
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
      setMaxReviewLoops(2)
      setMaxExecutionSeconds(180)
    } else {
      setMaxReviewLoops(3)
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
      setSearchParams({ projectId: created.id }, { replace: true })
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
        claimsRejected: 0,
        iterations: 0,
        qualityScore: null,
        qualityGate: null,
        activeAgent: 'Research Planner',
        activeTask: 'Decomposing query into validated research tracks',
        progressPercent: 0,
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

      void connectToProjectStream(created.id)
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
      triggerNotificationRefresh()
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

  const stageProgressPercent = useMemo(() => {
    if (projectStatus === 'completed') return 100
    if (liveCounters.progressPercent !== null) return liveCounters.progressPercent
    if (executions.length === 0) return 0
    const completedNames = new Set(
      executions
        .filter((e) => e.status === 'completed' || e.status === 'degraded')
        .map((e) => e.agent_name.toLowerCase()),
    )
    return Math.min(95, Math.round((completedNames.size / 8) * 100))
  }, [projectStatus, liveCounters.progressPercent, executions])

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <span className="clay-pill bg-white font-mono text-[11px] uppercase tracking-wider text-[#5B21B6]">
            Workspace
          </span>
          <h1 className="mt-2.5 text-2xl font-extrabold tracking-tight text-[#111827] sm:text-3xl">
            Research Workspace
          </h1>
          <p className="mt-1 text-sm text-[#4B5563]">
            Configure multi-agent investigation modes, guardrails, and inspect live source &amp; claim verification.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {activeProjectId && isActiveRun && (
            <button
              type="button"
              onClick={() => void handleCancelRun()}
              disabled={isCancelling}
              className="clay-magenta clay-interactive inline-flex items-center gap-2 whitespace-nowrap !rounded-full px-5 py-2.5 text-sm font-bold text-white cursor-pointer disabled:opacity-65"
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
        <div className="clay-hero flex flex-col items-start justify-between gap-4 p-6 sm:flex-row sm:items-center">
          <div>
            <span className="clay-pill bg-white/20 font-mono text-[11px] uppercase tracking-wider text-white">
              Investigation Complete
            </span>
            <p className="mt-2 text-sm font-bold text-white">
              All agents finished, validated citations, and generated your scored research report.
            </p>
          </div>
          <Link
            to={`/reports/${encodeURIComponent(activeProjectId)}`}
            className="clay-button-secondary shrink-0"
          >
            View Full Report
            <ArrowRight className="h-4 w-4" />
          </Link>
        </div>
      )}

      {/* Prominent Research Failure Banner */}
      {activeProjectId && projectStatus === 'failed' && (
        <div
          role="alert"
          className="clay-card border-2 border-[#FF2A85]/40 bg-[#FFF1F2] p-6"
        >
          <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
            <div>
              <span className="clay-pill bg-[#FF2A85] font-mono text-[11px] uppercase tracking-wider text-white">
                Research Execution Failed
              </span>
              <p className="mt-2 text-sm font-bold text-[#9D174D]">
                {error ||
                  'Investigation halted because no credible sources were retrieved or verified. Check search provider status or refine the research query and retry.'}
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Research Launcher */}
      <section className="clay-card p-6 sm:p-7">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#5B21B6] text-white shadow-[inset_3px_3px_6px_rgba(255,255,255,0.3)]">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-extrabold text-[#111827]">
                Research Launcher
              </h2>
              <p className="text-xs text-[#4B5563]">
                Select mode, iteration limits, source preferences, language, and private RAG scope.
              </p>
            </div>
          </div>

          {projectStatus && (
            <span className="clay-pill bg-[#00E5FF] font-mono text-xs capitalize text-[#111827]">
              Stage: {projectStatus}
            </span>
          )}
        </div>

        {error && (
          <div
            role="alert"
            className="mb-5 flex items-start gap-2.5 rounded-2xl bg-[#FF2A85]/12 px-4 py-3 text-xs font-semibold leading-relaxed text-[#9D174D]"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#D91468]" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleLaunch} className="space-y-5">
          <div>
            <label
              htmlFor="workspace-query"
              className="mb-1.5 block font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
            >
              Investigation Topic
            </label>
            <textarea
              id="workspace-query"
              rows={3}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g., Analyse enterprise adoption, regulatory milestones, and compute bottlenecks for AI in India by 2030..."
              className="clay-input resize-none px-4 py-3.5 text-sm leading-relaxed placeholder:text-[#9CA3AF]"
            />
          </div>

          {/* Controls Strip */}
          <div className="glass-panel grid gap-4 p-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <span className="mb-1.5 block font-mono text-[11px] font-bold uppercase tracking-wide text-[#4B5563]">
                Research Mode
              </span>
              <div className="inline-flex w-full rounded-full bg-white p-1 shadow-[inset_3px_3px_6px_rgba(17,24,39,0.06)]">
                {(['quick', 'standard', 'deep'] as const).map((option) => (
                  <button
                    key={option}
                    type="button"
                    onClick={() => handleModeSelect(option)}
                    className={`flex-1 rounded-full px-2.5 py-1.5 text-xs font-bold capitalize transition-all cursor-pointer ${
                      mode === option
                        ? 'bg-[#5B21B6] text-white shadow-sm'
                        : 'text-[#4B5563] hover:text-[#111827]'
                    }`}
                  >
                    {option}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <span className="mb-1.5 block font-mono text-[11px] font-bold uppercase tracking-wide text-[#4B5563]">
                Max Review Loops
              </span>
              <div className="inline-flex w-full rounded-full bg-white p-1 shadow-[inset_3px_3px_6px_rgba(17,24,39,0.06)]">
                {([1, 2, 3] as const).map((count) => (
                  <button
                    key={count}
                    type="button"
                    onClick={() => setMaxReviewLoops(count)}
                    className={`flex-1 rounded-full px-2 py-1.5 font-mono text-xs font-bold transition-all cursor-pointer ${
                      maxReviewLoops === count
                        ? 'bg-[#5B21B6] text-white shadow-sm'
                        : 'text-[#4B5563] hover:text-[#111827]'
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
                className="mb-1.5 block font-mono text-[11px] font-bold uppercase tracking-wide text-[#4B5563]"
              >
                Time Limit &amp; Language
              </label>
              <div className="flex gap-2">
                <select
                  id="time-limit-select"
                  value={maxExecutionSeconds}
                  onChange={(e) => setMaxExecutionSeconds(Number(e.target.value))}
                  className="clay-input flex-1 px-3 py-2 font-mono text-xs font-bold"
                >
                  <option value={90}>90s</option>
                  <option value={180}>180s</option>
                  <option value={300}>300s</option>
                </select>
                <select
                  aria-label="Report output language"
                  value={language}
                  onChange={(e) => setLanguage(e.target.value as 'en' | 'hi')}
                  className="clay-input w-28 px-3 py-2 font-mono text-xs font-bold"
                >
                  <option value="en">EN</option>
                  <option value="hi">HI (हिन्दी)</option>
                </select>
              </div>
            </div>

            <div className="flex items-center justify-between gap-3 rounded-2xl bg-white/85 px-4 py-2.5 shadow-[inset_3px_3px_6px_rgba(255,255,255,0.9)]">
              <div className="flex items-center gap-2">
                <Database className="h-4 w-4 text-[#5B21B6]" />
                <span className="text-xs font-bold text-[#111827]">
                  Private Docs (RAG)
                </span>
              </div>
              <ClayToggle
                checked={includeRag}
                onChange={() => setIncludeRag((prev) => !prev)}
                ariaLabel="Include Uploaded Documents (RAG)"
              />
            </div>
          </div>

          {/* Source Category Preferences */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-[11px] font-bold uppercase tracking-wide text-[#4B5563]">
              Source Focus:
            </span>
            {SOURCE_CATEGORY_OPTIONS.map((cat) => {
              const active = sourcePreferences.includes(cat.id)
              return (
                <button
                  key={cat.id}
                  type="button"
                  onClick={() => toggleSourcePreference(cat.id)}
                  className={`clay-interactive rounded-full px-3.5 py-1.5 text-[11px] font-bold cursor-pointer ${
                    active
                      ? 'bg-[#5B21B6] text-white shadow-sm'
                      : 'bg-white text-[#4B5563] shadow-[inset_2px_2px_5px_rgba(255,255,255,0.9),inset_-2px_-2px_5px_rgba(17,24,39,0.06)]'
                  }`}
                >
                  {cat.label}
                </button>
              )
            })}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <p className="font-mono text-xs text-[#4B5563]">
              Pipeline: <span className="font-bold text-[#111827]">11-Role LangGraph + SSE /stream</span>
            </p>
            <button
              type="submit"
              disabled={isLaunching || isActiveRun}
              className="clay-button-primary disabled:cursor-not-allowed disabled:opacity-65"
            >
              {isLaunching ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Launching...
                </>
              ) : isActiveRun ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Investigation Running...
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

      {/* Live Progress Strip */}
      <ClayProgressStrip
        title={
          projectStatus
            ? `Pipeline Progress — ${projectStatus.toUpperCase()}`
            : 'Pipeline Standing By'
        }
        subtitle={
          liveCounters.activeAgent
            ? `Active Agent: ${liveCounters.activeAgent}${liveCounters.activeTask ? ` — ${liveCounters.activeTask}` : ''}`
            : activeProjectId
              ? `Project ID: ${activeProjectId}`
              : 'Submit an investigation topic above to stream live agent telemetry.'
        }
        percent={stageProgressPercent}
        badgeText={
          liveCounters.qualityGate
            ? `${liveCounters.qualityGate}${liveCounters.qualityScore != null ? ` (${liveCounters.qualityScore.toFixed(0)}/100)` : ''}`
            : `${elapsedSeconds}s elapsed`
        }
      />

      {/* Live Execution Telemetry Counters */}
      <section
        aria-label="Live telemetry counters"
        className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8"
      >
        {[
          { label: 'Sources Discovered', value: liveCounters.sourcesDiscovered, accent: 'clay-card' },
          { label: 'Sources Accepted', value: liveCounters.sourcesAccepted, accent: 'clay-cyan' },
          { label: 'Claims Extracted', value: liveCounters.claimsExtracted, accent: 'clay-yellow' },
          { label: 'Claims Verified', value: liveCounters.claimsVerified, accent: 'clay-lilac' },
          { label: 'Claims Rejected', value: liveCounters.claimsRejected, accent: 'clay-card' },
          { label: 'Revision Cycles', value: liveCounters.iterations, accent: 'clay-card' },
          {
            label: 'Quality Score',
            value: liveCounters.qualityScore != null ? `${liveCounters.qualityScore.toFixed(0)}/100` : '—',
            accent: 'clay-cyan',
          },
          { label: 'Elapsed Time', value: `${elapsedSeconds}s`, accent: 'clay-magenta' },
        ].map((metric) => {
          const isMagenta = metric.accent === 'clay-magenta'
          return (
            <div key={metric.label} className={`${metric.accent} px-4 py-3.5`}>
              <p
                className={`font-mono text-[10px] font-bold uppercase tracking-wide ${
                  isMagenta ? 'text-white/90' : 'text-[#4B5563]'
                }`}
              >
                {metric.label}
              </p>
              <p
                className={`mt-1 flex items-center gap-1.5 font-mono text-lg font-extrabold ${
                  isMagenta ? 'text-white' : 'text-[#111827]'
                }`}
              >
                {metric.label === 'Elapsed Time' && (
                  <Clock className={`h-4 w-4 ${isMagenta ? 'text-white' : 'text-[#5B21B6]'}`} />
                )}
                {metric.value}
              </p>
            </div>
          )
        })}
      </section>

      {/* Live 11-Role Multi-Agent Monitor */}
      <AgentMonitor
        executions={executions}
        isConnected={isStreamConnected}
        projectStatus={projectStatus}
      />

      {/* Explorer Views Tabs */}
      <section className="clay-card p-6 sm:p-7">
        <div className="mb-5 flex flex-wrap items-center gap-2 border-b border-[#EDE9FE] pb-4">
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
                className={`clay-interactive inline-flex items-center gap-2 rounded-full px-4 py-2 text-xs font-bold cursor-pointer ${
                  isActive
                    ? 'bg-[#5B21B6] text-white shadow-[0_10px_20px_-6px_rgba(91,33,182,0.45)]'
                    : 'bg-[#F3F0FF] text-[#4B5563] hover:text-[#111827]'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{tab.label}</span>
                <span
                  className={`rounded-full px-2 py-0.5 font-mono text-[10px] ${
                    isActive
                      ? 'bg-white/20 text-white'
                      : 'bg-white text-[#5B21B6]'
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
                  className="rounded-3xl bg-[#F8F7FF] px-4 py-3.5 shadow-[inset_3px_3px_6px_rgba(255,255,255,0.9),inset_-3px_-3px_6px_rgba(91,33,182,0.06)]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-xs font-bold text-[#5B21B6]">
                      {item.agent_name}
                    </span>
                    <span className="font-mono text-[11px] text-[#4B5563]">
                      {new Date(item.timestamp).toLocaleTimeString()}
                    </span>
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-[#111827]">
                    {item.message}
                  </p>
                </li>
              ))}
            </ul>
          ))}

        {activeTab === 'sources' && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-bold text-[#4B5563]">
                <Filter className="h-3.5 w-3.5 text-[#5B21B6]" />
                <span>Filter evaluation status:</span>
              </div>
              <div className="flex gap-2">
                {(['all', 'accepted', 'rejected'] as const).map((f) => (
                  <button
                    key={f}
                    type="button"
                    onClick={() => setSourceFilter(f)}
                    className={`rounded-full px-3.5 py-1 font-mono text-[11px] font-bold capitalize cursor-pointer ${
                      sourceFilter === f
                        ? 'bg-[#5B21B6] text-white'
                        : 'bg-[#F3F0FF] text-[#4B5563]'
                    }`}
                  >
                    {f}
                  </button>
                ))}
              </div>
            </div>

            {displayedSources.length === 0 ? (
              <EmptyTabState
                message={
                  evaluations.length > 0 && sourceFilter === 'rejected'
                    ? 'No sources were rejected for this investigation.'
                    : undefined
                }
              />
            ) : (
              <div className="grid gap-4 md:grid-cols-2">
                {displayedSources.map((src) => {
                  const isAccepted = src.status === 'accepted'
                  return (
                    <article
                      key={`${src.id}-${src.status}`}
                      className={`rounded-3xl p-4 shadow-[inset_3px_3px_7px_rgba(255,255,255,0.9),inset_-3px_-3px_8px_rgba(17,24,39,0.06)] ${
                        isAccepted ? 'bg-[#F0FDFA]' : 'bg-[#FFF1F2]'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono text-[11px] font-bold text-[#5B21B6]">
                          {src.domain} · {src.provider}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <span className="rounded-full bg-white px-2.5 py-0.5 font-mono text-[10px] font-bold uppercase text-[#4B5563]">
                            {src.source_category}
                          </span>
                          <span
                            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold uppercase ${
                              isAccepted
                                ? 'bg-[#00E5FF]/35 text-[#111827]'
                                : 'bg-[#FF2A85] text-white'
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
                        className="mt-1.5 inline-flex items-center gap-1.5 text-sm font-bold text-[#111827] hover:text-[#5B21B6] hover:underline"
                      >
                        <span>{src.title || src.url}</span>
                        <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                      </a>
                      <p className="mt-2 line-clamp-2 text-xs leading-relaxed text-[#4B5563]">
                        {src.snippet}
                      </p>
                      <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-white pt-2 font-mono text-[10px] font-bold text-[#4B5563]">
                        <span>Relevance: {(src.relevance_score ?? 0).toFixed(2)}</span>
                        {src.credibility_score != null && (
                          <span>Credibility: {src.credibility_score.toFixed(2)}</span>
                        )}
                      </div>
                      <p className="mt-1.5 text-[11px] text-[#4B5563]">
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
                    className="rounded-3xl bg-[#F8F7FF] p-4 shadow-[inset_3px_3px_7px_rgba(255,255,255,0.9),inset_-3px_-3px_8px_rgba(91,33,182,0.06)]"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="clay-pill bg-[#C4B5FD]/55 font-mono text-[10px] uppercase text-[#111827]">
                          {label}
                        </span>
                        {claim.entity && (
                          <span className="rounded-full bg-white px-2.5 py-0.5 font-mono text-[10px] font-semibold text-[#4B5563]">
                            {claim.entity}
                          </span>
                        )}
                        {claim.metric_value && (
                          <span className="rounded-full bg-[#FFD600]/45 px-2.5 py-0.5 font-mono text-[10px] font-bold text-[#111827]">
                            {claim.metric_value}
                          </span>
                        )}
                        {claim.timeframe && (
                          <span className="font-mono text-[10px] text-[#4B5563]">
                            {claim.timeframe}
                          </span>
                        )}
                      </div>
                      <span className="clay-pill bg-[#00E5FF]/30 font-mono text-[11px] text-[#111827]">
                        Confidence: {(claim.confidence_score * 100).toFixed(0)}%
                      </span>
                    </div>
                    <p className="mt-2.5 text-xs font-semibold leading-relaxed text-[#111827]">
                      {claim.claim_text}
                    </p>
                    {claim.supporting_passage && (
                      <blockquote className="mt-2 border-l-3 border-[#5B21B6]/40 pl-3 text-[11px] italic text-[#4B5563]">
                        “{claim.supporting_passage}”
                      </blockquote>
                    )}
                    {claim.contradiction_notes && (
                      <p className="mt-2 text-[11px] text-[#4B5563]">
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
                  className="rounded-3xl bg-[#F8F7FF] p-4 shadow-[inset_3px_3px_7px_rgba(255,255,255,0.9),inset_-3px_-3px_8px_rgba(91,33,182,0.06)]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-bold text-[#5B21B6]">
                        {finding.agent_name}
                      </span>
                      <span className="rounded-full bg-white px-2.5 py-0.5 font-mono text-[10px] font-semibold text-[#4B5563]">
                        {finding.category}
                      </span>
                    </div>
                    <span className="clay-pill bg-[#00E5FF]/30 font-mono text-[10px] capitalize text-[#111827]">
                      {finding.confidence_level}
                    </span>
                  </div>
                  <p className="mt-2 text-xs leading-relaxed text-[#111827]">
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

function EmptyTabState({ message }: { message?: string }) {
  return (
    <div className="rounded-3xl bg-[#F3F0FF]/70 px-6 py-10 text-center shadow-[inset_4px_4px_10px_rgba(91,33,182,0.06),inset_-4px_-4px_10px_rgba(255,255,255,0.9)]">
      <p className="text-sm font-medium text-[#4B5563]">
        {message ??
          'Start an investigation to view real-time agent events, evaluated sources, and verified claims.'}
      </p>
    </div>
  )
}
