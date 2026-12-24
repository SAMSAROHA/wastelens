import type { Finding, ParkingOption } from '@/types/wastelens'

export const RESOURCE_TYPES: Record<
  string,
  { label: string; group: string; color: string }
> = {
  ebs_unattached: { label: 'EBS volume', group: 'Unattached EBS volumes', color: '#2563eb' },
  eip_unassociated: { label: 'Elastic IP', group: 'Unassociated Elastic IPs', color: '#64748b' },
  snapshot_orphaned: { label: 'Snapshot', group: 'Orphaned snapshots', color: '#0d9488' },
  ec2_idle: { label: 'EC2 instance', group: 'Idle EC2 instances', color: '#d97706' },
  elb_idle: { label: 'Load Balancer', group: 'Idle Load Balancers (ALB/NLB)', color: '#7c3aed' },
  rds_idle: { label: 'RDS database', group: 'Idle RDS Databases', color: '#dc2626' },
}

export const RISK_RANK: Record<string, number> = { high: 3, medium: 2, low: 1 }

export function formatMoney(n: number): string {
  return Number(n || 0).toLocaleString('en-US', {
    style: 'currency',
    currency: 'USD',
  })
}

export function formatDetails(details?: Record<string, unknown>): string {
  if (!details) return ''
  const parts: string[] = []
  if (details.name) parts.push(String(details.name))
  if (details.sizeGb) parts.push(`${details.sizeGb} GiB ${details.volumeType || ''}`.trim())
  if (details.volumeSizeGb) parts.push(`${details.volumeSizeGb} GiB`)
  if (details.ageDays) parts.push(`${details.ageDays}d old`)
  if (details.instanceType) parts.push(String(details.instanceType))
  if (details.avgCpuPct !== undefined) parts.push(`${details.avgCpuPct}% avg CPU`)
  if (details.lbType) parts.push(`${String(details.lbType).toUpperCase()} · 0 req (7d)`)
  if (details.instanceClass) {
    parts.push(`${details.instanceClass} (${details.engine || 'db'}) · 0 conn (7d)`)
  }
  if (details.publicIp) parts.push(String(details.publicIp))
  return parts.join(' · ')
}

export function buildCliCommand(f: Finding): string {
  const regionFlag = f.region && f.region !== 'unknown' ? ` --region ${f.region}` : ''
  switch (f.type) {
    case 'ebs_unattached':
      return `aws ec2 create-snapshot --volume-id ${f.resourceId}${regionFlag} && \\\naws ec2 delete-volume --volume-id ${f.resourceId}${regionFlag}`
    case 'eip_unassociated':
      return `aws ec2 release-address --allocation-id ${f.resourceId}${regionFlag}`
    case 'snapshot_orphaned':
      return `aws ec2 delete-snapshot --snapshot-id ${f.resourceId}${regionFlag}`
    case 'ec2_idle':
      return `aws ec2 stop-instances --instance-ids ${f.resourceId}${regionFlag}`
    case 'elb_idle': {
      const arn = String(f.details?.loadBalancerArn || f.resourceId)
      return `aws elbv2 delete-load-balancer --load-balancer-arn ${arn}${regionFlag}`
    }
    case 'rds_idle':
      return `aws rds stop-db-instance --db-instance-identifier ${f.resourceId}${regionFlag}`
    default:
      return `# Inspect ${f.resourceId} in AWS Console`
  }
}

export function buildParkingCliCommand(f: Finding, option: ParkingOption): string {
  const region = f.region && f.region !== 'unknown' ? f.region : 'us-east-1'
  const isRds = f.type === 'rds_idle'
  const stopArn = isRds
    ? 'arn:aws:scheduler:::aws-sdk:rds:stopDBInstance'
    : 'arn:aws:scheduler:::aws-sdk:ec2:stopInstances'
  const startArn = isRds
    ? 'arn:aws:scheduler:::aws-sdk:rds:startDBInstance'
    : 'arn:aws:scheduler:::aws-sdk:ec2:startInstances'
  const inputJson = isRds
    ? `{\\"DbInstanceIdentifier\\":\\"${f.resourceId}\\"}`
    : `{\\"InstanceIds\\":[\\"${f.resourceId}\\"]}`
  return (
    `# Off-hours stop (${option.label})\n` +
    `aws scheduler create-schedule --name wastelens-stop-${f.resourceId} \\\n` +
    `  --region ${region} --schedule-expression "${option.cronStop}" \\\n` +
    `  --flexible-time-window '{"Mode":"OFF"}' \\\n` +
    `  --target '{"Arn":"${stopArn}","RoleArn":"<SCHEDULER_ROLE_ARN>","Input":"${inputJson}"}'\n\n` +
    `# Morning start\n` +
    `aws scheduler create-schedule --name wastelens-start-${f.resourceId} \\\n` +
    `  --region ${region} --schedule-expression "${option.cronStart}" \\\n` +
    `  --flexible-time-window '{"Mode":"OFF"}' \\\n` +
    `  --target '{"Arn":"${startArn}","RoleArn":"<SCHEDULER_ROLE_ARN>","Input":"${inputJson}"}'`
  )
}

function triggerDownload(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

export function exportFindingsCsv(findings: Finding[]) {
  const headers = ['ResourceId', 'Type', 'Region', 'MonthlyCostUSD', 'Risk', 'Status', 'Details']
  const rows = findings.map((f) => [
    f.resourceId,
    f.type,
    f.region,
    Number(f.monthlyCost || 0).toFixed(2),
    f.riskLevel || 'medium',
    f.status,
    `"${formatDetails(f.details).replace(/"/g, '""')}"`,
  ])
  const csv = [headers.join(','), ...rows.map((r) => r.join(','))].join('\n')
  triggerDownload('wastelens-findings.csv', csv, 'text/csv;charset=utf-8;')
}

export function exportFindingsJson(findings: Finding[]) {
  triggerDownload(
    'wastelens-findings.json',
    JSON.stringify(findings, null, 2),
    'application/json'
  )
}
