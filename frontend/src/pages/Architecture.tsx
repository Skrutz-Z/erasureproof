import { useEffect, useState } from 'react'
import { get } from '../api'
import { PageHead } from '../components/ui'
import type { ConnectorManifest } from '../types'

function Box({ x, y, w, title, sub, tone = '' }: { x: number; y: number; w: number; title: string; sub: string; tone?: string }) {
  return (
    <g className={`box ${tone}`}>
      <rect x={x} y={y} width={w} height={62} rx={8} />
      <text x={x + 14} y={y + 26} className="box-title">{title}</text>
      <text x={x + 14} y={y + 46}>{sub}</text>
    </g>
  )
}

function Diagram() {
  const line = (d: string) => <path d={d} className="wire" markerEnd="url(#tip)" />
  return (
    <div className="diagram-scroll" role="region" aria-label="System diagram" tabIndex={0}>
      <svg viewBox="0 0 980 500" role="img" aria-label="A request passes through discovery, planner, executor, probe engine and certificate service. Discovery, executor and probes reach twelve stores through the connector layer. Failed probes return to the planner through human review.">
        <defs><marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z" /></marker></defs>
        <Box x={10} y={20} w={960} title="Dashboard and API" sub="React and FastAPI. Every step is a separate call, so another system can drive it." tone="soft" />
        {[['Discovery', 'Lineage, then sweep'], ['Planner', 'One action per record'], ['Executor', 'Ordered and retried'], ['Probe engine', 'Twelve attacks'], ['Certificate', 'Hashed and signed']].map(([t, s], i) => (
          <Box key={t} x={10 + i * 196} y={136} w={176} title={t ?? ''} sub={s ?? ''} tone="core" />
        ))}
        {[0, 1, 2, 3].map((i) => <g key={i}>{line(`M${186 + i * 196} 167H${204 + i * 196}`)}</g>)}
        {line('M98 82V134')}
        {line('M686 198V236H294V200')}
        <text x={490} y={254} textAnchor="middle">Copies the probes expose go back through human review</text>
        <Box x={10} y={290} w={960} title="Connector layer" sub="One contract for every store: items, get, put, apply. Described as tools, in the shape an MCP server would publish." tone="soft" />
        {line('M60 198V288')}{line('M490 262V288')}{line('M740 198V288')}
        {[['Agent reads', 'Conversations, memories, profile, summaries, documents, vectors, graph, cache', 10, 560], ['Agent leaves behind', 'Logs, analytics, eval sets, backups', 590, 380]].map(([t, s, x, w]) => (
          <Box key={t} x={Number(x)} y={400} w={Number(w)} title={String(t)} sub={String(s)} />
        ))}
        {line('M290 352V398')}{line('M780 352V398')}
        <text x={10} y={490}>Keys sit apart from the data. One per person wraps one per statement, so one statement can be shredded alone.</text>
      </svg>
    </div>
  )
}

const THREATS: [string, string, string][] = [
  ['A copy nobody recorded', 'Sweep by name and meaning, then probes with human review', 'Vaguely worded copies in unconnected tools'],
  ['A restore brings data back', 'Tombstone ledger checked on every write, plus a restore drill', 'Someone restoring outside the connector'],
  ['A vector outlives its text', 'Delete, compact, then read the index to confirm', 'Indexes that cannot be compacted on demand'],
  ['Destroying evidence on hold', 'Holds are re-encrypted before any key is destroyed', 'A hold nobody told the system about'],
  ['Deleting too much', 'Cautious sweep, shared records rebuilt, utility checks', 'Facts no utility check covers'],
  ['A forged or edited certificate', 'SHA-256 and an Ed25519 signature', 'Theft of the signing key, kept on disk in this demo'],
  ['The certificate leaking data', 'One-way references, no names, no probe wording', 'Someone holding the original IDs could match them'],
  ['The audit trail leaking data', 'Quoted evidence is wiped when the certificate is issued', 'Exports taken before then'],
  ['Instructions hidden in stored text', 'Stored text is passed to the model as data, and never triggers an action', 'A hosted model could still phrase an answer oddly'],
]

export function ArchitecturePage() {
  const [connectors, setConnectors] = useState<ConnectorManifest[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    get<ConnectorManifest[]>('/api/connectors').then(setConnectors, (e: unknown) => setError(e instanceof Error ? e.message : String(e)))
  }, [])
  return (
    <>
      <PageHead title="How it is put together">
        Finding, deciding, deleting and checking are separate parts. The part that checks never
        trusts what the part that deletes reported.
      </PageHead>
      <section className="panel"><Diagram /></section>

      <section>
        <h2>Connectors</h2>
        <p>
          Each store here is a local simulation behind the same contract a real one would use. To
          connect a real system, implement that contract and leave everything else alone.
        </p>
        {error && <p role="alert">{error}</p>}
        <div className="connectors">
          {connectors?.map((c) => (
            <details key={c.store} className="probe">
              <summary>
                <span className="probe-title"><b>{c.title}</b><small>{c.purpose}</small></span>
                <span className={c.agent_readable ? 'tag' : 'muted small'}>{c.agent_readable ? 'Agent reads it' : 'Agent cannot read it'}</span>
              </summary>
              <div className="probe-body">
                <p>Stands in for {c.real_systems.join(', ')}.</p>
                <pre tabIndex={0}>{JSON.stringify(c.tools, null, 2)}</pre>
              </div>
            </details>
          ))}
        </div>
      </section>

      <section className="two">
        <div>
          <h2>Moving it into an enterprise</h2>
          <ol>
            <li><b>Start with lineage.</b> Have the agent platform stamp a source ID on every write. Without it, everything downstream is guesswork.</li>
            <li><b>Connect the stores the agent reads.</b> Memory, vectors, summaries and cache come first, because that is where a customer would notice.</li>
            <li><b>Move keys to a managed service.</b> Encrypt backups and logs per person before relying on crypto-shredding.</li>
            <li><b>Put the job runner on a queue</b> and the catalog on PostgreSQL. Both sit behind interfaces today.</li>
            <li><b>Keep probing.</b> Run probes on a schedule against synthetic accounts, so a new pipeline that forgets lineage shows up.</li>
          </ol>
        </div>
        <div>
          <h2>What it cannot tell you</h2>
          <ul>
            <li>Whether an unconnected system holds a copy.</li>
            <li>Whether a model trained on the data has memorised it.</li>
            <li>That recovery is impossible. It reports that these attempts failed.</li>
            <li>Whether you comply with GDPR or CCPA. It produces evidence, and counsel decides.</li>
          </ul>
        </div>
      </section>

      <section>
        <h2>Threat model</h2>
        <div className="threats">
          {THREATS.map(([threat, control, left]) => (
            <div key={threat}><h3>{threat}</h3><p>{control}.</p><p className="muted">Still exposed: {left.charAt(0).toLowerCase() + left.slice(1)}.</p></div>
          ))}
        </div>
      </section>
    </>
  )
}
