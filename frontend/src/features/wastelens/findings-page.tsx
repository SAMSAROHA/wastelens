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
  AlertTriangle,
  ArrowDownRight,
  ArrowUpDown,
  Check,
  CheckCircle2,
  Clock,
  Code2,
  Copy,
  Database,
  Download,
  FastForward,
  Globe,
  HardDrive,
  Layers,
  Loader2,
  Lock,
  Mail,
  Network,
  Play,
  Plus,
  RotateCcw,
  Search,
  Server,
  ShieldAlert,
  ShieldCheck,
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
  quarantineFinding,
  requestAiAnalysis,
  restoreFinding,
  runScan,
  seedDemo,
  sweepQuarantine,
} from '@/lib/api'
import { notifyRestricted } from '@/lib/restricted'
import {
  RESOURCE_TYPES,
  buildCliCommand,
  buildParkingCliCommand,
  exportFindingsCsv,
  exportFindingsJson,
  formatDetails,
  formatMoney,
} from '@/lib/wastelens-meta'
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

function canRestore(f: Finding): boolean {
  if (f.status === 'quarantined' || f.status === 'ignored') return true
  if (f.status === 'cleaned') {
    if (f.type === 'ebs_unattached') return Boolean(f.snapshotId)
    return f.type === 'ec2_idle' || f.type === 'rds_idle'
  }
  return false
}

function OriginBadge({ finding }: { finding: Finding }) {
  const pf = finding.preflight
  const tool = pf?.iacTool || 'clickops'
  const isBlocked = pf?.driftRisk === 'blocked'
  const hasDeps = (pf?.dependencies?.length ?? 0) > 0

  return (
    <div className='flex items-center gap-1.5'>
      <span
        className={`inline-flex items-center rounded px-1.5 py-0.5 font-mono text-[10px] font-medium uppercase ${
          pf?.iacManaged
            ? 'bg-violet-500/10 text-violet-600 dark:text-violet-400'
            : 'bg-muted text-muted-foreground'
        }`}
      >
        {tool}
      </span>
      {isBlocked ? (
        <span
          title={pf?.dependencies?.[0]?.message || 'Blocked by dependency'}
          className='inline-flex items-center text-rose-500'
        >
          <ShieldAlert className='size-3.5' />
        </span>
      ) : hasDeps ? (
        <span
          title={pf?.dependencies?.[0]?.message || 'Has soft reference'}
          className='inline-flex items-center text-amber-500'
        >
          <AlertTriangle className='size-3' />
        </span>
      ) : null}
    </div>
  )
}

function ConfidenceCell({ finding }: { finding: Finding }) {
  const score = finding.preflight?.confidenceScore ?? 70
  const color =
    score >= 75
      ? 'text-emerald-600 dark:text-emerald-400'
      : score >= 45
        ? 'text-amber-600 dark:text-amber-400'
        : 'text-rose-600 dark:text-rose-400'
  const bar =
    score >= 75 ? 'bg-emerald-500' : score >= 45 ? 'bg-amber-500' : 'bg-rose-500'
  return (
    <div className='flex items-center gap-2'>
      <span className={`w-8 font-mono text-xs font-semibold tabular-nums ${color}`}>
        {score}%
      </span>
      <div className='h-1.5 w-10 overflow-hidden rounded-full bg-muted'>
        <div className={`h-full rounded-full ${bar}`} style={{ width: `${score}%` }} />
      </div>
    </div>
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
  if (base === 'quarantined') {
    return (
      <span className='inline-flex items-center gap-1 rounded-md bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-600 dark:text-amber-400'>
        <Clock className='size-2.5' />
        Quarantined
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
  if (base === 'restored') {
    return (
      <span className='inline-flex items-center rounded-md bg-indigo-500/10 px-2 py-0.5 text-[11px] font-medium text-indigo-600 dark:text-indigo-400'>
        Restored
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
  const [parkingPresetId, setParkingPresetId] = useState('business_9_to_6')
  const [confirmState, setConfirmState] = useState<{
    findings: Finding[]
    action: 'approve' | 'ignore' | 'quarantine' | 'restore'
  } | null>(null)
  const [typedConfirm, setTypedConfirm] = useState('')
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
      toast.success('Scan completed across 6 AWS detectors (lifecycle preserved)')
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

  async function handleSweepQuarantine() {
    if (!config) return
    setBusy(true)
    try {
      const res = await sweepQuarantine(config, dryRun, 8)
      await refresh()
      toast.info(
        `Fast-forwarded +8 days (${dryRun ? 'dry-run' : 'live'}): swept ${res.expiredCount} expired quarantined resource(s)`
      )
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Sweep failed')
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
    setTypedConfirm('')
    setBusy(true)
    try {
      if (targetFindings.length === 1) {
        const finding = targetFindings[0]
        if (action === 'quarantine') {
          const res = await quarantineFinding(config, token, finding.findingId)
          await refresh()
          setSelected(null)
          const note = res.result?.note ? ` (${res.result.note})` : ''
          toast.warning(`Quarantined ${finding.resourceId} for 7 days${note}`)
        } else if (action === 'restore') {
          const res = await restoreFinding(config, token, finding.findingId)
          await refresh()
          setSelected(null)
          if (res.result?.action === 'irreversible') {
            toast.error(res.result.reason || 'Action is irreversible in AWS')
          } else if (res.result?.restoredVolumeId) {
            toast.success(
              `Restored ${finding.resourceId} → new volume ${res.result.restoredVolumeId}`
            )
          } else {
            toast.success(`Restored ${finding.resourceId} back to Open`)
          }
        } else {
          const res = await actOnFinding(config, token, finding.findingId, action, dryRun)
          await refresh()
          setSelected(null)
          setSelectedIds((prev) => prev.filter((id) => id !== finding.findingId))
          if (action === 'approve' && res.cleanup?.action === 'blocked') {
            toast.warning(res.cleanup.reason || 'Remediation blocked by pre-flight guardrail')
          } else if (action === 'approve' && res.cleanup?.action === 'dry_run') {
            toast.info(
              `Dry-run for ${finding.resourceId}: ${(res.cleanup.wouldDo || []).join(' → ')}`
            )
          } else if (action === 'approve' && res.cleanup?.action === 'cleaned') {
            const snap = res.cleanup.snapshotId ? ` · snapshot ${res.cleanup.snapshotId}` : ''
            toast.success(`Remediated ${finding.resourceId}${snap}`)
          } else {
            toast.info(`Ignored ${finding.resourceId}`)
          }
        }
      } else {
        const ids = targetFindings.map((f) => f.findingId)
        const bulkOp = action === 'restore' ? 'ignore' : action
        const res = await bulkActOnFindings(config, token, ids, bulkOp, dryRun)
        await refresh()
        setSelectedIds([])
        if (action === 'quarantine') {
          toast.warning(`Quarantined ${res.processed} findings for 7 days`)
        } else if (action === 'approve' && dryRun) {
          toast.info(`Dry-run preview completed for ${res.processed} findings`)
        } else if (action === 'approve') {
          toast.success(`Processed live remediation for ${res.processed} findings`)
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
    const quarantined = findings.filter((f) => f.status === 'quarantined')
    const cleaned = findings.filter((f) => f.status === 'cleaned' || f.status === 'restored')
    const ignored = findings.filter((f) => f.status === 'ignored')
    const sum = (list: Finding[]) => list.reduce((s, f) => s + Number(f.monthlyCost || 0), 0)
    const openCost = sum(open)
    const maxItemCost = Math.max(...findings.map((f) => Number(f.monthlyCost || 0)), 1)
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
      quarantinedCount: quarantined.length,
      cleanedCount: cleaned.length,
      ignoredCount: ignored.length,
      totalCount: findings.length,
      openCost,
      cleanedCost: sum(findings.filter((f) => f.status === 'cleaned')),
      maxItemCost,
      blockedCount: open.filter(
        (f) => f.preflight?.driftRisk === 'blocked' || f.preflight?.iacManaged
      ).length,
      byType,
      sparkData,
      deltaPct,
    }
  }, [findings, scans])

  const filteredData = useMemo(() => {
    const q = search.trim().toLowerCase()
    return findings.filter((f) => {
      if (typeFilter !== 'all' && f.type !== typeFilter) return false
      if (statusFilter === 'cleaned') {
        if (f.status !== 'cleaned' && f.status !== 'restored') return false
      } else if (statusFilter !== 'all' && !f.status.startsWith(statusFilter)) {
        return false
      }
      if (q) {
        const hay = `${f.resourceId} ${f.region} ${f.preflight?.owner || ''} ${f.preflight?.iacTool || ''} ${formatDetails(f.details)}`.toLowerCase()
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
          const env = f.preflight?.environment
          return (
            <div className='flex items-center gap-3 py-0.5'>
              <div
                className={`flex size-7 shrink-0 items-center justify-center rounded-md border ${svc.cls}`}
              >
                <Icon className='size-3.5' />
              </div>
              <div className='min-w-0'>
                <div className='flex items-center gap-1.5'>
                  <span className='truncate font-mono text-xs font-medium text-foreground'>
                    {f.resourceId}
                  </span>
                  {env === 'prod' && (
                    <span className='rounded bg-rose-500/15 px-1 py-0.2 font-mono text-[9px] font-semibold uppercase text-rose-600 dark:text-rose-400'>
                      PROD
                    </span>
                  )}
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
        id: 'origin',
        header: 'Origin',
        cell: ({ row }) => <OriginBadge finding={row.original} />,
      },
      {
        id: 'confidence',
        accessorFn: (row) => row.preflight?.confidenceScore ?? 70,
        header: ({ column }) => (
          <Button
            variant='ghost'
            size='sm'
            className='-ms-3 h-7 text-xs font-medium text-muted-foreground'
            onClick={() => column.toggleSorting(column.getIsSorted() === 'asc')}
          >
            Confidence
            <ArrowUpDown className='ms-1 size-3' />
          </Button>
        ),
        cell: ({ row }) => <ConfidenceCell finding={row.original} />,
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
          if (f.status === 'open') {
            const blocked = !dryRun && (f.preflight?.driftRisk === 'blocked' || f.preflight?.iacManaged)
            return (
              <div className='text-end' onClick={(e) => e.stopPropagation()}>
                <Button
                  variant='ghost'
                  size='sm'
                  className='h-7 border border-border/60 px-2.5 text-xs font-medium hover:bg-accent'
                  disabled={busy}
                  onClick={() =>
                    blocked
                      ? setSelected(f)
                      : setConfirmState({ findings: [f], action: 'approve' })
                  }
                >
                  {dryRun ? 'Preview' : blocked ? 'Inspect' : 'Remediate'}
                </Button>
              </div>
            )
          }
          if (canRestore(f)) {
            return (
              <div className='text-end' onClick={(e) => e.stopPropagation()}>
                <Button
                  variant='ghost'
                  size='sm'
                  className='h-7 border border-border/60 px-2.5 text-xs font-medium hover:bg-accent'
                  disabled={busy}
                  onClick={() => setConfirmState({ findings: [f], action: 'restore' })}
                >
                  <RotateCcw className='me-1 size-3' />
                  {f.status === 'ignored' ? 'Un-ignore' : 'Restore'}
                </Button>
              </div>
            )
          }
          return null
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

  // Confirm modal helpers
  const confirmTarget = confirmState?.findings.length === 1 ? confirmState.findings[0] : null
  const isProdLiveConfirm =
    confirmState?.action === 'approve' &&
    !dryRun &&
    confirmState.findings.some((f) => f.preflight?.environment === 'prod')
  const prodConfirmTargetId =
    confirmState?.findings.find((f) => f.preflight?.environment === 'prod')?.resourceId || ''
  const isIrreversibleLive =
    confirmState?.action === 'approve' &&
    !dryRun &&
    confirmState.findings.some((f) => f.preflight?.reversible === false)
  const confirmDisabled = isProdLiveConfirm && typedConfirm.trim() !== prodConfirmTargetId

  const activeParkingOption = useMemo(() => {
    const opts = selected?.preflight?.parkingEstimate?.options || []
    return opts.find((o) => o.id === parkingPresetId) || opts[0] || null
  }, [selected, parkingPresetId])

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
        {/* Top Bento Strip */}
        <div className='grid gap-4 lg:grid-cols-12'>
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

          <div className='flex flex-col justify-between rounded-xl border border-border/70 bg-card p-5 lg:col-span-4'>
            <div className='grid grid-cols-3 gap-3 border-b border-border/60 pb-3.5'>
              <div>
                <div className='text-[11px] font-medium text-muted-foreground'>Open</div>
                <div className='mt-0.5 font-mono text-lg font-semibold tabular-nums'>
                  {summary.openCount}
                </div>
              </div>
              <div>
                <div className='text-[11px] font-medium text-muted-foreground'>IaC / Guarded</div>
                <div className='mt-0.5 font-mono text-lg font-semibold text-amber-600 tabular-nums dark:text-amber-400'>
                  {summary.blockedCount}
                </div>
              </div>
              <div>
                <div className='text-[11px] font-medium text-muted-foreground'>Reclaimed</div>
                <div className='mt-0.5 font-mono text-lg font-semibold text-emerald-600 tabular-nums dark:text-emerald-400'>
                  {formatMoney(summary.cleanedCost)}
                </div>
              </div>
            </div>

            <div className='pt-3.5'>
              <div className='mb-2 flex items-center justify-between text-[11px] font-medium text-muted-foreground'>
                <span>Scan Pipeline</span>
                <span className='font-mono'>{scanning ? 'running…' : 'pre-flight active'}</span>
              </div>
              <div className='space-y-1.5'>
                {(pipelineSteps.length > 0
                  ? pipelineSteps
                  : [
                      { id: 'd', label: 'Detectors (6)', status: 'completed', durationMs: 0 },
                      { id: 's', label: 'Pricing & Lifecycle', status: 'completed', durationMs: 0 },
                      { id: 'b', label: 'Amazon Bedrock AI', status: 'restricted', durationMs: 0 },
                      { id: 'n', label: 'SNS Digest', status: 'completed', durationMs: 0 },
                    ]
                ).map((step) => (
                  <div key={step.id} className='flex items-center justify-between text-xs'>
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
          <div className='flex flex-wrap items-center justify-between gap-3 border-b border-border/60 px-4 py-3'>
            <div className='inline-flex flex-wrap items-center rounded-lg bg-muted/70 p-0.5 text-xs'>
              {[
                { id: 'open', label: 'Open', count: summary.openCount },
                { id: 'quarantined', label: 'Quarantined', count: summary.quarantinedCount },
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

            <div className='flex flex-wrap items-center gap-2'>
              {isDemo && summary.quarantinedCount > 0 && (
                <Button
                  variant='outline'
                  size='sm'
                  className='h-8 border-amber-500/40 px-2.5 text-xs text-amber-600 dark:text-amber-400'
                  disabled={busy}
                  onClick={handleSweepQuarantine}
                  title='Simulate 7-day grace period expiry via SweeperFn'
                >
                  <FastForward className='me-1 size-3' />
                  Fast-forward 7d Sweep
                </Button>
              )}
              <div className='relative'>
                <Search className='pointer-events-none absolute top-2 start-2.5 size-3.5 text-muted-foreground' />
                <Input
                  placeholder='Filter ID, owner, IaC…'
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  className='h-8 w-[180px] ps-8 text-xs'
                />
              </div>
              <Select value={typeFilter} onValueChange={setTypeFilter}>
                <SelectTrigger className='h-8 w-[145px] text-xs'>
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
                  variant='outline'
                  className='h-7 text-xs'
                  disabled={busy}
                  onClick={() =>
                    setConfirmState({ findings: selectedFindings, action: 'quarantine' })
                  }
                >
                  <Clock className='me-1 size-3' />
                  Quarantine (7d)
                </Button>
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
        <SheetContent className='flex flex-col gap-0 p-0 sm:max-w-lg'>
          {selected && (
            <>
              <SheetHeader className='border-b border-border/60 px-5 py-4'>
                <div className='flex items-center gap-2'>
                  <Badge variant='outline' className='font-mono text-[10px]'>
                    {SERVICE_BADGE[selected.type]?.code || selected.type}
                  </Badge>
                  <OriginBadge finding={selected} />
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
                    {copiedId ? (
                      <Check className='size-3.5 text-emerald-500' />
                    ) : (
                      <Copy className='size-3.5' />
                    )}
                  </Button>
                </div>
                <SheetDescription className='text-xs'>
                  {RESOURCE_TYPES[selected.type]?.group || selected.type} · {selected.region} ·
                  Owner: {selected.preflight?.owner || 'unassigned'} · Env:{' '}
                  {selected.preflight?.environment || 'untagged'}
                </SheetDescription>
              </SheetHeader>

              <div className='flex-1 space-y-4 overflow-y-auto px-5 py-4'>
                {/* Cost + Confidence + Reversibility Strip */}
                <div className='grid grid-cols-3 gap-2 rounded-lg border border-border/60 bg-muted/30 p-3'>
                  <div>
                    <div className='text-[11px] text-muted-foreground'>Monthly / Year</div>
                    <div className='font-mono text-sm font-semibold tabular-nums'>
                      {formatMoney(selected.monthlyCost)}
                    </div>
                    <div className='font-mono text-[10px] text-muted-foreground'>
                      {formatMoney(selected.monthlyCost * 12)}/yr
                    </div>
                  </div>
                  <div>
                    <div className='text-[11px] text-muted-foreground'>Confidence</div>
                    <div className='mt-1'>
                      <ConfidenceCell finding={selected} />
                    </div>
                  </div>
                  <div>
                    <div className='text-[11px] text-muted-foreground'>Rollback</div>
                    <div className='mt-1 text-xs font-medium'>
                      {selected.preflight?.reversible ? (
                        <span className='text-emerald-600 dark:text-emerald-400'>Reversible</span>
                      ) : (
                        <span className='text-amber-600 dark:text-amber-400'>Irreversible</span>
                      )}
                    </div>
                  </div>
                </div>

                {/* Quarantine / Snapshot Banner */}
                {(selected.quarantineUntil || selected.snapshotId || selected.restoredVolumeId) && (
                  <div className='space-y-1 rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs'>
                    {selected.quarantineUntil && (
                      <div>
                        <span className='font-medium'>Quarantine expires:</span>{' '}
                        <span className='font-mono'>
                          {new Date(selected.quarantineUntil).toLocaleString()}
                        </span>
                      </div>
                    )}
                    {selected.snapshotId && (
                      <div>
                        <span className='font-medium'>Safety Snapshot:</span>{' '}
                        <span className='font-mono'>{selected.snapshotId}</span>
                      </div>
                    )}
                    {selected.restoredVolumeId && (
                      <div className='text-emerald-600 dark:text-emerald-400'>
                        <span className='font-medium'>Restored Volume:</span>{' '}
                        <span className='font-mono'>{selected.restoredVolumeId}</span>
                      </div>
                    )}
                  </div>
                )}

                {/* Blast-Radius & Pre-Flight Check */}
                {selected.preflight && (
                  <div className='rounded-lg border border-border/60 p-3.5'>
                    <div className='mb-2 flex items-center justify-between'>
                      <h4 className='flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground'>
                        <ShieldCheck className='size-3.5' />
                        Pre-Flight &amp; Blast Radius
                      </h4>
                      <span className='font-mono text-[11px] text-muted-foreground'>
                        {selected.preflight.dependencies.length} dep(s)
                      </span>
                    </div>

                    {selected.preflight.dependencies.length > 0 ? (
                      <div className='mb-3 space-y-1.5'>
                        {selected.preflight.dependencies.map((d, i) => (
                          <div
                            key={i}
                            className={`flex items-start gap-2 rounded-md p-2 text-xs ${
                              d.severity === 'blocker'
                                ? 'bg-rose-500/10 text-rose-600 dark:text-rose-400'
                                : 'bg-amber-500/10 text-amber-700 dark:text-amber-400'
                            }`}
                          >
                            {d.severity === 'blocker' ? (
                              <ShieldAlert className='mt-0.5 size-3.5 shrink-0' />
                            ) : (
                              <AlertTriangle className='mt-0.5 size-3.5 shrink-0' />
                            )}
                            <div>
                              <span className='font-semibold uppercase'>{d.severity}: </span>
                              {d.message}
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div className='mb-3 flex items-center gap-1.5 text-xs text-emerald-600 dark:text-emerald-400'>
                        <CheckCircle2 className='size-3.5' />
                        No blocking AMI, Target Group, or Security Group references detected.
                      </div>
                    )}

                    <div className='flex flex-wrap gap-1.5'>
                      {selected.preflight.confidenceSignals.map((sig, i) => (
                        <span
                          key={i}
                          title={sig.detail}
                          className='inline-flex items-center gap-1 rounded bg-muted px-2 py-0.5 text-[11px]'
                        >
                          <span className='text-muted-foreground'>{sig.label}</span>
                          <span
                            className={`font-mono font-semibold ${
                              sig.impact >= 0
                                ? 'text-emerald-600 dark:text-emerald-400'
                                : 'text-rose-600 dark:text-rose-400'
                            }`}
                          >
                            {sig.impact > 0 ? `+${sig.impact}` : sig.impact}
                          </span>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {/* IaC Drift Guard */}
                {selected.preflight?.iacManaged && (
                  <div className='rounded-lg border border-violet-500/30 bg-violet-500/5 p-3.5'>
                    <div className='mb-1.5 flex items-center justify-between'>
                      <h4 className='flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-violet-600 dark:text-violet-400'>
                        <Code2 className='size-3.5' />
                        IaC Drift Guard ({selected.preflight.iacTool.toUpperCase()})
                      </h4>
                      <Button
                        variant='ghost'
                        size='sm'
                        className='h-6 px-2 text-[11px]'
                        onClick={() => {
                          navigator.clipboard.writeText(selected.preflight?.iacSnippet || '')
                          toast.success('Copied IaC removal snippet')
                        }}
                      >
                        <Copy className='me-1 size-3' />
                        Copy
                      </Button>
                    </div>
                    <p className='mb-2 text-xs text-muted-foreground'>
                      Managed by{' '}
                      <span className='font-mono text-foreground'>
                        {selected.preflight.iacStack}
                      </span>
                      . Live API deletion is refused to prevent infrastructure drift—remove in code:
                    </p>
                    <pre className='overflow-x-auto rounded-md bg-zinc-950 p-2.5 font-mono text-[11px] leading-relaxed text-zinc-200'>
                      {selected.preflight.iacSnippet}
                    </pre>
                  </div>
                )}

                {/* Off-Hours Parking Simulator (EC2 & RDS) */}
                {selected.preflight?.parkingEstimate && activeParkingOption && (
                  <div className='rounded-lg border border-border/60 p-3.5'>
                    <div className='mb-2 flex items-center justify-between'>
                      <h4 className='flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground'>
                        <Clock className='size-3.5' />
                        Off-Hours Parking Simulator
                      </h4>
                      <span className='font-mono text-xs font-semibold text-emerald-600 dark:text-emerald-400'>
                        Save {formatMoney(activeParkingOption.monthlySavings)}/mo (
                        {activeParkingOption.savingsPct}%)
                      </span>
                    </div>
                    <div className='mb-2.5 grid grid-cols-3 gap-1.5'>
                      {selected.preflight.parkingEstimate.options.map((opt) => (
                        <button
                          key={opt.id}
                          type='button'
                          onClick={() => setParkingPresetId(opt.id)}
                          className={`rounded-md border px-2 py-1.5 text-left text-[11px] transition-colors ${
                            activeParkingOption.id === opt.id
                              ? 'border-primary bg-primary/10 font-medium text-foreground'
                              : 'border-border/60 text-muted-foreground hover:text-foreground'
                          }`}
                        >
                          <div className='font-mono font-semibold'>{opt.savingsPct}% off</div>
                          <div className='truncate text-[10px] opacity-80'>
                            {opt.label.split('(')[0].trim()}
                          </div>
                        </button>
                      ))}
                    </div>
                    <div className='mb-2 flex items-center justify-between text-[11px] text-muted-foreground'>
                      <span>
                        {activeParkingOption.label} · {formatMoney(activeParkingOption.annualSavings)}
                        /yr saved without deleting
                      </span>
                      <Button
                        variant='ghost'
                        size='sm'
                        className='h-6 px-2 text-[11px]'
                        onClick={() => {
                          navigator.clipboard.writeText(
                            buildParkingCliCommand(selected, activeParkingOption)
                          )
                          toast.success('Copied EventBridge Scheduler CLI command')
                        }}
                      >
                        <Copy className='me-1 size-3' />
                        Copy CLI
                      </Button>
                    </div>
                    <pre className='max-h-28 overflow-auto rounded-md bg-zinc-950 p-2.5 font-mono text-[10px] leading-relaxed text-zinc-200'>
                      {buildParkingCliCommand(selected, activeParkingOption)}
                    </pre>
                  </div>
                )}

                {/* AWS CLI Command */}
                <div>
                  <div className='mb-1.5 flex items-center justify-between'>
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
                  <pre className='overflow-x-auto rounded-lg bg-zinc-950 p-2.5 font-mono text-[11px] leading-relaxed text-zinc-200'>
                    {buildCliCommand(selected)}
                  </pre>
                </div>

                {/* Bedrock AI Advisor Gate */}
                <div>
                  <div className='mb-1.5 flex items-center justify-between'>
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
                    <div className='rounded-lg border border-dashed border-border bg-muted/20 p-3 text-xs text-muted-foreground'>
                      <p className='leading-relaxed'>
                        Amazon Bedrock AI analysis is disabled in the local demo. Deploy to AWS
                        with <code className='font-mono text-[11px]'>cdk deploy</code> for live AI
                        explanations.
                      </p>
                      <Button
                        variant='outline'
                        size='sm'
                        className='mt-2.5 h-7 text-xs'
                        onClick={() => handleRequestAi(selected)}
                      >
                        <Lock className='me-1.5 size-3' />
                        Request AI Analysis
                      </Button>
                    </div>
                  )}
                </div>
              </div>

              {/* Action Footer */}
              <SheetFooter className='flex-row justify-end gap-2 border-t border-border/60 px-5 py-3.5'>
                {selected.status === 'open' && (
                  <>
                    <Button
                      variant='ghost'
                      size='sm'
                      onClick={() => setConfirmState({ findings: [selected], action: 'ignore' })}
                    >
                      Ignore
                    </Button>
                    <Button
                      variant='outline'
                      size='sm'
                      onClick={() =>
                        setConfirmState({ findings: [selected], action: 'quarantine' })
                      }
                    >
                      <Clock className='me-1.5 size-3.5' />
                      Quarantine (7d)
                    </Button>
                    <Button
                      size='sm'
                      variant={dryRun ? 'default' : 'destructive'}
                      disabled={
                        !dryRun &&
                        (selected.preflight?.driftRisk === 'blocked' ||
                          selected.preflight?.iacManaged)
                      }
                      onClick={() => setConfirmState({ findings: [selected], action: 'approve' })}
                    >
                      {dryRun
                        ? 'Preview'
                        : selected.preflight?.driftRisk === 'blocked'
                          ? 'Blocked'
                          : selected.preflight?.iacManaged
                            ? 'IaC Guarded'
                            : 'Remediate'}
                    </Button>
                  </>
                )}
                {canRestore(selected) && (
                  <Button
                    size='sm'
                    variant='default'
                    onClick={() => setConfirmState({ findings: [selected], action: 'restore' })}
                  >
                    <RotateCcw className='me-1.5 size-3.5' />
                    {selected.status === 'ignored' ? 'Un-ignore' : '1-Click Restore'}
                  </Button>
                )}
              </SheetFooter>
            </>
          )}
        </SheetContent>
      </Sheet>

      {/* Confirm Action AlertDialog */}
      <AlertDialog
        open={Boolean(confirmState)}
        onOpenChange={(open) => {
          if (!open) {
            setConfirmState(null)
            setTypedConfirm('')
          }
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle className='flex items-center gap-2'>
              <span>
                {confirmState?.action === 'approve'
                  ? dryRun
                    ? `Preview remediation (${confirmState.findings.length})`
                    : `Confirm live remediation (${confirmState.findings.length})`
                  : confirmState?.action === 'quarantine'
                    ? `Quarantine for 7 days (${confirmState.findings.length})`
                    : confirmState?.action === 'restore'
                      ? 'Confirm 1-click restore'
                      : `Ignore ${confirmState?.findings.length} finding(s)`}
              </span>
              {isIrreversibleLive && (
                <Badge variant='destructive' className='text-[10px]'>
                  Irreversible
                </Badge>
              )}
            </AlertDialogTitle>
            <AlertDialogDescription asChild>
              <div className='space-y-3 text-sm text-muted-foreground'>
                <div className='font-mono text-xs text-foreground'>
                  {confirmTarget
                    ? confirmTarget.resourceId
                    : `${confirmState?.findings.length} selected resources`}
                </div>
                <p className='text-xs leading-relaxed'>
                  {confirmState?.action === 'approve'
                    ? dryRun
                      ? 'Dry-run mode is enabled. No AWS resource will be modified; planned actions will be logged.'
                      : isIrreversibleLive
                        ? 'Warning: Deleting/releasing Elastic IPs, Snapshots, or Load Balancers cannot be undone in AWS.'
                        : 'WasteLens will take safety snapshots where applicable, then delete or stop the selected resource(s).'
                    : confirmState?.action === 'quarantine'
                      ? confirmTarget?.type === 'rds_idle'
                        ? 'Stops the RDS instance and tags it for 7-day quarantine. Note: AWS automatically restarts stopped RDS instances after 7 days.'
                        : 'Tags the resource with a 7-day grace period, snapshots EBS volumes, and stops idle EC2/RDS without deleting.'
                      : confirmState?.action === 'restore'
                        ? confirmTarget?.status === 'cleaned' && confirmTarget?.type === 'ebs_unattached'
                          ? `Creates a new EBS volume from safety snapshot ${confirmTarget.snapshotId} (new Volume ID will be assigned).`
                          : 'Removes quarantine tags and restarts stopped EC2/RDS instances, returning the finding to Open.'
                        : 'Selected finding(s) will be marked ignored and carried forward across future scans.'}
                </p>

                {isProdLiveConfirm && (
                  <div className='space-y-1.5 rounded-md border border-rose-500/40 bg-rose-500/5 p-3'>
                    <div className='text-xs font-medium text-rose-600 dark:text-rose-400'>
                      Production resource detected — type{' '}
                      <code className='font-mono'>{prodConfirmTargetId}</code> to confirm:
                    </div>
                    <Input
                      value={typedConfirm}
                      onChange={(e) => setTypedConfirm(e.target.value)}
                      placeholder={prodConfirmTargetId}
                      className='h-8 font-mono text-xs'
                      autoFocus
                    />
                  </div>
                )}
              </div>
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              disabled={confirmDisabled}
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
                : confirmState?.action === 'quarantine'
                  ? 'Quarantine (7d)'
                  : confirmState?.action === 'restore'
                    ? 'Restore now'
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
