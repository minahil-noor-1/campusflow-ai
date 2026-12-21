import { HelpButton } from './Help'
import { useEffect, useRef, useState } from 'react'
import { ArrowRight, BookOpen, BrainCircuit, Check, CircleCheck, ClipboardCheck, Database, GitBranch, LoaderCircle, Network, Route, Search, ShieldCheck, Square, ThumbsDown, ThumbsUp, WandSparkles } from 'lucide-react'
import { readableError, serviceApi, timeOf, type Catalog, type PlanInput, type PlanReport } from './serviceModel'

type Role = 'intake' | 'planner' | 'staff'
const STAGES = [
  { id: 'orient', name: 'Understand', icon: Search },
  { id: 'evidence', name: 'Retrieve', icon: BookOpen },
  { id: 'plan', name: 'Plan', icon: GitBranch },
  { id: 'reflect', name: 'Verify', icon: ShieldCheck },
  { id: 'handoff', name: 'Handoff', icon: ClipboardCheck },
] as const
type Stage = typeof STAGES[number]['id']
interface Step {
  type: 'step'
  stage: Stage
  state: 'working' | 'done'
  detail: string
  tool: string
  transport: string
}
interface Source {
  id: string
  title: string
  section: string
  version: string
  text: string
  document: string
}
interface Alternative {
  objective: string
  label: string
  plan: PlanInput
  report: PlanReport
  credits: number
  kept: number
  days: number
  gap_minutes: number
  omitted: string[]
}
interface AgentResult {
  role: Role
  working_memory?: {scope:string|null; role:Role; stored:false; evidence_ids:string[]; evidence_intents:string[]; checks:Record<string,number|boolean>}
  service?: string | null
  service_name?: string
  candidates?: { id: string; name: string; matches: string[]; score: number[]; similarity?:number; prototype?:string; concepts?:string[] }[]
  routing_reason?:string
  routing_method?:string
  route?: string[]
  route_verified?: boolean
  checklist?: string[]
  target_hours?: number
  sources?: Source[]
  reflection?: { initial: number; recovered: string[]; final: number; missing: string[] }
  feedback?: { helpful: number; unclear: number }
  memory_warning?: boolean
  token?: string
  llm?: { status: 'verified' | 'fallback'; model?: string; tool?: string; intent?: string; notice?: string; sources?: Source[]; agreement?:{attempted:number;valid:number;votes:{id:string;intent:string;votes:number}[]} } | null
  initial?: PlanReport
  prerequisites?: { code: string; missing: string[] }[]
  alternatives?: Alternative[]
  expanded?: number
  eligible?: number
  beam_width?: number
  history?: { cases: number; approved: number; information_requested: number; declined: number; scope: string }
  current_desk?: string
  next_desk?: string | null
  plan_check?: PlanReport | null
  draft?: string
}
type AgentEvent = Step | { type: 'result'; result: AgentResult } | { type: 'error'; message: string }

interface Props {
  role: Role
  path: string
  body: object
  catalog: Catalog
  disabled?: boolean
  onService?: (service: string) => void
  onPlan?: (plan: PlanInput, report: PlanReport) => void
  onDraft?: (note: string) => void
}

const TITLES = {
  intake: { title: 'Request co-pilot', description: 'Identify the service, retrieve evidence and verify the review route.', button: 'Analyze request' },
  planner: { title: 'Planning co-pilot', description: 'Explore multiple timetable options and repair invalid selections.', button: 'Explore alternative plans' },
  staff: { title: 'Review co-pilot', description: 'Check requirements, prior outcomes and the current handoff.', button: 'Analyze this case' },
}

export function AgentAssistant({ role, path, body, catalog, disabled, onService, onPlan, onDraft }: Props) {
  const description = TITLES[role]
  const [events, setEvents] = useState<Step[]>([])
  const [result, setResult] = useState<AgentResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [method, setMethod] = useState('hybrid')
  const [useLLM, setUseLLM] = useState(false)
  const [consensus, setConsensus] = useState(false)
  const [rating, setRating] = useState<'helpful' | 'unclear' | ''>('')
  const [saving, setSaving] = useState(false)
  const controller = useRef<AbortController | null>(null)
  const requestSignature = JSON.stringify({ path, body })
  const logRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    controller.current?.abort()
    controller.current = null
    setEvents([])
    setResult(null)
    setBusy(false)
    setError('')
    setRating('')
    setSaving(false)
    return () => { controller.current?.abort(); controller.current = null }
  }, [requestSignature])

  useEffect(() => {
    if (busy && logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight
  }, [events.length, busy])

  async function run() {
    controller.current?.abort()
    const active = new AbortController()
    controller.current = active
    setEvents([])
    setResult(null)
    setBusy(true)
    setError('')
    setRating('')
    try {
      const headers = new Headers({ 'Content-Type': 'application/json' })
      const response = await fetch(`/api/services/agents${path}`, {
        method: 'POST', headers, signal: active.signal,
        body: JSON.stringify(role === 'planner' ? body : { ...body, ...(role === 'intake' ? { method } : {}), use_llm: useLLM, use_consensus: useLLM && consensus }),
      })
      if (!response.ok) {
        const payload = await response.json()
        throw new Error(typeof payload.detail === 'string' ? payload.detail : 'Check the analysis input.')
      }
      if (!response.body) throw new Error('Streaming is unavailable in this browser.')
      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let completed = false
      function consume(line: string) {
        if (!line.trim() || active.signal.aborted) return
        const event = JSON.parse(line) as AgentEvent
        if (event.type === 'step') setEvents(previous => [...previous, event])
        else if (event.type === 'result') { completed = true; setResult(event.result) }
        else throw new Error(event.message)
      }
      try {
        while (true) {
          const chunk = await reader.read()
          if (chunk.done) break
          buffer += decoder.decode(chunk.value, { stream: true })
          const lines = buffer.split('\n')
          buffer = lines.pop() ?? ''
          for (const line of lines) consume(line)
        }
        consume(buffer + decoder.decode())
      } finally { await reader.cancel().catch(() => {}) }
      if (!completed && !active.signal.aborted) throw new Error('Analysis ended before a result was received.')
    } catch (reason) {
      if (!active.signal.aborted) setError(readableError(reason))
    } finally {
      if (controller.current === active) { controller.current = null; setBusy(false) }
    }
  }

  function stop() {
    controller.current?.abort()
    controller.current = null
    setBusy(false)
    setError('Analysis stopped. You can run it again or continue manually.')
  }

  async function rate(value: 'helpful' | 'unclear') {
    if (!result?.token) return
    setSaving(true)
    try {
      await serviceApi('/agents/feedback', { body: { token: result.token, rating: value } })
      setRating(value)
    } catch (reason) { setError(readableError(reason)) }
    finally { setSaving(false) }
  }

  return <section className="agent-assistant" aria-label={description.title}>
    <header className="agent-heading">
      <div className="agent-emblem"><BrainCircuit size={23} /></div>
      <div><h3>{description.title} <HelpButton topic={role==='intake'?'copilotIntake':role==='planner'?'copilotPlanner':'copilotStaff'}/></h3><p>{description.description}</p></div>
      <span className={`agent-engine ${useLLM ? 'agent-engine--online' : ''}`}><i />{useLLM ? 'Optional LLM' : 'Offline engine'}</span>
    </header>
    <div className="agent-controls">
      <div className="agent-options">
        {role === 'intake' && <label>Evidence<select value={method} disabled={busy || disabled} onChange={e => setMethod(e.target.value)}>
          <option value="hybrid">Offline hybrid vector search</option><option value="local">Local text search</option><option value="semantic">Optional Chroma search</option>
        </select></label>}
        {role !== 'planner' && catalog.llm_ready && <label className="check-label"><input type="checkbox" checked={useLLM} disabled={busy || disabled} onChange={e => setUseLLM(e.target.checked)} /> Use free LLM on public policy only</label>}
        {useLLM && <label className="check-label"><input type="checkbox" checked={consensus} disabled={busy||disabled} onChange={e=>setConsensus(e.target.checked)}/> Require agreement (3 samples; up to 6 provider calls)</label>}
      </div>
      {busy ? <button type="button" className="button button--secondary" onClick={stop}><Square size={14} /> Stop</button> :
        <button type="button" className="button button--primary" disabled={disabled} onClick={() => void run()}><WandSparkles size={15} />{description.button}</button>}
    </div>
    {useLLM && <p className="agent-subtle">Only fixed public catalog content goes to OpenRouter. Request text, course history and student details stay local.</p>}
    {(events.length > 0 || busy) && <>
      <div className="agent-section-label"><h4>Agent workflow <HelpButton topic="toolActivity"/></h4></div><div className="agent-workflow" aria-label="Live agent workflow">
        {STAGES.map(({ id, name, icon: Icon }) => {
          const recent = [...events].reverse().find(event => event.stage === id)
          const state = recent?.state === 'done' ? 'done' : recent && busy ? 'working' : recent ? 'stopped' : 'idle'
          return <div className={`agent-node agent-node--${state}`} key={id} title={recent?.detail ?? name}>
            <span className="agent-node-icon">{state === 'done' ? <Check size={16} /> : <Icon size={19} />}</span>
            <strong>{name}</strong>
            <small>{state === 'done' ? 'Done' : state === 'working' ? 'Working' : state === 'stopped' ? 'Stopped' : result ? 'Skipped' : 'Pending'}</small>
          </div>
        })}
      </div>
      <div className="agent-activity" ref={logRef} role="log" aria-label="Agent tool activity">
        {events.map((event, index) => <div className="agent-log-row" key={index}>
          <span className={`agent-log-dot agent-log-dot--${event.state}`}>{event.state === 'done' ? <Check size={11} /> : <ArrowRight size={11} />}</span>
          <div><strong>{event.detail}</strong>{(event.tool || event.transport) && <small>{[event.tool, event.transport].filter(Boolean).join(' · ')}</small>}</div>
        </div>)}
        {busy && <div className="agent-wait"><LoaderCircle size={15} /> Waiting for the next tool result…</div>}
      </div>
    </>}
    {error && <p className="service-error" role="alert">{error}</p>}
    {result && <div className="agent-result">
      {role === 'planner' ? <PlannerResult result={result} onPlan={onPlan} /> : <ServiceResult result={result} catalog={catalog} onService={onService} onDraft={onDraft} />}
      {result.working_memory && <details className="agent-details working-memory"><summary>Short-term working memory <HelpButton topic="workingMemory"/></summary><p>Current analysis only · not saved to feedback storage.</p><dl className="memory-checks">{Object.entries(result.working_memory.checks).map(([key,value])=><div key={key}><dt>{key.replaceAll('_',' ')}</dt><dd>{typeof value==='boolean'?(value?'Yes':'No'):value}</dd></div>)}</dl>{result.working_memory.evidence_ids.length>0&&<><p>Verified evidence IDs</p><div className="memory-source-ids">{result.working_memory.evidence_ids.map(id=><code key={id}>{id}</code>)}</div><p>Evidence categories: {result.working_memory.evidence_intents.join(', ')}</p></>}</details>}
      {result.feedback && <div className="agent-memory">
        <Database size={17} /><div><strong>Local feedback memory <HelpButton topic="longMemory"/></strong><small>{result.feedback.helpful} helpful · {result.feedback.unclear} unclear (previous analyses of this task)</small>
        {result.memory_warning && <p>Several prior analyses needed clarification. Double-check every selected option and missing requirement before continuing.</p>}</div>
      </div>}
      {result.token && <div className="agent-feedback">
        <span>{rating ? <><Check size={14} /> Feedback saved locally</> : 'Was this analysis useful?'}</span>
        {!rating && <div><button type="button" className="button button--secondary" disabled={saving} onClick={() => void rate('helpful')}><ThumbsUp size={14} /> Helpful</button>
          <button type="button" className="button button--secondary" disabled={saving} onClick={() => void rate('unclear')}><ThumbsDown size={14} /> Needs clarification</button></div>}
      </div>}
    </div>}
  </section>
}

function ServiceResult({ result, catalog, onService, onDraft }: { result: AgentResult; catalog: Catalog; onService?: Props['onService']; onDraft?: Props['onDraft'] }) {
  return <>
    {!result.service ? <div className="service-notice"><strong>Choose a service</strong><p>The request does not identify a single service reliably. Select one from the catalog or clarify the problem, then analyze again.</p></div> :
      <div className="agent-outcome">
        <div><small>{result.role === 'staff' ? 'Review scope' : 'Suggested service'}</small><h3>{result.service_name}</h3></div>
        {result.role === 'intake' && (result.service === 'semester_plan' ? <small>Open Semester planner to build your selection.</small> :
          <button type="button" className="button button--secondary" onClick={() => onService?.(result.service!)}>Use this service <ArrowRight size={14} /></button>)}
      </div>}
    {result.routing_reason && <p className="agent-subtle">{result.routing_reason}</p>}
    {result.candidates?.length ? <details className="agent-details" open={!result.service || undefined}>
      <summary>Matching service evidence · {result.candidates.length} <HelpButton topic="matching"/></summary>
      {result.candidates.map(candidate => <div className="agent-candidate" key={candidate.id}><div><strong>{candidate.name}</strong><small>Score: {candidate.score[0]?.toFixed(3)} · {candidate.matches.length ? candidate.matches.join(', ') : 'Prototype similarity'}</small>{candidate.concepts?.length ? <small>Concepts: {candidate.concepts.join(', ')}</small>:null}{candidate.prototype&&<small>Nearest exemplar: {candidate.prototype}</small>}</div>
        {candidate.id !== 'semester_plan' && <button type="button" className="jump-button" onClick={() => onService?.(candidate.id)}>Choose</button>}</div>)}
    </details> : null}
    {result.route && <>
      <div className="agent-route"><Route size={16} />{result.route.map((desk, i) => <span key={desk}>{i > 0 && <ArrowRight size={13} />}{catalog.desks[desk]}</span>)}</div>
      {!result.route_verified && <p className="service-error">Graph and catalog disagree. Confirm the route manually.</p>}
      <div className="agent-checklist"><h4>Evidence to verify <HelpButton topic="checklist"/></h4>
        <ul>{result.checklist?.map(line => <li key={line}>{line}</li>)}</ul><small>Checklist from the policy catalog, no documents automatically verified. Target: {result.target_hours} calendar hours.</small>
      </div>
    </>}
    {result.history && <div className="agent-history">
      <div><Database size={17} /><strong>Similar prior reviews · {result.history.scope} <HelpButton topic="priorReviews"/></strong></div>
      <div className="agent-history-grid">{[
        [result.history.cases, 'Cases'], [result.history.approved, 'Approved'], [result.history.information_requested, 'Info requested'], [result.history.declined, 'Declined'],
      ].map(([count, label]) => <div key={label}><strong>{count}</strong><small>{label}</small></div>)}</div>
      <small>Same service and desk; current case excluded. A case can have more than one action. Historical outcomes do not decide this case.</small>
      {result.history.information_requested > 0 && <p>Prior reviews required additional information. Confirm the checklist before writing a decision.</p>}
    </div>}
    {result.role === 'staff' && <>
      <p className="agent-subtle">{result.next_desk ? `If approved by the reviewer, the next desk is ${catalog.desks[result.next_desk]}.` : 'This is the final assigned desk. A reviewer must confirm the outcome.'}</p>
      {result.plan_check && <div className={`plan-feedback ${result.plan_check.valid ? 'plan-valid' : 'plan-issues'}`}>{result.plan_check.valid ? 'Submitted plan remains valid.' : result.plan_check.issues.join(' ')}</div>}
      {result.draft && <div className="agent-draft"><strong>Information-request draft <HelpButton topic="staffDecision"/></strong><p>{result.draft}</p><button type="button" className="button button--secondary" onClick={() => onDraft?.(result.draft!)}>Use draft for review <ArrowRight size={14} /></button></div>}
    </>}
    {result.reflection && <details className="agent-details">
      <summary>Evidence audit · {result.reflection.recovered.length} supplemental passages <HelpButton topic="audit"/></summary>
      <p>{result.reflection.initial} initial passages → {result.reflection.final} verified passages. {result.reflection.missing.length ? `Still missing categories: ${result.reflection.missing.join(', ')}.` : 'Requirements and process are covered.'}</p>
      {result.reflection.recovered.length > 0 && <small>Recovered: {result.reflection.recovered.join(', ')}</small>}
    </details>}
    {result.llm && <div className="agent-memory"><Network size={17} /><div><strong>{result.llm.status === 'verified' ? 'LLM tool call verified' : 'Local fallback'} <HelpButton topic="llm"/></strong>
      <small>{result.llm.status === 'verified' ? `${result.llm.model} selected ${result.llm.sources?.length} exact passages via ${result.llm.tool}.` : result.llm.notice}</small>{result.llm.agreement&&<details className="agent-details"><summary>{result.llm.agreement.valid}/{result.llm.agreement.attempted} verified samples <HelpButton topic="llm"/></summary>{result.llm.agreement.votes.map(v=><p key={v.id+v.intent}>{v.id} · {v.intent}: {v.votes}/3 votes</p>)}</details>}</div></div>}
    {result.sources && <details className="agent-details"><summary>Policy sources · {result.sources.length} <HelpButton topic="sources"/></summary>
      {result.sources.map(source => <article key={source.id} className="agent-source"><strong>{source.id} · {source.section}</strong><p>{source.text}</p>
        <a className="policy-download" href={`/api/services/documents/${source.document}`}>Source document <ArrowRight size={13} /></a></article>)}
    </details>}
  </>
}

function PlannerResult({ result, onPlan }: { result: AgentResult; onPlan?: Props['onPlan'] }) {
  return <>
    {result.initial && !result.initial.valid && <details className="agent-details" open><summary>Original plan issues · {result.initial.issues.length} <HelpButton topic="planner"/></summary>
      <ul>{result.initial.issues.map((issue, i) => <li key={i}>{issue}</li>)}</ul></details>}
    <div className="agent-search-summary"><GitBranch size={17} /><strong>{result.expanded} section extensions explored</strong><small>{result.eligible} eligible courses · beam width {result.beam_width}</small></div>
    {result.alternatives?.length ? <div className="agent-alternatives">
      {result.alternatives.map(candidate => <article key={candidate.objective} className="agent-alternative">
        <header><h4>{candidate.label}</h4><span><CircleCheck size={14} /> Valid</span></header>
        <div className="agent-alt-metrics"><div><strong>{candidate.credits}</strong><small>Credits</small></div><div><strong>{candidate.days}</strong><small>Days</small></div><div><strong>{candidate.gap_minutes}</strong><small>Gap min</small></div><div><strong>{candidate.kept}</strong><small>Kept</small></div></div>
        <details className="agent-details"><summary>{candidate.plan.selections.length} selected sections <HelpButton topic="alternatives"/></summary>
          {candidate.report.classes.map(item => <p key={item.code}>{item.code} · {item.section.id} · {item.section.day} {timeOf(item.section.start)}–{timeOf(item.section.end)}</p>)}
        </details>
        {candidate.omitted.length > 0 && <p className="agent-subtle">Original courses omitted: {candidate.omitted.join(', ')}.</p>}
        <button type="button" className="button button--secondary" onClick={() => onPlan?.(candidate.plan, candidate.report)}>Use this plan <ArrowRight size={14} /></button>
      </article>)}
    </div> : <p className="service-notice">No valid nonempty plan was found. Check your completed courses, then try again.</p>}
    <p className="agent-subtle">Bounded search compares feasible options; it does not guarantee a globally optimal timetable or mark missing prerequisites complete.</p>
  </>
}
