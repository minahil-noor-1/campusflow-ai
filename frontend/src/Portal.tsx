import { useEffect, useState } from 'react'
import { BookOpen, GraduationCap, UsersRound, ClipboardList, CalendarDays, Inbox, Network, FileSearch } from 'lucide-react'
import { ToolNavigation, ToolPanel, WorkspaceHeader, type ToolGroup } from './Help'
import { routeTool, setToolRoute, replaceToolRoute, activeMode, SERVICE_TOOLS } from './navigation'
import { KnowledgeGraph } from './KnowledgeGraph'
import { Planner } from './Planner'
import { PolicyDesk } from './PolicyDesk'
import { ErrorNote, Requests } from './Requests'
import { StaffDesk } from './StaffDesk'
import { readableError, serviceApi, storeReceipts, storedReceipts, type Catalog, type CreatedCase, type Receipt } from './serviceModel'

const GROUPS:ToolGroup[]=[
  {id:'student',label:'Student',topic:'student',icon:GraduationCap,tools:[
    {id:'requests',icon:ClipboardList,label:'Requests & tracking',topic:'requests'},
    {id:'planner',icon:CalendarDays,label:'Semester planner',topic:'planner'}]},
  {id:'staff',label:'Staff',topic:'staff',icon:UsersRound,tools:[
    {id:'staff',icon:Inbox,label:'Staff desk',topic:'reviewQueue'}]},
  {id:'knowledge',label:'Knowledge',topic:'knowledge',icon:BookOpen,tools:[
    {id:'policy',icon:FileSearch,label:'Policy desk',topic:'policy'},
    {id:'knowledge',icon:Network,label:'Knowledge graph',topic:'graph'}]},
]
type Tab='requests'|'planner'|'staff'|'policy'|'knowledge'

export function Portal({active:workspaceActive=true}:{active?:boolean}) {
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [error, setError] = useState('')
  const [tab, setTab] = useState<Tab>(()=>routeTool('services',SERVICE_TOOLS)||'requests')
  const [visited,setVisited]=useState<Tab[]>([tab])
  function selectTab(id:string,link=true){const next=SERVICE_TOOLS.find(t=>t===id);if(!next)return;setTab(next);setVisited(v=>v.includes(next)?v:[...v,next]);if(link)setToolRoute('services',next)}
  useEffect(()=>{function route(){if(activeMode()!=='services')return;const next=routeTool('services',SERVICE_TOOLS);if(next)selectTab(next,false);else replaceToolRoute('services',tab)}
    route();window.addEventListener('hashchange',route);return()=>window.removeEventListener('hashchange',route)},[tab])
  const [receipts, setReceipts] = useState(storedReceipts)
  const [active, setActive] = useState<Receipt | null>(null)

  async function load(signal?: AbortSignal) {
    setError('')
    try { setCatalog(await serviceApi<Catalog>('/catalog', { signal })) }
    catch (reason) { if (!signal?.aborted) setError(readableError(reason)) }
  }

  useEffect(() => {
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [])

  function created(result: CreatedCase) {
    const receipt = { id: result.case.id, key: result.receipt, service: result.case.service }
    setReceipts(previous => {
      const next = [receipt, ...previous.filter(item => item.id !== receipt.id)].slice(0, 40)
      storeReceipts(next)
      return next
    })
    setActive(receipt)
    selectTab('requests')
  }

  return <main className="workspace portal">
    <WorkspaceHeader title="Campus services" description="Submit requests, plan semesters, review cases and consult campus policies." icon={GraduationCap} topic="services"/>
    <ToolNavigation groups={GROUPS} value={tab} onChange={selectTab} label="Service workspace" scope="service"/>
    <ErrorNote error={error} />
    {error && !catalog && <button className="button button--secondary" onClick={() => void load()}>Retry service desk</button>}
    {!catalog && !error && <section className="panel loading">Loading campus services…</section>}
    <ToolPanel scope="service" id="requests" active={tab==='requests'}>{catalog&&visited.includes('requests')&&<Requests catalog={catalog} receipts={receipts} active={active} select={setActive} onCreated={created}/>}</ToolPanel>
    <ToolPanel scope="service" id="planner" active={tab==='planner'}>{catalog&&visited.includes('planner')&&<Planner catalog={catalog} onCreated={created}/>}</ToolPanel>
    <ToolPanel scope="service" id="staff" active={tab==='staff'}>{catalog&&visited.includes('staff')&&<StaffDesk catalog={catalog} active={workspaceActive&&tab==='staff'}/>}</ToolPanel>
    <ToolPanel scope="service" id="policy" active={tab==='policy'}>{catalog&&visited.includes('policy')&&<PolicyDesk catalog={catalog}/>}</ToolPanel>
    <ToolPanel scope="service" id="knowledge" active={tab==='knowledge'}>{catalog&&visited.includes('knowledge')&&<KnowledgeGraph catalog={catalog}/>}</ToolPanel>
  </main>
}
