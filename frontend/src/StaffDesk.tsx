import { HelpButton } from './Help'
import { ProcessInsights } from './ProcessInsights'
import { AgentAssistant } from './AgentAssistant'
import { useEffect, useState, type FormEvent } from 'react'
import { ArrowRight, Database, RefreshCw, Send, UsersRound } from 'lucide-react'
import { CaseProgress, CaseTimeline, ErrorNote } from './Requests'
import { STATUS, readableError, serviceApi, type CampusCase, type Catalog } from './serviceModel'

interface QueueResult {
  cases: CampusCase[]
  summary: Record<'review' | 'waiting' | 'resolved' | 'declined' | 'overdue', number>
  total: number
  page: number
  pages: number
  limit: number
}

export function StaffDesk({ catalog,active=true }: { catalog: Catalog;active?:boolean }) {
  const [desk, setDesk] = useState('finance')
  const [queue, setQueue] = useState<CampusCase[]>([])
  const [selected, setSelected] = useState('')
  const [status, setStatus] = useState('active')
  const [scope, setScope] = useState('all')
  const [query, setQuery] = useState('')
  const [summary, setSummary] = useState<QueueResult['summary'] | null>(null)
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [pages, setPages] = useState(1)
  const [action, setAction] = useState('approve')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [processRefresh,setProcessRefresh]=useState(0)
  const [queueRefresh,setQueueRefresh]=useState(0)
  const item = queue.find(candidate => candidate.id === selected) ?? queue[0]
  const service = catalog.services.find(candidate => candidate.id === item?.service)

  function resetDraft() {
    setNote('')
    setAction('approve')
  }

  function useDraft() {
    if (!service) return
    const title = service.name.toLowerCase()
    if (action === 'request_info') setNote(`To continue the ${title} review, please confirm ${service.checklist.join(', ')}.`)
    else if (action === 'approve') setNote(`${catalog.desks[desk]} has completed its ${title} review. Check the case timeline for the next step.`)
    else setNote(`The ${title} request was declined. Contact ${catalog.desks[desk]} for the next available option.`)
  }

  async function load(signal?: AbortSignal, filters = { status, scope, search: query }) {
    setBusy(true)
    setError('')
    try {
      const params = new URLSearchParams({ desk, ...filters, page: String(page), limit: "30" })
      const result = await serviceApi<QueueResult>(`/staff/queue?${params}`, { signal })
      if (signal?.aborted) return false
      setQueue(result.cases)
      setSummary(result.summary)
      setTotal(result.total)
      setPages(result.pages)
      if (result.page !== page) setPage(result.page)
      return true
    } catch (reason) {
      if (!signal?.aborted) {
        setError(readableError(reason))
        setQueue([])
        setSummary(null)
        setTotal(0)
      }
      return false
    } finally { if (!signal?.aborted) setBusy(false) }
  }

  async function seedDemo() {
    setBusy(true)
    setError('')
    try {
      const result = await serviceApi<{ added: number; total: number }>('/staff/demo-data', { body: {} })
      setNotice(result.added ? `Loaded ${result.added} demo cases.` : `${result.total} demo cases are already loaded.`)
      resetDraft()
      setProcessRefresh(v=>v+1)
      if (scope === 'demo') await load()
      else { setPage(1); setScope('demo') }
    } catch (reason) { setError(readableError(reason)) }
    finally { setBusy(false) }
  }

  useEffect(() => {
    if(!active)return
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [active,desk, status, scope, query, page,queueRefresh])

  async function decide(event: FormEvent) {
    event.preventDefault()
    if (!item) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const updated = await serviceApi<CampusCase>(`/staff/cases/${item.id}/review`, {
        body: { desk, action, note, version: item.version },
      })
      setNote('')
      setAction('approve')
      setNotice(updated.desk && updated.desk !== desk ? `${updated.id} forwarded to ${catalog.desks[updated.desk]}.` :
        `${updated.id} · ${STATUS[updated.status]}.`)
      await load()
      setProcessRefresh(v=>v+1)
    } catch (reason) { setError(readableError(reason)) }
    finally { setBusy(false) }
  }

  return <>
    <ProcessInsights catalog={catalog} refresh={processRefresh} onDesk={(next,records)=>{setDesk(next);setScope(records);setStatus('active');setPage(1);setSelected('');setQueue([]);setQuery('');resetDraft();setQueueRefresh(n=>n+1)}}/>
    <div className="service-columns staff-columns">
    <aside className="panel service-card">
      <div className="service-card-heading"><UsersRound size={20} /><div><h2>Review queue <HelpButton topic="reviewQueue"/></h2><p>Search and review cases assigned to this desk.</p></div>
        <button className="icon-button card-action" aria-label="Refresh queue" disabled={busy} onClick={() => void load()}><RefreshCw size={16} /></button>
      </div>
      <div className="service-inline staff-capacity-action"><a className="button button--secondary" href="#operations">Plan counter capacity <ArrowRight size={16}/></a><HelpButton topic="counterPlanner"/></div>
      <label className="service-field">Review desk<select value={desk} disabled={busy} onChange={e => {
        setPage(1); setDesk(e.target.value); setQueue([]); setSelected(''); setNote(''); setNotice(''); setAction('approve')
      }}>
        {Object.entries(catalog.desks).map(([id, name]) => <option value={id} key={id}>{name}</option>)}
      </select></label>
      <div className="service-form-grid queue-filters">
        <label className="service-field">Status<select value={status} disabled={busy} onChange={e => { setPage(1); setStatus(e.target.value); resetDraft() }}>
          <option value="active">Active</option><option value="review">In review</option><option value="waiting">Waiting</option>
          <option value="overdue">Overdue</option><option value="resolved">Resolved</option><option value="declined">Declined</option><option value="all">All statuses</option>
        </select></label>
        <label className="service-field">Records<select value={scope} disabled={busy} onChange={e => { setPage(1); setScope(e.target.value); resetDraft() }}>
          <option value="all">All records</option><option value="live">Submitted cases</option><option value="demo">Demo cases</option>
        </select></label>
      </div>
      <label className="service-field">Search queue<input type="search" maxLength={100} value={query} onChange={e => { setPage(1); setQuery(e.target.value); resetDraft() }} /></label>
      {summary && <div className="queue-counts" aria-label="Desk totals">
        <span><strong>{summary.review}</strong> In review</span><span><strong>{summary.waiting}</strong> Waiting</span>
        <span><strong>{summary.overdue}</strong> Overdue</span><span><strong>{summary.resolved + summary.declined}</strong> Closed</span>
      </div>}
      {notice && <div className="service-notice" role="status">{notice}</div>}
      <ErrorNote error={error} />
      {total > 0 && <div className="queue-pagination"><small>{(page-1)*30+1}–{(page-1)*30+queue.length} of {total}</small><div><button className="button button--secondary" type="button" disabled={busy||page<=1} onClick={()=>{resetDraft();setSelected('');setPage(p=>p-1)}}>Previous</button><span>{page}/{pages}</span><button className="button button--secondary" type="button" disabled={busy||page>=pages} onClick={()=>{resetDraft();setSelected('');setPage(p=>p+1)}}>Next</button></div></div>}
      {queue.length ? <ul className="receipt-list staff-records">
        {queue.map(candidate => <li key={candidate.id}><button aria-pressed={item?.id === candidate.id} disabled={busy} onClick={() => {
          setSelected(candidate.id); setNote(''); setNotice(''); setAction('approve'); setError('')
        }}>
          <div><strong>{candidate.student_name}</strong><small>{catalog.services.find(service => service.id === candidate.service)?.name} · {candidate.id}</small><small>{STATUS[candidate.status]}{candidate.is_demo ? ' · Demo' : ''}{candidate.overdue ? ' · Overdue' : ''}</small></div>
          <ArrowRight size={16} />
        </button></li>)}
      </ul> : <p className="empty">{busy ? 'Loading desk…' : 'No cases match these filters.'}</p>}
      <div className="service-inline">
      <button className="button button--secondary" disabled={busy} onClick={() => void seedDemo()}><Database size={15} /> Load demo cases</button>
      </div>
    </aside>
    <section className="panel service-card">
      {item ? <>
        <CaseProgress item={item} catalog={catalog} />
        <p className="service-hint">{item.is_demo ? 'Demo case · ' : ''}{item.overdue ? 'Overdue · ' : ''}Review target {new Date(item.due_at).toLocaleString()}</p>
        {item.status === 'review' ? <form className="service-form review-form" onSubmit={decide}>
          <AgentAssistant key={item.id + ':' + item.version} role="staff" path={`/staff/${encodeURIComponent(item.id)}`}
            body={{ desk, version: item.version }} catalog={catalog} disabled={busy}
            onDraft={draft => { setAction('request_info'); setNote(draft) }} />
          <label><span>Review action <HelpButton topic="staffDecision"/></span><select value={action} onChange={e => setAction(e.target.value)}>
            <option value="approve">{desk === 'instructor' && item.step === item.route.length - 1 ? 'Reply and resolve' : 'Approve and advance'}</option>
            <option value="request_info">Request more information</option>
            <option value="decline">Decline request</option>
          </select></label>
          <label>Decision note<textarea rows={3} required minLength={3} maxLength={1200} value={note} onChange={e => setNote(e.target.value)} /></label>
          <div className="service-inline">
            <button type="button" className="button button--secondary" disabled={busy || !service} onClick={useDraft}>Use local draft</button>
            <button className="button button--primary" disabled={busy}><Send size={15} /> Apply decision</button>
          </div>
        </form> : item.status === 'waiting' && <p className="service-notice">This case returns to {catalog.desks[desk]} when the student replies.</p>}
        <CaseTimeline item={item} catalog={catalog} />
      </> : <div className="staff-empty"><UsersRound size={27} /><h2>No case selected <HelpButton topic="staffDecision"/></h2><p>Select a pending case from the review queue.</p></div>}
    </section>
  </div>
  </>
}
