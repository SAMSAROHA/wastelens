import type { AppConfig } from '@/types/wastelens'

let cachedConfig: AppConfig | null = null

export async function loadConfig(): Promise<AppConfig> {
  if (cachedConfig) return cachedConfig
  const resp = await fetch('/config.json')
  if (!resp.ok) {
    throw new Error('Failed to load /config.json')
  }
  const data = (await resp.json()) as AppConfig
  cachedConfig = {
    apiUrl: (data.apiUrl || '').replace(/\/+$/, ''),
    userPoolId: data.userPoolId || '',
    userPoolClientId: data.userPoolClientId || '',
    dryRun: data.dryRun !== false,
    demoMode: Boolean(data.demoMode),
  }
  return cachedConfig
}
