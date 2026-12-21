import { HelpButton, ToolPanel } from './Help'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Activity, ArrowDownToLine, ArrowRight, BarChart3, Check, ChevronRight, ClipboardCheck, Database, FlaskConical, GraduationCap, Landmark, Library, MapPin, Plus, Radio, RotateCcw, SlidersHorizontal, Square, UsersRound, Upload, Workflow } from 'lucide-react'
import { STRATEGY_LABEL, type RunConfig, type Strategy } from './model'
import { DEFAULT_SCENARIO, INCIDENT_LABEL, type Scenario } from './LabModel'
import { Exports, LineChart, ScenarioFields } from './LabCharts'
import { ErrorNote } from './Requests'
import { readableError } from './serviceModel'

const OFFICES = [
  { id:'finance', name:'Finance', base:2, icon:Landmark },
  { id:'library', name:'Library', base:2, icon:Library },
  { id:'affairs', name:'Student Affairs', base:1, icon:UsersRound },
  { id:'registrar', name:'Registrar', base:2, icon:GraduationCap },
] as const
type Desk = typeof OFFICES[number]['id']
type Plan = Partial<Record<Desk,number>>
type Objective = 'deadline'|'equity'|'speed'
type DeskStats = {peak_queue:number; queued_minutes:number; open_counter_minutes:number; busy_counter_minutes:number; admitted:number; served:number; wait_sum:number; mean_wait:number|null; occupancy_pct:number|null}
type Group = {students:number; on_time:number; on_time_pct:number|null}
type AllocationRow = {id:string; plan:Plan; cost:number; runs:number; students:number; completion_pct:number; on_time_pct:number; worst_gate_pct:number; gate_gap_pp:number; restricted_minutes:number; mean_wait:number|null; groups:Record<string,Group>; desks:Record<Desk,DeskStats>; verified:boolean}
type AllocationReport = {scenario:RunConfig; objective:Objective; budget:number; eligible:Desk[]; selection_seeds:number[]; holdout_seeds:number[]; ranking:AllocationRow[]; winner:string|null; baseline:string; confirmation:{baseline:AllocationRow; selected?:AllocationRow}; confirmation_status:'equal_or_better'|'worse'|null; recommendation:RunConfig|null; policy_id:string|null; verification:{passed:number;total:number}; training_overlap:boolean; runs:Record<string,unknown>[]}
type Observation = {day_id:string; split:'fit'|'holdout'; preset:Scenario['preset']; students:number; incident:Scenario['incident']; deadline:number; capacity_delta:number; observed_wait:number; observed_visits:number; observed_completed:number; observed_on_time:number}
type Dataset = {source:string; dataset_id:string; days:Observation[]; fit_days:number; holdout_days:number; total_students:number; observed_visits:number}
type MetricName = 'wait'|'on_time'|'completion'
type DayMetric = {day_id:string; split:string; observed:Record<MetricName,number>; predicted:Record<MetricName,number|null>; error:Record<MetricName,number|null>; loss:number|null; verified:boolean; seeds:number[]; predicted_visits:number}
type ErrorMetric = {mae:number|null; rmse:number|null; bias:number|null; days:number}
type Fit = {loss:number|null; verified:boolean; metrics:Record<MetricName,ErrorMetric>; days:DayMetric[]}
type Parameters = {service_scale:number; pace_scale:number}
type FitCandidate = Fit & Parameters
type ValidationReport = {dataset:Dataset; repeats:number; seeds:Record<string,number[]>; grid:FitCandidate[]; selected:Parameters|null; holdout_baseline:Fit; holdout_fitted:Fit|null; total_runs:number; loss_definition:string}
type Progress = {done:number; total:number; label:string}
type StreamRecord<R,C> = {kind:'start'; total:number; label:string; candidates:number}|({kind:'progress'}&Progress)|{kind:'candidate';row:C}|{kind:'result';report:R}
const fmt = (n:number|null|undefined, digits=1) => n == null ? '—' : n.toFixed(digits)
const planName = (p:Plan) => OFFICES.filter(d=>p[d.id]).map(d=>d.name+' +'+p[d.id]).join(' · ')||'Existing allocation'
const percent = (n:number|null) => n==null?'—':fmt(n)+'%'

async function operationJSON<T>(path:string, body:object, signal?:AbortSignal):Promise<T>{
  const response=await fetch('/api/operations'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal})
  const data=await response.json()
  if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Check the input values and try again.')
  return data
}

async function streamOperation<R,C>(path:string,body:object,signal:AbortSignal,onRecord:(rec:StreamRecord<R,C>)=>void):Promise<R>{
  const response=await fetch('/api/operations'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal})
  if(!response.ok||!response.body){
    const data=await response.json().catch(()=>null)
    throw new Error(typeof data?.detail==='string'?data.detail:'Check the input values and try again.')
  }
  const reader=response.body.getReader()
  const decoder=new TextDecoder()
  let pending='',result:R|undefined
  const consume=(line:string)=>{
    if(!line.trim())return
    const event=JSON.parse(line) as StreamRecord<R,C>
    onRecord(event)
    if(event.kind==='result')result=event.report
  }
  try{
    while(true){
      const {value,done}=await reader.read()
      if(done)break
      pending+=decoder.decode(value,{stream:true})
      const lines=pending.split('\n')
      pending=lines.pop()||''
      lines.forEach(consume)
    }
    consume(pending+decoder.decode())
  }finally{
    await reader.cancel().catch(()=>{})
    reader.releaseLock()
  }
  if(!result)throw new Error('The run stopped before the final report. Run it again.')
  return result
}

function StageProgress({progress,cancel,last}: {progress:Progress;cancel:()=>void;last?:ReactNode}){
  const pct=100*progress.done/Math.max(1,progress.total)
  return <div className="ops-progress" aria-live="polite">
    <div className="ops-progress-top"><span><Activity size={17}/> {progress.label}</span><strong>{progress.done}/{progress.total}</strong></div>
    <progress value={progress.done} max={progress.total||1} aria-label="Completed simulation runs"/>
    <div className="ops-progress-top"><small>{Math.round(pct)}% · actual completed runs</small><button className="button button--secondary" type="button" onClick={cancel}><Square size={13}/> Stop</button></div>
    {last}
  </div>
}
function MetricBox({label,value,note}:{label:string;value:ReactNode;note?:ReactNode}){
  return <div className="ops-metric"><small>{label}</small><strong>{value}</strong>{note&&<span>{note}</span>}</div>
}
function AllocationMap({plan,delta}:{plan:Plan;delta:number}){
  return <div className="ops-map">
    <div className="ops-map-title"><MapPin size={15}/> Clearance desks <span><i/> Additional counter</span></div>
    <div className="ops-map-grid">{OFFICES.map(({id,name,base,icon:Icon})=>{
      const initial=Math.max(1,base+delta),added=plan[id]||0
      return <div className={'ops-desk'+(added?' ops-desk--added':'')} key={id}><div className="ops-desk-head"><Icon size={19}/><span>{name}</span><b>{initial+added}</b></div>
        <div className="ops-counter-dots" aria-label={initial+' existing counters, '+added+' additional counters'}>{Array.from({length:initial+added},(_,i)=><i key={i} className={i>=initial?'extra':''}>{i>=initial?<Plus size={11}/>:<span/>}</i>)}</div>
        <small>{initial} existing{added>0?' + '+added+' added':''}</small></div>
    })}</div>
    <div className="ops-map-path"><span>Arrival</span><i/><span>Independent approvals</span><i/><span>Clearance</span></div>
  </div>
}

type Handoff=(config:RunConfig,policyId:string|null)=>void
function CounterPlanner({scenario,setScenario,onApply}:{scenario:Scenario;setScenario:(s:Scenario)=>void;onApply:Handoff}){
  const [strategy,setStrategy]=useState<Strategy>('adaptive')
  const [budget,setBudget]=useState(2)
  const [eligible,setEligible]=useState<Desk[]>(OFFICES.map(d=>d.id))
  const [repeats,setRepeats]=useState(3)
  const [objective,setObjective]=useState<Objective>('deadline')
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [progress,setProgress]=useState<Progress>({done:0,total:1,label:'Starting simulation'})
  const [tried,setTried]=useState<AllocationRow[]>([])
  const [report,setReport]=useState<AllocationReport|null>(null)
  const [focus,setFocus]=useState<string|null>(null)
  const [holdout,setHoldout]=useState(true)
  const controller=useRef<AbortController|null>(null)
  // Snapshot input changes do not mislabel already-computed output.
  const current=report?.ranking.find(r=>r.id===focus)||report?.ranking.find(r=>r.id===report.winner)
  const baseline=report?.ranking.find(r=>r.id===report.baseline)
  const isWinner=!!current&&current.id===report?.winner
  const selected=holdout&&isWinner?report?.confirmation.selected||current:current
  const compared=holdout&&isWinner?report?.confirmation.baseline:baseline
  const comparingHoldout=holdout&&isWinner&&!!report?.confirmation.selected
  const stale=!!report&&(Object.entries(scenario).some(([k,v])=>report.scenario[k as keyof RunConfig]!==v)||
    report.scenario.strategy!==strategy||report.budget!==budget||report.objective!==objective||
    report.selection_seeds.length!==repeats||report.eligible.length!==eligible.length||eligible.some(d=>!report.eligible.includes(d)))

  useEffect(()=>()=>controller.current?.abort(),[])
  async function run(event:FormEvent){
    event.preventDefault();if(busy||!eligible.length)return
    controller.current=new AbortController();setBusy(true);setError('');setReport(null);setTried([]);setFocus(null)
    setProgress({done:0,total:1,label:'Enumerating counter plans'})
    try{
      const result=await streamOperation<AllocationReport,AllocationRow>('/allocate',{scenario,strategy,budget,eligible,repeats,objective},controller.current.signal,rec=>{
        if(rec.kind==='start')setProgress({done:0,total:rec.total,label:rec.label})
        if(rec.kind==='progress')setProgress(rec)
        if(rec.kind==='candidate')setTried(v=>[...v,rec.row])
      })
      setReport(result);setFocus(result.winner);setHoldout(true)
    }catch(e){if(!controller.current?.signal.aborted)setError(readableError(e));else setError('Run stopped. No allocation was applied.')}
    finally{setBusy(false);controller.current=null}
  }
  return <div className="ops-layout">
    <section className="panel service-card ops-config">
      <div className="service-card-heading"><SlidersHorizontal size={20}/><div><h2>Counter allocation <HelpButton topic="counterPlanner"/></h2><p>Set demand, staffing limits and priorities.</p></div></div>
      <form onSubmit={run} className="service-form"><fieldset disabled={busy} className="planner-fields">
        <ScenarioFields scenario={scenario} change={setScenario}/>
        <div className="ops-options">
          <label>Route strategy<select value={strategy} onChange={e=>setStrategy(e.target.value as Strategy)}>{(Object.entries(STRATEGY_LABEL) as [Strategy,string][]).map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label>
          <label>Additional counters<select value={budget} onChange={e=>setBudget(+e.target.value)}>{[1,2,3].map(n=><option key={n} value={n}>Up to {n}</option>)}</select></label>
          <label>Selection objective<select value={objective} onChange={e=>setObjective(e.target.value as Objective)}><option value="deadline">On-time clearance</option><option value="equity">Worst arrival gate</option><option value="speed">Time to clearance</option></select></label>
          <label>Seeds per allocation<select value={repeats} onChange={e=>setRepeats(+e.target.value)}>{[2,3,4].map(n=><option key={n}>{n}</option>)}</select></label>
        </div>
        <fieldset className="ops-eligible"><legend>Eligible desks <HelpButton topic="counterBudget"/></legend>{OFFICES.map(({id,name,icon:Icon})=><label key={id}><input type="checkbox" checked={eligible.includes(id)} onChange={e=>setEligible(current=>e.target.checked?[...current,id]:current.filter(d=>d!==id))}/><Icon size={16}/>{name}</label>)}</fieldset>
        <p className="service-hint">The budget is on top of the operating-condition baseline. Each eligible desk can receive at most two additional counters; unused counters are permitted. Completion always takes priority.</p>
        <button className="button button--primary" disabled={busy||!eligible.length}><Workflow size={17}/>{busy?'Evaluating allocations…':'Optimize counter plan'}</button>
      </fieldset></form><ErrorNote error={error}/>
    </section>
    <section className="panel service-card ops-result">
      <div className="service-card-heading"><BarChart3 size={21}/><div><h2>Resource allocation report <HelpButton topic="counterReport"/></h2><p>{report?report.ranking.length+' feasible allocations · '+report.verification.total+' agent-model runs':'Enumerate and evaluate each feasible integer allocation.'}</p></div></div>
      {busy&&<StageProgress progress={progress} cancel={()=>controller.current?.abort()} last={<small>{tried.length} allocations fully evaluated{tried.length?' · latest: '+planName(tried[tried.length-1].plan):''}</small>}/>}
      {!report&&!busy&&<div className="ops-intro"><AllocationMap plan={{}} delta={scenario.capacity_delta}/></div>}
      {report&&<>
        {stale&&<p className="service-notice">The displayed report uses previous settings. Optimize again to evaluate the edited inputs.</p>}
        <div className="ops-decision">
          <div><small>Selected allocation</small><h2>{report.ranking.find(r=>r.id===report.winner)?planName(report.ranking.find(r=>r.id===report.winner)!.plan):'No verified plan'}</h2>
            <p>{report.scenario.students} students · {STRATEGY_LABEL[report.scenario.strategy]} · {INCIDENT_LABEL[report.scenario.incident]} · budget {report.budget}</p><p>{report.verification.passed}/{report.verification.total} simulation runs passed invariant checks.</p>
            {report.confirmation_status==='worse'&&<p className="service-notice">The selected plan performed worse than baseline on the confirmation objective. Treat it as an experiment, not a validated improvement.</p>}
            {report.confirmation_status==='equal_or_better'&&<p><Check size={15}/> Equal or better on the confirmation objective (three seeds).</p>}
            {report.training_overlap&&<p className="service-notice">The Q-policy training seeds overlap evaluation.</p>}
          </div>
          {report.recommendation&&<button className="button button--primary" onClick={()=>onApply(report.recommendation!,report.policy_id)}>Inspect in simulation <ArrowRight size={15}/></button>}
        </div>
        {selected&&compared&&<><div className="ops-inspect-head"><h3>{planName(selected.plan)}</h3><div className="ops-toggle"><button type="button" aria-pressed={!comparingHoldout} onClick={()=>setHoldout(false)}>Selection</button><button type="button" disabled={!isWinner||!report.confirmation.selected} aria-pressed={comparingHoldout} onClick={()=>setHoldout(true)}>Holdout</button></div></div>
          <AllocationMap plan={selected.plan} delta={report.scenario.capacity_delta??0}/>
          <div className="ops-kpis"><MetricBox label="On-time" value={percent(selected.on_time_pct)} note={fmt(selected.on_time_pct-compared.on_time_pct)+' pp vs baseline'}/><MetricBox label="Completion" value={percent(selected.completion_pct)} note={'Baseline '+percent(compared.completion_pct)}/><MetricBox label="Restricted time" value={fmt(selected.restricted_minutes)+' min'} note={'Baseline '+fmt(compared.restricted_minutes)+' min'}/><MetricBox label="Worst gate" value={percent(selected.worst_gate_pct)} note={'Gate gap '+fmt(selected.gate_gap_pp)+' pp'}/></div>
          <section className="ops-box"><h3>Desk workload <HelpButton topic="deskLoad"/></h3><p className="service-hint">Open-minute counter occupancy and sampled queue peaks; closed minutes are excluded from occupancy.</p>
            <div className="ops-load-list">{OFFICES.map(({id,name,icon:Icon})=>{const q=selected.desks[id];return <div className="ops-load" key={id}><span><Icon size={16}/><b>{name}</b></span><div className="ops-load-meter"><div><i style={{width:(q.occupancy_pct??0)+'%'}}/></div><small>{percent(q.occupancy_pct)} occupied</small></div><small>Peak queue <b>{q.peak_queue}</b></small><small>Wait <b>{q.mean_wait===null?'Not observed':fmt(q.mean_wait)+' min'}</b></small></div>})}</div>
            <div className="ops-group-bars">{Object.entries(selected.groups).map(([gate,g])=><div key={gate}><label>{gate==='west_gate'?'West gate':'East gate'} <strong>{percent(g.on_time_pct)}</strong></label><meter min={0} max={100} value={g.on_time_pct||0}/><small>{g.on_time}/{g.students} on time · sampled arrival group</small></div>)}</div>
          </section>
        </>}
        <section className="ops-box"><h3>Feasible plan ranking <HelpButton topic="planRanking"/></h3><p className="service-hint">Click a row to inspect selection results. Higher completion first, then {report.objective==='equity'?'worst-gate rate':report.objective==='speed'?'lower restricted time':'on-time rate'}. Fewer added counters break otherwise equal performance.</p>
          <div className="lab-table-wrap ops-scroll" tabIndex={0} aria-label="Counter allocation ranking"><table className="lab-table"><thead><tr><th>Plan</th><th>Extra</th><th>On time</th><th>Complete</th><th>Worst gate</th><th>Time (min)</th></tr></thead><tbody>{report.ranking.map(row=><tr key={row.id} className={current?.id===row.id?'ops-active-row':''}><th><button className="ops-row-action" aria-pressed={current?.id===row.id} onClick={()=>{setFocus(row.id);setHoldout(row.id===report.winner)}}>{planName(row.plan)}{row.id===report.winner&&<Check size={14}/>}</button>{!row.verified&&<small className="service-error">Failed invariants</small>}</th><td>{row.cost}</td><td>{percent(row.on_time_pct)}</td><td>{percent(row.completion_pct)}</td><td>{percent(row.worst_gate_pct)}</td><td>{fmt(row.restricted_minutes)}</td></tr>)}</tbody></table></div>
        </section>
        <details className="agent-details"><summary>Method and reproducibility <HelpButton topic="reproducibility"/></summary><p>Selection seeds: {report.selection_seeds.join(', ')}. Confirmation seeds: {report.holdout_seeds.join(', ')}. Restricted time assigns time to the 240-minute horizon to every blocked or unfinished student; it is not actual campus residence time. Gate comparison is diagnostic, not demographic fairness. Map handoff uses the nominal seed and does not modify staff records.</p>{report.policy_id&&<p>Frozen Q-policy: {report.policy_id}</p>}</details>
        <Exports name="campusflow-counter-allocation" data={report} rows={report.ranking.map(({desks,groups,...row})=>row)}/>
      </>}
    </section>
  </div>
}

const METRICS: {id:MetricName;label:string;unit:string}[]=[{id:'wait',label:'Mean queue wait',unit:'min'},{id:'on_time',label:'On-time rate',unit:'pp'},{id:'completion',label:'Completion rate',unit:'pp'}]
function ObservationsLab({onCalibrated}:{onCalibrated:(s:Scenario)=>void}){
  const [csv,setCsv]=useState<string|null>(null)
  const [dataset,setDataset]=useState<Dataset|null>(null)
  const [repeats,setRepeats]=useState(1)
  const [busy,setBusy]=useState(false)
  const [inspecting,setInspecting]=useState(false)
  const [error,setError]=useState('')
  const [report,setReport]=useState<ValidationReport|null>(null)
  const [progress,setProgress]=useState<Progress>({done:0,total:1,label:'Preparing fit'})
  const [tried,setTried]=useState(0)
  const [metric,setMetric]=useState<MetricName>('wait')
  const [transferDay,setTransferDay]=useState('')
  const controller=useRef<AbortController|null>(null)
  const fileInput=useRef<HTMLInputElement|null>(null)
  const inspection=useRef<AbortController|null>(null)
  const dataFileId=useRef(0)
  useEffect(()=>()=>{controller.current?.abort();inspection.current?.abort()},[])
  async function inspect(text:string|null){
    inspection.current?.abort()
    const ctrl=new AbortController();inspection.current=ctrl
    setInspecting(true);setError('');setDataset(null);setReport(null)
    try {
      const result=await operationJSON<Dataset>('/observations/inspect',{csv:text},ctrl.signal)
      if(!ctrl.signal.aborted){setDataset(result);setTransferDay(result.days.find(d=>d.split==='holdout')?.day_id||'')}
    }catch(e){if(!ctrl.signal.aborted)setError(readableError(e))}
    finally{if(!ctrl.signal.aborted)setInspecting(false)}
  }
  function edit(value:string|null){
    dataFileId.current++
    inspection.current?.abort();setInspecting(false);setCsv(value);setDataset(null);setReport(null);setError('')
  }
  async function loadFile(file:File|undefined){
    if(!file)return
    const id=++dataFileId.current
    if(file.size>60000){setError('CSV file is too large. Use at most 36 aggregate days.');return}
    try{
      const content=await file.text()
      if(dataFileId.current!==id)return
      edit(content)
      await inspect(content)
    }catch(e){if(dataFileId.current===id)setError(readableError(e))}
  }
  async function run(event:FormEvent){
    event.preventDefault()
    if(!dataset||busy)return
    controller.current=new AbortController();setBusy(true);setError('');setReport(null);setTried(0)
    setProgress({done:0,total:1,label:'Preparing calibration'})
    try{
      const result=await streamOperation<ValidationReport,FitCandidate>('/validate',{csv,repeats,dataset_id:dataset.dataset_id},controller.current.signal,rec=>{
        if(rec.kind==='start')setProgress({done:0,total:rec.total,label:rec.label})
        if(rec.kind==='progress')setProgress(rec)
        if(rec.kind==='candidate')setTried(v=>v+1)
      })
      setReport(result)
    }catch(e){if(!controller.current?.signal.aborted)setError(readableError(e));else setError('Fit stopped. No simulation assumptions were changed.')}
    finally{setBusy(false);controller.current=null}
  }
  const fitted=report?.holdout_fitted
  const baseline=report?.holdout_baseline
  const holdoutDays=report?.dataset.days.filter(d=>d.split==='holdout')||[]
  const transfer=holdoutDays.find(d=>d.day_id===transferDay)
  const chartDays=fitted?.days||[]
  const chartPossible=!!fitted&&!!baseline&&chartDays.every(d=>d.predicted[metric]!==null)&&baseline.days.every(d=>d.predicted[metric]!==null)
  const improved=fitted?.loss!=null&&baseline?.loss!=null&&fitted.loss<baseline.loss
  return <div className="ops-layout">
    <section className="panel service-card ops-config">
      <div className="service-card-heading"><Database size={20}/><div><h2>Observation dataset <HelpButton topic="dataset"/></h2><p>Aggregate clearance-day records only.</p></div></div>
      <div className="ops-data-source">
        <button type="button" className={'ops-source'+(csv===null?' ops-source-active':'')} disabled={busy||inspecting} onClick={()=>{edit(null);void inspect(null)}}><Database size={19}/><span><b>Bundled demonstration</b><small>30 synthetic days · generated by ABM</small></span><ChevronRight size={16}/></button>
        <button type="button" className={'ops-source'+(csv!==null?' ops-source-active':'')} disabled={busy||inspecting} onClick={()=>{edit('');fileInput.current?.click()}}><Upload size={19}/><span><b>Import observations</b><small>Use your own anonymous aggregate CSV</small></span><ChevronRight size={16}/></button>
        <input className="ops-file" type="file" accept=".csv,text/csv" aria-label="Import observation CSV" ref={fileInput} disabled={busy||inspecting} onChange={e=>{const file=e.target.files?.[0];e.target.value='';void loadFile(file)}}/>
        <a className="button button--secondary" href="/api/operations/observations.csv" download><ArrowDownToLine size={15}/> Download sample CSV</a>
      </div>
      {csv!==null&&<label className="ops-csv-editor">CSV content<textarea value={csv} disabled={busy} rows={7} spellCheck={false} maxLength={20000} onChange={e=>edit(e.target.value)}/></label>}
      <button type="button" className="button button--secondary ops-inspect-button" disabled={busy||inspecting||csv===''} onClick={()=>void inspect(csv)}><ClipboardCheck size={16}/>{inspecting?'Checking data…':'Inspect dataset'}</button>
      <p className="service-hint">No names or identifiers beyond an anonymous day code. Use 6–36 days per file in total, at least three fit and three holdout. Wait is the mean for admitted visits, and on-time/completion counts include all arrivals. Known staffing and disruption settings must be recorded.</p>
      {dataset&&<div className="ops-dataset-ready"><Check size={17}/><div><b>{dataset.days.length} days checked</b><small>{dataset.source} · {dataset.dataset_id.slice(0,12)}</small></div></div>}
      <form className="service-form" onSubmit={run}><fieldset disabled={busy||inspecting} className="planner-fields">
        <label>Replications per day and candidate<select value={repeats} onChange={e=>setRepeats(+e.target.value)}><option value={1}>1 — quick</option><option value={2}>2 — replicated</option></select></label>
        <button className="button button--primary" disabled={!dataset||busy}><FlaskConical size={17}/>{busy?'Running validation…':'Fit and validate'}</button>
      </fieldset></form>
      <ErrorNote error={error}/>
    </section>
    <section className="panel service-card ops-result">
      <div className="service-card-heading"><ClipboardCheck size={21}/><div><h2>Observation-based validation <HelpButton topic="validation"/></h2><p>Fit on one set of days, evaluate on a distinct set.</p></div></div>
      {dataset&&<><div className="ops-kpis"><MetricBox label="Calibration days" value={dataset.fit_days}/><MetricBox label="Held-out days" value={dataset.holdout_days}/><MetricBox label="Arrivals" value={dataset.total_students}/><MetricBox label="Admitted visits" value={dataset.observed_visits}/></div>
      <div className="ops-split"><div style={{flex:dataset.fit_days}}><b>Fit · {dataset.fit_days}</b><small>Parameter search</small></div><div style={{flex:dataset.holdout_days}}><b>Holdout · {dataset.holdout_days}</b><small>Never used to select</small></div></div>
      <details className="agent-details"><summary>Inspect all observation rows <HelpButton topic="dataset"/></summary><div className="lab-table-wrap ops-scroll" tabIndex={0} aria-label="Observation rows"><table className="lab-table"><thead><tr><th>Day</th><th>Split</th><th>Arrivals</th><th>Disruption</th><th>Wait</th><th>On time</th><th>Completed</th></tr></thead><tbody>{dataset.days.map(d=><tr key={d.day_id}><th>{d.day_id}</th><td>{d.split}</td><td>{d.students}</td><td>{INCIDENT_LABEL[d.incident]}</td><td>{fmt(d.observed_wait)}</td><td>{d.observed_on_time}</td><td>{d.observed_completed}</td></tr>)}</tbody></table></div></details>
      </>}
      {!dataset&&!busy&&<p className="service-notice">Load the bundled demonstration or inspect an observation CSV to begin.</p>}
      {busy&&<StageProgress progress={progress} cancel={()=>controller.current?.abort()} last={<small>{tried}/12 parameter combinations completed</small>}/>}
      {report&&baseline&&<>
        <div className="ops-decision"><div><small>Fit-only selected parameters</small><h2>{report.selected?'Service ×'+report.selected.service_scale.toFixed(2)+' · Pace ×'+report.selected.pace_scale.toFixed(2):'No verified fit'}</h2><p>{report.total_runs} model runs · {report.repeats} {report.repeats===1?'replication':'replications'} per day and candidate · {report.dataset.source}</p>{repeats!==report.repeats&&<p className="service-notice">Replication settings changed. Run validation again to update results.</p>}<p>{fitted?.verified&&baseline.verified?(improved?'Lower held-out loss than the default baseline.':'Held-out loss did not improve over the baseline.'):'No fully comparable held-out result.'}</p></div></div>
        {fitted&&<>
          <div className="ops-kpis"><MetricBox label="Default holdout loss" value={fmt(baseline.loss,4)}/><MetricBox label="Fitted holdout loss" value={fmt(fitted.loss,4)}/><MetricBox label="Holdout wait MAE" value={fmt(fitted.metrics.wait.mae)+' min'} note={'Baseline '+fmt(baseline.metrics.wait.mae)+' min'}/><MetricBox label="On-time MAE" value={fmt(fitted.metrics.on_time.mae)+' pp'} note={'Baseline '+fmt(baseline.metrics.on_time.mae)+' pp'}/></div>
          <section className="ops-box"><div className="ops-inspect-head"><h3>Held-out day comparison <HelpButton topic="dayAudit"/></h3><label className="ops-metric-select"><select aria-label="Chart metric" value={metric} onChange={e=>setMetric(e.target.value as MetricName)}>{METRICS.map(m=><option key={m.id} value={m.id}>{m.label}</option>)}</select></label></div>
            {chartPossible?<LineChart title={METRICS.find(m=>m.id===metric)!.label} labels={chartDays.map((d,i)=>chartDays.some(x=>x.day_id.length>9)?'Day '+(i+1):d.day_id)} series={[{name:'Observed',values:chartDays.map(d=>d.observed[metric])},{name:'Default simulation',values:baseline.days.map(d=>d.predicted[metric]!)},{name:'Fitted simulation',values:chartDays.map(d=>d.predicted[metric]!)}]} percent={metric!=='wait'} xLabel="Held-out observation day"/>:<p className="service-notice">At least one day has no comparable prediction for this metric.</p>}
            <div className="lab-table-wrap" tabIndex={0}><table className="lab-table"><thead><tr><th>Metric</th><th>Default MAE</th><th>Fitted MAE</th><th>Fitted RMSE</th><th>Fitted bias</th></tr></thead><tbody>{METRICS.map(({id,label,unit})=><tr key={id}><th>{label} ({unit})</th><td>{fmt(baseline.metrics[id].mae)}</td><td>{fmt(fitted.metrics[id].mae)}</td><td>{fmt(fitted.metrics[id].rmse)}</td><td>{fmt(fitted.metrics[id].bias)}</td></tr>)}</tbody></table></div>
          </section>
          <section className="ops-box"><h3>Held-out day audit <HelpButton topic="dayAudit"/></h3><div className="lab-table-wrap ops-scroll" tabIndex={0}><table className="lab-table"><thead><tr><th>Day</th><th>Observed</th><th>Default</th><th>Fitted</th><th>Fitted error</th></tr></thead><tbody>{chartDays.map((d,i)=><tr key={d.day_id}><th>{d.day_id}</th><td>{fmt(d.observed[metric])}</td><td>{fmt(baseline.days[i].predicted[metric])}</td><td>{fmt(d.predicted[metric])}</td><td>{fmt(d.error[metric])}</td></tr>)}</tbody></table></div></section>
          {report.selected&&fitted.verified&&baseline.verified&&<section className="ops-box ops-transfer"><h3>Reuse fitted assumptions <HelpButton topic="transfer"/></h3><p>Select a held-out day's known demand and staffing as a scenario for counter planning. Nothing is applied to the campus until a simulation is prepared.</p><label>Scenario day<select value={transferDay} onChange={e=>setTransferDay(e.target.value)}>{holdoutDays.map(d=><option key={d.day_id}>{d.day_id}</option>)}</select></label><button className="button button--primary" disabled={!transfer} onClick={()=>{if(transfer&&report.selected)onCalibrated({...DEFAULT_SCENARIO,preset:transfer.preset,students:transfer.students,incident:transfer.incident,deadline:transfer.deadline,capacity_delta:transfer.capacity_delta,...report.selected})}}>Use in counter planner <ArrowRight size={15}/></button></section>}
        </>}
        <section className="ops-box"><h3>Calibration grid — fit days only <HelpButton topic="fitGrid"/></h3><div className="lab-table-wrap ops-scroll" tabIndex={0}><table className="lab-table"><thead><tr><th>Service scale</th><th>Pace scale</th><th>Fit loss</th><th>Wait MAE</th><th>On-time MAE</th></tr></thead><tbody>{report.grid.map((r,i)=><tr key={r.service_scale+':'+r.pace_scale} className={i===0&&r.verified?'ops-active-row':''}><th>×{r.service_scale.toFixed(2)}</th><td>×{r.pace_scale.toFixed(2)}</td><td>{fmt(r.loss,4)}</td><td>{fmt(r.metrics.wait.mae)}</td><td>{fmt(r.metrics.on_time.mae)}</td></tr>)}</tbody></table></div><p className="service-hint">{report.loss_definition} Errors are predicted minus observed. Synthetic observations cannot validate a real institution; imported observations also require independent provenance and protocol checks.</p></section>
        <Exports name="campusflow-observation-validation" data={report} rows={fitted?.days.map((d,i)=>({day:d.day_id,split:d.split,observed_wait:d.observed.wait,default_wait:baseline.days[i].predicted.wait,fitted_wait:d.predicted.wait,observed_on_time:d.observed.on_time,default_on_time:baseline.days[i].predicted.on_time,fitted_on_time:d.predicted.on_time,observed_completion:d.observed.completion,default_completion:baseline.days[i].predicted.completion,fitted_completion:d.predicted.completion,seeds:d.seeds}))}/>
      </>}
    </section>
  </div>
}

export function OperationsLab({onApply,tab,onToolChange}:{onApply:Handoff;tab:"allocate"|"validate";onToolChange:(tab:"allocate"|"validate")=>void}){
  const [scenario,setScenario]=useState<Scenario>({...DEFAULT_SCENARIO,incident:'none'})
  const [handoff,setHandoff]=useState(false)
  const [revision,setRevision]=useState(0)
  return <div className="operations-lab">

    {handoff&&tab==='allocate'&&<div className="ops-handoff" role="status"><Check size={16}/> Fitted assumptions and selected-day settings loaded into the planner.<button className="button button--secondary" onClick={()=>{setScenario({...DEFAULT_SCENARIO,incident:'none'});setHandoff(false);setRevision(v=>v+1)}}><RotateCcw size={14}/> Reset settings</button></div>}
    <ToolPanel scope="experiment" id="allocate" active={tab==='allocate'}><CounterPlanner key={revision} scenario={scenario} setScenario={setScenario} onApply={onApply}/></ToolPanel>
    <ToolPanel scope="experiment" id="validate" active={tab==='validate'}><ObservationsLab onCalibrated={s=>{setScenario(s);setHandoff(true);setRevision(v=>v+1);onToolChange('allocate')}}/></ToolPanel>
  </div>
}
