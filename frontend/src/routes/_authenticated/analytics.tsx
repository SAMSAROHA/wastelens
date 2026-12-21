import { createFileRoute } from '@tanstack/react-router'
import { AnalyticsPage } from '@/features/wastelens/analytics-page'

export const Route = createFileRoute('/_authenticated/analytics')({
  component: AnalyticsPage,
})
