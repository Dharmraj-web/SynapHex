import {
  AlertCircle,
  BarChart3,
  CheckCircle2,
  Compass,
  FileText,
  GitBranch,
  Loader2,
  Microscope,
  Radio,
  SearchCheck,
} from 'lucide-react'
import type { AgentExecution } from '../types/research'

interface AgentMonitorProps {
  executions: AgentExecution[]
  isConnected: boolean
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
      'Decomposes the prompt into prioritized investigation tracks and search queries.',
    icon: Compass,
  },
  {
    key: 'specialized_researchers',
    aliases: [
      'specialized_researchers',
      'specialized researchers',
      'researcher',
      'web_search',
      'rag_retrieval',
    ],
    displayName: 'Specialized Researchers',
    responsibility:
      'Collects deduplicated web sources and retrieves hybrid pgvector document chunks.',
    icon: Microscope,
  },
  {
    key: 'data_analyst',
    aliases: ['data_analyst', 'data analyst', 'analyst'],
    displayName: 'Data Analyst',
    responsibility:
      'Synthesizes quantitative metrics, benchmarks, and structured comparisons.',
    icon: BarChart3,
  },
  {
    key: 'fact_checker',
    aliases: ['fact_checker', 'fact checker', 'verifier'],
    displayName: 'Fact Checker',
    responsibility:
      'Verifies extracted claims against primary sources and flags contradictions.',
    icon: SearchCheck,
  },
  {
    key: 'critical_reviewer',
    aliases: ['critical_reviewer', 'critical reviewer', 'critic', 'reviewer'],
    displayName: 'Critical Reviewer',
    responsibility:
      'Audits evidence gaps and citation completeness within bounded review loops.',
    icon: GitBranch,
  },
  {
    key: 'report_writer',
    aliases: ['report_writer', 'report writer', 'writer'],
    displayName: 'Report Writer',
    responsibility:
      'Compiles verified findings into structured sections and citation-backed reports.',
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
      label: status,
      classes: 'border-[#0CA678]/25 bg-[#0CA678]/10 text-[#0CA678]',
      icon: CheckCircle2,
      spin: false,
    }
  }
  if (normalized === 'failed' || normalized === 'error') {
    return {
      label: status,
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
      label: status,
      classes: 'border-[#3B5BDB]/25 bg-[#3B5BDB]/10 text-[#3B5BDB]',
      icon: Loader2,
      spin: true,
    }
  }
  if (normalized === 'pending' || normalized === 'queued') {
    return {
      label: status,
      classes: 'border-[#F59F00]/30 bg-[#F59F00]/12 text-[#B45309]',
      icon: Radio,
      spin: false,
    }
  }
  return {
    label: 'Idle',
    classes: 'border-[#CBD5E1] bg-[#F8FAFC] text-[#4A5568]',
    icon: null,
    spin: false,
  }
}

export function AgentMonitor({ executions, isConnected }: AgentMonitorProps) {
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

  return (
    <section aria-label="Multi-agent monitor" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-[#1A202C]">
            Multi-Agent Execution Monitor
          </h2>
          <p className="mt-0.5 text-xs text-[#4A5568]">
            Live execution status across all six specialized Synaphex agents.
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
          const statusValue = execution?.status ?? 'Idle'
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
                    className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-medium capitalize ${badge.classes}`}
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
                  {execution?.responsibility || agentDef.responsibility}
                </p>

                {execution?.error_message && (
                  <div className="mt-3 rounded-xl border border-[#FA5252]/25 bg-[#FA5252]/10 px-3 py-2 text-[11px] leading-relaxed text-[#B91C1C]">
                    {execution.error_message}
                  </div>
                )}
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-[#E2E8F0]/80 pt-3 font-mono text-[11px] text-[#4A5568]">
                <span>
                  Tasks:{' '}
                  <strong className="font-semibold text-[#1A202C]">
                    {tasksCompleted}
                  </strong>
                </span>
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
