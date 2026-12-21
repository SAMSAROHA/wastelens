import {
  BellRing,
  Building2,
  FileSliders,
  Lock,
  LogOut,
  ShieldAlert,
  ShieldCheck,
  Wallet,
} from 'lucide-react'
import { notifyRestricted } from '@/lib/restricted'
import { useLayout } from '@/context/layout-provider'
import { useWasteLens } from '@/context/wastelens-provider'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
} from '@/components/ui/sidebar'
import { Switch } from '@/components/ui/switch'
import { sidebarData } from './data/sidebar-data'
import { NavGroup } from './nav-group'

const RESTRICTED_MODULES = [
  {
    title: 'Policies & Rules',
    icon: FileSliders,
    note: 'Custom idle thresholds (CPU %, snapshot age, ignore tags) require Admin role.',
  },
  {
    title: 'Budgets & Alerts',
    icon: Wallet,
    note: 'AWS Budgets and Slack/PagerDuty alert routing require Admin role.',
  },
  {
    title: 'Integrations',
    icon: BellRing,
    note: 'Connecting AWS Organizations, Jira, or Slack requires Admin role.',
  },
]

export function AppSidebar() {
  const { collapsible, variant } = useLayout()
  const { config, dryRun, setDryRun, signOut } = useWasteLens()

  return (
    <Sidebar collapsible={collapsible} variant={variant}>
      <SidebarHeader className='border-b border-sidebar-border/70 pb-3'>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton
              size='lg'
              className='hover:bg-sidebar-accent/70'
              onClick={() =>
                config?.demoMode &&
                notifyRestricted(
                  'Account Switching',
                  'Multi-account AWS Organizations switching is disabled in the local sandbox.'
                )
              }
            >
              <div className='flex aspect-square size-8 items-center justify-center rounded-md bg-sidebar-primary font-mono text-xs font-bold tracking-tight text-sidebar-primary-foreground'>
                WL
              </div>
              <div className='grid flex-1 text-start text-xs leading-tight'>
                <span className='truncate text-sm font-semibold tracking-tight text-sidebar-accent-foreground'>
                  WasteLens
                </span>
                <span className='flex items-center gap-1 truncate text-[11px] text-sidebar-foreground/70'>
                  <Building2 className='size-3 shrink-0' />
                  {config?.demoMode ? 'Sandbox · 123456789012' : 'AWS FinOps'}
                </span>
              </div>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>

      <SidebarContent>
        {sidebarData.navGroups.map((props) => (
          <NavGroup key={props.title} {...props} />
        ))}

        {config?.demoMode && (
          <SidebarGroup>
            <SidebarGroupLabel className='text-[10px] uppercase tracking-wider text-sidebar-foreground/50'>
              Governance
            </SidebarGroupLabel>
            <SidebarMenu>
              {RESTRICTED_MODULES.map((item) => {
                const Icon = item.icon
                return (
                  <SidebarMenuItem key={item.title}>
                    <SidebarMenuButton
                      tooltip={`${item.title} (Restricted)`}
                      className='text-sidebar-foreground/60 hover:bg-sidebar-accent/60 hover:text-sidebar-accent-foreground'
                      onClick={() => notifyRestricted(item.title, item.note)}
                    >
                      <Icon className='size-4' />
                      <span className='flex-1 truncate'>{item.title}</span>
                      <Lock className='size-3 opacity-60' />
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                )
              })}
            </SidebarMenu>
          </SidebarGroup>
        )}
      </SidebarContent>

      <SidebarFooter className='gap-2 border-t border-sidebar-border/70 p-3'>
        <div className='rounded-md border border-sidebar-border bg-sidebar-accent/50 p-2.5 text-sidebar-foreground group-data-[collapsible=icon]:hidden'>
          <div className='flex items-center justify-between gap-2'>
            <div className='flex items-center gap-1.5 text-xs font-medium text-sidebar-accent-foreground'>
              {dryRun ? (
                <ShieldCheck className='size-3.5 text-emerald-400' />
              ) : (
                <ShieldAlert className='size-3.5 text-rose-400' />
              )}
              <Label htmlFor='dry-run-switch' className='cursor-pointer text-xs font-medium'>
                {dryRun ? 'Dry-Run Mode' : 'Live Cleanup'}
              </Label>
            </div>
            <Switch
              id='dry-run-switch'
              checked={dryRun}
              onCheckedChange={setDryRun}
              aria-label='Toggle dry-run mode'
            />
          </div>
          <p className='mt-1 text-[11px] leading-snug text-sidebar-foreground/70'>
            {dryRun
              ? 'Safe preview only. No resources modified.'
              : 'Snapshots then removes or stops resources.'}
          </p>
        </div>

        {config && !config.demoMode && (
          <Button
            variant='outline'
            size='sm'
            className='w-full justify-start gap-2 border-sidebar-border bg-transparent text-sidebar-foreground hover:bg-sidebar-accent group-data-[collapsible=icon]:hidden'
            onClick={signOut}
          >
            <LogOut className='size-3.5' />
            Sign out
          </Button>
        )}
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}
