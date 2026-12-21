import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { loadConfig } from '@/lib/config'
import type { AppConfig } from '@/types/wastelens'

interface WasteLensContextValue {
  config: AppConfig | null
  configError: string
  token: string
  setToken: (token: string) => void
  signOut: () => void
  dryRun: boolean
  setDryRun: (v: boolean) => void
}

const WasteLensContext = createContext<WasteLensContextValue | null>(null)

export function WasteLensProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<AppConfig | null>(null)
  const [configError, setConfigError] = useState('')
  const [token, setToken] = useState('')
  const [dryRun, setDryRun] = useState(true)

  useEffect(() => {
    loadConfig()
      .then((cfg) => {
        setConfig(cfg)
        setDryRun(cfg.dryRun)
        if (cfg.demoMode) {
          setToken('local-demo-token')
        }
      })
      .catch((err) => {
        setConfigError(err instanceof Error ? err.message : 'Failed to load config')
      })
  }, [])

  const signOut = () => {
    if (!config?.demoMode) {
      setToken('')
    }
  }

  return (
    <WasteLensContext.Provider
      value={{
        config,
        configError,
        token,
        setToken,
        signOut,
        dryRun,
        setDryRun,
      }}
    >
      {children}
    </WasteLensContext.Provider>
  )
}

export function useWasteLens() {
  const ctx = useContext(WasteLensContext)
  if (!ctx) throw new Error('useWasteLens must be used inside WasteLensProvider')
  return ctx
}
