import type {
  ActionResponse,
  ActivityEvent,
  AppConfig,
  DigestPreview,
  FindingsResponse,
  PipelineStep,
  PolicyConfig,
  ScanSummary,
} from '@/types/wastelens'

function buildHeaders(config: AppConfig, token: string): HeadersInit {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  }
  if (!config.demoMode && token) {
    headers.Authorization = token
  }
  return headers
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, init)
  if (!resp.ok) {
    let msg = `Request failed (${resp.status})`
    try {
      const errBody = (await resp.json()) as { error?: string }
      if (errBody.error) msg = errBody.error
    } catch {
      // ignore parse failure
    }
    throw new Error(msg)
  }
  return (await resp.json()) as T
}

export function getFindings(config: AppConfig, token: string): Promise<FindingsResponse> {
  return requestJson<FindingsResponse>(`${config.apiUrl}/findings`, {
    headers: buildHeaders(config, token),
  })
}

export async function getScans(config: AppConfig, token: string): Promise<ScanSummary[]> {
  const data = await requestJson<{ scans?: ScanSummary[] }>(`${config.apiUrl}/scans`, {
    headers: buildHeaders(config, token),
  })
  return data.scans || []
}

export async function getPipeline(config: AppConfig): Promise<PipelineStep[]> {
  const data = await requestJson<{ steps?: PipelineStep[] }>(`${config.apiUrl}/pipeline/latest`)
  return data.steps || []
}

export function runScan(
  config: AppConfig,
  token: string
): Promise<{ pipeline?: PipelineStep[]; findingCount?: number }> {
  return requestJson(`${config.apiUrl}/scans/run`, {
    method: 'POST',
    headers: buildHeaders(config, token),
  })
}

export function seedDemo(config: AppConfig, token: string): Promise<unknown> {
  return requestJson(`${config.apiUrl}/demo/seed`, {
    method: 'POST',
    headers: buildHeaders(config, token),
  })
}

export function actOnFinding(
  config: AppConfig,
  token: string,
  findingId: string,
  action: 'approve' | 'ignore',
  dryRun: boolean
): Promise<ActionResponse> {
  return requestJson<ActionResponse>(
    `${config.apiUrl}/findings/${encodeURIComponent(findingId)}/${action}`,
    {
      method: 'POST',
      headers: buildHeaders(config, token),
      body: JSON.stringify({ dryRun }),
    }
  )
}

export function bulkActOnFindings(
  config: AppConfig,
  token: string,
  findingIds: string[],
  action: 'approve' | 'ignore' | 'quarantine',
  dryRun: boolean
): Promise<{ processed: number }> {
  return requestJson<{ processed: number }>(`${config.apiUrl}/findings/bulk`, {
    method: 'POST',
    headers: buildHeaders(config, token),
    body: JSON.stringify({ findingIds, action, dryRun }),
  })
}

export function quarantineFinding(
  config: AppConfig,
  token: string,
  findingId: string
): Promise<ActionResponse> {
  return requestJson<ActionResponse>(
    `${config.apiUrl}/findings/${encodeURIComponent(findingId)}/quarantine`,
    {
      method: 'POST',
      headers: buildHeaders(config, token),
    }
  )
}

export function restoreFinding(
  config: AppConfig,
  token: string,
  findingId: string
): Promise<ActionResponse> {
  return requestJson<ActionResponse>(
    `${config.apiUrl}/findings/${encodeURIComponent(findingId)}/restore`,
    {
      method: 'POST',
      headers: buildHeaders(config, token),
    }
  )
}

export function sweepQuarantine(
  config: AppConfig,
  dryRun: boolean,
  fastForwardDays = 7
): Promise<{ expiredCount: number; processed: number }> {
  return requestJson<{ expiredCount: number; processed: number }>(
    `${config.apiUrl}/quarantine/sweep`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ dryRun, fastForwardDays }),
    }
  )
}

export function requestAiAnalysis(
  config: AppConfig,
  token: string,
  findingId: string
): Promise<unknown> {
  return requestJson(`${config.apiUrl}/ai/analyze`, {
    method: 'POST',
    headers: buildHeaders(config, token),
    body: JSON.stringify({ findingId }),
  })
}

export async function getActivity(config: AppConfig): Promise<ActivityEvent[]> {
  const data = await requestJson<{ events?: ActivityEvent[] }>(`${config.apiUrl}/activity`)
  return data.events || []
}

export function getDigest(config: AppConfig): Promise<DigestPreview> {
  return requestJson<DigestPreview>(`${config.apiUrl}/digest`)
}

export function getPolicies(config: AppConfig): Promise<PolicyConfig> {
  return requestJson<PolicyConfig>(`${config.apiUrl}/policies`)
}

export function updatePolicies(
  config: AppConfig,
  payload: Partial<PolicyConfig> & { rescan?: boolean }
): Promise<{ policies: PolicyConfig }> {
  return requestJson<{ policies: PolicyConfig }>(`${config.apiUrl}/policies`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}
