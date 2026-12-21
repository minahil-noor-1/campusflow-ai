import { HelpButton } from './Help'
import { useEffect, useState, type FormEvent } from 'react'
import { BrainCircuit, ChartNoAxesCombined, Download, FlaskConical, GitBranch, RotateCcw, SlidersHorizontal, Target } from 'lucide-react'
import { STRATEGY_LABEL, type Strategy } from './model'
import { readableError } from './serviceModel'
import { DEFAULT_SCENARIO, FACTOR_LABEL, INCIDENT_LABEL, downloadData, labApi, type Calibration, type Comparison, type Policy, type Scenario, type Sweep } from './LabModel'
import { Exports, LineChart, PairedTable, ScenarioFields, Stat, SummaryTable, Verification } from './LabCharts'

function ErrorMessage({error}:{error:string}) { return error ? <div role="alert" className="service-error">{error}</div> : null }

export function LearningLab() {
  const [policy,setPolicy] = useState<Policy|null>(null)
  const [episodes,setEpisodes] = useState(180)
  const [seed,setSeed] = useState(700000)
  const [busy,setBusy] = useState('')
  const [error,setError] = useState('')
  const [evaluation,setEvaluation] = useState<{policy_id:string; total_runs:number; groups:(Comparison&{incident:string})[]}|null>(null)
  async function refresh() {
    try { setPolicy(await labApi<Policy>('/policy')) } catch(e) { setError(readableError(e)) }
  }
  useEffect(()=>{void refresh()},[])
  async function runTraining(e:FormEvent) {
    e.preventDefault(); setBusy('training'); setError('')
    try { setPolicy(await labApi<Policy>('/train',{episodes,seed_start:seed})); setEvaluation(null) }
    catch(e) { setError(readableError(e)) }
    finally { setBusy('') }
  }
  async function reset() {
    if(!window.confirm('Restore the bundled policy? This replaces only your locally trained Q-policy, not campus case records.')) return
    setBusy('reset');setError('')
    try { setPolicy(await labApi<Policy>('/policy/reset',{}));setEvaluation(null) } catch(e){setError(readableError(e))} finally{setBusy('')}
  }
  async function heldout() {
    setBusy('evaluation');setError('')
    try { const result=await labApi<{policy_id:string; total_runs:number; groups:(Comparison&{incident:string})[]}>('/policy/heldout');setEvaluation(result);await refresh() }
    catch(e){setError(readableError(e))} finally{setBusy('')}
  }
  async function exportPolicy() {
    setError('')
    try { const result=await labApi<unknown>('/policy/table');downloadData('campusflow-q-policy.json',result) } catch(e){setError(readableError(e))}
  }
  return <>
    <div className="lab-layout">
      <section className="panel service-card lab-controls">
        <div className="service-card-heading"><BrainCircuit size={21}/><div><h2>Train a routing policy <HelpButton topic="learning"/></h2><p>Offline tabular Q-learning</p></div></div>
        <form className="service-form" onSubmit={runTraining}>
          <fieldset className="planner-fields" disabled={!!busy}>
            <label>Training episodes<input required type="number" min={20} max={300} step={1} value={Number.isNaN(episodes)?'':episodes} onChange={e=>setEpisodes(e.target.valueAsNumber)}/></label>
            <label>First training seed<input required type="number" min={700000} max={899700} step={1} value={Number.isNaN(seed)?'':seed} onChange={e=>setSeed(e.target.valueAsNumber)}/></label>
            <p className="service-hint">Reserved training range: 700000–899999. Each episode runs the actual campus model with varied load, deadline and disruption.</p>
            <button className="button button--primary" disabled={!!busy}><BrainCircuit size={16}/>{busy==='training'?'Training episodes…':'Train & activate'}</button>
          </fieldset>
        </form>
        <div className="lab-block">
          <h3>Active policy <HelpButton topic="activePolicy"/></h3>
          {policy?<><p className="service-notice"><strong>{policy.origin}</strong><br/><code>{policy.id}</code><br/>Seeds {policy.seed_start}–{policy.seed_start+policy.episodes-1}</p>
            <div className="service-inline"><button type="button" className="button button--secondary" disabled={!!busy} onClick={()=>void exportPolicy()}><Download size={15}/> Export Q-table</button>
              {policy.origin==='locally trained'&&<button type="button" className="button button--secondary" disabled={!!busy} onClick={()=>void reset()}><RotateCcw size={15}/> Restore bundled</button>}</div>
            {policy.notice&&<p className="service-hint">{policy.notice}</p>}
          </>:<p className="empty">Loading trained policy…</p>}
          <p className="service-hint">Training activates a new snapshot for future Q-learning runs. Existing replay data stays unchanged.</p>
        </div><ErrorMessage error={error}/>
      </section>
      <section className="panel service-card">
        <div className="service-card-heading"><GitBranch size={21}/><div><h2>Learning history <HelpButton topic="charts"/></h2><p>Measured rewards and clearance outcomes from training</p></div></div>
        {policy&&<>
          <div className="lab-stat-grid"><Stat label="Episodes" value={policy.episodes}/><Stat label="Learned states" value={policy.states}/><Stat label="State-action values" value={policy.actions}/><Stat label="Q updates" value={policy.updates.toLocaleString()}/></div>
          <div className="lab-chart-grid">
            <LineChart title="Mean reward per student" labels={policy.curve.map(p=>String(p.episode))} series={[{name:'Episode-block mean',values:policy.curve.map(p=>p.reward)}]} xLabel="Training episode"/>
            <LineChart title="Training on-time rate" labels={policy.curve.map(p=>String(p.episode))} series={[{name:'Episode-block mean',values:policy.curve.map(p=>p.on_time_pct)}]} percent xLabel="Training episode"/>
          </div>
          <div className="lab-equation"><code>Q(s,a) ← Q(s,a) + α[r + γ max Q(s′,a′) − Q(s,a)]</code><small>α = {policy.alpha} · γ = {policy.gamma} · ε decays 0.45 → 0.05. Reward penalizes elapsed time and walking distance; success adds a terminal bonus. Only legal open desks are selectable. Unseen states use a greedy fallback.</small></div>
          <p className="service-hint">Training mixes disruption severities, so fluctuations are expected. Training curves are not independent performance estimates.</p>
          <Exports name="campusflow-training" data={policy} rows={policy.training_runs.map(r=>({...r}))}/>
        </>}
      </section>
    </div>
    <section className="panel service-card lab-full">
      <div className="service-card-heading"><Target size={21}/><div><h2>Held-out policy benchmark <HelpButton topic="heldoutPolicy"/></h2><p>Static, Adaptive and Q-learning · four scenarios · four new seeds per scenario</p></div></div>
      <button type="button" className="button button--primary" disabled={!!busy||!policy} onClick={()=>void heldout()}><FlaskConical size={16}/>{busy==='evaluation'?'Evaluating…':'Run held-out benchmark'}</button>
      {evaluation&&<>
        <p className="service-hint">{evaluation.total_runs} runs · policy {evaluation.policy_id} · seeds 910000–910303 never used for training. All strategies see matched student profiles.</p>
        <div className="lab-heldout">
          {evaluation.groups.map(group=><article className="lab-block" key={group.incident}>
            <h3>{INCIDENT_LABEL[group.incident]}</h3><p className="service-hint">Seeds {group.seeds.join(', ')}</p>
            <div className="lab-bars">{group.summary.map(row=><div className="lab-bar" key={row.strategy}><span>{STRATEGY_LABEL[row.strategy]}</span><div><i style={{width:row.on_time_pct+'%'}}/></div><strong>{row.on_time_pct}%</strong></div>)}</div>
            <SummaryTable rows={group.summary}/><Verification result={group}/><PairedTable result={group}/>
          </article>)}
        </div>
        <Exports name="campusflow-heldout" data={evaluation} rows={evaluation.groups.flatMap(group=>group.runs.map(r=>({incident:group.incident,...r})))}/>
      </>}
      <p className="service-hint">The learned strategy may perform worse than heuristic baselines under some conditions. This comparison reports the measured results without selecting only favorable scenarios.</p>
    </section>
  </>
}

export function SensitivityLab() {
  const [scenario,setScenario] = useState<Scenario>({...DEFAULT_SCENARIO})
  const [factor,setFactor] = useState('students')
  const [repeats,setRepeats] = useState(4)
  const [strategies,setStrategies] = useState<Strategy[]>(['adaptive','qlearning'])
  const [result,setResult] = useState<Sweep|null>(null)
  const [metric,setMetric] = useState<'on_time_pct'|'mean_wait'|'mean_walk'>('on_time_pct')
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  async function run(e:FormEvent) {
    e.preventDefault();setBusy(true);setError('')
    try {setResult(await labApi<Sweep>('/sensitivity',{scenario,factor,repeats,strategies}))}
    catch(e){setError(readableError(e))}finally{setBusy(false)}
  }
  const metricLabel=metric==='on_time_pct'?'On-time rate':metric==='mean_wait'?'Mean queue wait (min)':'Mean distance walked (units)'
  return <div className="lab-layout">
    <section className="panel service-card">
      <div className="service-card-heading"><SlidersHorizontal size={21}/><div><h2>Sensitivity scenario <HelpButton topic="sensitivity"/></h2><p>Vary one factor while holding the others fixed</p></div></div>
      <form className="service-form" onSubmit={run}><fieldset className="planner-fields" disabled={busy}>
        <ScenarioFields scenario={scenario} change={setScenario}/>
        <label>Vary factor<select value={factor} onChange={e=>setFactor(e.target.value)}>{Object.entries(FACTOR_LABEL).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
        <label>Seeds at each level<input type="number" required min={1} max={8} value={Number.isNaN(repeats)?'':repeats} onChange={e=>setRepeats(e.target.valueAsNumber)}/></label>
        <fieldset className="strategy-picker"><legend>Compare up to 3 strategies <HelpButton topic="routeStrategies"/></legend>{Object.entries(STRATEGY_LABEL).map(([id,label])=><label key={id} className="strategy-check"><input type="checkbox" checked={strategies.includes(id as Strategy)} disabled={strategies.length>=3&&!strategies.includes(id as Strategy)} onChange={e=>setStrategies(prev=>e.target.checked?[...prev,id as Strategy]:prev.filter(s=>s!==id))}/>{label}</label>)}</fieldset>
        <button className="button button--primary" disabled={busy||strategies.length===0}><ChartNoAxesCombined size={16}/>{busy?'Running scenario sweep…':'Run sensitivity sweep'}</button>
      </fieldset></form><ErrorMessage error={error}/>
    </section>
    <section className="panel service-card">
      <div className="service-card-heading"><ChartNoAxesCombined size={21}/><div><h2>Sensitivity results <HelpButton topic="sensitivity"/></h2><p>{result?`${result.total_runs} runs · ${FACTOR_LABEL[result.factor]}`:'Matched-seed response across parameter levels'}</p></div></div>
      {result?<><div className="lab-inline-head"><span className="service-hint">Baseline factor value: <strong>{result.baseline}</strong></span><label>Metric <select value={metric} onChange={e=>setMetric(e.target.value as typeof metric)}><option value="on_time_pct">On-time rate</option><option value="mean_wait">Queue wait</option><option value="mean_walk">Walking distance</option></select></label></div>
        <LineChart title={metricLabel} labels={result.levels.map(r=>String(r.value))} xLabel={FACTOR_LABEL[result.factor]} percent={metric==='on_time_pct'} series={result.strategies.map(strategy=>({name:STRATEGY_LABEL[strategy],values:result.levels.map(level=>level.summary.find(r=>r.strategy===strategy)![metric])}))}/>
        {result.levels.map(level=><details key={level.value} className="agent-details" open={level.value===result.baseline?true:undefined}><summary>{FACTOR_LABEL[result.factor]}: {level.value}{level.value===result.baseline?' · baseline':''} · {level.verification.passed}/{level.verification.total} verified</summary><SummaryTable rows={level.summary}/><Verification result={level}/><PairedTable result={level}/></details>)}
        <Exports name="campusflow-sensitivity" data={result} rows={result.levels.flatMap(level=>level.runs.map(row=>({factor:result.factor,value:level.value,baseline:result.baseline,...row})))}/>
      </>:<p className="empty">Choose a factor and run the sweep to see its effect on performance.</p>}
    </section>
  </div>
}

export function CalibrationLab() {
  const [scenario,setScenario] = useState<Scenario>({...DEFAULT_SCENARIO,incident:'none'})
  const [repeats,setRepeats] = useState(3)
  const [strategy,setStrategy] = useState<Strategy>('adaptive')
  const [wait,setWait] = useState(8)
  const [onTime,setOnTime] = useState(85)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [result,setResult] = useState<Calibration|null>(null)
  async function run(e:FormEvent) {
    e.preventDefault();setBusy(true);setError('')
    try{setResult(await labApi<Calibration>('/calibration',{scenario,repeats,strategy,target_wait:wait,target_on_time:onTime}))}
    catch(e){setError(readableError(e))}finally{setBusy(false)}
  }
  return <div className="lab-layout">
    <section className="panel service-card">
      <div className="service-card-heading"><Target size={21}/><div><h2>Calibration targets <HelpButton topic="calibration"/></h2><p>Fit service duration and staffing to entered observations</p></div></div>
      <form className="service-form" onSubmit={run}><fieldset className="planner-fields" disabled={busy}>
        <ScenarioFields scenario={scenario} change={setScenario}/>
        <label>Strategy<select value={strategy} onChange={e=>setStrategy(e.target.value as Strategy)}>{Object.entries(STRATEGY_LABEL).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
        <div className="service-form-grid">
          <label>Target mean wait (min)<input type="number" min={0} max={150} step={.1} required value={Number.isNaN(wait)?'':wait} onChange={e=>setWait(e.target.valueAsNumber)}/></label>
          <label>Target on-time (%)<input type="number" min={0} max={100} step={.1} required value={Number.isNaN(onTime)?'':onTime} onChange={e=>setOnTime(e.target.valueAsNumber)}/></label>
          <label>Seeds per configuration<input type="number" min={1} max={6} required value={Number.isNaN(repeats)?'':repeats} onChange={e=>setRepeats(e.target.valueAsNumber)}/></label>
        </div>
        <p className="service-notice">Default targets are illustrative, not measured university data. Replace these values with actual observations if available.</p>
        <button className="button button--primary" disabled={busy}><Target size={16}/>{busy?'Fitting configurations…':'Fit and evaluate'}</button>
      </fieldset></form><ErrorMessage error={error}/>
    </section>
    <section className="panel service-card">
      <div className="service-card-heading"><Target size={21}/><div><h2>Calibration and hold-out <HelpButton topic="calibration"/></h2><p>12 parameter combinations ranked by normalized squared error</p></div></div>
      {result?<><div className="lab-stat-grid">
        <Stat label="Selected service multiplier" value={result.grid[0].service_scale}/><Stat label="Counter change" value={result.grid[0].capacity_delta}/>
        <Stat label="Calibration error" value={result.grid[0].loss.toFixed(4)}/><Stat label="Hold-out error" value={result.holdout.loss.toFixed(4)}/>
      </div><p className="service-hint">Calibration seeds {result.calibration_seeds.join(', ')} · distinct hold-out seeds {result.holdout_seeds.join(', ')}. Parameters are not automatically applied to simulation settings.</p>
        {result.training_overlap&&<p className="service-error">Q-policy training seeds overlap this calibration or hold-out batch.</p>}
        <div className="lab-table-wrap" tabIndex={0}><table className="lab-table"><thead><tr><th>Configuration</th><th>Wait</th><th>On time</th><th>Loss ↓</th></tr></thead><tbody>{result.grid.map((row,i)=><tr key={i} className={i===0?'lab-best':''}><th>{row.service_scale}× service / {row.capacity_delta>=0?'+':''}{row.capacity_delta} counter{i===0?' · best':''}</th><td>{row.mean_wait} min</td><td>{row.on_time_pct}%</td><td>{row.loss.toFixed(4)}</td></tr>)}</tbody></table></div>
        <h3>Same targets, independent simulation seeds <HelpButton topic="confirmation"/></h3>
        <div className="lab-table-wrap" tabIndex={0}><table className="lab-table"><thead><tr><th>Measurement</th><th>Wait (min)</th><th>On time</th><th>Loss</th></tr></thead><tbody>
          <tr><th>Entered targets</th><td>{result.targets.mean_wait}</td><td>{result.targets.on_time_pct}%</td><td>—</td></tr>
          <tr><th>Baseline hold-out</th><td>{result.baseline_holdout.mean_wait}</td><td>{result.baseline_holdout.on_time_pct}%</td><td>{result.baseline_holdout.loss.toFixed(4)}</td></tr>
          <tr><th>Fitted hold-out</th><td>{result.holdout.mean_wait}</td><td>{result.holdout.on_time_pct}%</td><td>{result.holdout.loss.toFixed(4)}</td></tr>
        </tbody></table></div>
        <p className="service-hint">Error = ((wait − target wait) / max(1, target wait))² + ((on-time % − target %) / 100)². A fit to illustrative targets demonstrates calibration mechanics, not validation against a real campus.</p>
        <Exports name="campusflow-calibration" data={result} rows={[...result.grid.flatMap(row=>row.runs.map(r=>({split:'calibration',service_scale:row.service_scale,capacity_delta:row.capacity_delta,...r}))),...result.holdout.runs.map(r=>({split:'fitted holdout',service_scale:result.grid[0].service_scale,capacity_delta:result.grid[0].capacity_delta,...r})),...result.baseline_holdout.runs.map(r=>({split:'baseline holdout',service_scale:result.scenario.service_scale,capacity_delta:result.scenario.capacity_delta,...r}))]}/>
      </>:<p className="empty">Enter observed targets and fit the model to compare calibration and held-out errors.</p>}
    </section>
  </div>
}
