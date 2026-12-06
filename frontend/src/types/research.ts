export type ResearchStatus =
  | 'pending'
  | 'planning'
  | 'researching'
  | 'analyzing'
  | 'reviewing'
  | 'completed'
  | 'failed'

export interface AgentExecution {
  id: string
  agent_name: string
  responsibility: string
  status: string
  tasks_completed: number
  error_message?: string | null
  duration_ms?: number | null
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
  introduction?: string
  methodology?: string
  findings?: string
  data_analysis?: string
  opportunities?: string
  challenges?: string
  conclusion?: string
}

export interface ReportCitation {
  id: string
  title: string
  url: string
  domain: string
}

export interface GeneratedReport {
  id: string
  project_id: string
  title?: string
  version: number
  executive_summary: string
  structured_sections: ReportStructuredSections
  citations: ReportCitation[]
  created_at: string
}
