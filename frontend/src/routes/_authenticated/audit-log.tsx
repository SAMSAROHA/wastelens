import { createFileRoute } from '@tanstack/react-router'
import { AuditLogPage } from '@/features/wastelens/audit-log-page'

export const Route = createFileRoute('/_authenticated/audit-log')({
  component: AuditLogPage,
})
