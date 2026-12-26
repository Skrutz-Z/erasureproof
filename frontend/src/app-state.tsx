import {
  createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode,
} from 'react'
import { get, post } from './api'
import { DEMO } from './labels'
import type { ErasureRequest, Evaluation, Fact, FaultMode, Job, User } from './types'

export const PAGES = [
  ['overview', 'Overview'],
  ['lineage', 'Lineage'],
  ['run', 'Deletion run'],
  ['probes', 'Probes'],
  ['evaluation', 'Evaluation'],
  ['certificate', 'Certificate'],
  ['briefing', 'Briefing'],
  ['architecture', 'Architecture'],
] as const
export type Page = (typeof PAGES)[number][0]

const pageFromHash = (): Page => {
  const name = window.location.hash.replace(/^#\/?/, '')
  return PAGES.find(([id]) => id === name)?.[0] ?? 'overview'
}

export type RequestAction = 'baseline' | 'plan' | 'execute' | 'verify' | 'certificate' | 'remediate'

interface AppState {
  page: Page
  go: (page: Page) => void
  users: User[]
  facts: Fact[]
  request: ErasureRequest | null
  evaluation: Evaluation | null
  evaluationJob: Job | null
  busy: boolean
  error: string | null
  dismissError: () => void
  guide: boolean
  setGuide: (on: boolean) => void
  open: (user: string, facts: string[], faults: FaultMode) => Promise<boolean>
  act: (action: RequestAction, body?: unknown) => Promise<boolean>
  reset: () => Promise<boolean>
  startGuide: () => Promise<void>
  runEvaluation: () => Promise<boolean>
}

const Context = createContext<AppState | null>(null)

export function useApp(): AppState {
  const value = useContext(Context)
  if (!value) throw new Error('useApp needs AppProvider')
  return value
}

const active = (job: Job | null) => job?.status === 'queued' || job?.status === 'running'

export function AppProvider({ children }: { children: ReactNode }) {
  const [page, setPage] = useState<Page>(pageFromHash)
  const [users, setUsers] = useState<User[]>([])
  const [facts, setFacts] = useState<Fact[]>([])
  const [request, setRequest] = useState<ErasureRequest | null>(null)
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null)
  const [evaluationJob, setEvaluationJob] = useState<Job | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [guide, setGuide] = useState(false)

  const go = useCallback((next: Page) => {
    window.location.hash = `/${next}`
  }, [])

  useEffect(() => {
    const sync = () => {
      setPage(pageFromHash())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', sync)
    return () => window.removeEventListener('hashchange', sync)
  }, [])

  const attempt = useCallback(async (work: () => Promise<void>): Promise<boolean> => {
    setBusy(true)
    setError(null)
    try {
      await work()
      return true
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
      return false
    } finally {
      setBusy(false)
    }
  }, [])

  const loadEvaluation = useCallback(async () => {
    const latest = await get<{ evaluation: Evaluation | null; job: Job | null }>(
      '/api/evaluation/latest',
    )
    setEvaluation(latest.evaluation)
    setEvaluationJob(latest.job)
  }, [])

  useEffect(() => {
    const load = async () => {
      const [people, allFacts, requests] = await Promise.all([
        get<User[]>('/api/users'),
        get<Fact[]>('/api/facts'),
        get<{ request_id: string }[]>('/api/requests'),
      ])
      setUsers(people)
      setFacts(allFacts)
      const last = requests[0]
      if (last) setRequest(await get<ErasureRequest>(`/api/requests/${last.request_id}`))
      await loadEvaluation()
    }
    load().catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))
  }, [loadEvaluation])

  // Follow a running deletion.
  const following = request?.stage === 'executing' && active(request.job)
  const requestId = request?.request_id
  useEffect(() => {
    if (!following || !requestId) return
    let stop = false
    const poll = async () => {
      while (!stop) {
        await new Promise((r) => setTimeout(r, 300))
        if (stop) return
        try {
          const next = await get<ErasureRequest>(`/api/requests/${requestId}`)
          if (!stop) setRequest(next)
        } catch (e) {
          setError(e instanceof Error ? e.message : String(e))
          return
        }
      }
    }
    void poll()
    return () => {
      stop = true
    }
  }, [following, requestId])

  // Follow a running benchmark.
  const evaluating = active(evaluationJob)
  useEffect(() => {
    if (!evaluating) return
    const timer = setInterval(() => {
      loadEvaluation().catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))
    }, 500)
    return () => clearInterval(timer)
  }, [evaluating, loadEvaluation])

  const value = useMemo<AppState>(() => {
    const open = (user_id: string, fact_ids: string[], faults: FaultMode) =>
      attempt(async () => {
        setRequest(await post<ErasureRequest>('/api/requests', { user_id, fact_ids, faults }))
      })
    const reset = () =>
      attempt(async () => {
        await post('/api/demo/reset')
        setRequest(null)
      })
    return {
      page, go, users, facts, request, evaluation, evaluationJob, busy, error, guide, setGuide,
      dismissError: () => setError(null),
      open,
      reset,
      act: (action, body) =>
        attempt(async () => {
          if (!requestId) throw new Error('Open a request first.')
          setRequest(await post<ErasureRequest>(`/api/requests/${requestId}/${action}`, body ?? {}))
        }),
      startGuide: async () => {
        if (!(await reset())) return
        if (await open(DEMO.user, DEMO.facts, 'transient')) {
          setGuide(true)
          go('lineage')
        }
      },
      runEvaluation: () =>
        attempt(async () => {
          setEvaluationJob(await post<Job>('/api/evaluation/run'))
        }),
    }
  }, [page, go, users, facts, request, evaluation, evaluationJob, busy, error, guide, attempt, requestId])

  return <Context.Provider value={value}>{children}</Context.Provider>
}
