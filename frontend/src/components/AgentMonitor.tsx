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
    aliases: ['report_writer', 'report writer', 'writer', 'quality evaluator'],
    displayName: 'Report Writer & Quality Gate',
    responsibility:
      'Validates citations, compiles dynamic taxonomy sections, and runs the 8-criterion quality gate.',
    icon: FileText,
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
      classes: 'border-[#0CA678]/25 bg-[#0CA678]/10 text-[#0CA678]',
      icon: CheckCircle2,
      spin: false,
    }
  }
  if (normalized === 'failed' || normalized === 'error') {
    return {
      label: 'FAILED',
      classes: 'border-[#FA5252]/25 bg-[#FA5252]/10 text-[#FA5252]',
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
      classes: 'border-[#3B5BDB]/25 bg-[#3B5BDB]/10 text-[#3B5BDB]',
      icon: Loader2,
      spin: true,
    }
  }
  if (normalized === 'waiting' || normalized === 'pending' || normalized === 'queued') {
    return {
      label: 'WAITING',
      classes: 'border-[#F59F00]/30 bg-[#F59F00]/12 text-[#B45309]',
      icon: Radio,
      spin: false,
    }
  }
  return {
    label: 'WAITING',
    classes: 'border-[#CBD5E1] bg-[#F8FAFC] text-[#4A5568]',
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
    return 'WAITING'
  }

  return (
    <section aria-label="Multi-agent monitor" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-[#1A202C]">
            11-Role Multi-Agent Execution Monitor
          </h2>
          <p className="mt-0.5 text-xs text-[#4A5568]">
            Live execution trace across planning, parallel discovery, source evaluation, verification, and quality gating.
          </p>
        </div>

        <span
          className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 font-mono text-xs font-medium ${
            isConnected
              ? 'border-[#0CA678]/25 bg-[#0CA678]/10 text-[#0CA678]'
              : 'border-[#CBD5E1] bg-white/80 text-[#4A5568]'
          }`}
        >
          <span
            className={`h-2 w-2 rounded-full ${
              isConnected ? 'animate-pulse bg-[#0CA678]' : 'bg-[#94A3B8]'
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
              className="clay-card flex flex-col justify-between p-5"
            >
              <div>
                <div className="mb-3 flex items-start justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#3B5BDB]/10 text-[#3B5BDB]">
                      <Icon className="h-4 w-4" />
                    </div>
                    <h3 className="text-sm font-bold text-[#1A202C]">
                      {agentDef.displayName}
                    </h3>
                  </div>

                  <span
                    className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-semibold ${badge.classes}`}
                  >
                    {BadgeIcon && (
                      <BadgeIcon
                        className={`h-3 w-3 ${badge.spin ? 'animate-spin' : ''}`}
                      />
                    )}
                    {badge.label}
                  </span>
                </div>

                <p className="text-xs leading-relaxed text-[#4A5568]">
                  {execution?.assigned_task || execution?.responsibility || agentDef.responsibility}
                </p>

                {execution?.error_message && (
                  <div className="mt-3 rounded-xl border border-[#FA5252]/25 bg-[#FA5252]/10 px-3 py-2 text-[11px] leading-relaxed text-[#B91C1C]">
                    {execution.error_message}
                  </div>
                )}
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#E2E8F0]/80 pt-3 font-mono text-[11px] text-[#4A5568]">
                <span>
                  Tasks:{' '}
                  <strong className="font-semibold text-[#1A202C]">
                    {tasksCompleted}
                  </strong>
                </span>
                {execution?.sources_retrieved != null && (
                  <span>
                    Sources:{' '}
                    <strong className="font-semibold text-[#1A202C]">
                      {execution.sources_retrieved}
                    </strong>
                  </span>
                )}
                <span>
                  Duration:{' '}
                  <strong className="font-semibold text-[#1A202C]">
                    {formatDuration(execution?.duration_ms)}
                  </strong>
                </span>
              </div>
            </article>
          )
        })}
      </div>
    </section>
  )
}
