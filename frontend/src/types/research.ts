export type ResearchStatus =
  | 'pending'
  | 'planning'
  | 'researching'
  | 'analyzing'
  | 'reviewing'
  | 'completed'
  | 'failed'
  | 'cancelled'

export type ResearchMode = 'quick' | 'standard' | 'deep'

export interface AgentExecution {
  id: string
  agent_name: string
  responsibility: string
  status: string
  tasks_completed: number
  assigned_task?: string | null
  sources_retrieved?: number | null
  findings_produced?: number | null
  errors?: string[] | null
  error_message?: string | null
  duration_ms?: number | null
  retry_count?: number
  tokens_used?: number
  contribution_to_report?: string | null
  started_at?: string | null
  completed_at?: string | null
}

export interface ResearchSource {
  id: string
  url: string
  title: string
  domain: string
  published_at?: string | null
  snippet: string
  source_type: 'web' | 'document'
  canonical_url?: string | null
  source_category?: string | null
  provider?: string | null
  author?: string | null
  publisher?: string | null
  relevance_score?: number | null
  credibility_score?: number | null
  decision_reason?: string | null
  credibility_breakdown?: Record<string, { score: number; rationale: string }> | null
}

export interface SourceEvaluationItem {
  id: string
  url: string
  canonical_url: string
  title: string
  domain: string
  snippet: string
  source_category: string
  provider: string
  published_at?: string | null
  author?: string | null
  publisher?: string | null
  status: 'accepted' | 'rejected'
  relevance_score: number
  credibility_score?: number | null
  decision_reason: string
  credibility_breakdown?: Record<string, { score: number; rationale: string }> | null
  evaluated_at?: string | null
}

export interface SourceEvaluationsSummary {
  project_id: string
  discovered_count: number
  accepted_count: number
  rejected_count: number
  evaluations: SourceEvaluationItem[]
}

export interface VerifiedClaimItem {
  id: string
  claim_id?: string | null
  claim_text: string
  verification_status: string
  verification_label?: string | null
  entity?: string | null
  metric_value?: string | null
  timeframe?: string | null
  source_url?: string | null
  supporting_passage?: string | null
  supporting_source_ids: string[]
  contradicting_source_ids?: string[]
  evidence_excerpts?: string[]
  claim_category?: string | null
  fact_checker_explanation?: string | null
  contradiction_notes?: string | null
  confidence_score: number
  created_at?: string | null
}

export interface ResearchFinding {
  id: string
  agent_name: string
  category: string
  finding_text: string
  confidence_level: string
  source_id?: string | null
}

export interface ReportStructuredSections {
  metadata?: string
  objectives?: string
  questions?: string
  introduction?: string
  background?: string
  methodology?: string
  findings?: string
  evidence_based_analysis?: string
  data_analysis?: string
  comparative_analysis?: string
  contradictory_evidence?: string
  stakeholder_perspectives?: string
  opportunities?: string
  challenges?: string
  implications?: string
  conclusion?: string
  limitations?: string
  research_gaps?: string
  appendix?: string
  [key: string]: string | undefined
}

export interface ReportCitation {
  id: string
  title: string
  url: string
  domain: string
  source_category?: string | null
  credibility_score?: number | null
  credibility_score_100?: number | null
  credibility_tier?: string | null
  published_date?: string | null
  author?: string | null
  organization?: string | null
  provider?: string | null
  supporting_passage?: string | null
}

export interface QualityCriterionScore {
  criterion: string
  weight_percent: number
  score: number
  weighted_points: number
  rationale: string
}

export interface QualityGateMetricCheck {
  metric: string
  target: string
  actual: string
  passed: boolean
  responsible_agent: string
}

export interface QualityEvaluation {
  overall_score: number
  quality_gate: string
  passed: boolean
  hard_fail: boolean
  hard_fail_reasons: string[]
  criteria_breakdown: QualityCriterionScore[]
  recommendations: string[]
  engineering_gate_passed?: boolean
  quality_gate_checks?: QualityGateMetricCheck[]
  failed_criteria?: string[]
  remediation_targets?: string[]
}

export interface GeneratedReport {
  id: string
  project_id: string
  title?: string
  version: number
  executive_summary: string
  structured_sections: ReportStructuredSections
  citations: ReportCitation[]
  quality_evaluation?: QualityEvaluation | null
  created_at: string
}
