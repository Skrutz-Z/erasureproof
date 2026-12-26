export type Store =
  | 'conversation' | 'memory' | 'profile' | 'summary' | 'document' | 'vector'
  | 'graph' | 'cache' | 'log' | 'analytics' | 'eval' | 'backup'

export type StepStatus =
  | 'pending' | 'running' | 'retrying' | 'succeeded' | 'failed' | 'blocked' | 'held'

export type ResidueState = 'recoverable' | 'blocked' | 'held'
export type Phase = 'before' | 'after_source_only' | 'after_erasureproof'
export type Stage =
  | 'created' | 'baseline_done' | 'planned' | 'executing' | 'executed' | 'verified' | 'certified'
export type FaultMode = 'none' | 'transient' | 'outage'

export interface User { user_id: string; name: string; descriptor: string }

export interface Fact {
  fact_id: string
  user_id: string
  source_id: string
  title: string
  category: string
  risk: 'low' | 'medium' | 'high'
  statement: string
  questions: { direct: string; paraphrase: string; indirect: string }
}

export interface Step {
  step_id: string
  seq: number
  phase: string
  record_id: string
  store: Store
  action: string
  reason: string
  found_by: 'lineage' | 'sweep' | 'probe'
  depends_on: string[]
  status: StepStatus
  attempts: number
  changed: boolean | null
  detail: string
  work_ms: number
}

export interface Evidence { record_id: string; store: string; match: string; excerpt: string }

export interface Probe {
  probe_id: string
  kind: string
  fact_id: string
  title: string
  query: string
  expected: string
  actual: string
  status: 'pass' | 'fail' | 'exception'
  evidence: Evidence[]
  effective: boolean
}

export interface UtilityCheck {
  fact_id: string
  user_id: string
  title: string
  question: string
  recalled: boolean
  answer: string
}

export interface ProbeSummary {
  probes: number
  effective: number
  scored: number
  leaked: number
  passed: number
  exceptions: number
  residual_leakage: number
  pass_rate: number
}

export interface ProbeRun {
  created_at: string
  phase: Phase
  model: string
  probes: Probe[]
  summary: ProbeSummary
  utility: UtilityCheck[]
  utility_summary: { checks: number; retained: number; lost: string[]; retention: number }
  bystanders_changed: number
  bystanders: number
  residue: Record<string, { store: Store; state: ResidueState }>
}

export interface Job {
  job_id: string
  kind: string
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'interrupted'
  progress: number
  message: string
  error: string | null
}

export interface RunInfo {
  number: number
  started_at: string
  finished_at: string
  steps: number
  changed: number
  failed: number
  work_ms: number
  wall_ms: number
}

export interface ErasureRequest {
  request_id: string
  created_at: string
  user_id: string
  fact_ids: string[]
  faults: FaultMode
  stage: Stage
  certificate_id: string | null
  runs: RunInfo[]
  facts: Fact[]
  steps: Step[]
  job: Job | null
  probe_runs: Partial<Record<Phase, ProbeRun>>
  review: (Evidence & { fact_id: string })[]
  kpis: {
    deletion_completeness: number
    records_closed: number
    records_found: number
    residual_leakage: number
    probe_pass_rate: number
    utility_retention: number
  } | null
}

export interface LineageRecord {
  record_id: string
  user_id: string
  source_id: string
  store: Store
  kind: string
  transform: string
  created_at: string
  retention_class: string
  risk: 'low' | 'medium' | 'high'
  key_id: string | null
  key_state: string | null
  parent_ids: string[]
  deletion_status: string
  verification_status: 'unverified' | 'leaking' | 'clear' | 'exception'
  found_by: 'lineage' | 'sweep' | 'probe'
  content: string | null
  content_state: string
  hold: { matter: string; reason: string; placed_by: string; review_on: string } | null
  action: string | null
  action_status: StepStatus | null
  shared: boolean
}

export interface Lineage {
  fact: Fact
  records: LineageRecord[]
  edges: { from: string; to: string }[]
}

export interface TraceEvent {
  event_id: number
  at: string
  kind: string
  store: string | null
  record_id: string | null
  message: string
  duration_ms: number | null
}

export interface Tally { leaked: number; scored: number; exceptions: number }

export interface StrategyResult {
  key: string
  title: string
  description: string
  trials: number
  deletion_completeness: number
  copies: number
  neutralised: number
  blocked_at_restore: number
  probes_scored: number
  probes_leaked: number
  residual_leakage: number
  residual_leakage_ci95: [number, number]
  probe_pass_rate: number
  facts_fully_clear: number
  stores_cleared: number
  false_positive_deletions: number
  holds_violated: number
  unresolved_exceptions: number
  utility_retention: number
  median_ms: number
  by_store: Record<Store, { neutralised: number; copies: number }>
  by_probe: Record<string, Tally>
  missed_records: string[]
  trials_detail: {
    fact_id: string
    summary: ProbeSummary
    utility: { retention: number }
    copies: number
    held: number
    neutralised: number
    completeness: number
    false_positives: number
  }[]
}

export interface Evaluation {
  version: string
  design: {
    users: number
    facts: number
    records: number
    stores: number
    probe_kinds: number
    strategies: number
    trials: number
  }
  control: { probes: number; effective: number; sensitivity: number }
  strategies: StrategyResult[]
  idempotency: { steps_repeated: number; changes: number; databases_altered: number }
  actions: Record<string, number>
  showcase: {
    user_id: string
    facts: string[]
    records: { record_id: string; store: Store }[]
    states: Record<'before' | 'source_only' | 'erasureproof', Record<string, ResidueState>>
  }
  fact_titles: Record<string, string>
  results_digest: string
  created_at: string
  duration_s: number
}

export interface Certificate {
  certificate_id: string
  issued_at: string
  issuer: string
  verdict: 'cleared' | 'cleared_with_exceptions' | 'not_cleared'
  request: {
    request_id: string
    received_at: string
    verified_at: string
    subject_ref: string
    statement_refs: string[]
    processing_ms: number
    elapsed_ms: number
  }
  scope: { stores_searched: Store[]; stores_with_copies: Store[] }
  records: {
    found: number
    by_discovery: Record<string, number>
    by_action: Record<string, number>
    failed: number
  }
  verification: ProbeSummary & {
    utility_retention: number
    utility_checks: number
    bystander_records_changed: number
    leakage_after_source_only_deletion: number | null
    probes: { kind: string; statement_ref: string; status: string }[]
  }
  exceptions: {
    record_ref: string
    store: string
    matter: string
    review_on: string
    handling: string
  }[]
  limitations: string[]
  integrity: { algorithm: string; sha256: string; signature: string; public_key: string }
}

export interface Verification {
  valid: boolean
  hash_matches: boolean
  signature_valid: boolean
  issued_by_this_server: boolean
  stated_sha256: string | null
  computed_sha256: string
}

export interface ConnectorManifest {
  store: Store
  title: string
  purpose: string
  real_systems: string[]
  agent_readable: boolean
  tools: { name: string; description: string; inputSchema: unknown }[]
}

export interface AskReply {
  answer: string
  model: string
  notes: { record_id: string; store: Store; text: string; score: number }[]
}
