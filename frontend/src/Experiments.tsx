import { Route, Compass, BrainCircuit as BrainIcon, UsersRound as CounterIcon, ClipboardCheck as ObservationIcon, Activity, Database, Search as RetrievalIcon } from 'lucide-react'
import { routeTool, setToolRoute, replaceToolRoute, activeMode, EXPERIMENT_TOOLS } from './navigation'
import { ToolNavigation, ToolPanel, WorkspaceHeader, type ToolGroup, HelpButton } from './Help'
import { RetrievalLab } from './RetrievalLab'
import { OperationsLab } from './OperationsLab'
import { StrategyAdvisor } from './StrategyAdvisor'
import { useEffect, useState, type FormEvent } from 'react'
import { BrainCircuit, ClipboardCheck, FlaskConical, SlidersHorizontal, Target } from 'lucide-react'
import { STRATEGY_LABEL, type Strategy, type RunConfig } from './model'
import { ErrorNote } from './Requests'
import { readableError } from './serviceModel'
import { DEFAULT_SCENARIO, type Comparison, type Scenario } from './LabModel'
import { Exports, PairedTable, ScenarioFields, Verification } from './LabCharts'
import { CalibrationLab, LearningLab, SensitivityLab } from './SimulationLab'
import { AgentEvaluation } from './AgentEvaluation'

interface Results extends Comparison {scenario: Scenario}

function ComparisonLab() {
  const [result,setResult]=useState<Results|null>(null)
  const [scenario,setScenario]=useState<Scenario>({...DEFAULT_SCENARIO})
  const [repeats,setRepeats]=useState(4)
  const [strategies,setStrategies]=useState<Strategy[]>(['static','greedy','aco','adaptive','shortest','deadline','qlearning'])
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  async function run(event:FormEvent) {
    event.preventDefault();setBusy(true);setError('')
    try {
      const response=await fetch('/api/experiments',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...scenario,repeats,strategies})})
      const data=await response.json()
      if(!response.ok) throw new Error('The experiment could not run. Check your scenario settings and try again.')
      setResult(data)
    }catch(reason){setError(readableError(reason))}finally{setBusy(false)}
  }
  return <div className="service-columns experiment-columns">
    <section className="panel service-card">
      <div className="service-card-heading"><div><h2>Scenario <HelpButton topic="conditions"/></h2><p>Each seed runs once per strategy.</p></div></div>
      <form className="service-form" onSubmit={run}><fieldset className="planner-fields" disabled={busy}>
        <ScenarioFields scenario={scenario} change={setScenario}/>
        <label>Seeds per strategy<input required type="number" min={1} max={8} value={Number.isNaN(repeats)?'':repeats} onChange={e=>setRepeats(e.target.valueAsNumber)}/></label>
        <fieldset className="strategy-picker"><legend>Strategies · {strategies.length} selected <HelpButton topic="routeStrategies"/></legend>
          {(Object.entries(STRATEGY_LABEL) as [Strategy,string][]).map(([id,label])=><label key={id} className="strategy-check"><input type="checkbox" checked={strategies.includes(id)} onChange={e=>setStrategies(current=>e.target.checked?[...current,id]:current.filter(value=>value!==id))}/>{label}</label>)}
        </fieldset>
        <button className="button button--primary" disabled={busy||!strategies.length}><FlaskConical size={16}/>{busy?'Running experiments…':'Run comparison'}</button>
      </fieldset><ErrorNote error={error}/></form>
    </section>
    <section className="panel service-card" aria-live="polite">
      <div className="service-card-heading"><div><h2>Strategy comparison <HelpButton topic="comparison"/></h2><p>{result?`${result.runs.length} runs · seeds ${result.seeds.join(', ')}`:'Completion, queue wait and deadline performance'}</p></div></div>
      {result?<><Verification result={result}/>
        {result.policy&&<p className="service-hint">Q-policy {result.policy.id} · {result.policy.origin} · training seeds {result.policy.seed_start}–{result.policy.seed_start+result.policy.episodes-1}</p>}
        <div className="experiment-scores">{result.summary.map(row=><article className="experiment-score" key={row.strategy}>
          <h3>{STRATEGY_LABEL[row.strategy]}</h3><p><strong>{row.on_time_pct}%</strong> on time</p>
          <meter min={0} max={100} value={row.on_time_pct} aria-label={`${STRATEGY_LABEL[row.strategy]} on-time rate`}/>
          <dl><div><dt>Completed</dt><dd>{row.completed_pct}%</dd></div><div><dt>Blocked</dt><dd>{row.blocked_pct}%</dd></div>
            <div><dt>Unfinished</dt><dd>{row.unfinished_pct}%</dd></div><div><dt>Mean wait</dt><dd>{row.mean_wait} min</dd></div>
            <div><dt>Mean run P90</dt><dd>{row.p90_minutes===null?'—':`${row.p90_minutes} min`}</dd></div>
            <div><dt>Replans/run</dt><dd>{row.mean_replans}</dd></div><div><dt>Mean walk</dt><dd>{row.mean_walk} units</dd></div>
            {row.learned_pct!=null&&<><div><dt>Learned choices</dt><dd>{row.learned_pct}%</dd></div><div><dt>Mean reward</dt><dd>{row.mean_reward}</dd></div></>}
          </dl></article>)}</div>
        <PairedTable result={result}/>
        <p className="service-hint">P90 measures time from arrival to clearance among completed students. On-time, blocked and unfinished rates use all students. Mean queue wait uses admitted queue visits. Reserve counters are off. Q-learning evaluation freezes the table.</p>
        <Exports name="campusflow-experiment" data={result} rows={result.runs.map(row=>({...result.scenario,...row}))}/>
      </>:<p className="service-notice">Select strategies and run the matched-seed comparison.</p>}
    </section>
  </div>
}

const GROUPS:ToolGroup[]=[
  {id:'strategies',label:'Strategies',icon:BrainCircuit,topic:'strategies',tools:[
    {id:'comparison',icon:Route,label:'Compare routes',topic:'comparison'},
    {id:'advisor',icon:Compass,label:'Strategy advisor',topic:'advisor'},
    {id:'learning',icon:BrainIcon,label:'Q-learning',topic:'learning'}]},
  {id:'operations',label:'Operations',icon:SlidersHorizontal,topic:'operations',tools:[
    {id:'allocate',icon:CounterIcon,label:'Counter planner',topic:'counterPlanner'},
    {id:'validate',icon:ObservationIcon,label:'Observation validation',topic:'observations'},
    {id:'sensitivity',icon:Activity,label:'Sensitivity analysis',topic:'sensitivity'},
    {id:'calibration',icon:Target,label:'Target calibration',topic:'calibration'}]},
  {id:'evaluation',label:'Evaluation',icon:ClipboardCheck,topic:'evaluation',tools:[
    {id:'agents',icon:Database,label:'Agent benchmark & memory',topic:'benchmark'},
    {id:'retrieval',icon:RetrievalIcon,label:'Retrieval evaluation',topic:'retrievalEval'}]},
]
type Tab='comparison'|'advisor'|'learning'|'allocate'|'validate'|'sensitivity'|'calibration'|'agents'|'retrieval'
export function Experiments({onApply}:{onApply:(config:RunConfig,policyId:string|null)=>void}){
  const [tab,setTab]=useState<Tab>(()=>routeTool('experiments',EXPERIMENT_TOOLS)||'comparison')
  const [visited,setVisited]=useState<Tab[]>([tab])
  function select(id:string,link=true){const next=EXPERIMENT_TOOLS.find(t=>t===id);if(!next)return;setTab(next);setVisited(v=>v.includes(next)?v:[...v,next]);if(link)setToolRoute('experiments',next)}
  useEffect(()=>{
    function route(){if(activeMode()!=='experiments')return;const next=routeTool('experiments',EXPERIMENT_TOOLS);if(next)select(next,false);else replaceToolRoute('experiments',tab)}
    route();window.addEventListener('hashchange',route);return ()=>window.removeEventListener('hashchange',route)
  },[tab])
  return <main className="workspace experiments-workspace">
    <WorkspaceHeader title="Experiments" description="Compare agent strategies, optimize resources and validate model performance." icon={FlaskConical} topic="experiments"/>
    <ToolNavigation groups={GROUPS} value={tab} onChange={select} label="Experiment workspace" scope="experiment"/>
    <ToolPanel scope="experiment" id="comparison" active={tab==='comparison'}>{visited.includes('comparison')&&<ComparisonLab/>}</ToolPanel>
    {(visited.includes('allocate')||visited.includes('validate'))?<div hidden={tab!=='allocate'&&tab!=='validate'}><OperationsLab tab={tab==='validate'?'validate':'allocate'} onToolChange={select} onApply={onApply}/></div>:<>
      <ToolPanel scope="experiment" id="allocate" active={false}/><ToolPanel scope="experiment" id="validate" active={false}/>
    </>}
    <ToolPanel scope="experiment" id="advisor" active={tab==='advisor'}>{visited.includes('advisor')&&<StrategyAdvisor onApply={onApply}/>}</ToolPanel>
    <ToolPanel scope="experiment" id="learning" active={tab==='learning'}>{visited.includes('learning')&&<LearningLab/>}</ToolPanel>
    <ToolPanel scope="experiment" id="sensitivity" active={tab==='sensitivity'}>{visited.includes('sensitivity')&&<SensitivityLab/>}</ToolPanel>
    <ToolPanel scope="experiment" id="calibration" active={tab==='calibration'}>{visited.includes('calibration')&&<CalibrationLab/>}</ToolPanel>
    <ToolPanel scope="experiment" id="agents" active={tab==='agents'}>{visited.includes('agents')&&<AgentEvaluation/>}</ToolPanel>
    <ToolPanel scope="experiment" id="retrieval" active={tab==='retrieval'}>{visited.includes('retrieval')&&<RetrievalLab/>}</ToolPanel>
  </main>
}
