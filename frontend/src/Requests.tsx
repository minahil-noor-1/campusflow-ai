import { HelpButton } from './Help'
import { AgentAssistant } from './AgentAssistant'
import { useEffect, useState, type FormEvent } from 'react'
import { ArrowRight, BadgeCheck, ClipboardList, FileText, RefreshCw, Route, Send, WandSparkles } from 'lucide-react'
import {
  EVENTS, STATUS, readableError, serviceApi, timeOf,
  type CampusCase, type Catalog, type CreatedCase, type PlanReport, type Receipt,
} from './serviceModel'

export function ErrorNote({ error }: { error: string }) {
  return error ? <div className="service-error" role="alert">{error}</div> : null
}

export function StudentFields({ name, reference, setName, setReference }: {
  name: string; reference: string; setName: (value: string) => void; setReference: (value: string) => void
}) {
  return <div className="service-form-grid">
    <label>Student name or alias<input autoComplete="off" value={name} minLength={2} maxLength={80} required onChange={e => setName(e.target.value)} /></label>
    <label><span>Student reference <HelpButton topic="identity"/></span><input autoComplete="off" value={reference} minLength={3} maxLength={40} required onChange={e => setReference(e.target.value)} /></label>
  </div>
}

export function PlanSummary({ report }: { report: PlanReport }) {
  if (!report.classes.length) return null
  return <ul className="class-list">
    {report.classes.map(item => <li key={item.code}>
      <div><strong>{item.code} · {item.name}</strong><small>Section {item.section.id} · {item.credits} credits</small></div>
      <span>{item.section.day} {timeOf(item.section.start)}–{timeOf(item.section.end)}</span>
    </li>)}
  </ul>
}

export function CaseProgress({ item, catalog }: { item: CampusCase; catalog: Catalog }) {
  const name = catalog.services.find(service => service.id === item.service)?.name ?? item.service
  return <>
    <div className="case-heading">
      <div><p className="case-ref">{item.id}</p><h2>{name} <HelpButton topic="caseDetails"/></h2></div>
      <span className={`case-status case-status--${item.status}`}>{STATUS[item.status]}</span>
    </div>
    <ol className="case-route" aria-label="Case route">
      {item.route.map((desk, index) => <li key={desk} className={index < item.step ? 'route-cleared' : index === item.step ? 'route-active' : ''}>
        <span className="case-route-dot">{index < item.step ? <BadgeCheck size={17} /> : index + 1}</span>
        <span>{catalog.desks[desk]}</span>
        {index < item.route.length - 1 && <ArrowRight size={14} className="route-arrow" />}
      </li>)}
    </ol>
    <details className="case-details"><summary>Submitted details <HelpButton topic="caseDetails"/></summary>
      <p><strong>{item.student_name}</strong> · {item.student_ref}</p>
      <p>{item.details}</p>
      {item.plan && <PlanSummary report={item.plan.report} />}
    </details>
  </>
}

export function CaseTimeline({ item, catalog }: { item: CampusCase; catalog: Catalog }) {
  return <section className="case-history">
    <h3>Case activity <HelpButton topic="caseActivity"/></h3>
    <ol>
      {[...item.events].reverse().map(event => <li key={event.seq}>
        <div className="history-dot" />
        <div><strong>{EVENTS[event.kind] ?? event.kind}</strong>
          <small>{event.desk ? catalog.desks[event.desk] : 'CampusFlow'} · {new Date(event.at).toLocaleString()}</small>
          <p>{event.note}</p>
        </div>
      </li>)}
    </ol>
  </section>
}

function NewRequest({ catalog, onCreated }: { catalog: Catalog; onCreated: (created: CreatedCase) => void }) {
  const [name, setName] = useState('')
  const [reference, setReference] = useState('')
  const [service, setService] = useState('')
  const [details, setDetails] = useState('')
  const [hint, setHint] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState<'submit' | 'suggest' | ''>('')
  const choices = catalog.services.filter(item => item.id !== 'semester_plan')
  const groups = [...new Set(choices.map(item => item.category))]
  const selected = choices.find(item => item.id === service)

  async function suggest() {
    setBusy('suggest')
    setError('')
    setHint('')
    try {
      const result = await serviceApi<{ service: string | null; message: string; transport: string }>('/intake', { body: { text: details.trim().slice(0, 500) } })
      if (result.service && result.service !== 'semester_plan') setService(result.service)
      setHint(result.service === 'semester_plan' ? 'Open Semester planner to build and submit your course plan.' : `${result.message} · ${result.transport}`)
    } catch (reason) { setError(readableError(reason)) }
    finally { setBusy('') }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError('')
    setBusy('submit')
    try {
      const created = await serviceApi<CreatedCase>('/cases', {
        body: { student_name: name, student_ref: reference, service, details },
      })
      onCreated(created)
    } catch (reason) { setError(readableError(reason)) }
    finally { setBusy('') }
  }

  return <section className="panel service-card">
    <div className="service-card-heading"><FileText size={20} /><div><h2>New student request <HelpButton topic="requests"/></h2><p>Submit one case and follow its review.</p></div></div>
    <form className="service-form" onSubmit={submit}>
      <StudentFields name={name} reference={reference} setName={setName} setReference={setReference} />
      <label>Problem or request<textarea required minLength={8} maxLength={1200} rows={4} value={details} onChange={e => { setDetails(e.target.value); setHint('') }} /></label>
      <div className="service-inline">
        <button type="button" className="button button--secondary" disabled={!!busy || details.trim().length < 4} onClick={() => void suggest()}>
          <WandSparkles size={15} /> {busy === 'suggest' ? 'Finding a service…' : 'Suggest service'}
        </button>
        {hint && <span className="service-hint" role="status">{hint}</span>}
      </div>
      <AgentAssistant role="intake" path="/intake" catalog={catalog}
        body={{ problem: details.trim(), service: service || null }} disabled={!!busy || details.trim().length < 4}
        onService={id => { setService(id); setHint('Confirm the selected service before submitting.') }} />
      <label>Service<select required value={service} onChange={e => setService(e.target.value)}><option value="">Choose service</option>
        {groups.map(group => <optgroup label={group} key={group}>
          {choices.filter(item => item.category === group).map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </optgroup>)}
      </select></label>
      {selected && <div className="service-notice intake-brief">
        <p><Route size={15} /> {selected.route.map(desk => catalog.desks[desk]).join(' → ')}</p>
        <p><strong>Include in your request <HelpButton topic="checklist"/></strong></p>
        <ul>{selected.checklist.map(line => <li key={line}>{line}</li>)}</ul>
        <small>Review target · {selected.target_hours} calendar hours</small>
      </div>}
      <ErrorNote error={error} />
      <button className="button button--primary" disabled={!!busy}><Send size={16} /> {busy === 'submit' ? 'Submitting…' : 'Submit request'}</button>
    </form>
  </section>
}

function TrackedCase({ catalog, receipt }: { catalog: Catalog; receipt: Receipt }) {
  const [item, setItem] = useState<CampusCase | null>(null)
  const [error, setError] = useState('')
  const [reply, setReply] = useState('')
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const { id, key } = receipt

  async function refresh(signal?: AbortSignal) {
    setBusy(true)
    setError('')
    try {
      setItem(await serviceApi<CampusCase>(`/cases/${encodeURIComponent(id)}`, { receipt: key, signal }))
    } catch (reason) {
      if (!signal?.aborted) setError(readableError(reason))
    } finally { if (!signal?.aborted) setBusy(false) }
  }

  useEffect(() => {
    const controller = new AbortController()
    void refresh(controller.signal)
    return () => controller.abort()
  }, [id, key])

  useEffect(() => {
    if (!item || busy || error || item.status === 'resolved' || item.status === 'declined') return
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const next = await serviceApi<CampusCase>(`/cases/${encodeURIComponent(id)}`, { receipt: key, signal: controller.signal })
        setItem(current => !current || next.version >= current.version ? next : current)
      } catch (reason) {
        if (!controller.signal.aborted) setError(readableError(reason))
      }
    }, 6000)
    return () => { window.clearTimeout(timer); controller.abort() }
  }, [item, busy, error, id, key])

  async function sendReply(event: FormEvent) {
    event.preventDefault()
    if (!item) return
    setBusy(true)
    setError('')
    try {
      setItem(await serviceApi<CampusCase>(`/cases/${item.id}/reply`, {
        receipt: key, body: { note: reply, version: item.version },
      }))
      setReply('')
    } catch (reason) { setError(readableError(reason)) }
    finally { setBusy(false) }
  }

  return <section className="panel service-card track-card">
    <div className="service-card-heading"><ClipboardList size={20} /><div><h2>Track case <HelpButton topic="tracking"/></h2><p>Review your routing history and staff replies.</p></div>
      <button className="icon-button card-action" aria-label="Refresh case" title="Refresh case" disabled={busy} onClick={() => void refresh()}><RefreshCw size={16} /></button>
    </div>
    <ErrorNote error={error} />
    {!item && !error && <p className="empty">Loading case…</p>}
    {item && <>
      <CaseProgress item={item} catalog={catalog} />
      {item.status === 'waiting' && <form onSubmit={sendReply} className="service-form reply-form">
        <label>Your reply<textarea required rows={3} minLength={3} maxLength={1200} value={reply} onChange={e => setReply(e.target.value)} /></label>
        <button className="button button--primary" disabled={busy}><Send size={15} /> Send reply</button>
      </form>}
      <details className="case-details receipt-details"><summary>Tracking receipt <HelpButton topic="receipt"/></summary>
        <p>Save this receipt key with the case ID to reopen it on another browser connected to this server.</p>
        <code>{key}</code>
        <button className="button button--secondary" onClick={() => void navigator.clipboard.writeText(key).then(() => setCopied(true)).catch(() => setCopied(false))}>
          {copied ? 'Copied' : 'Copy receipt key'}
        </button>
      </details>
      <CaseTimeline item={item} catalog={catalog} />
    </>}
  </section>
}

export function Requests({
  catalog, receipts, active, select, onCreated,
}: {
  catalog: Catalog; receipts: Receipt[]; active: Receipt | null;
  select: (receipt: Receipt | null) => void; onCreated: (created: CreatedCase) => void
}) {
  const [lookupId, setLookupId] = useState('')
  const [lookupKey, setLookupKey] = useState('')
  return <div className="service-columns request-columns">
    {active ? <TrackedCase key={active.id + active.key} catalog={catalog} receipt={active} /> : <NewRequest catalog={catalog} onCreated={onCreated} />}
    <aside className="panel service-card receipt-panel">
      <div className="service-card-heading"><Route size={19} /><div><h2>My cases <HelpButton topic="myCases"/></h2><p>Receipts saved in this browser.</p></div></div>
      {receipts.length ? <ul className="receipt-list">
        {receipts.map(receipt => <li key={receipt.id}>
          <button aria-pressed={active?.id === receipt.id} onClick={() => select(receipt)}>
            <div><strong>{catalog.services.find(service => service.id === receipt.service)?.name ?? 'Campus request'}</strong><small>{receipt.id}</small></div><ArrowRight size={16} />
          </button>
        </li>)}
      </ul> : <p className="empty">No saved cases. Submit a request or open one with a receipt.</p>}
      {active && <button className="button button--secondary" onClick={() => select(null)}><FileText size={15} /> Start new request</button>}
      <form className="service-form lookup-form" onSubmit={event => {
        event.preventDefault()
        select({ id: lookupId.trim().toUpperCase(), key: lookupKey.trim(), service: '' })
      }}>
        <h3>Open with a receipt <HelpButton topic="receipt"/></h3>
        <label>Case ID<input required maxLength={20} value={lookupId} onChange={e => setLookupId(e.target.value)} /></label>
        <label>Receipt key<input required type="password" value={lookupKey} maxLength={80} onChange={e => setLookupKey(e.target.value)} /></label>
        <button className="button button--secondary">Open case <ArrowRight size={15} /></button>
      </form>
    </aside>
  </div>
}
