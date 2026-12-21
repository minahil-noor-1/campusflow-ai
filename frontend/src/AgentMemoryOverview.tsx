import { useState } from 'react'
import { Database, RefreshCw } from 'lucide-react'
import { HelpButton } from './Help'
import { readableError, serviceApi } from './serviceModel'
import { Stat } from './LabCharts'

type Counts={episodes:number;helpful:number;unclear:number;unrated:number}
type Group=Counts & {role:string;service:string;extended_audit:boolean}
type Inventory={storage:string;scope:string;totals:Counts;groups:Group[]}
const roleNames:Record<string,string>={intake:'Student request',staff:'Staff review',planner:'Semester plan'}
export function AgentMemoryOverview(){
  const [data,setData]=useState<Inventory|null>(null)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [role,setRole]=useState('all')
  async function refresh(){
    setBusy(true);setError('')
    try{setData(await serviceApi<Inventory>('/agents/memory'))}catch(e){setError(readableError(e))}finally{setBusy(false)}
  }
  return <details className="agent-details memory-overview" onToggle={e=>{if(e.currentTarget.open&&!data&&!busy)void refresh()}}>
    <summary><Database size={16}/> Long-term feedback memory <HelpButton topic="longMemory"/></summary>
    <div className="memory-overview-body">
      <p className="service-hint">Local SQLite totals, grouped by agent role and service. No student text or identities are displayed.</p>
      <div className="service-inline"><button type="button" className="button button--secondary" disabled={busy} onClick={()=>void refresh()}><RefreshCw size={14}/>{busy?'Loading…':'Refresh memory'}</button></div>
      {error&&<p className="service-error" role="alert">{error}</p>}
      {data&&<>
        <div className="lab-stat-grid">{([['Episodes',data.totals.episodes],['Helpful',data.totals.helpful],['Needs clarification',data.totals.unclear],['Unrated',data.totals.unrated]] as const).map(([label,value])=><Stat key={label} label={label} value={value}/>)}</div>
        <label className="service-field memory-filter">Agent role<select value={role} onChange={e=>setRole(e.target.value)}><option value="all">All roles</option>{Object.entries(roleNames).map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label>
        {data.groups.filter(g=>role==='all'||g.role===role).length>0?<div className="lab-table-wrap" tabIndex={0} aria-label="Feedback memory groups"><table className="lab-table"><thead><tr><th>Role</th><th>Service</th><th>Episodes</th><th>Helpful</th><th>Unclear</th><th>Unrated</th><th>Next evidence check</th></tr></thead><tbody>{data.groups.filter(g=>role==='all'||g.role===role).map(g=><tr key={g.role+g.service}><th>{roleNames[g.role]||g.role}</th><td>{g.service.replaceAll('_',' ')}</td><td>{g.episodes}</td><td>{g.helpful}</td><td>{g.unclear}</td><td>{g.unrated}</td><td>{g.role==='planner'?(g.unclear>=2&&g.unclear>g.helpful?'Feedback warning':'Standard validation'):g.extended_audit?'Expanded evidence audit':'Standard evidence audit'}</td></tr>)}</tbody></table></div>:<p className="service-notice">No recorded analyses for this role. Run an agent co-pilot to create a feedback episode.</p>}
      </>}
    </div>
  </details>
}
