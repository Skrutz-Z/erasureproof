import { useState } from 'react'
import { RECORDED } from '../api'
import { useApp } from '../app-state'
import { Figures, PageHead, StepBadge, Tabs } from '../components/ui'
import { ACTION_NAME, count, DEMO, FOUND_NAME, ms, pct, STAGE_NAME, STORE_NAME, STORES } from '../labels'
import type { ErasureRequest, FaultMode, Step } from '../types'

const FIXED = 'This recorded run covers one request. Run the app locally to choose your own.'

function Setup() {
  const { users, facts, open, busy } = useApp()
  const [userId, setUserId] = useState(DEMO.user)
  const [picked, setPicked] = useState<string[]>(DEMO.facts)
  const [faults, setFaults] = useState<FaultMode>('transient')
  const mine = facts.filter((f) => f.user_id === userId)
  return (
    <section className="panel setup">
      <h2>Open an erasure request</h2>
      <Tabs
        label="Person" value={userId}
        options={users.map((u) => ({ id: u.user_id, name: u.name, disabled: RECORDED && u.user_id !== DEMO.user, title: RECORDED && u.user_id !== DEMO.user ? FIXED : undefined }))}
        onChange={(id) => { setUserId(id); setPicked([]) }}
      />
      <fieldset>
        <legend>What should be forgotten?</legend>
        <div className="checks">
          {mine.map((f) => (
            <label key={f.fact_id}>
              <input
                type="checkbox" checked={picked.includes(f.fact_id)} disabled={RECORDED}
                onChange={(e) => setPicked(e.target.checked ? [...picked, f.fact_id] : picked.filter((p) => p !== f.fact_id))}
              />
              <span><b>{f.title}</b><small>{f.statement}</small></span>
            </label>
          ))}
        </div>
        {RECORDED && <p className="hint">{FIXED}</p>}
      </fieldset>
      <label className="field">Store failures to simulate
        <select value={faults} disabled={RECORDED} onChange={(e) => setFaults(e.target.value as FaultMode)}>
          <option value="none">None</option>
          <option value="transient">Two stores fail once, then recover</option>
          <option value="outage">Analytics goes offline until you retry</option>
        </select>
      </label>
      <button className="primary" disabled={busy || picked.length === 0} onClick={() => void open(userId, picked, faults)}>
        Open request
      </button>
      {picked.length === 0 && <p className="hint">Choose at least one fact.</p>}
    </section>
  )
}

function Actions({ request }: { request: ErasureRequest }) {
  const { act, busy, go, reset } = useApp()
  const { stage } = request
  const unfinished = request.steps.filter((s) => s.status === 'failed' || s.status === 'blocked').length
  const interrupted = request.job?.status === 'interrupted'
  const off = busy || (stage === 'executing' && !interrupted)
  return (
    <div className="row">
      {stage === 'created' && <button disabled={off} onClick={() => void act('baseline').then((ok) => { if (ok) go('probes') })}>Delete only the source</button>}
      {(stage === 'created' || stage === 'baseline_done') && <button className="primary" disabled={off || (RECORDED && stage === 'created')} title={RECORDED && stage === 'created' ? 'This recording deletes the source first.' : undefined} onClick={() => void act('plan')}>Build the deletion plan</button>}
      {stage === 'planned' && <button className="primary" disabled={off} onClick={() => void act('execute')}>Run the plan</button>}
      {stage === 'executing' && !interrupted && <button className="primary" disabled>Deleting</button>}
      {interrupted && <button className="primary" disabled={off} onClick={() => void act('execute')}>Resume the plan</button>}
      {unfinished > 0 && stage !== 'executing' && request.runs.length > 0 && (
        <button className="primary" disabled={off} onClick={() => void act('execute', { only_unfinished: true })}>Retry {count(unfinished, 'unfinished step')}</button>
      )}
      {stage === 'executed' && <button className={unfinished ? '' : 'primary'} disabled={off} onClick={() => void act('verify').then((ok) => { if (ok) go('probes') })}>Probe again</button>}
      {['executed', 'verified', 'certified'].includes(stage) && unfinished === 0 && (
        <button disabled={off || RECORDED} title={RECORDED ? 'Not part of this recorded run.' : undefined} onClick={() => void act('execute')}>Run it a second time</button>
      )}
      <button className="quiet" disabled={off} onClick={() => void reset()}>Reset and start over</button>
    </div>
  )
}

function StoreBoard({ steps }: { steps: Step[] }) {
  return (
    <ul className="stores">
      {STORES.map((store) => {
        const own = steps.filter((s) => s.store === store)
        const done = own.filter((s) => s.status === 'succeeded' || s.status === 'held').length
        const failed = own.filter((s) => s.status === 'failed' || s.status === 'blocked').length
        const now = own.find((s) => s.status === 'running' || s.status === 'retrying')
        const retried = own.reduce((n, s) => n + Math.max(0, s.attempts - 1), 0)
        const held = own.filter((s) => s.status === 'held').length
        return (
          <li key={store} className={failed ? 'failed' : now ? 'now' : own.length && done === own.length ? 'done' : ''}>
            <b>{STORE_NAME[store]}</b>
            <span className="store-count">{own.length ? `${done} of ${own.length}` : 'No copies'}</span>
            <span className="track" aria-hidden="true"><i style={{ width: own.length ? `${(done / own.length) * 100}%` : 0 }} /></span>
            <small>
              {failed ? `${failed} failed`
                : now?.status === 'retrying' ? 'Retrying'
                  : [retried && count(retried, 'retry', 'retries'), held && `${held} held`].filter(Boolean).join(', ') || ' '}
            </small>
          </li>
        )
      })}
    </ul>
  )
}

function Timeline({ steps }: { steps: Step[] }) {
  const phases = [...new Set(steps.map((s) => s.phase))]
  const seq = new Map(steps.map((s) => [s.step_id, s.seq]))
  return (
    <ol className="timeline">
      {phases.map((phase) => {
        const own = steps.filter((s) => s.phase === phase)
        return (
          <li key={phase}>
            <h3>{phase}</h3>
            <ul>
              {own.map((s) => (
                <li key={s.step_id} className={`step ${s.status}`}>
                  <span className="seq">{s.seq}</span>
                  <div>
                    <p><b>{ACTION_NAME[s.action]}</b> <span className="muted">in {STORE_NAME[s.store].toLowerCase()}</span></p>
                    <p className="muted">{s.status === 'pending' ? s.reason : s.detail || s.reason}</p>
                    <p className="small">
                      <code>{s.record_id}</code>
                      {s.found_by !== 'lineage' && <span className="tag">Found by {FOUND_NAME[s.found_by].toLowerCase()}</span>}
                      {s.depends_on.length > 0 && <span className="muted">After step{s.depends_on.length > 1 ? 's' : ''} {s.depends_on.map((d) => seq.get(d)).join(', ')}</span>}
                      {s.attempts > 1 && <span className="muted">{s.attempts} attempts</span>}
                    </p>
                  </div>
                  <StepBadge status={s.status} />
                </li>
              ))}
            </ul>
          </li>
        )
      })}
    </ol>
  )
}

export function RunPage() {
  const { request, users } = useApp()
  if (!request)
    return (
      <>
        <PageHead title="Delete it properly">
          Choose what someone wants forgotten. You will get a plan with one action per copy, then
          watch it run.
        </PageHead>
        <Setup />
      </>
    )
  const name = users.find((u) => u.user_id === request.user_id)?.name
  const held = request.steps.filter((s) => s.action === 'legal_hold')
  const last = request.runs.at(-1)
  const sweep = request.steps.filter((s) => s.found_by === 'sweep').length
  const probe = request.steps.filter((s) => s.found_by === 'probe').length
  return (
    <>
      <PageHead title={`${name} wants ${count(request.facts.length, 'thing')} forgotten`} aside={<Actions request={request} />}>
        {request.facts.map((f) => f.title).join(' and ')}. {STAGE_NAME[request.stage]}.
      </PageHead>

      {request.job?.status === 'failed' && <p role="alert" className="alert">{request.job.error}</p>}
      {request.kpis && (
        <Figures items={[
          { label: 'Deletion completeness', value: pct(request.kpis.deletion_completeness), note: `${request.kpis.records_closed} of ${request.kpis.records_found} known copies` },
          { label: 'Residual leakage', value: pct(request.kpis.residual_leakage), tone: request.kpis.residual_leakage ? 'leak' : undefined },
          { label: 'Probe pass rate', value: pct(request.kpis.probe_pass_rate) },
          { label: 'Utility retention', value: pct(request.kpis.utility_retention) },
        ]} />
      )}

      {request.steps.length === 0 ? (
        <section className="panel">
          <h2>No plan yet</h2>
          <p>
            Building the plan traces lineage from each source, sweeps for copies nobody recorded, and
            picks a method for every record.
          </p>
        </section>
      ) : (
        <>
          <section>
            <h2>Stores</h2>
            {(request.stage === 'executing' || last) && (
              <p aria-live="polite">
                {request.stage === 'executing' && request.job?.status !== 'interrupted' ? request.job?.message || 'Starting'
                  : last && `Run ${last.number}: ${count(last.changed, 'record')} changed, ${last.failed} failed. ${ms(last.work_ms)} of work${last.number > 1 && last.changed === 0 ? '. Running it again was safe and altered nothing.' : `, slowed to ${ms(last.wall_ms)} so you can follow it.`}`}
              </p>
            )}
            <StoreBoard steps={request.steps} />
          </section>
          {held.length > 0 && (
            <section className="notice">
              <h2>{count(held.length, 'record')} on legal hold</h2>
              <p>
                {held.length === 1 ? 'It is' : 'They are'} re-encrypted under a separate key and moved out
                of the agent's reach, not deleted. That happens before any key is destroyed, so the
                evidence survives. The certificate lists {held.length === 1 ? 'it' : 'them'} as unresolved.
              </p>
            </section>
          )}
          <section>
            <h2>Plan</h2>
            <p>
              {request.steps.length} steps in dependency order. {request.steps.length - sweep - probe} came from lineage
              {sweep > 0 && `, ${sweep} from sweeping for untracked copies`}
              {probe > 0 && `, ${probe} from a probe and approved by a person`}.
            </p>
            <Timeline steps={request.steps} />
          </section>
        </>
      )}
    </>
  )
}
