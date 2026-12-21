import { HelpButton } from './Help'
import { useState } from 'react'
import { ArrowRight, BrainCircuit, Download, FlaskConical, ShieldCheck } from 'lucide-react'
import { STRATEGY_LABEL, type RunConfig, type Strategy } from './model'
import { DEFAULT_SCENARIO, labApi, downloadData, type Scenario } from './LabModel'
import { ScenarioFields } from './LabCharts'
import { readableError } from './serviceModel'
import { ErrorNote } from './Requests'

type Row={strategy:Strategy;utility:number;mean_utility:number;worst_utility:number;on_time_pct:number;completion_pct:number;mean_wait:number;mean_walk:number;worst_on_time_pct:number;verified:boolean;scores:number[]}
type Result={winner:Strategy|null;recommendation:RunConfig|null;ranking:Row[];pareto:Strategy[];holdout:Row[];samples:Scenario[];holdout_samples:Scenario[];weights:Record<string,number>;risk:number;policy_id:string|null;training_overlap:boolean;verification:{passed:number;total:number};note:string}
export function StrategyAdvisor({onApply}:{onApply:(config:RunConfig,policyId:string|null)=>void}){
  const [scenario,setScenario]=useState({...DEFAULT_SCENARIO})
  const [strategies,setStrategies]=useState<Strategy[]>(Object.keys(STRATEGY_LABEL) as Strategy[])
  const [objective,setObjective]=useState('balanced'),[samples,setSamples]=useState(6),[risk,setRisk]=useState(.35),[mixed,setMixed]=useState(false)
  const [result,setResult]=useState<Result|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('')
  async function run(e:React.FormEvent){e.preventDefault();setBusy(true);setError('');setResult(null);try{setResult(await labApi<Result>('/advisor',{scenario,strategies,samples,objective,risk,mixed}))}catch(e){setError(readableError(e))}finally{setBusy(false)}}
  return <div className="service-columns experiment-columns advisor-layout"><section className="panel service-card"><div className="service-card-heading"><BrainCircuit size={22}/><div><h2>Strategy advisor <HelpButton topic="advisor"/></h2><p>Compare actual agent policies across uncertain campus conditions.</p></div></div>
      <form className="service-form" onSubmit={run}><fieldset className="planner-fields" disabled={busy}>
        <ScenarioFields scenario={scenario} change={setScenario}/>
        <label>Priority objective<select value={objective} onChange={e=>setObjective(e.target.value)}><option value="balanced">Balanced performance</option><option value="deadline">On-time clearance</option><option value="congestion">Queue congestion</option><option value="walking">Walking distance</option></select></label>
        <label>Stress samples per strategy<input type="number" required min={3} max={10} value={Number.isNaN(samples)?'':samples} onChange={e=>setSamples(e.target.valueAsNumber)}/></label>
        <label>Worst-case emphasis · {Math.round(risk*100)}%<input type="range" min={0} max={1} step={.05} value={risk} onChange={e=>setRisk(e.target.valueAsNumber)}/></label>
        <label className="check-label"><input type="checkbox" checked={mixed} onChange={e=>setMixed(e.target.checked)}/> Stress-test mixed office closures</label>
        <fieldset className="strategy-picker"><legend>Candidate strategies (at least two) <HelpButton topic="routeStrategies"/></legend>{(Object.entries(STRATEGY_LABEL) as [Strategy,string][]).map(([id,name])=><label key={id} className="strategy-check"><input type="checkbox" checked={strategies.includes(id)} onChange={e=>setStrategies(a=>e.target.checked?[...a,id]:a.filter(v=>v!==id))}/>{name}</label>)}</fieldset>
        <button className="button button--primary" disabled={busy||strategies.length<2}><FlaskConical size={16}/>{busy?'Evaluating paired scenarios…':'Find robust strategy'}</button>
      </fieldset></form><ErrorNote error={error}/>
    </section><section className="panel service-card" aria-live="polite"><div className="service-card-heading"><ShieldCheck size={22}/><div><h2>Counterfactual comparison <HelpButton topic="advisor"/></h2><p>Matched stress scenarios, multi-objective utility and separate confirmation seeds.</p></div></div>
      {result?<>
        <div className="advisor-recommendation"><span className="case-ref">Recommended for this objective</span><h2>{result.winner?STRATEGY_LABEL[result.winner]:'No verified recommendation'}</h2><p>{result.verification.passed}/{result.verification.total} runs passed checks · {result.samples.length} selection scenarios · {result.holdout_samples.length} confirmation scenarios.</p>
          {result.recommendation&&result.holdout.find(x=>x.strategy===result.winner)?.verified&&<button className="button button--primary" onClick={()=>onApply(result.recommendation!,result.policy_id)}>Use in simulation <ArrowRight size={16}/></button>}
        </div>
        <div className="policy-result-meta">{Object.entries(result.weights).map(([key,val])=><span key={key}>{key.replaceAll('_',' ')} {Math.round(val*100)}%</span>)}<span>Risk {Math.round(result.risk*100)}%</span></div>
        {result.training_overlap&&<p className="service-notice">Active Q-learning training seeds overlap this evaluation.</p>}
        {result.policy_id&&<p className="service-hint">Frozen Q-policy: {result.policy_id}</p>}
        <h3>Selection ranking <HelpButton topic="advisorRank"/></h3><div className="advisor-ranks">{result.ranking.map(r=><article className="intel-section" key={r.strategy}>
          <header><strong>{STRATEGY_LABEL[r.strategy]}</strong><span>{result.pareto.includes(r.strategy)?'Pareto-efficient':r.verified?'Verified':'Failed checks'}</span><b>{r.utility.toFixed(1)}</b></header>
          <meter value={Math.max(0,Math.min(100,r.utility))} min={0} max={100}/><div className="advisor-score-grid"><span><small>On time</small>{r.on_time_pct}%</span><span><small>Completion</small>{r.completion_pct}%</span><span><small>Wait</small>{r.mean_wait.toFixed(1)} min</span><span><small>Walk</small>{r.mean_walk.toFixed(0)}</span></div>
          <div className="stress-markers" aria-label="Individual scenario utilities">{r.scores.map((score,i)=><div key={i} title={'Sample '+(i+1)+': '+score.toFixed(1)}><i style={{height:score+'%'}}/></div>)}</div>
          <small>Mean utility {r.mean_utility.toFixed(1)} · worst {r.worst_utility.toFixed(1)} · worst on-time {r.worst_on_time_pct}%</small></article>)}</div>
        <h3>Independent-seed confirmation <HelpButton topic="confirmation"/></h3><div className="intel-detail-grid">{result.holdout.map(r=><article className="intel-section" key={r.strategy}><h3>{STRATEGY_LABEL[r.strategy]}</h3><div className="intel-kpis"><div><small>Utility</small><strong>{r.utility.toFixed(1)}</strong></div><div><small>On-time</small><strong>{r.on_time_pct}%</strong></div></div><p className="service-hint">{r.verified?'All runs verified':'Invariant failure'}</p></article>)}</div>
        <p className="service-hint">{result.note} Pareto-efficient means not dominated across on-time rate, completion, mean wait and walking distance.</p>
        <button className="button button--secondary" onClick={()=>downloadData('campusflow-strategy-advisor.json',result)}><Download size={16}/> Export all scenarios and results</button>
      </>:<p className="service-notice">Choose candidate strategies and run the advisor.</p>}
    </section></div>
}
