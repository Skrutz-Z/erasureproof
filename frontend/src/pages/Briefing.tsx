import { useEffect, useState } from 'react'
import { get } from '../api'
import { useApp } from '../app-state'
import { NeedRequest, PageHead, TableScroll, Tabs } from '../components/ui'
import { count, ms, pct, STORE_NAME, words } from '../labels'
import type { ErasureRequest, Evaluation, Store, TraceEvent } from '../types'

function Executive({ request, evaluation: e }: { request: ErasureRequest; evaluation: Evaluation | null }) {
  const naive = request.probe_runs.after_source_only?.summary
  const final = request.probe_runs.after_erasureproof
  const held = request.steps.filter((s) => s.status === 'held').length
  const ours = e?.strategies.find((s) => s.key === 'erasureproof')
  const purge = e?.strategies.find((s) => s.key === 'account_purge')
  return (
    <div className="prose">
      <h2>What happened</h2>
      <p>
        A customer asked for {count(request.facts.length, 'personal detail')} to be forgotten.{' '}
        {naive && `Deleting the original message left the data recoverable in ${naive.leaked} of ${naive.scored} attempts. `}
        {request.steps.length > 0 && `The full search found ${count(request.steps.length, 'record')} in ${new Set(request.steps.map((s) => s.store)).size} systems. `}
        {final
          ? `After targeted deletion, ${final.summary.leaked} of ${final.summary.scored} attempts recovered it, and ${pct(final.utility_summary.retention)} of other data still works.`
          : 'Deletion has not been verified yet, so no outcome can be claimed.'}
      </p>
      <h2>Why it matters</h2>
      <p>
        "Deleted" is a promise to a customer. An assistant that repeats a deleted medical detail
        breaks it in front of them. The exposure is not the database everyone remembers. It is the
        summary, the vector index and last month's backup.
      </p>
      <h2>What still needs a decision</h2>
      <ul>
        {held > 0 && <li>{count(held, 'record')} cannot be deleted because of a legal hold. Legal must decide when to release {held === 1 ? 'it' : 'them'}.</li>}
        {request.review.length > 0 && <li>{count(request.review.length, 'untracked copy', 'untracked copies')} found by the probes and waiting for someone to approve deletion.</li>}
        <li>Older plaintext backups keep the bytes until they expire. Restores block them. Decide whether to shorten retention or encrypt backups per person.</li>
        <li>Any system without a connector is outside this result.</li>
      </ul>
      {ours && purge && e && (
        <>
          <h2>The trade-off</h2>
          <p>
            Purging a whole account is simpler, but it keeps only {pct(purge.utility_retention)} of other
            facts working, breaks {count(purge.holds_violated, 'legal hold')} in the benchmark, and still leaks
            from {purge.probes_leaked} restored backups. Targeted deletion keeps {pct(ours.utility_retention)} working.
            Its cost is integration: each store needs a connector, and each write needs lineage.
          </p>
        </>
      )}
      <h2>Suggested rollout</h2>
      <ol>
        <li><b>Measure.</b> Connect read-only to one product and run probes on synthetic accounts. No deletions.</li>
        <li><b>Shadow.</b> Produce plans for real requests alongside today's process and compare.</li>
        <li><b>Act with approval.</b> Execute in caches, memories and vectors first. A person approves each plan.</li>
        <li><b>Automate.</b> Remove approval where shadow results held up. Keep it for holds and probe findings.</li>
      </ol>
      <p>Move on only when false deletions are zero and leakage stays under the limit you set at the start.</p>
    </div>
  )
}

function Engineer({ request }: { request: ErasureRequest }) {
  const [events, setEvents] = useState<TraceEvent[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [kind, setKind] = useState('all')
  const stamp = `${request.stage}:${request.runs.length}`
  useEffect(() => {
    let live = true
    get<TraceEvent[]>(`/api/requests/${request.request_id}/events`).then(
      (d) => { if (live) setEvents(d) },
      (e: unknown) => { if (live) setError(e instanceof Error ? e.message : String(e)) },
    )
    return () => { live = false }
  }, [request.request_id, stamp])
  if (error) return <p role="alert">{error}</p>
  if (!events) return <p>Loading the trace.</p>
  const group = (k: string) => (k.startsWith('step') ? 'step' : k)
  const kinds = [...new Set(events.map((e) => group(e.kind)))]
  const shown = events.filter((e) => kind === 'all' || group(e.kind) === kind)
  const start = Date.parse(events[0]?.at ?? '')
  return (
    <>
      {request.runs.length > 0 && (
        <TableScroll label="Runs">
          <table className="numbers">
            <thead><tr><th scope="col">Run</th><th scope="col">Steps</th><th scope="col">Records changed</th><th scope="col">Failed</th><th scope="col">Work</th><th scope="col">Elapsed</th></tr></thead>
            <tbody>{request.runs.map((r) => <tr key={r.number}><th scope="row">{r.number}</th><td>{r.steps}</td><td>{r.changed}</td><td>{r.failed}</td><td>{ms(r.work_ms)}</td><td>{ms(r.wall_ms)}</td></tr>)}</tbody>
          </table>
        </TableScroll>
      )}
      <div className="controls filters">
        <label>Event type
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="all">All {events.length} events</option>
            {kinds.map((k) => <option key={k} value={k}>{words(k)}</option>)}
          </select>
        </label>
      </div>
      <TableScroll label="Event trace">
        <table className="trace">
          <thead><tr><th scope="col">Elapsed</th><th scope="col">Event</th><th scope="col">Store</th><th scope="col">Record</th><th scope="col">Message</th><th scope="col">Took</th></tr></thead>
          <tbody>
            {shown.map((e) => (
              <tr key={e.event_id} className={e.kind === 'step_failed' || e.kind === 'step_retrying' ? 'warn' : ''}>
                <td className="num">{ms(Date.parse(e.at) - start)}</td>
                <td>{words(e.kind)}</td>
                <td>{e.store ? STORE_NAME[e.store as Store] ?? words(e.store) : ''}</td>
                <td>{e.record_id && <code>{e.record_id}</code>}</td>
                <td>{e.message}</td>
                <td className="num">{e.duration_ms === null ? '' : ms(e.duration_ms)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableScroll>
    </>
  )
}

export function BriefingPage() {
  const { request, evaluation } = useApp()
  const [view, setView] = useState<'executive' | 'engineer'>('executive')
  return (
    <>
      <PageHead title="One request, told two ways" aside={request && (
        <Tabs label="Audience" value={view} options={[{ id: 'executive', name: 'Executive summary' }, { id: 'engineer', name: 'Engineer trace' }]} onChange={setView} />
      )}>
        A summary for the person accountable, and the full event trail for the person on call.
      </PageHead>
      {!request ? <NeedRequest what="Both views are written from a real request." />
        : view === 'executive' ? <Executive request={request} evaluation={evaluation} /> : <Engineer request={request} />}
    </>
  )
}
