/**
 * Replays a run captured from the real backend by scripts/record_demo.py.
 *
 * Nothing is computed here. Each action moves to the next captured moment, and reads return
 * what the backend returned at that moment. Only the pacing of the deletion is re-created.
 */
import type { ErasureRequest, Step } from './types'

interface Recording {
  blobs: unknown[]
  moments: Record<string, number>[]
  run_ms: number
}

const AFTER: Record<string, number> = {
  '/api/demo/reset': 0, '/api/requests': 1, baseline: 2, plan: 3, execute: 3, verify: 5, certificate: 6,
}
const DELETED = 4

let recording: Recording | null = null
let moment = 0
let startedAt: number | null = null

function load(): Recording {
  if (!recording) {
    const text = document.getElementById('recording')?.textContent
    if (!text) throw new Error('This build has no recording in it.')
    recording = JSON.parse(text) as Recording
  }
  return recording
}

function read(path: string, at = moment): unknown {
  const { blobs, moments } = load()
  const index = moments[at]?.[path]
  if (index === undefined) throw new Error('That is not part of this recorded run.')
  return blobs[index]
}

/** The plan part-way through: finished steps as recorded, the rest still waiting. */
export function partWay(planned: ErasureRequest, done: ErasureRequest, fraction: number): ErasureRequest {
  const reached = fraction * done.steps.length
  const steps = done.steps.map((step, i): Step => {
    if (i < Math.floor(reached)) return step
    const waiting = planned.steps[i] ?? step
    if (i > reached) return waiting
    const retrying = step.attempts > 1
    return { ...waiting, status: retrying ? 'retrying' : 'running', attempts: retrying ? 2 : 1 }
  })
  const finished = Math.min(steps.length, Math.floor(reached))
  return {
    ...planned,
    stage: 'executing',
    steps,
    job: {
      job_id: 'recorded', kind: 'execute', status: 'running', progress: fraction, error: null,
      message: `${finished} of ${steps.length} steps`,
    },
  }
}

export async function recordedCall(method: string, path: string, body?: unknown): Promise<unknown> {
  if (startedAt !== null) {
    const fraction = (performance.now() - startedAt) / load().run_ms
    const request = /^\/api\/requests\/[^/]+$/.exec(path)
    if (fraction >= 1) {
      startedAt = null
      moment = DELETED
    } else if (method === 'GET' && request) {
      return partWay(read(path) as ErasureRequest, read(path, DELETED) as ErasureRequest, fraction)
    }
  }
  if (method === 'GET') return read(path)
  if (path === '/api/assistant/ask') return read(`ask:${(body as { question: string }).question}`)
  if (path === '/api/certificates/verify') {
    const { certificate_id, verification } = body as {
      certificate_id: string
      verification: { leaked: number }
    }
    const genuine = read(`/api/certificates/${certificate_id}`) as { verification: { leaked: number } }
    return read(genuine.verification.leaked === verification.leaked ? 'verify:genuine' : 'verify:altered')
  }
  const action = path.startsWith('/api/requests/') ? (path.split('/').pop() ?? '') : path
  const next = AFTER[action]
  if (next === undefined) throw new Error('That is not part of this recorded run.')
  moment = next
  if (moment === 0) return { status: 'reset' }
  const latest = (read('/api/requests') as { request_id: string }[])[0]
  const detail = read(`/api/requests/${latest?.request_id}`) as ErasureRequest
  if (action !== 'execute') return detail
  startedAt = performance.now()
  return partWay(detail, read(`/api/requests/${latest?.request_id}`, DELETED) as ErasureRequest, 0)
}
