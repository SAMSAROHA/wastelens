import { createFileRoute } from '@tanstack/react-router'
import { IntegrationsPage } from '@/features/wastelens/integrations-page'

export const Route = createFileRoute('/_authenticated/integrations')({
  component: IntegrationsPage,
})
