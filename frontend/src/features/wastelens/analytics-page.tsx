import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { getFindings, getScans } from '@/lib/api'
import { RESOURCE_TYPES, formatMoney } from '@/lib/wastelens-meta'
import { useWasteLens } from '@/context/wastelens-provider'
import { Badge } from '@/components/ui/badge'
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

export function AnalyticsPage() {
  const { config, token, dryRun } = useWasteLens()

  const { data: scans = [], isLoading: scansLoading } = useQuery({
    queryKey: ['scans', config, token],
    queryFn: () => getScans(config!, token),
    enabled: Boolean(config && token),
  })

  const { data: findingsData } = useQuery({
    queryKey: ['findings', config, token],
    queryFn: () => getFindings(config!, token),
    enabled: Boolean(config && token),
  })

  const trendData = useMemo(
    () =>
      scans.map((s) => ({
        date: new Date(s.startedAt).toLocaleDateString('en-US', {
          month: 'short',
          day: 'numeric',
        }),
        waste: Number(s.totalMonthlySavings || 0),
        reclaimed: Number(s.reclaimedMonthlySavings || 0),
        findings: s.findingCount,
      })),
    [scans]
  )

  const serviceBreakdown = useMemo(() => {
    const open = (findingsData?.findings || []).filter((f) => f.status === 'open')
    return Object.entries(RESOURCE_TYPES)
      .map(([key, meta]) => {
        const items = open.filter((f) => f.type === key)
        return {
          name: meta.label,
          color: meta.color,
          cost: Number(items.reduce((s, f) => s + Number(f.monthlyCost || 0), 0).toFixed(2)),
          count: items.length,
        }
      })
      .sort((a, b) => b.cost - a.cost)
  }, [findingsData])

  const ownerBreakdown = useMemo(() => {
    const open = (findingsData?.findings || []).filter((f) => f.status === 'open')
    const total = open.reduce((s, f) => s + Number(f.monthlyCost || 0), 0) || 1
    const map = new Map<
      string,
      { owner: string; envs: Set<string>; count: number; iac: number; cost: number }
    >()
    for (const f of open) {
      const owner = f.preflight?.owner || 'unassigned'
      const env = f.preflight?.environment || 'untagged'
      const cur = map.get(owner) || { owner, envs: new Set<string>(), count: 0, iac: 0, cost: 0 }
      cur.envs.add(env)
      cur.count += 1
      if (f.preflight?.iacManaged) cur.iac += 1
      cur.cost += Number(f.monthlyCost || 0)
      map.set(owner, cur)
    }
    return Array.from(map.values())
      .map((r) => ({
        ...r,
        envsList: Array.from(r.envs).join(', '),
        share: Math.round((r.cost / total) * 100),
      }))
      .sort((a, b) => b.cost - a.cost)
  }, [findingsData])

  const kpis = useMemo(() => {
    const latest = scans[scans.length - 1]
    const peak = scans.reduce((m, s) => Math.max(m, Number(s.totalMonthlySavings || 0)), 0)
    const totalReclaimed = Number(latest?.reclaimedMonthlySavings || 0)
    return {
      totalScans: scans.length,
      peakWaste: peak,
      currentWaste: Number(latest?.totalMonthlySavings || 0),
      totalReclaimed,
    }
  }, [scans])

  return (
    <>
      <Header fixed>
        <div className='flex w-full items-center justify-between gap-4'>
          <div className='flex items-center gap-2 text-xs'>
            <span className='font-medium text-foreground'>Analytics</span>
            <span className='text-muted-foreground/50'>/</span>
            <span className='text-muted-foreground'>Cost Trajectory &amp; Scan History</span>
          </div>
          <div className='flex items-center gap-2'>
            <Badge variant={dryRun ? 'secondary' : 'destructive'} className='text-[11px]'>
              {dryRun ? 'Dry-Run' : 'Live'}
            </Badge>
            <ThemeSwitch />
          </div>
        </div>
      </Header>

      <Main className='flex flex-1 flex-col gap-5 py-5'>
        {/* Compact Metric Strip */}
        <div className='grid grid-cols-2 divide-x divide-border/60 rounded-lg border border-border/70 bg-card lg:grid-cols-4'>
          <div className='p-4'>
            <div className='text-[11px] font-medium text-muted-foreground'>Current Monthly Waste</div>
            <div className='mt-1 font-mono text-xl font-semibold tabular-nums'>
              {formatMoney(kpis.currentWaste)}
            </div>
          </div>
          <div className='p-4'>
            <div className='text-[11px] font-medium text-muted-foreground'>14-Day Peak Waste</div>
            <div className='mt-1 font-mono text-xl font-semibold tabular-nums'>
              {formatMoney(kpis.peakWaste)}
            </div>
          </div>
          <div className='p-4'>
            <div className='text-[11px] font-medium text-muted-foreground'>Reclaimed Monthly</div>
            <div className='mt-1 font-mono text-xl font-semibold text-emerald-600 tabular-nums dark:text-emerald-400'>
              {formatMoney(kpis.totalReclaimed)}
            </div>
          </div>
          <div className='p-4'>
            <div className='text-[11px] font-medium text-muted-foreground'>Recorded Scans</div>
            <div className='mt-1 font-mono text-xl font-semibold tabular-nums'>
              {kpis.totalScans}
            </div>
          </div>
        </div>

        {/* Charts Grid */}
        <div className='grid gap-4 lg:grid-cols-2'>
          <div className='rounded-lg border border-border/70 bg-card p-5'>
            <div className='mb-4 flex items-center justify-between'>
              <div>
                <h2 className='text-sm font-semibold'>Monthly Waste vs. Reclaimed Savings</h2>
                <p className='text-xs text-muted-foreground'>USD/month across historical scans</p>
              </div>
              <div className='flex items-center gap-3 text-[11px] text-muted-foreground'>
                <span className='inline-flex items-center gap-1.5'>
                  <span className='size-2 rounded-full bg-blue-600' />
                  Waste
                </span>
                <span className='inline-flex items-center gap-1.5'>
                  <span className='size-2 rounded-full bg-emerald-600' />
                  Reclaimed
                </span>
              </div>
            </div>
            <div className='h-[260px]'>
              {trendData.length > 0 ? (
                <ResponsiveContainer width='100%' height='100%'>
                  <AreaChart data={trendData} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                    <defs>
                      <linearGradient id='wasteFill' x1='0' y1='0' x2='0' y2='1'>
                        <stop offset='5%' stopColor='#2563eb' stopOpacity={0.22} />
                        <stop offset='95%' stopColor='#2563eb' stopOpacity={0} />
                      </linearGradient>
                      <linearGradient id='reclaimFill' x1='0' y1='0' x2='0' y2='1'>
                        <stop offset='5%' stopColor='#16a34a' stopOpacity={0.22} />
                        <stop offset='95%' stopColor='#16a34a' stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray='3 3' strokeOpacity={0.15} />
                    <XAxis dataKey='date' tick={{ fontSize: 11 }} axisLine={false} tickLine={false} />
                    <YAxis
                      tick={{ fontSize: 11 }}
                      tickFormatter={(v) => `$${v}`}
                      axisLine={false}
                      tickLine={false}
                    />
                    <Tooltip
                      contentStyle={{ fontSize: '12px', borderRadius: '6px' }}
                      formatter={(val) => formatMoney(Number(val))}
                    />
                    <Area
                      type='monotone'
                      dataKey='waste'
                      name='Identified Waste'
                      stroke='#2563eb'
                      fill='url(#wasteFill)'
                      strokeWidth={2}
                    />
                    <Area
                      type='monotone'
                      dataKey='reclaimed'
                      name='Reclaimed'
                      stroke='#16a34a'
                      fill='url(#reclaimFill)'
                      strokeWidth={2}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <div className='flex h-full items-center justify-center text-xs text-muted-foreground'>
                  {scansLoading ? 'Loading scan history…' : 'No scan history yet.'}
                </div>
              )}
            </div>
          </div>

          <div className='rounded-lg border border-border/70 bg-card p-5'>
            <div className='mb-4'>
              <h2 className='text-sm font-semibold'>Open Monthly Cost by AWS Service</h2>
              <p className='text-xs text-muted-foreground'>Active findings across all 6 detectors</p>
            </div>
            <div className='h-[260px]'>
              <ResponsiveContainer width='100%' height='100%'>
                <BarChart
                  data={serviceBreakdown}
                  margin={{ top: 8, right: 8, left: -12, bottom: 0 }}
                >
                  <CartesianGrid strokeDasharray='3 3' strokeOpacity={0.15} vertical={false} />
                  <XAxis dataKey='name' tick={{ fontSize: 11 }} axisLine={false} tickLine={false} />
                  <YAxis
                    tick={{ fontSize: 11 }}
                    tickFormatter={(v) => `$${v}`}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip
                    contentStyle={{ fontSize: '12px', borderRadius: '6px' }}
                    formatter={(val) => [formatMoney(Number(val)), 'Monthly Cost']}
                  />
                  <Bar dataKey='cost' radius={[4, 4, 0, 0]} maxBarSize={42}>
                    {serviceBreakdown.map((entry) => (
                      <Cell key={entry.name} fill={entry.color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>

        {/* Open Waste by Owner & Environment */}
        <div className='overflow-hidden rounded-lg border border-border/70 bg-card'>
          <div className='border-b border-border/60 px-4 py-3'>
            <h2 className='text-sm font-semibold'>Open Waste by Owner &amp; Environment</h2>
          </div>
          <Table>
            <TableHeader>
              <TableRow className='hover:bg-transparent'>
                <TableHead className='h-9 text-xs'>Owner / Team</TableHead>
                <TableHead className='h-9 text-xs'>Environments</TableHead>
                <TableHead className='h-9 text-end text-xs'>Open Findings</TableHead>
                <TableHead className='h-9 text-end text-xs'>IaC Managed</TableHead>
                <TableHead className='h-9 text-end text-xs'>Monthly Cost</TableHead>
                <TableHead className='h-9 text-end text-xs'>Share</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {ownerBreakdown.map((row) => (
                <TableRow key={row.owner} className='border-border/50'>
                  <TableCell className='py-2.5 font-mono text-xs font-medium'>
                    {row.owner}
                  </TableCell>
                  <TableCell className='py-2.5 text-xs text-muted-foreground'>
                    {row.envsList}
                  </TableCell>
                  <TableCell className='py-2.5 text-end font-mono text-xs tabular-nums'>
                    {row.count}
                  </TableCell>
                  <TableCell className='py-2.5 text-end font-mono text-xs text-muted-foreground tabular-nums'>
                    {row.iac} / {row.count}
                  </TableCell>
                  <TableCell className='py-2.5 text-end font-mono text-xs font-medium tabular-nums'>
                    {formatMoney(row.cost)}
                  </TableCell>
                  <TableCell className='py-2.5 text-end font-mono text-xs text-muted-foreground tabular-nums'>
                    {row.share}%
                  </TableCell>
                </TableRow>
              ))}
              {ownerBreakdown.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className='h-20 text-center text-xs text-muted-foreground'>
                    No open waste attributed yet.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>

        {/* Scan History Table */}
        <div className='overflow-hidden rounded-lg border border-border/70 bg-card'>
          <div className='border-b border-border/60 px-4 py-3'>
            <h2 className='text-sm font-semibold'>Scan History</h2>
          </div>
          <Table>
            <TableHeader>
              <TableRow className='hover:bg-transparent'>
                <TableHead className='h-9 text-xs'>Started At</TableHead>
                <TableHead className='h-9 text-xs'>Scan ID</TableHead>
                <TableHead className='h-9 text-end text-xs'>Findings</TableHead>
                <TableHead className='h-9 text-end text-xs'>Monthly Waste</TableHead>
                <TableHead className='h-9 text-end text-xs'>Reclaimed</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {[...scans].reverse().map((s) => (
                <TableRow key={s.scanId} className='border-border/50'>
                  <TableCell className='py-2.5 text-xs text-muted-foreground tabular-nums'>
                    {new Date(s.startedAt).toLocaleString()}
                  </TableCell>
                  <TableCell className='py-2.5 font-mono text-xs'>{s.scanId}</TableCell>
                  <TableCell className='py-2.5 text-end font-mono text-xs tabular-nums'>
                    {s.findingCount}
                  </TableCell>
                  <TableCell className='py-2.5 text-end font-mono text-xs font-medium tabular-nums'>
                    {formatMoney(s.totalMonthlySavings)}
                  </TableCell>
                  <TableCell className='py-2.5 text-end font-mono text-xs text-emerald-600 tabular-nums dark:text-emerald-400'>
                    {formatMoney(s.reclaimedMonthlySavings || 0)}
                  </TableCell>
                </TableRow>
              ))}
              {scans.length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className='h-24 text-center text-xs text-muted-foreground'>
                    No scans recorded yet.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
      </Main>
    </>
  )
}
