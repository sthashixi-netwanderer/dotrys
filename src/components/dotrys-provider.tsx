import * as React from "react"

import { ApiError, api } from "@/lib/api"
import type { BulkResult, Job, JobRequest, ProbeInfo, SavedFile, Settings, SystemInfo, UpdateState } from "@/lib/types"

interface DotrysContextValue {
  jobs: Job[]
  system: SystemInfo | null
  settings: Settings | null
  updates: UpdateState | null
  loading: boolean
  connected: boolean
  error: string | null
  refresh: () => Promise<void>
  refreshSystem: () => Promise<void>
  refreshUpdates: () => Promise<void>
  checkUpdates: () => Promise<UpdateState>
  applyUpdates: () => Promise<UpdateState>
  saveSettings: (value: Settings) => Promise<void>
  createJobs: (requests: JobRequest[]) => Promise<{ added: number; failures: { url: string; message: string }[] }>
  jobAction: (id: string, action: "pause" | "resume" | "cancel" | "retry" | "delete") => Promise<void>
  bulkAction: (action: "pause" | "resume" | "cancel" | "delete") => Promise<BulkResult>
  filesByJob: Record<string, SavedFile[]>
  probe: (url: string, mode: string, playlist?: boolean) => Promise<ProbeInfo>
}

const DotrysContext = React.createContext<DotrysContextValue | null>(null)

export function DotrysProvider({ children }: { children: React.ReactNode }) {
  const [jobs, setJobs] = React.useState<Job[]>([])
  const [system, setSystem] = React.useState<SystemInfo | null>(null)
  const [settings, setSettings] = React.useState<Settings | null>(null)
  const [updates, setUpdates] = React.useState<UpdateState | null>(null)
  const [loading, setLoading] = React.useState(true)
  const [connected, setConnected] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [filesByJob, setFilesByJob] = React.useState<Record<string, SavedFile[]>>({})
  const filesByJobRef = React.useRef<Record<string, SavedFile[]>>({})
  const loadingFiles = React.useRef(new Set<string>())
  const inFlight = React.useRef(false)
  const mounted = React.useRef(true)

  const refresh = React.useCallback(async () => {
    if (inFlight.current) return
    inFlight.current = true
    try {
      const next = await api.jobs()
      if (!mounted.current) return
      setJobs(next)
      setConnected(true)
      setError(null)
    } catch (cause) {
      if (!mounted.current) return
      setConnected(false)
      setError(cause instanceof Error ? cause.message : "The local engine is unavailable.")
    } finally {
      inFlight.current = false
      if (mounted.current) setLoading(false)
    }
  }, [])

  const refreshSystem = React.useCallback(async () => {
    try {
      const [info, config] = await Promise.all([api.system(), api.settings()])
      if (!mounted.current) return
      setSystem(info)
      setSettings(config)
    } catch (cause) {
      if (mounted.current) setError(cause instanceof Error ? cause.message : "Could not read engine settings.")
    }
  }, [])

  const refreshUpdates = React.useCallback(async () => {
    try {
      const next = await api.updates()
      if (mounted.current) setUpdates(next)
    } catch {
      // Offline or shutting down: keep the last known state quietly.
    }
  }, [])

  const checkUpdates = React.useCallback(async () => {
    const next = await api.checkUpdates()
    if (mounted.current) setUpdates(next)
    return next
  }, [])

  const applyUpdates = React.useCallback(async () => {
    const next = await api.applyUpdates()
    if (mounted.current) setUpdates(next)
    return next
  }, [])

  React.useEffect(() => {
    mounted.current = true
    // Initial subscription to the local engine, then polling.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh()
    void refreshSystem()
    const timer = window.setInterval(() => {
      if (!document.hidden) void refresh()
    }, 1000)
    const onVisibility = () => {
      if (!document.hidden) void refresh()
    }
    document.addEventListener("visibilitychange", onVisibility)
    return () => {
      mounted.current = false
      window.clearInterval(timer)
      document.removeEventListener("visibilitychange", onVisibility)
    }
  }, [refresh, refreshSystem])

  React.useEffect(() => {
    // Initial subscription to the local engine, then polling.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refreshUpdates()
    const timer = window.setInterval(() => void refreshUpdates(), 30_000)
    return () => window.clearInterval(timer)
  }, [refreshUpdates])

  const saveSettings = React.useCallback(async (value: Settings) => {
    const saved = await api.saveSettings(value)
    setSettings(saved)
  }, [])

  const createJobs = React.useCallback(async (requests: JobRequest[]) => {
    const failures: { url: string; message: string }[] = []
    let added = 0
    for (const request of requests) {
      try {
        await api.create(request)
        added += 1
      } catch (cause) {
        failures.push({
          url: request.url,
          message: cause instanceof Error ? cause.message : "Could not add this download.",
        })
      }
    }
    if (added) await refresh()
    return { added, failures }
  }, [refresh])

  const jobAction = React.useCallback<DotrysContextValue["jobAction"]>(
    async (id, action) => {
      if (action === "delete") {
        await api.remove(id)
      } else {
        await api.action(id, action)
      }
      await refresh()
    },
    [refresh]
  )

  React.useEffect(() => {
    for (const job of jobs) {
      if (job.status !== "completed") continue
      if (filesByJobRef.current[job.id] !== undefined || loadingFiles.current.has(job.id)) continue
      loadingFiles.current.add(job.id)
      api
        .files(job.id)
        .then((files) => {
          if (!mounted.current) return
          filesByJobRef.current = { ...filesByJobRef.current, [job.id]: files }
          setFilesByJob(filesByJobRef.current)
        })
        .catch(() => {
          // Files are optional row actions; retry on the next poll.
        })
        .finally(() => {
          loadingFiles.current.delete(job.id)
        })
    }
  }, [jobs])

  const bulkAction = React.useCallback<DotrysContextValue["bulkAction"]>(async (action) => {
    const result = await api.bulkAction(action)
    await refresh()
    return result
  }, [refresh])

  const probe = React.useCallback((url: string, mode: string, playlist = false) => api.probe(url, mode, playlist), [])

  const value = React.useMemo<DotrysContextValue>(
    () => ({
      jobs,
      system,
      settings,
      updates,
      loading,
      connected,
      error,
      refresh,
      refreshSystem,
      refreshUpdates,
      checkUpdates,
      applyUpdates,
      saveSettings,
      createJobs,
      jobAction,
      bulkAction,
      filesByJob,
      probe,
    }),
    [jobs, system, settings, updates, loading, connected, error, refresh, refreshSystem, refreshUpdates, checkUpdates, applyUpdates, saveSettings, createJobs, jobAction, bulkAction, filesByJob, probe]
  )

  return <DotrysContext.Provider value={value}>{children}</DotrysContext.Provider>
}

export function useDotrys(): DotrysContextValue {
  const context = React.useContext(DotrysContext)
  if (!context) throw new Error("useDotrys must be used inside DotrysProvider")
  return context
}

export { ApiError }
