import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { getActivity } from '@/lib/api'
import { useWasteLens } from '@/context/wastelens-provider'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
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

export function AuditLogPage() {
  const { config, dryRun } = useWasteLens()
  const isDemo = Boolean(config?.demoMode)
  const [search, setSearch] = useState('')
  const [levelFilter, setLevelFilter] = useState('all')

  const { data: events = [], isLoading } = useQuery({
    queryKey: ['activity', config],
    queryFn: () => getActivity(config!),
    enabled: Boolean(config && isDemo),
  })

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return events.filter((ev) => {
      if (levelFilter !== 'all' && ev.level !== levelFilter) return false
      if (q && !`${ev.action} ${ev.detail}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [events, search, levelFilter])

  return (
    <>
      <Header fixed>
        <div className='flex w-full items-center justify-between gap-4'>
          <div className='flex items-center gap-2 text-xs'>
            <span className='font-medium text-foreground'>Audit Log</span>
            <span className='text-muted-foreground/50'>/</span>
            <span className='text-muted-foreground'>Execution &amp; Remediation Events</span>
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
        <div className='overflow-hidden rounded-lg border border-border/70 bg-card'>
          <div className='flex flex-wrap items-center justify-between gap-3 border-b border-border/60 px-4 py-3'>
            <div className='inline-flex items-center rounded-md bg-muted/70 p-0.5 text-xs'>
              {[
                { id: 'all', label: 'All' },
                { id: 'success', label: 'Cleaned' },
                { id: 'warn', label: 'Dry-Run' },
                { id: 'info', label: 'Scans' },
              ].map((t) => (
                <button
                  key={t.id}
                  type='button'
                  onClick={() => setLevelFilter(t.id)}
                  className={`rounded-sm px-2.5 py-1 font-medium transition-colors ${
                    levelFilter === t.id
                      ? 'bg-background text-foreground shadow-xs'
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>

            <div className='relative'>
              <Search className='pointer-events-none absolute top-2 start-2.5 size-3.5 text-muted-foreground' />
              <Input
                placeholder='Filter events…'
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className='h-8 w-[210px] ps-8 text-xs'
              />
            </div>
          </div>

          <Table>
            <TableHeader>
              <TableRow className='hover:bg-transparent'>
                <TableHead className='h-9 w-[190px] text-xs'>Timestamp</TableHead>
                <TableHead className='h-9 w-[130px] text-xs'>Event</TableHead>
                <TableHead className='h-9 text-xs'>Details</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {isLoading ? (
                <TableRow>
                  <TableCell colSpan={3} className='h-24 text-center text-xs text-muted-foreground'>
                    Loading events…
                  </TableCell>
                </TableRow>
              ) : filtered.length ? (
                filtered.map((ev, idx) => (
                  <TableRow key={idx} className='border-border/50'>
                    <TableCell className='py-2.5 font-mono text-xs text-muted-foreground tabular-nums'>
                      {new Date(ev.timestamp).toLocaleString()}
                    </TableCell>
                    <TableCell className='py-2.5'>
                      <span
                        className={`inline-flex items-center rounded-sm px-2 py-0.5 font-mono text-[11px] font-medium ${
                          ev.level === 'success'
                            ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400'
                            : ev.level === 'warn'
                              ? 'bg-amber-500/10 text-amber-600 dark:text-amber-400'
                              : 'bg-muted text-muted-foreground'
                        }`}
                      >
                        {ev.action}
                      </span>
                    </TableCell>
                    <TableCell className='py-2.5 text-xs'>{ev.detail}</TableCell>
                  </TableRow>
                ))
              ) : (
                <TableRow>
                  <TableCell colSpan={3} className='h-24 text-center text-xs text-muted-foreground'>
                    {isDemo
                      ? 'No events match your current filter.'
                      : 'In AWS deployments, view CloudTrail and CloudWatch Logs for full audit history.'}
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
