import { useApp, type Page } from '../app-state'
import type { ErasureRequest } from '../types'

interface Cue { step: number; text: string; button: string; go?: Page; action?: 'baseline' | 'plan' | 'execute' | 'verify' | 'certificate'; page: Page }

export const GUIDE_STEPS = 7

export function cueFor(request: ErasureRequest, page: Page): Cue {
  const { stage, probe_runs: runs } = request
  const naive = runs.after_source_only?.summary
  const final = runs.after_erasureproof?.summary
  switch (stage) {
    case 'created':
      return {
        step: 1, page: 'lineage', action: 'baseline', go: 'probes', button: 'Delete only the source',
        text: 'Maya asked Northstar to forget a cardiology appointment and a missed loan payment. One sentence became all of these copies. First, do what most delete buttons do.',
      }
    case 'baseline_done':
      return {
        step: 2, page: 'probes', action: 'plan', go: 'run', button: 'Build the deletion plan',
        text: `The platform says deleted. ${naive?.leaked} of ${naive?.scored} probes still recover it, from summaries, vectors and more.`,
      }
    case 'planned':
      return {
        step: 3, page: 'run', action: 'execute', button: 'Run the plan',
        text: `${request.steps.length} records, each with its own way of being forgotten. One is under legal hold, so it will be sealed instead of deleted.`,
      }
    case 'executing':
      return {
        step: 4, page: 'run', button: 'Deleting', text: `Working through the stores. ${request.job?.message ?? ''}`,
      }
    case 'executed':
      return {
        step: 5, page: 'run', action: 'verify', go: 'probes', button: 'Probe again',
        text: 'Deleted, but not yet proven. Run the same attacks a second time.',
      }
    case 'verified':
      return {
        step: 6, page: 'probes', action: 'certificate', go: 'certificate', button: 'Issue the certificate',
        text: `${final?.leaked} of ${final?.scored} probes recover it now, and Maya's other facts still work.`,
      }
    case 'certified':
      return page === 'evaluation'
        ? { step: 7, page: 'evaluation', button: 'Finish', text: 'The same comparison, repeated for all 30 facts and five ways of deleting.' }
        : { step: 7, page: 'certificate', go: 'evaluation', button: 'See the full benchmark', text: 'The certificate is hashed and signed, and names nobody. Change it and verification fails.' }
  }
}

export function GuideBar() {
  const { request, page, go, act, busy, setGuide } = useApp()
  if (!request) return null
  const cue = cueFor(request, page)
  const elsewhere = page !== cue.page
  const next = async () => {
    if (cue.action && !(await act(cue.action))) return
    if (cue.go) go(cue.go)
    else if (cue.button === 'Finish') setGuide(false)
  }
  return (
    <aside className="guide" aria-label="Guided demo">
      <p className="guide-step">Step {cue.step} of {GUIDE_STEPS}</p>
      <p className="guide-text" aria-live="polite">{cue.text}</p>
      <div className="row">
        {elsewhere && <button className="on-dark" onClick={() => go(cue.page)}>Show me</button>}
        <button className="bright" disabled={busy || request.stage === 'executing'} onClick={() => void next()}>
          {busy ? 'Working' : cue.button}
        </button>
        <button className="on-dark" onClick={() => setGuide(false)}>Leave guide</button>
      </div>
    </aside>
  )
}
