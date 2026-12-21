import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, Bell, CheckCircle2, Lock, Mail } from 'lucide-react'
import { getFindings, getPolicies } from '@/lib/api'
import { notifyRestricted } from '@/lib/restricted'
import { formatMoney } from '@/lib/wastelens-meta'
import { useWasteLens } from '@/context/wastelens-provider'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Header } from '@/components/layout/header'
import { Main } from '@/components/layout/main'
import { ThemeSwitch } from '@/components/theme-switch'

export function BudgetsPage() {
  const { config, token, dryRun } = useWasteLens()
  const isDemo = Boolean(config?.demoMode)

  const { data: findingsData } = useQuery({
    queryKey: ['findings', config, token],
    queryFn: () => getFindings(config!, token),
    enabled: Boolean(config && token),
  })

  const { data: policy } = useQuery({
    queryKey: ['policies', config],
    queryFn: () => getPolicies(config!),
    enabled: Boolean(config && isDemo),
  })

  const openMonthly = useMemo(
    () =>
      (findingsData?.findings || [])
        .filter((f) => f.status === 'open')
        .reduce((s, f) => s + Number(f.monthlyCost || 0), 0),
    [findingsData]
  )

  const cap = policy?.monthlyBudgetCap ?? 200
  const pct = Math.min(100, Math.round((openMonthly / cap) * 100))
  const overBudget = openMonthly > cap

  return (
    <>
      <Header fixed>
        <div className='flex w-full items-center justify-between gap-4'>
          <div className='flex items-center gap-2 text-xs'>
            <span className='font-medium text-foreground'>Governance</span>
            <span className='text-muted-foreground/50'>/</span>
            <span className='text-muted-foreground'>Budgets &amp; Alert Thresholds</span>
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
        <div className='flex flex-wrap items-center justify-between gap-3'>
          <div>
            <h1 className='text-lg font-semibold tracking-tight'>Budgets &amp; Alerts</h1>
            <p className='text-xs text-muted-foreground'>
              Track open waste against your monthly target cap and inspect alert routing.
            </p>
          </div>
          <Button
            variant='outline'
            size='sm'
            className='h-8 text-xs'
            onClick={() =>
              notifyRestricted(
                'Budget Cap Configuration',
                'Editing AWS Budgets caps and SNS alert thresholds requires Billing Admin access.'
              )
            }
          >
            <Lock className='me-1.5 size-3.5' />
            Edit Budget Cap
          </Button>
        </div>

        {/* Budget Utilization Card */}
        <div className='rounded-lg border border-border/70 bg-card p-5'>
          <div className='flex flex-wrap items-center justify-between gap-4'>
            <div>
              <div className='text-xs font-medium text-muted-foreground'>
                Monthly Idle Waste Ceiling
              </div>
              <div className='mt-1 flex items-baseline gap-2'>
                <span className='font-mono text-2xl font-semibold tabular-nums'>
                  {formatMoney(openMonthly)}
                </span>
                <span className='text-xs text-muted-foreground'>
                  of {formatMoney(cap)}/mo target ceiling
                </span>
              </div>
            </div>
            <Badge variant={overBudget ? 'destructive' : 'secondary'} className='gap-1.5 text-xs'>
              {overBudget ? (
                <>
                  <AlertTriangle className='size-3.5' />
                  Threshold Exceeded
                </>
              ) : (
                <>
                  <CheckCircle2 className='size-3.5 text-emerald-500' />
                  Within Ceiling
                </>
              )}
            </Badge>
          </div>

          <div className='mt-4 h-2.5 w-full overflow-hidden rounded-full bg-muted'>
            <div
              className={`h-full rounded-full transition-all ${
                overBudget ? 'bg-rose-500' : pct > 75 ? 'bg-amber-500' : 'bg-emerald-500'
              }`}
              style={{ width: `${pct}%` }}
            />
          </div>

          <div className='mt-3 grid grid-cols-3 gap-3 text-xs'>
            {[
              { label: '50% Warning', amount: cap * 0.5, active: openMonthly >= cap * 0.5 },
              { label: '80% Escalation', amount: cap * 0.8, active: openMonthly >= cap * 0.8 },
              { label: '100% Cap Breach', amount: cap, active: openMonthly >= cap },
            ].map((t) => (
              <div key={t.label} className='rounded-md border border-border/60 bg-muted/20 p-2.5'>
                <div className='flex items-center justify-between'>
                  <span className='font-medium'>{t.label}</span>
                  <span
                    className={`size-2 rounded-full ${t.active ? 'bg-rose-500' : 'bg-muted-foreground/30'}`}
                  />
                </div>
                <div className='mt-1 font-mono text-[11px] text-muted-foreground'>
                  {formatMoney(t.amount)}/mo
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Notification Channels */}
        <div className='rounded-lg border border-border/70 bg-card p-5'>
          <div className='mb-4 flex items-center justify-between'>
            <div>
              <h2 className='text-sm font-semibold'>Notification Channels</h2>
              <p className='text-xs text-muted-foreground'>
                Destinations receiving scan digests and cap breach notifications.
              </p>
            </div>
            <Button
              variant='outline'
              size='sm'
              className='h-7 text-xs'
              onClick={() =>
                notifyRestricted(
                  'Alert Routing',
                  'Adding new SNS topics, Slack webhooks, or PagerDuty keys requires Admin access.'
                )
              }
            >
              <Lock className='me-1.5 size-3' />
              Add Channel
            </Button>
          </div>

          <div className='divide-y divide-border/60 text-xs'>
            <div className='flex items-center justify-between py-3'>
              <div className='flex items-center gap-3'>
                <Mail className='size-4 text-blue-500' />
                <div>
                  <div className='font-medium'>Amazon SNS Email Digest</div>
                  <div className='text-muted-foreground'>
                    Sends top-5 monthly waste summary after every scan
                  </div>
                </div>
              </div>
              <Badge variant='outline' className='border-emerald-500/40 text-emerald-600 dark:text-emerald-400'>
                Active
              </Badge>
            </div>
            <div className='flex items-center justify-between py-3'>
              <div className='flex items-center gap-3'>
                <Bell className='size-4 text-muted-foreground' />
                <div>
                  <div className='font-medium'>Slack #finops-alerts Webhook</div>
                  <div className='text-muted-foreground'>
                    Real-time approval cards for high-risk findings
                  </div>
                </div>
              </div>
              <Badge variant='secondary' className='gap-1 text-[11px]'>
                <Lock className='size-2.5' />
                Admin Only
              </Badge>
            </div>
          </div>
        </div>
      </Main>
    </>
  )
}
