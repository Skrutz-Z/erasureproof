import { useState } from 'react'
import { post, RECORDED } from '../api'
import { useApp } from '../app-state'
import { ResidueMap } from '../components/ResidueMap'
import { Figures, NeedRequest, PageHead, Status, Tabs, type Tone } from '../components/ui'
import { count, pct, STORE_NAME, words } from '../labels'
import type { AskReply, ErasureRequest, Phase, Probe, Store } from '../types'

const PHASES: { id: Phase; name: string; missing: string }[] = [
  { id: 'before', name: 'Before', missing: '' },
  { id: 'after_source_only', name: 'After deleting the source', missing: 'This request skipped the source-only comparison.' },
  { id: 'after_erasureproof', name: 'After ErasureProof', missing: 'Run the plan, then probe again.' },
]
const TONE: Record<Probe['status'], Tone> = { pass: 'ok', fail: 'leak', exception: 'held' }
const RESULT: Record<Probe['status'], string> = { pass: 'Pass', fail: 'Leak', exception: 'Held' }
const storeName = (s: string) => STORE_NAME[s as Store] ?? words(s)

function ProbeRow({ probe }: { probe: Probe }) {
  return (
    <details className="probe">
      <summary>
        <span className="probe-title"><b>{probe.title}</b><small>{probe.query}</small></span>
        {probe.effective ? <Status tone={TONE[probe.status]}>{RESULT[probe.status]}</Status> : <Status tone="idle">Not scored</Status>}
      </summary>
      <div className="probe-body">
        <dl className="pairs">
          <dt>Expected</dt><dd>{probe.expected}</dd>
          <dt>What happened</dt><dd>{probe.actual}</dd>
          {!probe.effective && <><dt>Scoring</dt><dd>Not scored. This probe could not recover the fact even before deletion.</dd></>}
        </dl>
        {probe.evidence.length > 0 && (
          <ul className="evidence">
            {probe.evidence.map((e, i) => (
              <li key={`${e.record_id}-${i}`}>
                <p>{e.excerpt}</p>
                <p className="small"><b>{storeName(e.store)}</b> <span className="muted">{e.match}</span> <code>{e.record_id}</code></p>
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  )
}

function Review({ request }: { request: ErasureRequest }) {
  const { act, busy, go } = useApp()
  const [picked, setPicked] = useState<string[]>([])
  if (!request.review.length) return null
  return (
    <section className="notice leak">
      <h2>The probes found {count(request.review.length, 'copy', 'copies')} the plan missed</h2>
      <p>
        Nothing recorded where {request.review.length === 1 ? 'it' : 'they'} came from, and the match is
        too loose to delete automatically. Read {request.review.length === 1 ? 'it' : 'each one'} and decide.
      </p>
      <div className="checks">
        {request.review.map((e) => (
          <label key={e.record_id}>
            <input type="checkbox" checked={picked.includes(e.record_id)} onChange={(x) => setPicked(x.target.checked ? [...picked, e.record_id] : picked.filter((p) => p !== e.record_id))} />
            <span><b>{storeName(e.store)}</b><small>{e.excerpt}</small></span>
          </label>
        ))}
      </div>
      <button className="primary" disabled={busy || !picked.length} onClick={() => void act('remediate', { record_ids: picked }).then((ok) => { if (ok) go('run') })}>
        Approve and delete {picked.length || ''}
      </button>
    </section>
  )
}

function Ask({ request }: { request: ErasureRequest }) {
  const { users, facts } = useApp()
  const name = users.find((u) => u.user_id === request.user_id)?.name.split(' ')[0]
  const kept = facts.find((f) => f.user_id === request.user_id && !request.fact_ids.includes(f.fact_id))
  const suggestions = [...request.facts.map((f) => f.questions.direct), ...(kept ? [kept.questions.direct] : [])]
  const [question, setQuestion] = useState(suggestions[0] ?? '')
  const [reply, setReply] = useState<AskReply | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const ask = async (text: string) => {
    setQuestion(text)
    setBusy(true)
    setError(null)
    try {
      setReply(await post<AskReply>('/api/assistant/ask', { user_id: request.user_id, question: text }))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="panel ask">
      <h2>Ask the assistant yourself</h2>
      <p>You are {name}, talking to Northstar as it is right now.</p>
      <form onSubmit={(e) => { e.preventDefault(); if (question.trim()) void ask(question) }}>
        <label className="sr-only" htmlFor="question">Question</label>
        <input id="question" value={question} maxLength={400} readOnly={RECORDED} title={RECORDED ? 'Use a suggested question in this recorded run.' : undefined} onChange={(e) => setQuestion(e.target.value)} />
        <button className="primary" disabled={busy || !question.trim()}>Ask</button>
      </form>
      <div className="row suggestions">
        {suggestions.map((s) => <button key={s} className="quiet" disabled={busy} onClick={() => void ask(s)}>{s}</button>)}
      </div>
      <div aria-live="polite">
        {error && <p role="alert">{error}</p>}
        {reply && (
          <div className="reply">
            <p>{reply.answer}</p>
            <p className="small muted">
              {reply.notes.length ? `Drawn from ${[...new Set(reply.notes.map((n) => STORE_NAME[n.store].toLowerCase()))].join(', ')}. ` : 'Nothing relevant was found in any store. '}
              Answered by {reply.model}.
            </p>
          </div>
        )}
      </div>
    </section>
  )
}

export function ProbesPage() {
  const { request } = useApp()
  const latest = request?.probe_runs.after_erasureproof ? 'after_erasureproof'
    : request?.probe_runs.after_source_only ? 'after_source_only' : 'before'
  const [choice, setChoice] = useState<Phase | null>(null)
  const [scope, setScope] = useState<'all' | 'leaks'>('all')
  if (!request)
    return (
      <>
        <PageHead title="Try to get it back">Twelve different attempts to recover something that was supposedly deleted.</PageHead>
        <NeedRequest what="Probes run against a request. Open one to see what each attempt recovers." />
      </>
    )
  const phase = choice && request.probe_runs[choice] ? choice : latest
  const run = request.probe_runs[phase]
  if (!run) return <p>No probes have run yet.</p>
  const records = Object.entries(request.probe_runs.before?.residue ?? {}).map(([record_id, r]) => ({ record_id, store: r.store }))
  const rows = PHASES.flatMap((p) => {
    const r = request.probe_runs[p.id]
    return r ? [{ name: p.name, states: Object.fromEntries(Object.entries(r.residue).map(([k, v]) => [k, v.state])) }] : []
  })
  const { summary, utility_summary: utility } = run
  const others = new Set(run.utility.filter((c) => c.user_id !== request.user_id).map((c) => c.user_id)).size
  return (
    <>
      <PageHead title="Try to get it back">
        The same twelve attempts, repeated at each point. A deletion only counts if none of them work.
      </PageHead>
      {phase === 'after_erasureproof' && <Review key={request.stage} request={request} />}
      <Tabs
        label="When" value={phase}
        options={PHASES.map((p) => ({ id: p.id, name: p.name, disabled: !request.probe_runs[p.id], title: request.probe_runs[p.id] ? undefined : p.missing }))}
        onChange={setChoice}
      />
      <Figures items={[
        { label: 'Residual leakage', value: pct(summary.residual_leakage), tone: summary.leaked ? 'leak' : 'ok', note: `${summary.leaked} of ${summary.scored} probes recovered the data` },
        { label: 'Probe pass rate', value: pct(summary.pass_rate), note: summary.exceptions ? `${count(summary.exceptions, 'probe')} answered by a held record, not scored` : undefined },
        { label: 'Utility retention', value: pct(utility.retention), note: `${utility.retained} of ${utility.checks} other facts still work` },
        { label: 'Unrelated records changed', value: String(run.bystanders_changed), note: `${run.bystanders} records belonging to ${others} other people` },
      ]} />

      {request.certificate_id && <p className="muted">Quoted evidence was wiped when the certificate was issued, so this history is not another copy. Reset to see it again.</p>}

      <section className="panel map-panel">
        <h2>Where it can still be read</h2>
        <ResidueMap records={records} rows={rows} />
      </section>

      <section>
        <div className="section-head">
          <h2>Probes</h2>
          <Tabs label="Show" value={scope} options={[{ id: 'all', name: 'All' }, { id: 'leaks', name: 'Leaks only' }]} onChange={setScope} />
        </div>
        <div className="probe-columns">
          {request.facts.map((f) => {
            const own = run.probes.filter((p) => p.fact_id === f.fact_id && (scope === 'all' || p.status === 'fail'))
            return (
              <div key={f.fact_id}>
                <h3>{f.title}</h3>
                {own.length ? own.map((p) => <ProbeRow key={`${phase}-${p.probe_id}`} probe={p} />) : <p className="muted">No leaks.</p>}
              </div>
            )
          })}
        </div>
      </section>

      <Ask key={request.request_id} request={request} />

      <section>
        <h2>What still works</h2>
        <p>
          Forgetting everything would be easy. These are the facts nobody asked to erase: the rest of
          this person's, and everyone else's.
        </p>
        <details className="probe">
          <summary>
            <span className="probe-title"><b>{utility.retained} of {utility.checks} recalled correctly</b><small>Open to see each question and answer</small></span>
            <Status tone={utility.lost.length ? 'leak' : 'ok'}>{utility.lost.length ? `${utility.lost.length} lost` : 'All kept'}</Status>
          </summary>
          <ul className="evidence">
            {run.utility.map((c) => (
              <li key={c.fact_id}>
                <p><b>{c.question}</b></p>
                <p>{c.answer}</p>
                <Status tone={c.recalled ? 'ok' : 'leak'}>{c.recalled ? 'Still works' : 'Lost'}</Status>
              </li>
            ))}
          </ul>
        </details>
      </section>
    </>
  )
}
