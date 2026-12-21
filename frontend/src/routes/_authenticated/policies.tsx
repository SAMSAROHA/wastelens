import { createFileRoute } from '@tanstack/react-router'
import { PoliciesPage } from '@/features/wastelens/policies-page'

export const Route = createFileRoute('/_authenticated/policies')({
  component: PoliciesPage,
})
