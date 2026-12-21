import { useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  type ColumnDef,
  type SortingState,
  flexRender,
  getCoreRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
} from '@tanstack/react-table'
import {
  ArrowDownRight,
  ArrowUpDown,
  Check,
  CheckCircle2,
  Copy,
  Database,
  Download,
  Globe,
  HardDrive,
  Layers,
  Loader2,
  Lock,
  Mail,
  Network,
  Play,
  Plus,
  Search,
  Server,
  Sparkles,
  Terminal,
} from 'lucide-react'
import { Area, AreaChart, ResponsiveContainer, Tooltip as RechartsTooltip } from 'recharts'
import { toast } from 'sonner'
import {
  actOnFinding,
  bulkActOnFindings,
  getDigest,
  getFindings,
  getPipeline,
  getScans,
  requestAiAnalysis,
  runScan,
  seedDemo,
} from '@/lib/api'
import {
  RESOURCE_TYPES,
  RISK_RANK,
  buildCliCommand,
  exportFindingsCsv,
  exportFindingsJson,
  formatDetails,
  formatMoney,
} from '@/lib/wastelens-meta'
import { notifyRestricted } from '@/lib/restricted'
import { useWasteLens } from '@/context/wastelens-provider'
import type { DigestPreview, Finding } from '@/types/wastelens'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Header } from '@/components/layout/header'
import { Main } from '@/components/layout/main'
import { ThemeSwitch } from '@/components/theme-switch'

const SERVICE_BADGE: Record<
  string,
  { code: string; icon: typeof HardDrive; cls: string }
> = {
  ebs_unattached: {
    code: 'EBS',
    icon: HardDrive,
    cls: 'bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/20',
  },
  eip_unassociated: {
    code: 'EIP',
    icon: Globe,
    cls: 'bg-slate-500/10 text-slate-600 dark:text-slate-300 border-slate-500/20',
  },
  snapshot_orphaned: {
    code: 'SNAP',
    icon: Layers,
    cls: 'bg-teal-500/10 text-teal-600 dark:text-teal-400 border-teal-500/20',
  },
  ec2_idle: {
    code: 'EC2',
    icon: Server,
    cls: 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20',
  },
  elb_idle: {
    code: 'ELB',
    icon: Network,
    cls: 'bg-violet-500/10 text-violet-600 dark:text-violet-400 border-violet-500/20',
  },
  rds_idle: {
    code: 'RDS',
    icon: Database,
    cls: 'bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20',
  },
}

function RiskIndicator({ level }: { level?: string }) {
  const risk = level || 'medium'
  const cls =
    risk === 'high'
      ? 'text-rose-600 dark:text-rose-400'
      : risk === 'medium'
        ? 'text-amber-600 dark:text-amber-400'
        : 'text-emerald-600 dark:text-emerald-400'
  const dot =
    risk === 'high' ? 'bg-rose-500' : risk === 'medium' ? 'bg-amber-500' : 'bg-emerald-500'
  return (
    <span className={`inline-flex items-center gap-1.5 text-xs font-medium capitalize ${cls}`}>
      <span className={`size-1.5 rounded-full ${dot}`} />
      {risk}
    </span>
  )
}

function StatusPill({ status }: { status: string }) {
  const base = status.split(' ')[0]
  if (base === 'open') {
    return (
      <span className='inline-flex items-center rounded-md bg-blue-500/10 px-2 py-0.5 text-[11px] font-medium text-blue-600 dark:text-blue-400'>
        Open
      </span>
    )
  }
  if (base === 'cleaned') {
    return (
      <span className='inline-flex items-center rounded-md bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-600 dark:text-emerald-400'>
        Remediated
      </span>
    )
  }
  return (
    <span className='inline-flex items-center rounded-md bg-muted px-2 py-0.5 text-[11px] font-medium text-muted-foreground capitalize'>
      {status}
    </span>
  )
}

export function FindingsPage() {
  const { config, token, dryRun } = useWasteLens()
  const queryClient = useQueryClient()

  const [typeFilter, setTypeFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('open')
  const [search, setSearch] = useState('')
  const [sorting, setSorting] = useState<SortingState>([{ id: 'monthlyCost', desc: true }])
  const [selectedIds, setSelectedIds] = useState<string[]>([])

  const [selected, setSelected] = useState<Finding | null>(null)
  const [confirmState, setConfirmState] = useState<{
    findings: Finding[]
    action: 'approve' | 'ignore'
  } | null>(null)
  const [digest, setDigest] = useState<DigestPreview | null>(null)
  const [showDigest, setShowDigest] = useState(false)
  const [busy, setBusy] = useState(false)
  const [scanning, setScanning] = useState(false)
  const [copiedId, setCopiedId] = useState(false)

  const isDemo = Boolean(config?.demoMode)

  const { data, isLoading } = useQuery({
    queryKey: ['findings', config, token],
    queryFn: () => getFindings(config!, token),
    enabled: Boolean(config && token),
  })

  const { data: scans = [] } = useQuery({
    queryKey: ['scans', config, token],
    queryFn: () => getScans(config!, token),
    enabled: Boolean(config && token),
  })

  const { data: pipelineSteps = [] } = useQuery({
    queryKey: ['pipeline', config],
    queryFn: () => getPipeline(config!),
    enabled: Boolean(config && isDemo),
  })

  const findings = useMemo(() => data?.findings ?? [], [data])
  const scan = data?.scan ?? null

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['findings'] }),
      queryClient.invalidateQueries({ queryKey: ['scans'] }),
      queryClient.invalidateQueries({ queryKey: ['pipeline'] }),
      queryClient.invalidateQueries({ queryKey: ['activity'] }),
    ])
  }

  async function handleRunScan() {
    if (!config) return
    setBusy(true)
    setScanning(true)
    try {
      await runScan(config, token)
      await refresh()
      setSelectedIds([])
      toast.success('Scan completed across 6 AWS detectors')
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Scan failed')
    } finally {
      setBusy(false)
      setScanning(false)
    }
  }

  async function handleSeedDemo() {
    if (!config) return
    setBusy(true)
    try {
      await seedDemo(config, token)
      await refresh()
      setSelectedIds([])
      toast.success('Injected simulated AWS waste across 6 services')
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Seeding failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleOpenDigest() {
    if (!config) return
    try {
      const d = await getDigest(config)
      setDigest(d)
      setShowDigest(true)
    } catch {
      toast.error('Could not load email digest preview')
    }
  }

  async function handleRequestAi(finding: Finding) {
    if (!config) return
    try {
      await requestAiAnalysis(config, token, finding.findingId)
    } catch (err) {
      notifyRestricted(
        'Amazon Bedrock AI Advisor',
        err instanceof Error
          ? err.message
          : 'Live AI analysis requires an active AWS account with Bedrock permissions.'
      )
    }
  }

  async function handleConfirmAction() {
    if (!config || !confirmState) return
    const { findings: targetFindings, action } = confirmState
    setConfirmState(null)
    setBusy(true)
    try {
      if (targetFindings.length === 1) {
        const finding = targetFindings[0]
        const res = await actOnFinding(config, token, finding.findingId, action, dryRun)
        await refresh()
        setSelected(null)
        setSelectedIds((prev) => prev.filter((id) => id !== finding.findingId))
        if (action === 'approve' && res.cleanup?.action === 'dry_run') {
          toast.info(
            `Dry-run for ${finding.resourceId}: ${(res.cleanup.wouldDo || []).join(' → ')}`
          )
        } else if (action === 'approve' && res.cleanup?.action === 'cleaned') {
          const snap = res.cleanup.snapshotId ? ` · snapshot ${res.cleanup.snapshotId}` : ''
          toast.success(`Remediated ${finding.resourceId}${snap}`)
        } else {
          toast.info(`Ignored ${finding.resourceId}`)
        }
      } else {
        const ids = targetFindings.map((f) => f.findingId)
        const res = await bulkActOnFindings(config, token, ids, action, dryRun)
        await refresh()
        setSelectedIds([])
        if (action === 'approve' && dryRun) {
          toast.info(`Dry-run preview completed for ${res.processed} findings`)
        } else if (action === 'approve') {
          toast.success(`Remediated ${res.processed} findings`)
        } else {
          toast.info(`Ignored ${res.processed} findings`)
        }
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Action failed')
    } finally {
      setBusy(false)
    }
  }

  const summary = useMemo(() => {
    const open = findings.filter((f) => f.status === 'open')
    const cleaned = findings.filter((f) => f.status === 'cleaned')
    const ignored = findings.filter((f) => f.status === 'ignored')
    const sum = (list: Finding[]) => list.reduce((s, f) => s + Number(f.monthlyCost || 0), 0)
    const openCost = sum(open)
    const maxItemCost = Math.max(...open.map((f) => Number(f.monthlyCost || 0)), 1)
    const byType = Object.entries(RESOURCE_TYPES)
      .map(([key, meta]) => {
        const items = open.filter((f) => f.type === key)
        return { key, ...meta, count: items.length, cost: sum(items) }
      })
      .sort((a, b) => b.cost - a.cost)

    const sparkData = scans.map((s) => ({
      date: new Date(s.startedAt).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
      waste: Number(s.totalMonthlySavings || 0),
    }))
    const firstWaste = sparkData[0]?.waste ?? openCost
    const deltaPct =
      firstWaste > 0 ? Math.round(((openCost - firstWaste) / firstWaste) * 100) : 0

    return {
      openCount: open.length,
      cleanedCount: cleaned.length,
      ignoredCount: ignored.length,
      totalCount: findings.length,
      openCost,
      cleanedCost: sum(cleaned),
      maxItemCost,
      highCount: open.filter((f) => f.riskLevel === 'high').length,
      medCount: open.filter((f) => f.riskLevel === 'medium').length,
      lowCount: open.filter((f) => f.riskLevel === 'low').length,
      byType,
      sparkData,
      deltaPct,
    }
  }, [findings, scans])

  const filteredData = useMemo(() => {
    const q = search.trim().toLowerCase()
    return findings.filter((f) => {
      if (typeFilter !== 'all' && f.type !== typeFilter) return false
      if (statusFilter !== 'all' && !f.status.startsWith(statusFilter)) return false
      if (q) {
        const hay = `${f.resourceId} ${f.region} ${formatDetails(f.details)}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [findings, typeFilter, statusFilter, search])

  const openFilteredIds = useMemo(
    () => filteredData.filter((f) => f.status === 'open').map((f) => f.findingId),
    [filteredData]
  )

  const selectedFindings = useMemo(
    () => findings.filter((f) => selectedIds.includes(f.findingId) && f.status === 'open'),
    [findings, selectedIds]
  )

  const toggleSelectOne = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  const toggleSelectAll = () => {
    if (openFilteredIds.length > 0 && openFilteredIds.every((id) => selectedIds.includes(id))) {
      setSelectedIds((prev) => prev.filter((id) => !openFilteredIds.includes(id)))
    } else {
      setSelectedIds(Array.from(new Set([...selectedIds, ...openFilteredIds])))
    }
  }

  const columns = useMemo<ColumnDef<Finding>[]>(
    () => [
      {
        id: 'select',
        header: () => (
          <Checkbox
            checked={
              openFilteredIds.length > 0 &&
              openFilteredIds.every((id) => selectedIds.includes(id))
            }
            onCheckedChange={toggleSelectAll}
            aria-label='Select all open findings'
          />
        ),
        cell: ({ row }) => {
          const f = row.original
          return (
            <div onClick={(e) => e.stopPropagation()}>
              <Checkbox
                disabled={f.status !== 'open'}
                checked={selectedIds.includes(f.findingId)}
                onCheckedChange={() => toggleSelectOne(f.findingId)}
                aria-label={`Select ${f.resourceId}`}
              />
            </div>
          )
        },
      },
      {
        accessorKey: 'resourceId',
        header: 'Resource',
        cell: ({ row }) => {
          const f = row.original
          const svc = SERVICE_BADGE[f.type] || SERVICE_BADGE.ebs_unattached
          const Icon = svc.icon
          const details = formatDetails(f.details)
          return (
            <div className='flex items-center gap-3 py-0.5'>
              <div
                className={`flex size-7 shrink-0 items-center justify-center rounded-md border ${svc.cls}`}
              >
                <Icon className='size-3.5' />
              </div>
              <div className='min-w-0'>
                <div className='flex items-center gap-2'>
                  <span className='truncate font-mono text-xs font-medium text-foreground'>
                    {f.resourceId}
                  </span>
                  <span className='text-[11px] text-muted-foreground'>{f.region}</span>
                </div>
                {details && (
                  <div className='truncate text-xs text-muted-foreground'>{details}</div>
                )}
              </div>
            </div>
          )
        },
      },
      {
        accessorKey: 'type',
        header: 'Service',
        cell: ({ row }) => {
          const svc = SERVICE_BADGE[row.original.type]
          return (
            <span className='font-mono text-xs text-muted-foreground'>
              {svc?.code || row.original.type}
            </span>
          )
        },
      },
      {
        accessorKey: 'riskLevel',
        header: ({ column }) => (
          <Button
            variant='ghost'
            size='sm'
            className='-ms-3 h-7 text-xs font-medium text-muted-foreground'
            onClick={() => column.toggleSorting(column.getIsSorted() === 'asc')}
          >
            Risk
            <ArrowUpDown className='ms-1 size-3' />
          </Button>
        ),
        sortingFn: (a, b) =>
          (RISK_RANK[a.original.riskLevel || 'medium'] || 0) -
          (RISK_RANK[b.original.riskLevel || 'medium'] || 0),
        cell: ({ row }) => <RiskIndicator level={row.original.riskLevel} />,
      },
      {
        accessorKey: 'monthlyCost',
        header: ({ column }) => (
          <div className='text-end'>
            <Button
              variant='ghost'
              size='sm'
              className='-me-3 h-7 text-xs font-medium text-muted-foreground'
              onClick={() => column.toggleSorting(column.getIsSorted() === 'asc')}
            >
              Est. Monthly
              <ArrowUpDown className='ms-1 size-3' />
            </Button>
          </div>
        ),
        cell: ({ row }) => {
          const cost = Number(row.original.monthlyCost || 0)
          const pct = Math.min(100, Math.max(6, Math.round((cost / summary.maxItemCost) * 100)))
          return (
            <div className='flex flex-col items-end gap-1'>
              <span className='font-mono text-xs font-semibold tabular-nums'>
                {formatMoney(cost)}
              </span>
              <div className='h-1 w-16 overflow-hidden rounded-full bg-muted'>
                <div
                  className='h-full rounded-full bg-foreground/40'
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>
          )
        },
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusPill status={row.original.status} />,
      },
      {
        id: 'actions',
        header: () => <span className='sr-only'>Actions</span>,
        cell: ({ row }) => {
          const f = row.original
          if (f.status !== 'open') return null
          return (
            <div className='text-end' onClick={(e) => e.stopPropagation()}>
              <Button
                variant='ghost'
                size='sm'
                className='h-7 border border-border/60 px-2.5 text-xs font-medium hover:bg-accent'
                disabled={busy}
                onClick={() => setConfirmState({ findings: [f], action: 'approve' })}
              >
                {dryRun ? 'Preview' : 'Remediate'}
              </Button>
            </div>
          )
        },
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [busy, dryRun, selectedIds, openFilteredIds, summary.maxItemCost]
  )

  const table = useReactTable({
    data: filteredData,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize: 12 } },
  })

  return (
    <>
      <Header fixed>
        <div className='flex w-full items-center justify-between gap-4'>
          <div className='flex items-center gap-2 text-xs'>
            <span className='font-medium text-foreground'>Findings</span>
            <span className='text-muted-foreground/50'>/</span>
            <span className='font-mono text-muted-foreground'>
              {scan ? `${scan.accountId} · us-east-1` : 'us-east-1'}
            </span>
            {scan && (
              <span className='hidden text-muted-foreground sm:inline'>
                · Scanned {new Date(scan.startedAt).toLocaleTimeString()}
              </span>
            )}
          </div>
          <div className='flex items-center gap-2'>
            {isDemo && (
              <>
                <Button variant='ghost' size='sm' className='h-8 text-xs' onClick={handleOpenDigest}>
                  <Mail className='me-1.5 size-3.5' />
                  Digest
                </Button>
                <Button
                  variant='ghost'
                  size='sm'
                  className='h-8 text-xs'
                  disabled={busy}
                  onClick={handleSeedDemo}
                >
                  <Plus className='me-1.5 size-3.5' />
                  Seed
                </Button>
              </>
            )}
            <Button size='sm' className='h-8 text-xs' disabled={busy} onClick={handleRunScan}>
              {scanning ? (
                <Loader2 className='me-1.5 size-3.5 animate-spin' />
              ) : (
                <Play className='me-1.5 size-3.5' />
              )}
              {scanning ? 'Scanning' : 'Run scan'}
            </Button>
            <ThemeSwitch />
          </div>
        </div>
      </Header>

      <Main className='flex flex-1 flex-col gap-5 py-5'>
        {/* Top Bento Strip: Savings Overview + Compact Pipeline/Health */}
        <div className='grid gap-4 lg:grid-cols-12'>
          {/* Left 8 cols: Primary Spend & Category Breakdown */}
          <div className='flex flex-col justify-between rounded-xl border border-border/70 bg-card p-5 lg:col-span-8'>
            <div className='flex flex-wrap items-start justify-between gap-4'>
              <div>
                <div className='text-xs font-medium text-muted-foreground'>
                  Identified Monthly Waste
                </div>
                <div className='mt-1 flex items-baseline gap-2.5'>
                  <span className='text-3xl font-semibold tracking-tight tabular-nums'>
                    {formatMoney(summary.openCost)}
                  </span>
                  <span className='text-xs text-muted-foreground tabular-nums'>
                    {formatMoney(summary.openCost * 12)} / yr
                  </span>
                  {summary.deltaPct !== 0 && (
                    <span className='inline-flex items-center gap-0.5 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-600 dark:text-emerald-400'>
                      <ArrowDownRight className='size-3' />
                      {Math.abs(summary.deltaPct)}% vs 14d
                    </span>
                  )}
                </div>
              </div>

              {/* Inline Sparkline */}
              {summary.sparkData.length > 1 && (
                <div className='h-14 w-44'>
                  <ResponsiveContainer width='100%' height='100%'>
                    <AreaChart data={summary.sparkData}>
                      <defs>
                        <linearGradient id='wasteSpark' x1='0' y1='0' x2='0' y2='1'>
                          <stop offset='5%' stopColor='#2563eb' stopOpacity={0.25} />
                          <stop offset='95%' stopColor='#2563eb' stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <RechartsTooltip
                        contentStyle={{
                          fontSize: '11px',
                          padding: '4px 8px',
                          borderRadius: '6px',
                        }}
                        formatter={(v) => [formatMoney(Number(v)), 'Waste']}
                      />
                      <Area
                        type='monotone'
                        dataKey='waste'
                        stroke='#2563eb'
                        strokeWidth={1.75}
                        fill='url(#wasteSpark)'
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            {/* Segmented Proportional Bar + Interactive Filter Legend */}
            <div className='mt-5 space-y-3'>
              <div className='flex h-2 w-full overflow-hidden rounded-full bg-muted'>
                {summary.byType
                  .filter((t) => t.cost > 0)
                  .map((t) => (
                    <button
                      key={t.key}
                      type='button'
                      onClick={() => {
                        setTypeFilter(typeFilter === t.key ? 'all' : t.key)
                        setStatusFilter('open')
                      }}
                      style={{
                        width: `${(t.cost / (summary.openCost || 1)) * 100}%`,
                        backgroundColor: t.color,
                      }}
                      className='h-full transition-opacity hover:opacity-80'
                      title={`${t.group}: ${formatMoney(t.cost)}/mo`}
                    />
                  ))}
              </div>
              <div className='flex flex-wrap items-center gap-x-4 gap-y-1.5'>
                {summary.byType.map((t) => {
                  const active = typeFilter === t.key
                  return (
                    <button
                      key={t.key}
                      type='button'
                      onClick={() => {
                        setTypeFilter(active ? 'all' : t.key)
                        setStatusFilter('open')
                      }}
                      className={`inline-flex items-center gap-1.5 rounded-md px-1.5 py-0.5 text-xs transition-colors ${
                        active
                          ? 'bg-accent font-medium text-foreground'
                          : 'text-muted-foreground hover:text-foreground'
                      }`}
                    >
                      <span
                        className='size-2 rounded-full'
                        style={{ backgroundColor: t.color }}
                      />
                      <span>{t.label}</span>
                      <span className='font-mono text-[11px] tabular-nums text-foreground'>
                        {formatMoney(t.cost)}
                      </span>
                      <span className='text-[11px] opacity-60'>({t.count})</span>
                    </button>
                  )
                })}
              </div>
            </div>
          </div>

          {/* Right 4 cols: Compact Health & Pipeline Stepper */}
          <div className='flex flex-col justify-between rounded-xl border border-border/70 bg-card p-5 lg:col-span-4'>
            <div className='grid grid-cols-2 gap-4 border-b border-border/60 pb-3.5'>
              <div>
                <div className='text-[11px] font-medium text-muted-foreground'>Open Findings</div>
                <div className='mt-0.5 flex items-baseline gap-2'>
                  <span className='text-xl font-semibold tabular-nums'>{summary.openCount}</span>
                  <span className='text-[11px] text-rose-600 dark:text-rose-400'>
                    {summary.highCount} high
                  </span>
                </div>
              </div>
              <div>
                <div className='text-[11px] font-medium text-muted-foreground'>Reclaimed</div>
                <div className='mt-0.5 flex items-baseline gap-1.5'>
                  <span className='text-xl font-semibold text-emerald-600 tabular-nums dark:text-emerald-400'>
                    {formatMoney(summary.cleanedCost)}
                  </span>
                  <span className='text-[11px] text-muted-foreground'>/mo</span>
                </div>
              </div>
            </div>

            {/* Compact Step Functions Pipeline */}
            <div className='pt-3.5'>
              <div className='mb-2 flex items-center justify-between text-[11px] font-medium text-muted-foreground'>
                <span>Scan Pipeline</span>
                <span className='font-mono'>{scanning ? 'running…' : '6 detectors'}</span>
              </div>
              <div className='space-y-1.5'>
                {(pipelineSteps.length > 0
                  ? pipelineSteps
                  : [
                      { id: 'd', label: 'Detectors (6)', status: 'completed', durationMs: 0 },
                      { id: 's', label: 'Pricing & DynamoDB', status: 'completed', durationMs: 0 },
                      { id: 'b', label: 'Amazon Bedrock AI', status: 'restricted', durationMs: 0 },
                      { id: 'n', label: 'SNS Digest', status: 'completed', durationMs: 0 },
                    ]
                ).map((step) => (
                  <div
                    key={step.id}
                    className='flex items-center justify-between text-xs'
                  >
                    <div className='flex items-center gap-2'>
                      {scanning ? (
                        <Loader2 className='size-3 animate-spin text-muted-foreground' />
                      ) : step.status === 'restricted' ? (
                        <Lock className='size-3 text-amber-500' />
                      ) : (
                        <CheckCircle2 className='size-3 text-emerald-500' />
                      )}
                      <span
                        className={
                          step.status === 'restricted'
                            ? 'text-muted-foreground'
                            : 'text-foreground'
                        }
                      >
                        {step.label}
                      </span>
                    </div>
                    <span className='font-mono text-[11px] text-muted-foreground tabular-nums'>
                      {step.status === 'restricted'
                        ? 'AWS only'
                        : step.durationMs > 0
                          ? `${step.durationMs}ms`
                          : 'ok'}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* High-Density Findings Table Surface */}
        <div className='overflow-hidden rounded-xl border border-border/70 bg-card'>
          {/* Integrated Toolbar */}
          <div className='flex flex-wrap items-center justify-between gap-3 border-b border-border/60 px-4 py-3'>
            {/* Segmented Status Tabs */}
            <div className='inline-flex items-center rounded-lg bg-muted/70 p-0.5 text-xs'>
              {[
                { id: 'open', label: 'Open', count: summary.openCount },
                { id: 'cleaned', label: 'Remediated', count: summary.cleanedCount },
                { id: 'ignored', label: 'Ignored', count: summary.ignoredCount },
                { id: 'all', label: 'All', count: summary.totalCount },
              ].map((t) => (
                <button
                  key={t.id}
                  type='button'
                  onClick={() => setStatusFilter(t.id)}
                  className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                    statusFilter === t.id
                      ? 'bg-background text-foreground shadow-xs'
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  {t.label}
                  <span className='ms-1.5 font-mono text-[11px] opacity-60'>{t.count}</span>
                </button>
              ))}
            </div>

            {/* Search, Type Filter & Export */}
            <div className='flex flex-wrap items-center gap-2'>
              <div className='relative'>
                <Search className='pointer-events-none absolute top-2 start-2.5 size-3.5 text-muted-foreground' />
                <Input
                  placeholder='Filter resources…'
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  className='h-8 w-[190px] ps-8 text-xs'
                />
              </div>
              <Select value={typeFilter} onValueChange={setTypeFilter}>
                <SelectTrigger className='h-8 w-[155px] text-xs'>
                  <SelectValue placeholder='All services' />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value='all'>All services</SelectItem>
                  {Object.entries(RESOURCE_TYPES).map(([k, v]) => (
                    <SelectItem key={k} value={k}>
                      {v.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                variant='outline'
                size='sm'
                className='h-8 px-2.5 text-xs'
                onClick={() => exportFindingsCsv(filteredData)}
                disabled={filteredData.length === 0}
              >
                <Download className='me-1 size-3' />
                CSV
              </Button>
              <Button
                variant='outline'
                size='sm'
                className='h-8 px-2.5 text-xs'
                onClick={() => exportFindingsJson(filteredData)}
                disabled={filteredData.length === 0}
              >
                <Download className='me-1 size-3' />
                JSON
              </Button>
            </div>
          </div>

          {/* Bulk Selection Bar */}
          {selectedFindings.length > 0 && (
            <div className='flex flex-wrap items-center justify-between gap-2 border-b border-border/60 bg-muted/40 px-4 py-2 text-xs'>
              <span className='font-medium'>
                {selectedFindings.length} selected ·{' '}
                <span className='font-mono'>
                  {formatMoney(
                    selectedFindings.reduce((s, f) => s + Number(f.monthlyCost || 0), 0)
                  )}
                  /mo
                </span>
              </span>
              <div className='flex items-center gap-2'>
                <Button
                  size='sm'
                  className='h-7 text-xs'
                  variant={dryRun ? 'default' : 'destructive'}
                  disabled={busy}
                  onClick={() =>
                    setConfirmState({ findings: selectedFindings, action: 'approve' })
                  }
                >
                  {dryRun ? 'Bulk Preview' : 'Bulk Remediate'}
                </Button>
                <Button
                  size='sm'
                  variant='outline'
                  className='h-7 text-xs'
                  disabled={busy}
                  onClick={() =>
                    setConfirmState({ findings: selectedFindings, action: 'ignore' })
                  }
                >
                  Ignore
                </Button>
                <Button
                  size='sm'
                  variant='ghost'
                  className='h-7 text-xs'
                  onClick={() => setSelectedIds([])}
                >
                  Clear
                </Button>
              </div>
            </div>
          )}

          {/* Data Table */}
          <Table>
            <TableHeader>
              {table.getHeaderGroups().map((hg) => (
                <TableRow key={hg.id} className='hover:bg-transparent'>
                  {hg.headers.map((h) => (
                    <TableHead
                      key={h.id}
                      className='h-9 text-xs font-medium text-muted-foreground'
                    >
                      {h.isPlaceholder
                        ? null
                        : flexRender(h.column.columnDef.header, h.getContext())}
                    </TableHead>
                  ))}
                </TableRow>
              ))}
            </TableHeader>
            <TableBody>
              {isLoading ? (
                <TableRow>
                  <TableCell
                    colSpan={columns.length}
                    className='h-24 text-center text-xs text-muted-foreground'
                  >
                    Loading findings…
                  </TableCell>
                </TableRow>
              ) : table.getRowModel().rows.length ? (
                table.getRowModel().rows.map((row) => (
                  <TableRow
                    key={row.id}
                    className='cursor-pointer border-border/50 transition-colors hover:bg-muted/40'
                    onClick={() => setSelected(row.original)}
                  >
                    {row.getVisibleCells().map((cell) => (
                      <TableCell key={cell.id} className='py-2.5'>
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </TableCell>
                    ))}
                  </TableRow>
                ))
              ) : (
                <TableRow>
                  <TableCell
                    colSpan={columns.length}
                    className='h-24 text-center text-xs text-muted-foreground'
                  >
                    No findings match your current filters.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>

          {/* Footer / Pagination */}
          <div className='flex items-center justify-between border-t border-border/60 px-4 py-2.5 text-xs text-muted-foreground'>
            <span>
              Showing {table.getRowModel().rows.length} of {filteredData.length} resources
            </span>
            {table.getPageCount() > 1 && (
              <div className='flex items-center gap-2'>
                <span>
                  Page {table.getState().pagination.pageIndex + 1} / {table.getPageCount()}
                </span>
                <Button
                  variant='outline'
                  size='sm'
                  className='h-7 px-2 text-xs'
                  onClick={() => table.previousPage()}
                  disabled={!table.getCanPreviousPage()}
                >
                  Prev
                </Button>
                <Button
                  variant='outline'
                  size='sm'
                  className='h-7 px-2 text-xs'
                  onClick={() => table.nextPage()}
                  disabled={!table.getCanNextPage()}
                >
                  Next
                </Button>
              </div>
            )}
          </div>
        </div>
      </Main>

      {/* Resource Detail Sheet */}
      <Sheet open={Boolean(selected)} onOpenChange={(open) => !open && setSelected(null)}>
        <SheetContent className='flex flex-col gap-0 p-0 sm:max-w-md'>
          {selected && (
            <>
              <SheetHeader className='border-b border-border/60 px-5 py-4'>
                <div className='flex items-center gap-2'>
                  <Badge variant='outline' className='font-mono text-[10px]'>
                    {SERVICE_BADGE[selected.type]?.code || selected.type}
                  </Badge>
                  <StatusPill status={selected.status} />
                </div>
                <div className='mt-1.5 flex items-center justify-between gap-2'>
                  <SheetTitle className='truncate font-mono text-sm'>
                    {selected.resourceId}
                  </SheetTitle>
                  <Button
                    variant='ghost'
                    size='icon'
                    className='size-7 shrink-0'
                    onClick={() => {
                      navigator.clipboard.writeText(selected.resourceId)
                      setCopiedId(true)
                      setTimeout(() => setCopiedId(false), 1500)
                    }}
                  >
                    {copiedId ? <Check className='size-3.5 text-emerald-500' /> : <Copy className='size-3.5' />}
                  </Button>
                </div>
                <SheetDescription className='text-xs'>
                  {RESOURCE_TYPES[selected.type]?.group || selected.type} · {selected.region}
                </SheetDescription>
              </SheetHeader>

              <div className='flex-1 space-y-5 overflow-y-auto px-5 py-4'>
                {/* Cost Summary Strip */}
                <div className='grid grid-cols-3 gap-2 rounded-lg border border-border/60 bg-muted/30 p-3'>
                  <div>
                    <div className='text-[11px] text-muted-foreground'>Monthly</div>
                    <div className='font-mono text-sm font-semibold tabular-nums'>
                      {formatMoney(selected.monthlyCost)}
                    </div>
                  </div>
                  <div>
                    <div className='text-[11px] text-muted-foreground'>Annualized</div>
                    <div className='font-mono text-sm font-semibold tabular-nums'>
                      {formatMoney(selected.monthlyCost * 12)}
                    </div>
                  </div>
                  <div>
                    <div className='text-[11px] text-muted-foreground'>Risk</div>
                    <div className='mt-0.5'>
                      <RiskIndicator level={selected.riskLevel} />
                    </div>
                  </div>
                </div>

                {/* Metadata Grid */}
                <div>
                  <h4 className='mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground'>
                    Resource Attributes
                  </h4>
                  <div className='grid grid-cols-2 gap-2.5 rounded-lg border border-border/60 p-3 text-xs'>
                    {Object.entries(selected.details || {}).map(([k, v]) => (
                      <div key={k} className='min-w-0'>
                        <div className='text-[11px] text-muted-foreground'>{k}</div>
                        <div className='truncate font-mono font-medium'>{String(v) || '—'}</div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* AWS CLI Command */}
                <div>
                  <div className='mb-2 flex items-center justify-between'>
                    <h4 className='flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground'>
                      <Terminal className='size-3.5' />
                      AWS CLI Remediation
                    </h4>
                    <Button
                      variant='ghost'
                      size='sm'
                      className='h-6 px-2 text-[11px]'
                      onClick={() => {
                        navigator.clipboard.writeText(buildCliCommand(selected))
                        toast.success('Copied AWS CLI command')
                      }}
                    >
                      <Copy className='me-1 size-3' />
                      Copy
                    </Button>
                  </div>
                  <pre className='overflow-x-auto rounded-lg bg-zinc-950 p-3 font-mono text-[11px] leading-relaxed text-zinc-200'>
                    {buildCliCommand(selected)}
                  </pre>
                </div>

                {/* Bedrock AI Advisor Gate */}
                <div>
                  <div className='mb-2 flex items-center justify-between'>
                    <h4 className='flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground'>
                      <Sparkles className='size-3.5' />
                      Bedrock AI Advisor
                    </h4>
                    {!selected.explanation && (
                      <span className='inline-flex items-center gap-1 text-[11px] text-amber-600 dark:text-amber-400'>
                        <Lock className='size-3' />
                        Restricted
                      </span>
                    )}
                  </div>
                  {selected.explanation ? (
                    <p className='rounded-lg border border-border/60 bg-muted/20 p-3 text-xs leading-relaxed text-muted-foreground'>
                      {selected.explanation}
                    </p>
                  ) : (
                    <div className='rounded-lg border border-dashed border-border bg-muted/20 p-3.5 text-xs text-muted-foreground'>
                      <p className='leading-relaxed'>
                        User does not have full Amazon Bedrock access in local demo mode. Deploy
                        to AWS with <code className='font-mono text-[11px]'>cdk deploy</code> to
                        enable live AI analysis.
                      </p>
                      <Button
                        variant='outline'
                        size='sm'
                        className='mt-3 h-7 text-xs'
                        onClick={() => handleRequestAi(selected)}
                      >
                        <Lock className='me-1.5 size-3' />
                        Request AI Analysis
                      </Button>
                    </div>
                  )}
                </div>
              </div>

              {selected.status === 'open' && (
                <SheetFooter className='flex-row justify-end gap-2 border-t border-border/60 px-5 py-3.5'>
                  <Button
                    variant='outline'
                    size='sm'
                    onClick={() => setConfirmState({ findings: [selected], action: 'ignore' })}
                  >
                    Ignore
                  </Button>
                  <Button
                    size='sm'
                    variant={dryRun ? 'default' : 'destructive'}
                    onClick={() => setConfirmState({ findings: [selected], action: 'approve' })}
                  >
                    {dryRun ? 'Preview remediation' : 'Remediate'}
                  </Button>
                </SheetFooter>
              )}
            </>
          )}
        </SheetContent>
      </Sheet>

      {/* Confirm Action AlertDialog */}
      <AlertDialog
        open={Boolean(confirmState)}
        onOpenChange={(open) => !open && setConfirmState(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {confirmState?.action === 'approve'
                ? dryRun
                  ? `Preview remediation (${confirmState.findings.length})`
                  : `Confirm live remediation (${confirmState.findings.length})`
                : `Ignore ${confirmState?.findings.length} finding(s)`}
            </AlertDialogTitle>
            <AlertDialogDescription asChild>
              <div className='space-y-2 text-sm text-muted-foreground'>
                <div className='font-mono text-xs text-foreground'>
                  {confirmState?.findings.length === 1
                    ? confirmState.findings[0].resourceId
                    : `${confirmState?.findings.length} selected resources`}
                </div>
                <p>
                  {confirmState?.action === 'approve'
                    ? dryRun
                      ? 'Dry-run mode is enabled. No AWS resource will be modified; planned actions will be logged.'
                      : 'WasteLens will take safety snapshots where applicable, then delete, release, or stop the selected resource(s).'
                    : 'Selected finding(s) will be marked ignored and left untouched.'}
                </p>
              </div>
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={handleConfirmAction}
              className={
                confirmState?.action === 'approve' && !dryRun
                  ? 'bg-destructive text-destructive-foreground hover:bg-destructive/90'
                  : undefined
              }
            >
              {confirmState?.action === 'approve'
                ? dryRun
                  ? 'Run preview'
                  : 'Remediate'
                : 'Ignore'}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {/* SNS Digest Preview Dialog */}
      <Dialog open={showDigest} onOpenChange={setShowDigest}>
        <DialogContent className='sm:max-w-xl'>
          <DialogHeader>
            <DialogTitle>SNS Email Digest</DialogTitle>
            <DialogDescription>{digest?.subject}</DialogDescription>
          </DialogHeader>
          <pre className='max-h-[55vh] overflow-auto rounded-lg bg-zinc-950 p-4 font-mono text-xs leading-relaxed whitespace-pre-wrap text-zinc-200'>
            {digest?.body}
          </pre>
        </DialogContent>
      </Dialog>
    </>
  )
}
