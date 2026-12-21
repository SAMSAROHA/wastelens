import { cn } from '@/lib/utils'
import { Separator } from '@/components/ui/separator'
import { SidebarTrigger } from '@/components/ui/sidebar'

type HeaderProps = React.HTMLAttributes<HTMLElement> & {
  fixed?: boolean
  ref?: React.Ref<HTMLElement>
}

export function Header({ className, fixed, children, ...props }: HeaderProps) {
  return (
    <header
      className={cn(
        'z-40 h-12 border-b border-border bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/80',
        fixed && 'header-fixed peer/header sticky top-0 w-[inherit]',
        className
      )}
      {...props}
    >
      <div className='relative flex h-full items-center gap-3 px-4'>
        <SidebarTrigger variant='ghost' className='size-7 text-muted-foreground' />
        <Separator orientation='vertical' className='h-4' />
        {children}
      </div>
    </header>
  )
}
