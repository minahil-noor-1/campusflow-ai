import { HelpButton } from './Help'
import type { ReactNode } from 'react'
import { Download, ShieldCheck, AlertTriangle } from 'lucide-react'
import { STRATEGY_LABEL } from './model'
import { downloadData, csvRows, type Comparison, type Scenario, type Summary } from './LabModel'

export function Exports({ name, data, rows }: { name:string; data:unknown; rows?:Record<string,unknown>[] }) {
  return <div className="service-inline lab-exports">
    <button type="button" className="button button--secondary" onClick={() => downloadData(name+'.json', data)}><Download size={15}/> Export JSON</button>
    {rows && <button type="button" className="button button--secondary" onClick={() => downloadData(name+'.csv', csvRows(rows), true)}><Download size={15}/> Export CSV</button>}
  </div>
}

export function Verification({ result }: {result:Comparison}) {
  const verified = result.verification.passed===result.verification.total
  return <div className={`lab-verification ${verified ? '' : 'lab-verification--warning'}`}>
    {verified ? <ShieldCheck size={18}/> : <AlertTriangle size={18}/>}
    <div><strong>{result.verification.passed}/{result.verification.total} runs passed invariant checks</strong>
    <small>{verified ? 'Approval dependencies, desk membership, event order and closure safety.' : result.verification.violations.join('; ')}</small>
    {result.training_overlap && <p className="service-error">Some seeds overlap Q-policy training. Do not interpret this comparison as held-out evaluation.</p>}</div>
  </div>
}

export function SummaryTable({ rows }: { rows:Summary[] }) {
  return <div className="lab-table-wrap" tabIndex={0} aria-label="Strategy result table"><table className="lab-table"><thead><tr>
    <th>Strategy</th><th>On time</th><th>Complete</th><th>Blocked</th><th>Unfinished</th><th>Wait (min)</th><th>Walk</th><th>Learned choices</th>
  </tr></thead><tbody>{rows.map(r=><tr key={r.strategy}><th>{STRATEGY_LABEL[r.strategy]}</th><td>{r.on_time_pct}%</td><td>{r.completed_pct}%</td><td>{r.blocked_pct}%</td><td>{r.unfinished_pct}%</td><td>{r.mean_wait}</td><td>{r.mean_walk}</td><td>{r.learned_pct == null ? '—' : r.learned_pct+'%'}</td></tr>)}</tbody></table></div>
}

export function PairedTable({ result }: {result:Comparison}) {
  if (!result.paired.length) return null
  return <section className="lab-block">
    <h3>Matched-seed differences <HelpButton topic="paired"/></h3><p className="service-hint">On-time rate difference versus {STRATEGY_LABEL[result.paired[0].baseline]}. Descriptive 95% paired bootstrap intervals (1,000 resamples). Few seeds give limited uncertainty estimates.</p>
    <div className="lab-table-wrap" tabIndex={0}><table className="lab-table"><thead><tr><th>Strategy</th><th>Change (pp)</th><th>95% interval (pp)</th><th>Seed pairs</th></tr></thead><tbody>
      {result.paired.map(row=><tr key={row.strategy}><th>{STRATEGY_LABEL[row.strategy]}</th><td className={row.delta_pp>0?'lab-positive':row.delta_pp<0?'lab-negative':''}>{row.delta_pp>0?'+':''}{row.delta_pp}</td><td>{row.interval?row.interval.join(' to '):'Not estimated'}</td><td>{row.pairs}</td></tr>)}
    </tbody></table></div>
  </section>
}

export function Stat({label,value,description}: {label:string;value:ReactNode;description?:string}) {
  return <div className="lab-stat"><span>{label}</span><strong>{value}</strong>{description&&<small>{description}</small>}</div>
}

type Series = { name:string; values:number[] }
const PALETTE = ['var(--accent)', 'var(--mint)', 'var(--amber)', 'var(--danger)']
export function LineChart({ title, labels, series, percent=false, xLabel }: {title:string;labels:string[];series:Series[];percent?:boolean;xLabel:string}) {
  const width = 560, height = 222, left = 51, right = 45, top=15, bottom=36
  const vals = series.flatMap(s=>s.values)
  const low = percent ? 0 : Math.floor(Math.min(0, ...vals))
  const high = percent ? 100 : Math.max(low+1,Math.ceil(Math.max(0,...vals)))
  const x = (i:number) => left+(width-left-right)*i/Math.max(1,labels.length-1)
  const y = (v:number) => top+(height-top-bottom)*(high-v)/(high-low)
  const tickStep=Math.ceil(labels.length/5)
  const labelIndices = labels.map((_,i)=>i).filter(i => labels.length<=6 || i===0 || i===labels.length-1 || (i%tickStep===0 && labels.length-1-i>=tickStep))
  return <section className="lab-chart"><h3>{title} <HelpButton topic="charts"/></h3>
    <div className="lab-chart-viewport" tabIndex={0} aria-label={title+' chart scroll'}><svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={title}>
      {[0,1,2,3,4].map(i=>{const value=low+(high-low)*i/4;return <g key={i}><line x1={left} y1={y(value)} x2={width-right} y2={y(value)} stroke="var(--line)" strokeDasharray="3 4"/>
      <text x={left-7} y={y(value)+4} textAnchor="end" className="lab-axis">{Number(value.toFixed(1))}{percent?'%':''}</text></g>})}
      {labelIndices.map(i=><text key={i} x={x(i)} y={height-17} textAnchor="middle" className="lab-axis">{labels[i]}</text>)}
      <text x={width/2} y={height-2} textAnchor="middle" className="lab-axis">{xLabel}</text>
      {series.map((s,j)=><g key={s.name}><polyline points={s.values.map((v,i)=>`${x(i)},${y(v)}`).join(' ')} fill="none" stroke={PALETTE[j%PALETTE.length]} strokeWidth="2.5" strokeLinejoin="round"/>
        {s.values.map((v,i)=><circle key={i} cx={x(i)} cy={y(v)} r="3.2" fill={PALETTE[j%PALETTE.length]} stroke="var(--panel)" strokeWidth="1"><title>{s.name} · {labels[i]}: {v}{percent?'%':''}</title></circle>)}</g>)}
    </svg></div><div className="lab-legend">{series.map((s,j)=><span key={s.name}><i style={{background:PALETTE[j%PALETTE.length]}}/>{s.name}</span>)}</div>
  </section>
}

export function ScenarioFields({ scenario, change, controls=true }: { scenario:Scenario; change:(next:Scenario)=>void; controls?:boolean }) {
  const number = (key: 'seed'|'students'|'deadline'|'service_scale'|'pace_scale'|'capacity_delta', label:string,min:number,max:number,step=1) =>
    <label>{label}<input required type="number" min={min} max={max} step={step} value={Number.isNaN(scenario[key])?'':scenario[key]}
      onChange={e=>change({...scenario,[key]:e.target.valueAsNumber})}/></label>
  return <><div className="service-form-grid">
    <label>Arrival pattern<select value={scenario.preset} onChange={e=>change({...scenario,preset:e.target.value})}><option value="standard">Regular arrivals</option><option value="peak">Peak arrivals</option></select></label>
    <label>Office disruption<select value={scenario.incident} onChange={e=>change({...scenario,incident:e.target.value})}><option value="none">None</option><option value="finance_closure">Finance closes</option><option value="library_closure">Library closes</option><option value="registrar_closure">Registrar closes</option></select></label>
    {number('students','Students',4,36)}{number('deadline','Deadline from 09:00 (min)',20,220)}{number('seed','Starting seed',0,999999)}
  </div>{controls&&<details className="agent-details lab-conditions"><summary>Operating conditions <HelpButton topic="conditions"/></summary>
    <div className="service-form-grid lab-operating">{number('service_scale','Service duration multiplier',.5,2,.05)}{number('pace_scale','Walking speed multiplier',.5,2,.05)}{number('capacity_delta','Counter change per desk',-1,2)}</div></details>}</>
}
