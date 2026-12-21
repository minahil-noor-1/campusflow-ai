import { HelpButton } from './Help'
import { useEffect, useState } from 'react'
import { Activity, ArrowRight, CheckCircle2, Download, RefreshCw, Workflow } from 'lucide-react'
import { serviceApi, readableError, STATUS, type Catalog } from './serviceModel'
import { downloadData } from './LabModel'
import { ErrorNote } from './Requests'

type Desk={id:string;name:string;review:number;waiting:number;overdue:number;completed_reviews:number;requests_for_info:number;review_samples:number;reply_samples:number;median_review_hours:number|null;median_reply_hours:number|null}
type Process={scope:string;cases:number;events:number;states:Record<string,number>;conforming:number;nonconforming:number;rework_cases:number;resolved_total:number;resolved_on_time:number;median_resolution_hours:number|null;desks:Desk[];flows:{from:string;to:string;count:number}[];variants:{service:string;approvals:string[];status:keyof typeof STATUS;count:number}[];violations:{reason:string;count:number}[];note:string;transport:string}
const duration=(v:number|null)=>v===null?'—':v<1?Math.round(v*60)+' min':v.toFixed(1)+' h'

export function ProcessInsights({catalog,refresh,onDesk}:{catalog:Catalog;refresh:number;onDesk:(desk:string,scope:string)=>void}){
  const [open,setOpen]=useState(false)
  const [scope,setScope]=useState('demo')
  const [result,setResult]=useState<Process|null>(null)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [tick,setTick]=useState(0)
  const [all,setAll]=useState(false)
  useEffect(()=>{
    if(!open)return
    const controller=new AbortController()
    setBusy(true);setError('');setResult(null)
    serviceApi<Process>('/staff/process?scope='+scope,{signal:controller.signal}).then(r=>{if(!controller.signal.aborted)setResult(r)}).catch(e=>{if(!controller.signal.aborted)setError(readableError(e))}).finally(()=>{if(!controller.signal.aborted)setBusy(false)})
    return()=>controller.abort()
  },[open,scope,refresh,tick])
  return <section className="panel service-card process-intelligence">
    <div className="service-card-heading"><Workflow size={22}/><div><h2>Workflow intelligence <HelpButton topic="workflow"/></h2><p>Mine actual case-event logs to find handoffs, review delays and conformance exceptions.</p></div>
      <button className="button button--secondary card-action" onClick={()=>setOpen(v=>!v)} aria-expanded={open}>{open?'Hide report':'Explore workflows'} <ArrowRight size={15}/></button>
    </div>
    {open&&<>
      <div className="service-inline intelligence-controls"><label className="service-field">Analyze records<select value={scope} onChange={e=>setScope(e.target.value)}><option value="demo">Demo records</option><option value="live">Submitted records</option></select></label>
      <button className="button button--secondary" disabled={busy} onClick={()=>setTick(t=>t+1)}><RefreshCw size={15}/> Refresh</button>
      <button className="button button--secondary" disabled={!result} onClick={()=>downloadData('campusflow-process-'+scope+'.json',result)}><Download size={15}/> Export report</button></div>
      <ErrorNote error={error}/>
      {busy&&<p role="status" className="service-hint">Replaying event log through the process-mining tool…</p>}
      {result&&<div className="intelligence-report">
        <div className="policy-result-meta"><span>{result.transport}</span><span>Read-only event replay · {result.events} events</span></div>
        <div className="intel-kpis">
          <div><small>Cases analyzed</small><strong>{result.cases}</strong></div>
          <div><small>Conforming traces</small><strong>{result.conforming}/{result.cases}</strong></div>
          <div><small>Needed more information</small><strong>{result.rework_cases}</strong></div>
          <div><small>Median resolution</small><strong>{duration(result.median_resolution_hours)}</strong></div>
        </div>
        {result.cases===0?<p className="service-notice">No records in this scope yet. Load demo cases or submit a campus request.</p>:<>
          <div className="intel-section"><h3><Activity size={17}/> Desk workload and elapsed review time <HelpButton topic="workload"/></h3><p className="service-hint">Choose a desk to inspect its queue. Bar length shows current active cases; amber indicates overdue.</p>
          <div className="desk-load-list">{result.desks.map(d=>{const active=d.review+d.waiting;const max=Math.max(1,...result.desks.map(x=>x.review+x.waiting));return <button type="button" key={d.id} className="desk-load-row" onClick={()=>onDesk(d.id,scope)}>
            <span><strong>{d.name}</strong><small>{d.review} review · {d.waiting} waiting</small></span>
            <div className="desk-load-track"><i style={{width:(100*(active-d.overdue)/max)+'%'}}/><b style={{width:(100*d.overdue/max)+'%'}}/></div>
            <span><strong>{d.overdue} overdue</strong><small>{duration(d.median_review_hours)} · {d.review_samples} decisions</small></span>
            <ArrowRight size={15}/></button>})}</div></div>
          <div className="intel-detail-grid"><section className="intel-section"><h3><Workflow size={17}/> Observed handoffs <HelpButton topic="handoffs"/></h3>
            {result.flows.length?result.flows.slice(0,12).map(f=><div className="flow-row" key={f.from+f.to}><span>{catalog.desks[f.from]}</span><ArrowRight size={13}/><span>{catalog.desks[f.to]}</span><b>{f.count}</b></div>):<p className="service-hint">No approval handoffs yet.</p>}</section>
          <section className="intel-section"><h3><CheckCircle2 size={17}/> Conformance checks <HelpButton topic="conformance"/></h3>
            {result.nonconforming===0?<div className="service-notice">All observed traces match the expected lifecycle.</div>:result.violations.map(v=><p key={v.reason} className="service-notice">{v.reason}: {v.count}</p>)}
            <p>{result.resolved_on_time} of {result.resolved_total} resolved cases met the policy target.</p><p className="service-hint">{result.note}</p>
          </section></div>
          <details className="intel-section"><summary>Observed approval-path variants ({result.variants.length}) <HelpButton topic="variants"/></summary>
            {(all?result.variants:result.variants.slice(0,12)).map((v,i)=><div className="variant-row" key={i}><div><strong>{catalog.services.find(s=>s.id===v.service)?.name}</strong><small>{v.approvals.map(d=>catalog.desks[d]).join(' → ')||'No approval yet'} · {STATUS[v.status]}</small></div><b>{v.count}</b></div>)}
            {result.variants.length>12&&<button className="button button--secondary" onClick={()=>setAll(!all)}>{all?'Show fewer':'Show all variants'}</button>}
          </details>
        </>}
      </div>}
    </>}
  </section>
}
