import type { ResidueState, Stage, StepStatus, Store } from './types'

export const STORES: Store[] = [
  'conversation', 'memory', 'profile', 'summary', 'document', 'vector',
  'graph', 'cache', 'log', 'analytics', 'eval', 'backup',
]

export const STORE_NAME: Record<Store, string> = {
  conversation: 'Conversations',
  memory: 'Memories',
  profile: 'Profile',
  summary: 'Summaries',
  document: 'Documents',
  vector: 'Vectors',
  graph: 'Graph',
  cache: 'Cache',
  log: 'Logs',
  analytics: 'Analytics',
  eval: 'Eval sets',
  backup: 'Backups',
}

export const ACTION_NAME: Record<string, string> = {
  hard_delete: 'Hard delete',
  tombstone: 'Tombstone',
  cache_purge: 'Purge from cache',
  vector_delete: 'Delete vector and check index',
  graph_remove: 'Remove from graph',
  regenerate_summary: 'Rebuild summary without it',
  reindex_vector: 'Re-embed rebuilt summary',
  redact_log: 'Redact log line',
  crypto_shred: 'Crypto-shred',
  suppress_export: 'Remove and suppress export',
  remove_eval_example: 'Remove from eval set',
  restore_tombstone: 'Block at restore',
  legal_hold: 'Seal under legal hold',
  retain_shared: 'Keep, shared with other data',
}

export const STATUS_NAME: Record<string, string> = {
  active: 'Active',
  deleted: 'Deleted',
  tombstoned: 'Tombstoned',
  redacted: 'Redacted',
  regenerated: 'Rebuilt',
  crypto_shredded: 'Crypto-shredded',
  suppressed: 'Suppressed',
  restore_blocked: 'Blocked at restore',
  held: 'On legal hold',
  retained: 'Kept, shared',
  unverified: 'Not verified yet',
  leaking: 'Still recoverable',
  clear: 'Not recoverable',
  exception: 'Held exception',
}

export const STEP_NAME: Record<StepStatus, string> = {
  pending: 'Waiting',
  running: 'Running',
  retrying: 'Retrying',
  succeeded: 'Done',
  failed: 'Failed',
  blocked: 'Blocked',
  held: 'Held',
}

export const RESIDUE_NAME: Record<ResidueState | 'gone', string> = {
  recoverable: 'Recoverable',
  blocked: 'Blocked at restore',
  held: 'On legal hold',
  gone: 'Gone',
}

export const FOUND_NAME = { lineage: 'Lineage', sweep: 'Sweep', probe: 'Probe' }

export const STAGE_NAME: Record<Stage, string> = {
  created: 'Request opened',
  baseline_done: 'Only the source deleted',
  planned: 'Plan ready',
  executing: 'Deleting',
  executed: 'Deleted, not yet verified',
  verified: 'Verified',
  certified: 'Certified',
}

export const DEMO = { user: 'maya', facts: ['maya-cardiology', 'maya-hardship'] }

export const words = (value: string) => {
  const text = value.replaceAll('_', ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** 100% and 0% are only ever shown when they are exact. */
export function pct(value: number): string {
  if (value === 0 || value === 1) return `${value * 100}%`
  const shown = Math.min(99.9, Math.max(0.1, value * 100))
  return `${shown.toFixed(1)}%`
}

export function ms(value: number): string {
  if (value < 10) return `${value.toFixed(1)} ms`
  return value < 1000 ? `${Math.round(value)} ms` : `${(value / 1000).toFixed(1)} s`
}

export const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

export const time = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
