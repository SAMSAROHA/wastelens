import { toast } from 'sonner'

/**
 * Shown whenever a sandbox user tries a capability their role does not include
 * (AI analysis, policy edits, integrations, account switching, etc.).
 */
export function notifyRestricted(feature: string, suggestion?: string) {
  toast.warning(`${feature} is not available for your role`, {
    description:
      suggestion ??
      'This sandbox account has read and remediate access only. Ask your administrator for elevated access, or deploy WasteLens to your own AWS account with `cdk deploy`.',
  })
}
