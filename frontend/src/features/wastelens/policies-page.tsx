import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Lock, Play, RotateCcw, ShieldCheck } from 'lucide-react'
import { toast } from 'sonner'
import { getPolicies, updatePolicies } from '@/lib/api'
import { notifyRestricted } from '@/lib/restricted'
import { RESOURCE_TYPES } from '@/lib/wastelens-meta'
import { useWasteLens } from '@/context/wastelens-provider'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Header } from '@/components/layout/header'
import { Main } from '@/components/layout/main'
import { ThemeSwitch } from '@/components/theme-switch'

const DEFAULT_ENABLED: Record<string, boolean> = {
  ebs_unattached: true,
  eip_unassociated: true,
  snapshot_orphaned: true,
  ec2_idle: true,
  elb_idle: true,
  rds_idle: true,
}

export function PoliciesPage() {
  const { config, dryRun } = useWasteLens()
  const queryClient = useQueryClient()
  const isDemo = Boolean(config?.demoMode)

  const { data: policy } = useQuery({
    queryKey: ['policies', config],
    queryFn: () => getPolicies(config!),
    enabled: Boolean(config && isDemo),
  })

  const [cpuDraft, setCpuDraft] = useState<string | null>(null)
  const [snapDraft, setSnapDraft] = useState<string | null>(null)
  const [detectorsDraft, setDetectorsDraft] = useState<Record<string, boolean> | null>(null)
  const [saving, setSaving] = useState(false)

  const cpuThreshold = cpuDraft ?? String(policy?.ec2CpuThreshold ?? 5)
  const snapAge = snapDraft ?? String(policy?.snapshotMinAgeDays ?? 90)
  const enabledDetectors = detectorsDraft ?? {
    ...DEFAULT_ENABLED,
    ...(policy?.enabledDetectors || {}),
  }

  async function handleSave(rescan: boolean) {
    if (!config) return
    if (!isDemo) {
      notifyRestricted('Policy Updates', 'Editing production scan policies requires Admin role.')
      return
    }
    setSaving(true)
    try {
      await updatePolicies(config, {
        ec2CpuThreshold: Number(cpuThreshold) || 5,
        snapshotMinAgeDays: Number(snapAge) || 90,
        enabledDetectors,
        rescan,
      })
      setCpuDraft(null)
      setSnapDraft(null)
      setDetectorsDraft(null)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['policies'] }),
        queryClient.invalidateQueries({ queryKey: ['findings'] }),
        queryClient.invalidateQueries({ queryKey: ['scans'] }),
        queryClient.invalidateQueries({ queryKey: ['pipeline'] }),
        queryClient.invalidateQueries({ queryKey: ['activity'] }),
      ])
      toast.success(
        rescan
          ? 'Policies saved and scan re-executed across enabled detectors.'
          : 'Detection policies saved.'
      )
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to save policies')
    } finally {
      setSaving(false)
    }
  }

  function handleReset() {
    setCpuDraft('5')
    setSnapDraft('90')
    setDetectorsDraft(DEFAULT_ENABLED)
  }

  return (
    <>
      <Header fixed>
        <div className='flex w-full items-center justify-between gap-4'>
          <div className='flex items-center gap-2 text-xs'>
            <span className='font-medium text-foreground'>Governance</span>
            <span className='text-muted-foreground/50'>/</span>
            <span className='text-muted-foreground'>Policies &amp; Detection Rules</span>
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
            <h1 className='text-lg font-semibold tracking-tight'>Detection Policies</h1>
            <p className='text-xs text-muted-foreground'>
              Tune idle thresholds and toggle individual AWS detectors. Changes apply immediately
              in the local moto sandbox.
            </p>
          </div>
          <div className='flex items-center gap-2'>
            <Button variant='outline' size='sm' className='h-8 text-xs' onClick={handleReset}>
              <RotateCcw className='me-1.5 size-3.5' />
              Reset defaults
            </Button>
            <Button
              size='sm'
              className='h-8 text-xs'
              disabled={saving}
              onClick={() => handleSave(true)}
            >
              <Play className='me-1.5 size-3.5' />
              {saving ? 'Applying…' : 'Save & Re-Scan'}
            </Button>
          </div>
        </div>

        <div className='grid gap-4 lg:grid-cols-12'>
          {/* Left: Thresholds & Protection Guardrails */}
          <div className='space-y-4 lg:col-span-5'>
            <div className='rounded-lg border border-border/70 bg-card p-5'>
              <h2 className='text-sm font-semibold'>Idle Thresholds</h2>
              <p className='mt-0.5 text-xs text-muted-foreground'>
                Resources below these thresholds are flagged as waste.
              </p>

              <div className='mt-4 space-y-4'>
                <div className='grid gap-1.5'>
                  <Label htmlFor='cpu-thresh' className='text-xs'>
                    EC2 Idle CPU Threshold (%) — 7-day average
                  </Label>
                  <div className='flex items-center gap-2'>
                    <Input
                      id='cpu-thresh'
                      type='number'
                      min={0.5}
                      max={90}
                      step={0.5}
                      value={cpuThreshold}
                      onChange={(e) => setCpuDraft(e.target.value)}
                      className='h-8 w-28 font-mono text-xs'
                    />
                    <span className='text-xs text-muted-foreground'>
                      (Try setting to 1.0% to exclude dev-sandbox-01 @ 1.2%)
                    </span>
                  </div>
                </div>

                <div className='grid gap-1.5'>
                  <Label htmlFor='snap-age' className='text-xs'>
                    Orphaned Snapshot Minimum Age (days)
                  </Label>
                  <div className='flex items-center gap-2'>
                    <Input
                      id='snap-age'
                      type='number'
                      min={1}
                      max={365}
                      value={snapAge}
                      onChange={(e) => setSnapDraft(e.target.value)}
                      className='h-8 w-28 font-mono text-xs'
                    />
                    <span className='text-xs text-muted-foreground'>
                      (Set above 120 to skip simulated snapshots)
                    </span>
                  </div>
                </div>
              </div>
            </div>

            <div className='rounded-lg border border-border/70 bg-card p-5'>
              <div className='flex items-center justify-between'>
                <h2 className='flex items-center gap-2 text-sm font-semibold'>
                  <ShieldCheck className='size-4 text-emerald-500' />
                  IAM Protection Guardrail
                </h2>
                <Badge variant='outline' className='text-[10px]'>
                  <Lock className='me-1 size-2.5' />
                  Admin Locked
                </Badge>
              </div>
              <p className='mt-2 text-xs leading-relaxed text-muted-foreground'>
                Resources tagged{' '}
                <code className='rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-foreground'>
                  {policy?.ignoreTagKey || 'wastelens:ignore'}=true
                </code>{' '}
                are skipped by all detectors and explicitly denied in IAM{' '}
                <code className='rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-foreground'>
                  CleanupRole
                </code>
                .
              </p>
              <Button
                variant='outline'
                size='sm'
                className='mt-3 h-7 text-xs'
                onClick={() =>
                  notifyRestricted(
                    'IAM Tag Policy',
                    'Modifying the global protection tag key requires Organization Admin privileges.'
                  )
                }
              >
                <Lock className='me-1.5 size-3' />
                Edit Protection Tag
              </Button>
            </div>
          </div>

          {/* Right: 6 Detector Toggles */}
          <div className='rounded-lg border border-border/70 bg-card p-5 lg:col-span-7'>
            <h2 className='text-sm font-semibold'>Active AWS Detectors</h2>
            <p className='mt-0.5 text-xs text-muted-foreground'>
              Toggle which services are included in Step Functions / local moto scans.
            </p>

            <div className='mt-4 divide-y divide-border/60'>
              {Object.entries(RESOURCE_TYPES).map(([key, meta]) => {
                const checked = enabledDetectors[key] !== false
                return (
                  <div key={key} className='flex items-center justify-between gap-4 py-3'>
                    <div className='flex items-center gap-3'>
                      <span
                        className='size-2.5 rounded-full'
                        style={{ backgroundColor: meta.color }}
                      />
                      <div>
                        <div className='text-xs font-medium text-foreground'>{meta.group}</div>
                        <div className='font-mono text-[11px] text-muted-foreground'>{key}</div>
                      </div>
                    </div>
                    <Switch
                      checked={checked}
                      onCheckedChange={(v) =>
                        setDetectorsDraft({ ...enabledDetectors, [key]: v })
                      }
                      aria-label={`Toggle ${meta.group}`}
                    />
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      </Main>
    </>
  )
}
