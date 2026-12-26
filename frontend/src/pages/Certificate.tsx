import { useEffect, useState } from 'react'
import { get, post, RECORDED } from '../api'
import { useApp } from '../app-state'
import { NeedRequest, PageHead, Status } from '../components/ui'
import { ACTION_NAME, ms, pct, STORE_NAME, time, words } from '../labels'
import type { Certificate, Verification } from '../types'

const VERDICT: Record<Certificate['verdict'], string> = {
  cleared: 'Not recoverable by any probe',
  cleared_with_exceptions: 'Not recoverable by any probe, with records on legal hold',
  not_cleared: 'Not cleared. Data is still recoverable or a step failed.',
}

function save(name: string, type: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

/** Hosted pages may not start downloads, so the recorded demo copies instead. */
function CopyButton({ text }: { text: string }) {
  const [note, setNote] = useState('Copy JSON')
  return (
    <button className="primary" onClick={() => {
      navigator.clipboard.writeText(text).then(() => setNote('Copied'), () => setNote('Copying was blocked'))
    }}>{note}</button>
  )
}

function Check({ result, of }: { result: Verification; of: string }) {
  return (
    <div className="check" role="status">
      <p><Status tone={result.valid ? 'ok' : 'leak'}>{result.valid ? `${of} is genuine and unchanged` : `${of} failed verification`}</Status></p>
      <ul className="plain">
        <li>Contents {result.hash_matches ? 'match' : 'do not match'} the stated hash</li>
        <li>Signature is {result.signature_valid ? 'valid' : 'not valid'} for these contents</li>
        <li>{result.issued_by_this_server ? 'Signed with this server’s key' : 'Not signed with this server’s key'}</li>
      </ul>
      {!result.hash_matches && <p className="small muted">Stated <code>{result.stated_sha256 ?? 'none'}</code><br />Actual <code>{result.computed_sha256}</code></p>}
    </div>
  )
}

function Verify({ certificate }: { certificate: Certificate }) {
  const [result, setResult] = useState<{ of: string; check: Verification } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const check = async (of: string, body: unknown) => {
    setError(null)
    try {
      setResult({ of, check: await post<Verification>('/api/certificates/verify', body) })
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }
  const tampered = () => ({
    ...certificate,
    verification: { ...certificate.verification, leaked: certificate.verification.leaked + 1 },
  })
  const upload = async (file: File | undefined) => {
    if (!file) return
    let body: unknown
    try {
      body = JSON.parse(await file.text())
    } catch {
      setResult(null)
      setError(`${file.name} is not a JSON file.`)
      return
    }
    await check(file.name, body)
  }
  return (
    <section className="panel verify">
      <h2>Check it</h2>
      <p>The server recomputes the hash and tests the signature. Changing one number breaks both.</p>
      <div className="row">
        <button className="primary" onClick={() => void check('This certificate', certificate)}>Verify this certificate</button>
        <button onClick={() => void check('The altered copy', tampered())}>Alter one number and verify</button>
      </div>
      <label className="field">Verify a downloaded file
        <input type="file" accept="application/json,.json" disabled={RECORDED} onChange={(e) => void upload(e.target.files?.[0])} />
      </label>
      {RECORDED && <p className="hint">Checking your own file needs the local backend.</p>}
      {error && <p role="alert">{error}</p>}
      {result && <Check result={result.check} of={result.of} />}
    </section>
  )
}

export function CertificatePage() {
  const { request, act, busy } = useApp()
  const id = request?.certificate_id
  const [certificate, setCertificate] = useState<Certificate | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (!id) return
    let live = true
    get<Certificate>(`/api/certificates/${id}`).then(
      (c) => { if (live) setCertificate(c) },
      (e: unknown) => { if (live) setError(e instanceof Error ? e.message : String(e)) },
    )
    return () => { live = false }
  }, [id])

  if (!request)
    return <><PageHead title="Evidence you can hand over">A signed record of what was found, what was done, and what the probes saw.</PageHead><NeedRequest what="A certificate is issued once a deletion has been run and verified." /></>
  if (!id || !certificate) {
    const ready = request.stage === 'verified'
    return (
      <>
        <PageHead title="Evidence you can hand over">A signed record of what was found, what was done, and what the probes saw.</PageHead>
        <section className="panel">
          <h2>{ready ? 'Ready to issue' : 'Not ready yet'}</h2>
          <p>{ready ? 'The deletion has been run and probed.' : 'Run the plan and probe again first. A certificate without verification would only repeat a claim.'}</p>
          {error && <p role="alert">{error}</p>}
          <button className="primary" disabled={!ready || busy} onClick={() => void act('certificate')}>Issue the certificate</button>
        </section>
      </>
    )
  }
  const c = certificate
  const v = c.verification
  const print = async () => {
    if (RECORDED) return
    window.open(`/api/certificates/${c.certificate_id}/report.html`, '_blank', 'noopener')
  }
  return (
    <>
      <PageHead title="Evidence you can hand over" aside={
        <div className="row">
          {RECORDED ? <CopyButton text={JSON.stringify(c, null, 2)} />
            : <button className="primary" onClick={() => save(`${c.certificate_id}.json`, 'application/json', JSON.stringify(c, null, 2))}>Download JSON</button>}
          <button disabled={RECORDED} title={RECORDED ? 'Needs the local backend.' : undefined} onClick={() => void print()}>Open printable version</button>
          {request.stage === 'verified' && <button disabled={busy} onClick={() => void act('certificate')}>Issue an updated certificate</button>}
        </div>
      }>
        It names nobody. People, statements and records appear as one-way references, so the
        certificate does not become another copy of the data.
      </PageHead>
      <div className="certificate-area">
        <article className="certificate" aria-label="Certificate">
          <h2>Deletion certificate</h2>
          <p className={`verdict ${c.verdict}`}>{VERDICT[c.verdict]}</p>
          <dl className="pairs">
            <dt>Certificate</dt><dd><code>{c.certificate_id}</code></dd>
            <dt>Request</dt><dd><code>{c.request.request_id}</code></dd>
            <dt>Subject</dt><dd><code>{c.request.subject_ref}</code></dd>
            <dt>Received</dt><dd>{time(c.request.received_at)}</dd>
            <dt>Verified</dt><dd>{time(c.request.verified_at)}</dd>
            <dt>Working time</dt><dd>{ms(c.request.processing_ms)}</dd>
          </dl>
          <h3>Outcome</h3>
          <dl className="pairs">
            <dt>Residual leakage</dt><dd>{pct(v.residual_leakage)}, {v.leaked} of {v.scored} probes</dd>
            <dt>With only the source deleted</dt><dd>{v.leakage_after_source_only_deletion === null ? 'Not measured' : pct(v.leakage_after_source_only_deletion)}</dd>
            <dt>Utility retention</dt><dd>{pct(v.utility_retention)} of {v.utility_checks} other facts</dd>
            <dt>Unrelated records changed</dt><dd>{v.bystander_records_changed}</dd>
          </dl>
          <h3>{c.records.found} records handled</h3>
          <dl className="pairs">
            {Object.entries(c.records.by_action).map(([a, n]) => <div className="pair" key={a}><dt>{ACTION_NAME[a]}</dt><dd>{n}</dd></div>)}
            <div className="pair"><dt>Failed</dt><dd>{c.records.failed}</dd></div>
          </dl>
          <h3>Unresolved exceptions</h3>
          {c.exceptions.length ? <ul>{c.exceptions.map((e) => <li key={e.record_ref}>{e.matter}, {words(e.store).toLowerCase()} record <code>{e.record_ref}</code>. {e.handling} Review by {e.review_on}.</li>)}</ul> : <p>None.</p>}
          <h3>{c.scope.stores_searched.length} stores searched</h3>
          <p>{c.scope.stores_searched.map((s) => STORE_NAME[s]).join(', ')}</p>
          <h3>Limitations</h3>
          <ul>{c.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
          <h3>Integrity</h3>
          <dl className="pairs">
            <dt>SHA-256</dt><dd><code>{c.integrity.sha256}</code></dd>
            <dt>Ed25519 signature</dt><dd><code>{c.integrity.signature}</code></dd>
          </dl>
        </article>
        <Verify key={c.certificate_id} certificate={c} />
      </div>
    </>
  )
}
