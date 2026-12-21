import { BarChart3, Cloud, History, SearchCheck } from 'lucide-react'
import { type SidebarData } from '../types'

export const sidebarData: SidebarData = {
  user: {
    name: 'Cloud FinOps',
    email: 'wastelens@local',
    avatar: '',
  },
  teams: [
    {
      name: 'WasteLens',
      logo: Cloud,
      plan: 'AWS Cost Optimization',
    },
  ],
  navGroups: [
    {
      title: 'Workspace',
      items: [
        {
          title: 'Findings',
          url: '/',
          icon: SearchCheck,
        },
        {
          title: 'Analytics',
          url: '/analytics',
          icon: BarChart3,
        },
        {
          title: 'Audit Log',
          url: '/audit-log',
          icon: History,
        },
      ],
    },
  ],
}
