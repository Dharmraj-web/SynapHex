import {
  AlertCircle,
  BarChart3,
  BookOpen,
  CheckCircle2,
  Compass,
  FileText,
  GitBranch,
  Globe,
  Loader2,
  Microscope,
  Newspaper,
  Radio,
  Scale,
  SearchCheck,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import type { AgentExecution, ResearchStatus } from '../types/research'

interface AgentMonitorProps {
  executions: AgentExecution[]
  isConnected: boolean
  projectStatus?: ResearchStatus | null
}

interface CanonicalAgentDef {
  key: string
  aliases: string[]
  displayName: string
  responsibility: string
  icon: typeof Compass
}

const CANONICAL_AGENTS: CanonicalAgentDef[] = [
  {
    key: 'research_planner',
    aliases: ['research_planner', 'planner', 'research planner'],
    displayName: 'Research Planner',
    responsibility:
      'Decomposes the prompt into prioritized investigation tracks and assigns specialized researcher roles.',
    icon: Compass,
  },
  {
    key: 'web_researcher',
    aliases: ['web researcher', 'web_researcher'],
    displayName: 'Web Researcher',
    responsibility:
      'Searches broad web indices (Tavily, Exa, DuckDuckGo, Wikipedia) for primary evidence.',
    icon: Globe,
  },
  {
    key: 'academic_researcher',
    aliases: ['academic researcher', 'academic_researcher'],
    displayName: 'Academic Researcher',
    responsibility:
      'Queries arXiv and Semantic Scholar APIs for peer-reviewed papers and technical preprints.',
    icon: BookOpen,
  },
  {
    key: 'news_researcher',
    aliases: ['news researcher', 'news_researcher'],
    displayName: 'News Researcher',
    responsibility:
      'Gathers current-events reporting and policy updates from journalistic sources.',
    icon: Newspaper,
  },
  {
    key: 'domain_researcher',
    aliases: ['domain researcher', 'domain_researcher', 'specialized researchers'],
    displayName: 'Domain Researcher',
    responsibility:
      'Investigates market, policy, economic, and private RAG document tracks.',
    icon: Microscope,
  },
  {
    key: 'source_evaluator',
    aliases: ['source evaluator', 'source_evaluator'],
    displayName: 'Source Evaluator',
    responsibility:
      'Filters noise, deduplicates candidates, and scores 6-dimension source credibility.',
    icon: ShieldCheck,
  },
  {
    key: 'data_analyst',
    aliases: ['data_analyst', 'data analyst', 'analyst'],
    displayName: 'Data Analyst',
    responsibility:
      'Synthesizes quantitative metrics, benchmarks, opportunities, and challenges.',
    icon: BarChart3,
  },
  {
    key: 'fact_checker',
    aliases: ['fact_checker', 'fact checker', 'verifier'],
    displayName: 'Fact Checker',
    responsibility:
      'Extracts atomic claims and cross-verifies them against accepted sources.',
    icon: SearchCheck,
  },
  {
    key: 'contradiction_detector',
    aliases: ['contradiction detector', 'contradiction_detector'],
    displayName: 'Contradiction Detector',
    responsibility:
      'Detects cross-source disagreements across dates, scopes, and metrics while preserving both sides.',
    icon: Scale,
  },
  {
    key: 'critical_reviewer',
    aliases: ['critical_reviewer', 'critical reviewer', 'critic', 'reviewer'],
    displayName: 'Critical Reviewer',
    responsibility:
      'Detects coverage gaps and enforces autonomous iteration guardrails.',
    icon: GitBranch,
  },
  {
    key: 'report_writer',
    aliases: ['report_writer', 'report writer', 'writer'],
    displayName: 'Report Writer',
    responsibility:
      'Validates citations and compiles structured 20-section taxonomy deliverables.',
    icon: FileText,
  },
  {
    key: 'quality_evaluator',
    aliases: ['quality evaluator', 'quality_evaluator'],
    displayName: 'Quality Evaluator',
    responsibility:
      'Scores the report across 8 weighted criteria and enforces citation hard-fail gates.',
    icon: ShieldCheck,
  },
]

function formatDuration(durationMs?: number | null): string {
  if (durationMs === undefined || durationMs === null) {
    return '—'
  }
  if (durationMs < 1000) {
    return `${durationMs} ms`
  }
  return `${(durationMs / 1000).toFixed(2)} s`
}

function getStatusBadge(status: string) {
  const normalized = status.toLowerCase()
  if (
    normalized === 'completed' ||
    normalized === 'succeeded' ||
    normalized === 'done'
  ) {
    return {
      label: 'COMPLETED',
      classes: 'bg-[#00E5FF]/28 text-[#111827]',
      icon: CheckCircle2,
      spin: false,
    }
  }
  if (normalized === 'degraded' || normalized === 'warning') {
    return {
      label: 'DEGRADED',
      classes: 'bg-[#FFD600]/65 text-[#111827]',
      icon: AlertCircle,
      spin: false,
    }
  }
  if (normalized === 'failed' || normalized === 'error') {
    return {
      label: 'FAILED',
      classes: 'bg-[#FF2A85] text-white',
      icon: AlertCircle,
      spin: false,
    }
  }
  if (
    normalized === 'running' ||
    normalized === 'started' ||
    normalized === 'in_progress' ||
    normalized === 'active'
  ) {
    return {
      label: 'RUNNING',
      classes: 'bg-[#5B21B6] text-white',
      icon: Loader2,
      spin: true,
    }
  }
  if (normalized === 'waiting' || normalized === 'pending' || normalized === 'queued') {
    return {
      label: 'WAITING',
      classes: 'bg-[#FFD600]/45 text-[#111827]',
      icon: Radio,
      spin: false,
    }
  }
  return {
    label: 'WAITING',
    classes: 'bg-[#EDE9FE] text-[#4B5563]',
    icon: Sparkles,
    spin: false,
  }
}

export function AgentMonitor({
  executions,
  isConnected,
  projectStatus,
}: AgentMonitorProps) {
  const findExecution = (agentDef: CanonicalAgentDef): AgentExecution | null => {
    const matches = executions.filter((ex) => {
      const normalized = ex.agent_name.trim().toLowerCase()
      return agentDef.aliases.some(
        (alias) => normalized === alias || normalized.includes(alias),
      )
    })
    if (matches.length === 0) return null
    return matches[matches.length - 1]
  }

  const inferStageStatus = (agentDef: CanonicalAgentDef, execution: AgentExecution | null): string => {
    if (execution?.status) return execution.status
    if (!projectStatus || projectStatus === 'pending') return 'WAITING'
    if (projectStatus === 'planning' && agentDef.key === 'research_planner') return 'RUNNING'
    if (
      projectStatus === 'researching' &&
      ['web_researcher', 'academic_researcher', 'news_researcher', 'domain_researcher', 'source_evaluator'].includes(agentDef.key)
    ) {
      return 'RUNNING'
    }
    if (
      projectStatus === 'analyzing' &&
      ['data_analyst', 'fact_checker', 'contradiction_detector'].includes(agentDef.key)
    ) {
      return 'RUNNING'
    }
    if (projectStatus === 'reviewing' && agentDef.key === 'critical_reviewer') return 'RUNNING'
    if (
      (projectStatus === 'completed' || projectStatus === 'failed' || projectStatus === 'cancelled') &&
      !execution
    ) {
      return 'WAITING'
    }
    return 'WAITING'
  }

  return (
    <section aria-label="Multi-agent monitor" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-extrabold text-[#111827]">
            11-Role Multi-Agent Execution Monitor
          </h2>
          <p className="mt-0.5 text-xs text-[#4B5563]">
            Live execution trace across planning, parallel discovery, source evaluation, verification, and quality gating.
          </p>
        </div>

        <span
          className={`clay-pill font-mono text-xs ${
            isConnected
              ? 'bg-[#00E5FF] text-[#111827]'
              : 'bg-white text-[#4B5563]'
          }`}
        >
          <span
            className={`h-2.5 w-2.5 rounded-full ${
              isConnected ? 'animate-pulse bg-[#5B21B6]' : 'bg-[#9CA3AF]'
            }`}
          />
          {isConnected ? 'SSE Stream Connected' : 'Stream Idle'}
        </span>
      </div>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {CANONICAL_AGENTS.map((agentDef) => {
          const Icon = agentDef.icon
          const execution = findExecution(agentDef)
          const statusValue = inferStageStatus(agentDef, execution)
          const badge = getStatusBadge(statusValue)
          const BadgeIcon = badge.icon
          const tasksCompleted = execution?.tasks_completed ?? 0

          return (
            <article
              key={agentDef.key}
              className="clay-card clay-interactive flex flex-col justify-between p-5"
            >
              <div>
                <div className="mb-3 flex items-start justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-[#F3F0FF] text-[#5B21B6] shadow-[inset_3px_3px_6px_rgba(255,255,255,0.9)]">
                      <Icon className="h-4.5 w-4.5" />
                    </div>
                    <h3 className="text-sm font-extrabold text-[#111827]">
                      {agentDef.displayName}
                    </h3>
                  </div>

                  <span
                    className={`clay-pill shrink-0 !px-2.5 !py-1 font-mono text-[10px] ${badge.classes}`}
                  >
                    {BadgeIcon && (
                      <BadgeIcon
                        className={`h-3 w-3 ${badge.spin ? 'animate-spin' : ''}`}
                      />
                    )}
                    {badge.label}
                  </span>
                </div>

                <p className="text-xs leading-relaxed text-[#4B5563]">
                  {execution?.assigned_task || execution?.responsibility || agentDef.responsibility}
                </p>

                {execution?.contribution_to_report && (
                  <p className="mt-2 text-[11px] font-medium leading-snug text-[#5B21B6]">
                    {execution.contribution_to_report}
                  </p>
                )}

                {execution?.error_message && (
                  <div className="mt-3 rounded-2xl bg-[#FF2A85]/12 px-3 py-2 text-[11px] font-semibold leading-relaxed text-[#9D174D]">
                    {execution.error_message}
                  </div>
                )}
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#EDE9FE] pt-3 font-mono text-[11px] text-[#4B5563]">
                <span>
                  Tasks:{' '}
                  <strong className="font-bold text-[#111827]">
                    {tasksCompleted}
                  </strong>
                </span>
                {execution?.sources_retrieved != null && (
                  <span>
                    Sources:{' '}
                    <strong className="font-bold text-[#111827]">
                      {execution.sources_retrieved}
                    </strong>
                  </span>
                )}
                <span>
                  Duration:{' '}
                  <strong className="font-bold text-[#111827]">
                    {formatDuration(execution?.duration_ms)}
                  </strong>
                </span>
                {(execution?.tokens_used ?? 0) > 0 && (
                  <span>
                    Tokens:{' '}
                    <strong className="font-bold text-[#111827]">
                      {execution?.tokens_used}
                    </strong>
                  </span>
                )}
                {(execution?.retry_count ?? 0) > 0 && (
                  <span>
                    Retries:{' '}
                    <strong className="font-bold text-[#111827]">
                      {execution?.retry_count}
                    </strong>
                  </span>
                )}
              </div>
            </article>
          )
        })}
      </div>
    </section>
  )
}
