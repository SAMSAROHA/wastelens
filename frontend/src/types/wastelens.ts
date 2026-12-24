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

export interface DependencyCheck {
  kind: string
  target: string
  severity: 'warning' | 'blocker'
  message: string
}

export interface ConfidenceSignal {
  label: string
  impact: number
  detail: string
}

export interface ParkingOption {
  id: string
  label: string
  savingsPct: number
  monthlySavings: number
  annualSavings: number
  cronStop: string
  cronStart: string
}

export interface ParkingEstimate {
  recommendedId: string
  options: ParkingOption[]
}

export interface PreflightInfo {
  iacManaged: boolean
  iacTool: 'clickops' | 'terraform' | 'cdk' | 'cloudformation' | string
  iacStack: string
  iacSnippet: string
  dependencies: DependencyCheck[]
  driftRisk: 'none' | 'warning' | 'blocked'
  environment: string
  owner: string
  reversible: boolean
  confidenceScore: number
  confidenceBand: 'high' | 'medium' | 'low'
  confidenceSignals: ConfidenceSignal[]
  parkingEstimate?: ParkingEstimate | null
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
  preflight?: PreflightInfo
  quarantineUntil?: string
  quarantinedAt?: string
  snapshotId?: string
  restoredVolumeId?: string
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
  action: 'dry_run' | 'cleaned' | 'skip' | 'blocked' | 'quarantined' | 'restored' | 'irreversible'
  wouldDo?: string[]
  snapshotId?: string
  restoredVolumeId?: string
  fromSnapshotId?: string
  startedInstanceId?: string
  startedDbInstanceId?: string
  quarantineUntil?: string
  newStatus?: string
  reason?: string
  note?: string
  iacSnippet?: string
}

export interface ActionResponse {
  finding: Finding
  cleanup?: CleanupResult | null
  result?: CleanupResult | null
}

export interface PolicyConfig {
  ec2CpuThreshold: number
  snapshotMinAgeDays: number
  ignoreTagKey: string
  monthlyBudgetCap: number
  enabledDetectors: Record<string, boolean>
}
