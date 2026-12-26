import { recordedCall } from './recorded'

/** True in the static build, which replays a recorded run instead of calling a server. */
export const RECORDED = import.meta.env.MODE === 'recorded'

export class ApiError extends Error {}

async function liveCall(method: string, path: string, body?: unknown): Promise<unknown> {
  let response: Response
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('Cannot reach the ErasureProof server. Check that it is running.')
  }
  const data = (await response.json().catch(() => null)) as { detail?: unknown } | null
  if (!response.ok) {
    const detail = typeof data?.detail === 'string' ? data.detail : `Error ${response.status}`
    throw new ApiError(detail)
  }
  return data
}

const call = RECORDED ? recordedCall : liveCall

export const get = <T>(path: string) => call('GET', path) as Promise<T>
export const post = <T>(path: string, body?: unknown) => call('POST', path, body) as Promise<T>
