import { HelpButton } from './Help'
import { AgentMemoryOverview } from './AgentMemoryOverview'
import { useEffect, useState } from 'react'
import { ClipboardCheck, FlaskConical, Download, Database } from 'lucide-react'
import { readableError } from './serviceModel'
import { labApi } from './LabModel'
import { Exports, Stat } from './LabCharts'

interface RoutingCase {id:string; text:string; expected:string; predicted:string; correct:boolean; matched_terms:string[]; concepts:string[]; prototype:string|null; reason:string; legacy:string; margin:number}
interface RetrievalCase {id:string; question:string; service:string|null; expected:string[]; retrieved:string[]; rank:number|null; hit:boolean; canonical:boolean}
interface PlanCase {id:string;title:string;expected_valid:boolean;observed_valid:boolean;correct:boolean;issues:string[];alternatives:number;verified_alternatives:number}
interface Evaluation {
  version:string;description:string
  routing:{method:string;prototype_count:number;legacy_accuracy:number;original_count:number;original_accuracy:number;original_legacy_accuracy:number;labels:{id:string;name:string}[];matrix:number[][];scores:{label:string;support:number;predicted:number;precision:number;recall:number;f1:number}[];cases:RoutingCase[];
    accuracy:number;macro_precision:number;macro_recall:number;macro_f1:number;micro_f1:number;coverage:number;answered_accuracy:number;unmatched_recall:number}
  retrieval:{cases:RetrievalCase[];hit_at_1:number;hit_at_3:number;mrr:number;abstention_accuracy:number;answerable:number;unanswerable:number}
  planning:{cases:PlanCase[];accuracy:number;alternatives:number;verified_alternatives:number}
}
interface Inventory {services:number;documents:number;passages:number;courses:number;demo_cases:number;prototypes:number;routing:number;retrieval:number;plans:number;version:string}
const pct=(n:number)=>`${(100*n).toFixed(1)}%`
export function AgentEvaluation() {
  const [result,setResult]=useState<Evaluation|null>(null)
  const [inventory,setInventory]=useState<Inventory|null>(null)
  const [inventoryError,setInventoryError]=useState('')
  useEffect(()=>{labApi<Inventory>('/datasets').then(setInventory).catch(e=>setInventoryError(readableError(e)))},[])
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [filter,setFilter]=useState<'errors'|'all'>('errors')
  const [label,setLabel]=useState('all')
  const [section,setSection]=useState<'routing'|'retrieval'|'planning'>('routing')
  async function run(){
    setBusy(true);setError('')
    try{setResult(await labApi<Evaluation>('/agents'))}catch(e){setError(readableError(e))}finally{setBusy(false)}
  }
  const name=(id:string)=>result?.routing.labels.find(l=>l.id===id)?.name??id
  return <section className="panel service-card lab-full agent-evaluation">
    <div className="service-card-heading"><ClipboardCheck size={22}/><div><h2>Campus agent benchmark <HelpButton topic="benchmark"/></h2><p>Diagnostic evaluation against hand-labeled fictional cases; no external API calls</p></div></div>
    <AgentMemoryOverview/>
    {inventory&&<details className="agent-details dataset-inventory" open><summary><Database size={15}/> Local data inventory and downloads <HelpButton topic="inventory"/></summary>
      <div className="lab-stat-grid">{([['Services',inventory.services],['Documents',inventory.documents],['Policy passages',inventory.passages],['Courses',inventory.courses],['Demo cases',inventory.demo_cases],['Routing exemplars',inventory.prototypes],['Routing diagnostics',inventory.routing],['Retrieval diagnostics',inventory.retrieval],['Planning diagnostics',inventory.plans]] as [string,number][]).map(([label,value])=><Stat key={label} label={label} value={value}/>)}</div>
      <div className="service-inline">{[['evaluation_cases','Evaluation fixtures'],['routing_examples','Routing exemplars'],['services','Policy catalog'],['semester_catalog','Course catalog']].map(([id,label])=><a className="button button--secondary" key={id} href={'/api/lab/datasets/'+id} download><Download size={14}/> {label}</a>)}</div>
      <p className="service-hint">All data is fictional. Prototype text and diagnostic prompts are separate. Demo records are created only through Staff desk.</p>
    </details>}
    {inventoryError&&<p className="service-error">{inventoryError}</p>}
    <div className="lab-inline-head"><p className="service-hint">Evaluate the same offline routing, policy retrieval and timetable validation functions used by the co-pilots.</p><button className="button button--primary" disabled={busy} onClick={()=>void run()}><FlaskConical size={16}/>{busy?'Evaluating cases…':'Run agent benchmark'}</button></div>
    {error&&<p role="alert" className="service-error">{error}</p>}
    {result&&<>
      <div className="lab-stat-grid"><Stat label="Routing accuracy" value={pct(result.routing.accuracy)} description={result.routing.cases.length+' labeled requests'}/><Stat label="Macro F1" value={pct(result.routing.macro_f1)} description="Equal weight per class"/><Stat label="RAG hit@3" value={pct(result.retrieval.hit_at_3)} description={result.retrieval.answerable+' answerable queries'}/><Stat label="Plan validation accuracy" value={pct(result.planning.accuracy)} description={result.planning.cases.length+' labeled plans'}/></div>
      <div className="current-tool benchmark-tool"><label>Benchmark view<select aria-label="Benchmark view" value={section} onChange={e=>setSection(e.target.value as typeof section)}><option value="routing">Request routing</option><option value="retrieval">Policy retrieval</option><option value="planning">Semester planning</option></select></label><HelpButton topic={section==='routing'?'routingEval':section==='retrieval'?'retrievalEval':'plannerEval'}/></div>
      {section==='routing'&&<>
        <div className="lab-stat-grid"><Stat label="Macro precision" value={pct(result.routing.macro_precision)}/><Stat label="Macro recall" value={pct(result.routing.macro_recall)}/><Stat label="Coverage" value={pct(result.routing.coverage)}/><Stat label="Accuracy when answered" value={pct(result.routing.answered_accuracy)}/></div>
        <div className="lab-block"><h3>Routing method comparison <HelpButton topic="routingEval"/></h3><div className="router-comparisons">
      {[{label:'Original 80 prompts',baseline:result.routing.original_legacy_accuracy,hybrid:result.routing.original_accuracy},{label:'Expanded diagnostic set',baseline:result.routing.legacy_accuracy,hybrid:result.routing.accuracy}].map(group=><article key={group.label}><h4>{group.label}</h4>{[['Catalog phrases',group.baseline],['Hybrid classifier',group.hybrid]].map(([label,value])=><div className="lab-bar" key={label}><span>{label}</span><div><i style={{width:pct(Number(value))}}/></div><strong>{pct(Number(value))}</strong></div>)}</article>)}
      </div><p className="service-hint">Matched prompts; baseline is the previous phrase matcher on the current catalog. The original set informed development, so neither set is an independent field validation.</p></div>
      <div className="lab-block"><h3>Confusion matrix <HelpButton topic="confusion"/></h3><p className="service-hint">Rows = expected service; columns = predicted service. Green diagonal cells are correct. Amber cells indicate misrouting or abstention errors. Scroll within the matrix to inspect all {result.routing.labels.length} classes.</p>
        <div className="lab-matrix-wrap" tabIndex={0} aria-label="Routing confusion matrix"><table className="lab-matrix"><thead><tr><th scope="col">Actual ↓ / Predicted →</th>{result.routing.labels.map(l=><th key={l.id} scope="col" title={l.name}>{l.id.replaceAll('_',' ')}</th>)}</tr></thead><tbody>
          {result.routing.matrix.map((row,i)=><tr key={i}><th scope="row">{result.routing.labels[i].name}</th>{row.map((value,j)=><td key={j} className={value?(i===j?'matrix-correct':'matrix-error'):''} title={`${result.routing.labels[i].name} → ${result.routing.labels[j].name}: ${value}`}>{value}</td>)}</tr>)}
        </tbody></table></div></div>
        <details className="agent-details"><summary>Per-class precision, recall and F1 <HelpButton topic="perClass"/></summary><div className="lab-table-wrap" tabIndex={0}><table className="lab-table"><thead><tr><th>Service</th><th>Support</th><th>Predictions</th><th>Precision</th><th>Recall</th><th>F1</th></tr></thead><tbody>{result.routing.scores.map(row=><tr key={row.label}><th>{name(row.label)}</th><td>{row.support}</td><td>{row.predicted}</td><td>{pct(row.precision)}</td><td>{pct(row.recall)}</td><td>{pct(row.f1)}</td></tr>)}</tbody></table></div></details>
        <div className="lab-inline-head"><h3>Case-level error analysis <HelpButton topic="errors"/></h3><div className="service-inline">
          <label>Show<select value={filter} onChange={e=>setFilter(e.target.value as typeof filter)}><option value="errors">Errors only</option><option value="all">All cases</option></select></label>
          <label>Expected service<select value={label} onChange={e=>setLabel(e.target.value)}><option value="all">All services</option>{result.routing.labels.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}</select></label>
        </div></div>
        <div className="lab-case-list">{result.routing.cases.filter(c=>(filter==='all'||!c.correct)&&(label==='all'||c.expected===label)).map(c=><article key={c.id}><p className="case-ref">{c.id} · <span className={c.correct?'lab-positive':'lab-negative'}>{c.correct?'Correct':'Mismatch'}</span></p><h4>{c.text}</h4><p>Expected: {name(c.expected)} · Predicted: {name(c.predicted)}</p><small>Phrase matches: {c.matched_terms.join(', ')||'None'} · Concepts: {c.concepts.join(', ')||'None'}</small><small>{c.reason} · margin {c.margin}</small>{c.prototype&&<small>Nearest exemplar: {c.prototype}</small>}</article>)}
        {!result.routing.cases.some(c=>(filter==='all'||!c.correct)&&(label==='all'||c.expected===label))&&<p className="empty">No cases match these filters.</p>}</div>
        <p className="service-hint">Macro scores average all {result.routing.labels.length} classes, assigning zero when a denominator is zero. Coverage is the fraction assigned a service instead of asking for clarification. Abstentions on in-domain prompts count as routing errors; ambiguous/out-of-scope prompts are labeled unmatched.</p>
      </>}
      {section==='retrieval'&&<>
        <div className="lab-stat-grid"><Stat label="Hit@1" value={pct(result.retrieval.hit_at_1)}/><Stat label="Hit@3" value={pct(result.retrieval.hit_at_3)}/><Stat label="Mean reciprocal rank" value={result.retrieval.mrr.toFixed(3)}/><Stat label="Unanswerable abstention" value={pct(result.retrieval.abstention_accuracy)}/></div>
        <p className="service-hint">Scoped lexical retrieval is tested against acceptable passage IDs. Hit metrics exclude the {result.retrieval.unanswerable} unanswerable queries. Those are evaluated separately for abstention.</p>
        <div className="lab-case-list">{result.retrieval.cases.map(c=><article key={c.id}><p className="case-ref">{c.id} · <span className={c.hit?'lab-positive':'lab-negative'}>{c.hit?'Pass':'Miss'}</span></p><h4>{c.question}</h4><p>Expected: {c.expected.join(' / ')||'No evidence'}</p><small>Retrieved: {c.retrieved.join(', ')||'No evidence'}{c.rank? ` · Rank ${c.rank}`:''}</small></article>)}</div>
      </>}
      {section==='planning'&&<>
        <div className="lab-stat-grid"><Stat label="Validation accuracy" value={pct(result.planning.accuracy)}/><Stat label="Alternatives generated" value={result.planning.alternatives}/><Stat label="Verified alternatives" value={result.planning.verified_alternatives}/></div>
        <p className="service-hint">Each candidate is independently revalidated against the same completed-course history. This checks constraint safety, not timetable optimality.</p>
        <div className="lab-case-list">{result.planning.cases.map(c=><article key={c.id}><p className="case-ref">{c.id} · <span className={c.correct?'lab-positive':'lab-negative'}>{c.correct?'Pass':'Mismatch'}</span></p><h4>{c.title}</h4><p>Expected {c.expected_valid?'valid':'invalid'} · Observed {c.observed_valid?'valid':'invalid'} · {c.verified_alternatives}/{c.alternatives} alternatives verified</p><small>{c.issues.join(' ')||'No issues'}</small></article>)}</div>
      </>}
      <Exports name="campusflow-agent-benchmark" data={result} rows={section==='routing'?result.routing.cases.map(r=>({...r})):section==='retrieval'?result.retrieval.cases.map(r=>({...r})):result.planning.cases.map(r=>({...r}))}/>
      <p className="service-hint">{result.description} Fixture version: {result.version}. Results characterize these test cases only, not production accuracy or LLM performance.</p>
    </>}
  </section>
}
