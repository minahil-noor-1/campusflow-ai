import { HelpButton } from './Help'
import { useState } from 'react'
import { Braces, Download, GitBranch, ShieldCheck } from 'lucide-react'
import { readableError, serviceApi, type Catalog } from './serviceModel'
import { Exports, Stat } from './LabCharts'
interface Fact {subject:string;predicate:string;object:string;rule:string;premises:string[][]}
interface Inference {subject:string;asserted:number;inferred:number;total:number;facts:Fact[];rules:Record<string,number>;issues:string[];consistent:boolean;query:string;transport:string}
export function ReasoningInspector({catalog}:{catalog:Catalog}) {
  const [kind,setKind]=useState<'course'|'service'|'desk'>('course')
  const [ident,setIdent]=useState('CS311')
  const [result,setResult]=useState<Inference|null>(null)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const options=kind==='course'?catalog.semester.courses.map(c=>({id:c.code,name:c.code+' · '+c.name})):kind==='service'?catalog.services: Object.entries(catalog.desks).map(([id,name])=>({id,name}))
  async function run(){
    setBusy(true);setError('')
    try{setResult(await serviceApi<Inference>('/knowledge/reasoning',{body:{kind,ident}}))}
    catch(e){setError(readableError(e))}finally{setBusy(false)}
  }
  return <section className="panel service-card reason-workspace">
    <div className="service-card-heading"><GitBranch size={22}/><div><h2>Semantic reasoning <HelpButton topic="semantic"/></h2><p>Materialize declared OWL/RDFS rules, inspect inferred facts, and check catalog integrity.</p></div></div>
    <form className="reason-controls" onSubmit={e=>{e.preventDefault();void run()}}>
      <label className="service-field">Resource type<select value={kind} disabled={busy} onChange={e=>{
        const k=e.target.value as typeof kind;setKind(k);setIdent(k==='course'?'CS311':k==='service'?catalog.services[0].id:Object.keys(catalog.desks)[0]);setResult(null)
      }}><option value="course">Course</option><option value="service">Campus service</option><option value="desk">Review desk</option></select></label>
      <label className="service-field">Resource to infer<select value={ident} disabled={busy} onChange={e=>{setIdent(e.target.value);setResult(null)}}>{options.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
      <button className="button button--primary" disabled={busy}><GitBranch size={15}/>{busy?'Materializing…':'Run inference'}</button>
    </form>
    {error&&<p className="service-error" role="alert">{error}</p>}
    {result&&<>
      <div className="lab-stat-grid"><Stat label="Asserted triples" value={result.asserted.toLocaleString()}/><Stat label="Inferred triples" value={result.inferred.toLocaleString()}/><Stat label="Total triples" value={result.total.toLocaleString()}/><Stat label="Selected inferred facts" value={result.facts.length}/></div>
      <div className={'lab-verification'+(result.consistent?'':' lab-verification--warning')}><ShieldCheck size={18}/><div><strong>{result.consistent?'All defined consistency checks passed':result.issues.length+' inconsistencies found'}</strong><small>{result.consistent?'Disjoint classes, cyclic prerequisites, faculty catalog and ordered workflows.':result.issues.join('; ')} · {result.transport}</small></div></div>
      <div className="reason-grid">
        <article className="lab-block"><h3>Inferred rule contributions <HelpButton topic="rules"/></h3><div className="lab-bars">{Object.entries(result.rules).map(([rule,count])=><div className="reason-bar" key={rule}><span>{rule}</span><div><i style={{width:100*count/Math.max(1,result.inferred)+'%'}} /></div><strong>{count}</strong></div>)}</div><p className="service-hint">Distinct inferred triples assigned to their first successful rule.</p></article>
        <article className="lab-block"><h3>New facts for {result.subject} <HelpButton topic="inference"/></h3>
          <div className="reason-facts">{result.facts.map((fact,i)=><details className="agent-details" key={i}><summary>{fact.predicate} → {fact.object}</summary><div className="reason-proof"><span>{fact.rule}</span>{fact.premises.map((p,j)=><code key={j}>{p.join(' · ')}</code>)}</div></details>)}{!result.facts.length&&<p className="empty">No new facts for this resource.</p>}</div>
        </article>
      </div>
      <details className="kg-query-code"><summary><Braces size={15}/> Query on the materialized graph <HelpButton topic="sparql"/></summary><pre>{result.query}</pre></details>
      <div className="service-inline"><a className="button button--secondary" download href="/api/services/knowledge/inferred.ttl"><Download size={15}/> Export materialized ontology</a><Exports name="campusflow-inferences" data={result}/></div>
    </>}
    <p className="service-hint">Bounded rule materializer: subclass, subproperty, inverse, transitivity and two-link property chains. Not a complete OWL DL reasoner.</p>
  </section>
}
