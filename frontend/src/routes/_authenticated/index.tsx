import { createFileRoute } from '@tanstack/react-router'
import { FindingsPage } from '@/features/wastelens/findings-page'

export const Route = createFileRoute('/_authenticated/')({
  component: FindingsPage,
})
