import { CheckCircle2, Cloud, GitBranch, Lock, Mail, MessageSquare, Sparkles } from 'lucide-react'
import { notifyRestricted } from '@/lib/restricted'
import { useWasteLens } from '@/context/wastelens-provider'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Header } from '@/components/layout/header'
import { Main } from '@/components/layout/main'
import { ThemeSwitch } from '@/components/theme-switch'

const INTEGRATIONS = [
  {
    name: 'AWS Account (Primary)',
    category: 'Cloud Provider',
    description: 'Read-only ScannerRole & tag-guarded CleanupRole across 6 AWS services.',
    status: 'connected',
    icon: Cloud,
  },
  {
    name: 'Amazon SNS',
    category: 'Alerting',
    description: 'Publishes scan summaries and top-5 cost leaks after Step Functions completes.',
    status: 'connected',
    icon: Mail,
  },
  {
    name: 'GitHub Actions CI',
    category: 'DevOps',
    description: 'Automated ruff, pytest (moto), CDK synth, and frontend build checks.',
    status: 'connected',
    icon: GitBranch,
  },
  {
    name: 'Amazon Bedrock (Claude)',
    category: 'AI Advisor',
    description: 'Generates plain-English remediation guidance and risk assessments online.',
    status: 'restricted',
    icon: Sparkles,
    note: 'Requires an active AWS deployment with Bedrock model access enabled.',
  },
  {
    name: 'AWS Organizations',
    category: 'Multi-Account',
    description: 'Cross-account IAM role assumption to scan all member accounts in an OU.',
    status: 'restricted',
    icon: Cloud,
    note: 'Multi-account Organization scanning requires Organization Admin privileges.',
  },
  {
    name: 'Slack & Jira',
    category: 'Workflow',
    description: 'Interactive Slack approval buttons and automatic Jira FinOps tickets.',
    status: 'restricted',
    icon: MessageSquare,
    note: 'Connecting third-party Slack/Jira webhooks requires Admin role.',
  },
]

export function IntegrationsPage() {
  const { dryRun } = useWasteLens()

  return (
    <>
      <Header fixed>
        <div className='flex w-full items-center justify-between gap-4'>
          <div className='flex items-center gap-2 text-xs'>
            <span className='font-medium text-foreground'>Governance</span>
            <span className='text-muted-foreground/50'>/</span>
            <span className='text-muted-foreground'>Integrations</span>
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
        <div>
          <h1 className='text-lg font-semibold tracking-tight'>Integrations</h1>
          <p className='text-xs text-muted-foreground'>
            Connected AWS services and enterprise workflow connectors.
          </p>
        </div>

        <div className='grid gap-4 sm:grid-cols-2 lg:grid-cols-3'>
          {INTEGRATIONS.map((item) => {
            const Icon = item.icon
            const connected = item.status === 'connected'
            return (
              <div
                key={item.name}
                className='flex flex-col justify-between rounded-lg border border-border/70 bg-card p-4'
              >
                <div>
                  <div className='flex items-start justify-between gap-2'>
                    <div className='flex size-8 items-center justify-center rounded-md border border-border/70 bg-muted/40'>
                      <Icon className='size-4 text-foreground' />
                    </div>
                    {connected ? (
                      <Badge
                        variant='outline'
                        className='gap-1 border-emerald-500/40 text-[11px] text-emerald-600 dark:text-emerald-400'
                      >
                        <CheckCircle2 className='size-3' />
                        Connected
                      </Badge>
                    ) : (
                      <Badge variant='secondary' className='gap-1 text-[11px]'>
                        <Lock className='size-2.5' />
                        Restricted
                      </Badge>
                    )}
                  </div>
                  <div className='mt-3 text-sm font-semibold'>{item.name}</div>
                  <div className='text-[11px] text-muted-foreground'>{item.category}</div>
                  <p className='mt-2 text-xs leading-relaxed text-muted-foreground'>
                    {item.description}
                  </p>
                </div>

                <div className='mt-4 border-t border-border/60 pt-3'>
                  <Button
                    variant='outline'
                    size='sm'
                    className='h-7 w-full text-xs'
                    onClick={() =>
                      notifyRestricted(
                        item.name,
                        item.note || 'Modifying active integration credentials requires Admin role.'
                      )
                    }
                  >
                    {connected ? 'Configure' : 'Connect'}
                  </Button>
                </div>
              </div>
            )
          })}
        </div>
      </Main>
    </>
  )
}
