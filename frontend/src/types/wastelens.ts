export type FindingType =
  | 'ebs_unattached'
  | 'eip_unassociated'
  | 'snapshot_orphaned'
  | 'ec2_idle'
  | 'elb_idle'
  | 'rds_idle'

export type RiskLevel = 'low' | 'medium' | 'high'

export interface AppConfig {
  apiUrl: string
  userPoolId: string
  userPoolClientId: string
  dryRun: boolean
  demoMode: boolean
}

export interface Finding {
  findingId: string
  pk?: string
  sk?: string
  accountId?: string
  scanId?: string
  type: FindingType | string
  resourceId: string
  region: string
  monthlyCost: number
  riskLevel?: RiskLevel
  explanation?: string
  aiStatus?: string
  status: string
  details?: Record<string, unknown>
  createdAt?: string
}

export interface ScanSummary {
  accountId: string
  scanId: string
  startedAt: string
  totalMonthlySavings: number
  reclaimedMonthlySavings?: number
  findingCount: number
}

export interface FindingsResponse {
  findings: Finding[]
  scan: ScanSummary | null
}

export interface PipelineStep {
  id: string
  label: string
  status: 'completed' | 'running' | 'restricted' | 'failed'
  durationMs: number
  detail: string
}

export interface ActivityEvent {
  timestamp: string
  action: string
  detail: string
  level: 'info' | 'success' | 'warn' | 'error'
}

export interface DigestPreview {
  subject: string
  body: string
}

export interface CleanupResult {
  action: 'dry_run' | 'cleaned' | 'skip'
  wouldDo?: string[]
  snapshotId?: string
  reason?: string
}

export interface ActionResponse {
  finding: Finding
  cleanup?: CleanupResult | null
}

export interface PolicyConfig {
  ec2CpuThreshold: number
  snapshotMinAgeDays: number
  ignoreTagKey: string
  monthlyBudgetCap: number
  enabledDetectors: Record<string, boolean>
}
