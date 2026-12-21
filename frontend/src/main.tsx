import { useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity, ArrowDownToLine, ArrowRight, BadgeCheck, Building2, Check, ChevronDown,
  CircleAlert, Clock3, Footprints, GitBranch, GraduationCap, Hourglass, Landmark, MapPin, Radio, ShieldCheck, GitPullRequestArrow,
  Pause, Play, RotateCcw, Settings2, SkipBack, SkipForward, FlaskConical, UsersRound, X,
} from 'lucide-react'
import { HelpProvider, WorkspaceHeader, HelpButton } from './Help'
import { ProtocolMonitor } from "./ProtocolMonitor"
import { CampusMap } from './CampusMap'
import { Experiments } from './Experiments'
import { Portal } from './Portal'
import { usePlayback } from './playback'
import { getTheme, applyTheme, saveTheme, type ThemeId } from './theme'
import { ThemePicker } from './ThemePicker'
import { activeMode } from './navigation'
import {
  clock, downloadRun, getCampus, getRun, STATE_LABEL, STRATEGY_LABEL, type Campus,
  type CounterAction, type CounterDecision, type FlowEvent, type Frame, type Run, type RunConfig, type Student,
} from './model'
import './style.css'

const STRATEGY_DESC: Record<RunConfig['strategy'],string> = {
  adaptive:'React to congestion and closures.', static:'Follow the initial route.',
  greedy:'Choose the lowest estimated route cost.', aco:'Reinforce promising paths.',
  shortest:'Minimize walking distance.', deadline:'Replan with BDI and deadline estimates.',
  qlearning:'Learned Q-table; choose eligible next desks.',
}

const DEFAULT_RUN: RunConfig = {
  seed: 42, preset: 'standard', students: 14, incident: 'none',
  strategy: 'adaptive', deadline: 90, temporary_counter: false,
}

function eventName(campus: Campus, name: string) {
  const roles: Record<string, string> = { campus: 'Campus', coordinator: 'Coordinator', operator: 'Operator' }
  return campus.offices.find(office => office.id === name)?.name ?? roles[name] ?? name
}

function EventList({ events, campus, run, full = false }: { events: FlowEvent[]; campus: Campus; run: Run; full?: boolean }) {
  if (!events.length) return <p className="empty">Events will appear as the run advances.</p>
  return (
    <ol className={`event-list${full ? ' event-list--full' : ''}`}>
      {events.map(event => (
        <li key={event.id}>
          <span className={`event-dot event-dot--${event.kind}`} />
          <div>
            <p>{event.text}</p>
            <small>{eventName(campus, event.sender)} <ArrowRight size={10} /> {eventName(campus, event.receiver)}{full && <> · {event.performative.replaceAll('_', ' ')}</>}</small>
          </div>
          <time>{clock(run.start_minute + event.t)}</time>
        </li>
      ))}
    </ol>
  )
}

function Metric({ label, value, icon: Icon, note }: {
  label: string; value: string | number; icon: typeof UsersRound; note?: string
}) {
  return (
    <div className="metric">
      <span className="metric-icon"><Icon size={17} strokeWidth={1.7} /></span>
      <div><p>{label}{label==='On campus'&&<HelpButton topic="metrics"/>}</p><strong>{value}</strong>{note && <span className="metric-note">{note}</span>}</div>
    </div>
  )
}

function Inspector({ campus, run, frame, student, office, events, onStudent, onOffice }: {
  campus: Campus; run: Run; frame: Frame; student: string; office: string | null; events: FlowEvent[];
  onStudent: (id: string) => void; onOffice: (id: string) => void;
}) {
  const profile = run.profiles.find(item => item.id === student)!
  const state = frame.students.find(item => item.id === student)
  const destination = campus.offices.find(item => item.id === state?.office)
  const selectedOffice = campus.offices.find(item => item.id === office)
  const officeState = frame.offices.find(item => item.id === office)
  const incident = campus.incidents.find(item => item.id === run.config.incident)
  const summary: Record<Student['state'], string> = {
    walking: destination ? `Walking to ${destination.name}` : 'Walking',
    queued: destination ? `Waiting at ${destination.name}` : 'In queue',
    serving: destination ? `At the ${destination.name} counter` : 'At counter',
    holding: state?.reason ?? 'Waiting for reopening',
    blocked: state?.reason ?? 'Clearance blocked',
    complete: 'Clearance certificate issued',
  }
  const inspectorEvents = events.filter(event => selectedOffice ? event.office === office : event.student === student)
  const recent = inspectorEvents.slice(-3).reverse()
  const adjustment = [...inspectorEvents].reverse().find(event => event.kind === 'replanned')
  const deliberation = [...inspectorEvents].reverse().find(event => !!event.decision_trace)
  const trace = deliberation?.decision_trace
  const qEvent = [...inspectorEvents].reverse().find(event => !!event.q_trace)
  const qTrace = qEvent?.q_trace
  const officeName = (id: string) => campus.offices.find(item => item.id === id)?.name ?? id
  const deadlineMissed = state?.completed_at != null ? state.completed_at > run.config.deadline :
    frame.t >= run.config.deadline || state?.state === 'blocked'
  const plan = state?.plan ?? profile.plan

  return (
    <aside className="panel inspector" aria-label="Run inspector">
      <div className="inspector-header">
        <h2>Inspector <HelpButton topic="inspector"/></h2>
        <div className="segmented">
          <button aria-pressed={!office} onClick={() => onStudent(student)}><UsersRound size={14} /> Student</button>
          <button aria-pressed={!!office} onClick={() => onOffice(office ?? 'finance')}><Building2 size={14} /> Office</button>
        </div>
      </div>
      {selectedOffice && officeState ? (
        <>
          <label className="select-control">
            <Building2 size={15} />
            <select aria-label="Inspect office" value={selectedOffice.id} onChange={event => onOffice(event.target.value)}>
              {campus.offices.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
            </select>
            <ChevronDown size={14} />
          </label>
          <div className="office-caption">
            <p className="inspect-subtitle">{selectedOffice.service}</p>
            {officeState.closed && <span className="tag tag--alert">Closed</span>}
            {!officeState.closed && officeState.congested && <span className="tag tag--wait">Congested</span>}
          </div>
          {officeState.closed && <div className="closure-note"><CircleAlert size={15} />
            <div>{selectedOffice.name} closed {officeState.permanent ? 'for this run' : 'temporarily'}.
              {incident?.reopen != null && <> Reopens at {clock(run.start_minute + incident.reopen)}.</>}
            </div>
          </div>}
          {officeState.extra_until != null && <div className="operator-note"><ShieldCheck size={15} />
            Extra counter until {clock(run.start_minute + officeState.extra_until)}
          </div>}
          {officeState.capacity > officeState.admission_capacity && <p className="empty">The reserve counter is finishing its current service.</p>}
          <div className="office-stats">
            <div><strong>{officeState.queue.length}</strong><span>Waiting</span></div>
            <div><strong>{officeState.serving.length}/{officeState.capacity}</strong><span>Counters busy</span></div>
            <div><strong>{officeState.served}</strong><span>Served</span></div>
          </div>
          <h3>Service queue <HelpButton topic="officeQueue"/></h3>
          {officeState.queue.length || officeState.serving.length ?
            <div className="queue-list">
              {officeState.serving.map(id => <button key={id} onClick={() => onStudent(id)}>{id}<span>{officeState.closed ? 'Service paused' : 'At counter'}</span><ArrowRight size={13} /></button>)}
              {officeState.queue.map((id, index) => <button key={id} onClick={() => onStudent(id)}>{id}<span>Position {index + 1}</span><ArrowRight size={13} /></button>)}
            </div> :
            <p className="empty">{campus.workflow.includes(selectedOffice.id) || selectedOffice.fulfills ? 'No students at this office.' : 'This office has no stop in the clearance route.'}</p>
          }
        </>
      ) : (
        <>
          <label className="select-control">
            <UsersRound size={15} />
            <select aria-label="Inspect student" value={student} onChange={event => onStudent(event.target.value)}>
              {run.profiles.map(item => <option key={item.id} value={item.id}>Student {item.id}</option>)}
            </select>
            <ChevronDown size={14} />
          </label>
          <div className="inspect-status">
            <span className={`state-swatch state-swatch--${state?.state ?? 'scheduled'}`} />
            {state ? summary[state.state] : `Arrives at ${clock(run.start_minute + profile.arrival)}`}
          </div>
          <h3>Clearance route <span>{state?.approvals.length ?? 0}/{campus.workflow.length} approved</span> <HelpButton topic="route"/></h3>
          <ol className="route-list">
            {plan.map(officeId => {
              const stop = campus.offices.find(item => item.id === officeId)!
              const approved = state?.approvals.includes(stop.fulfills ?? officeId)
              const current = !approved && state?.office === officeId
              const eligible = stop.requires.every(required => state?.approvals.includes(required))
              return (
                <li key={officeId} className={approved ? 'route-done' : current ? 'route-current' : ''}>
                  <span className="route-point">{approved ? <Check size={13} /> : current ? <Footprints size={13} /> : <span />}</span>
                  <div><strong>{stop.name}</strong><small>{stop.service}</small></div>
                  <span className="route-state">{approved ? 'Approved' : current ? STATE_LABEL[state.state] : eligible ? 'Pending' : 'Prerequisites'}</span>
                </li>
              )
            })}
          </ol>
          {adjustment && <div className="replan-note"><GitPullRequestArrow size={15} />
            <div><strong>{adjustment.cause === 'closure' ? 'Rerouted after closure' : 'Rerouted around congestion'}</strong>
              <small>{adjustment.text}{adjustment.expected_finish != null && ` · Estimate ${clock(run.start_minute + adjustment.expected_finish)}`}</small>
            </div>
          </div>}
          <div className={`student-wait${deadlineMissed ? ' deadline-missed' : ''}`}>
            <Clock3 size={14} /> Clearance deadline <strong>{clock(run.start_minute + run.config.deadline)}</strong>
            {deadlineMissed && <span className="tag tag--alert">{state?.state === 'blocked' ? 'Blocked' : 'Missed'}</span>}
          </div>
          <div className="student-wait"><Clock3 size={14} /> Queue time <strong>{(state?.wait ?? 0) + (state?.queued_at == null ? 0 : frame.t - state.queued_at)} min</strong></div>
          <div className="student-wait"><Footprints size={14} /> Distance walked <strong>{Math.round(state?.walk_distance ?? 0)} units</strong></div>
          {qTrace && qEvent && <div className="bdi-inspector">
            <div className="bdi-heading"><h3><GitBranch size={14} /> Q-learning action <HelpButton topic="qAction"/></h3><span>{clock(run.start_minute + qEvent.t)}</span></div>
            <div className="bdi-layer intention"><span>Selected next desk</span><p>{officeName(qTrace.selected)} · {qTrace.method}</p>
              <p>{qTrace.queue_band.replaceAll('_', ' ')} · {qTrace.slack} min remaining</p>
            </div>
            <details open><summary>Legal actions and learned values <HelpButton topic="qAction"/></summary>
              {qTrace.actions.map(action => <div className={`bdi-candidate${action.selected ? ' bdi-candidate--selected' : ''}`} key={action.office}>
                <strong>{officeName(action.office)}</strong>
                <span>{action.q === null ? 'Unseen' : `Q = ${action.q.toFixed(3)}`} · {action.visits} training visits · {action.estimated_cost} min estimate</span>
              </div>)}
              <p className="service-hint">Frozen policy {qTrace.policy_id.slice(0,8)}. No learning during playback.</p>
            </details>
          </div>}
          {trace && deliberation && <div className="bdi-inspector">
            <div className="bdi-heading"><h3><GitBranch size={14} /> BDI decision <HelpButton topic="bdi"/></h3><span>{clock(run.start_minute + deliberation.t)}</span></div>
            <div className="bdi-layer"><span>Beliefs</span>
              <p>{trace.beliefs.approved.length} approvals recorded · {trace.beliefs.closed.length ? trace.beliefs.closed.map(officeName).join(', ') + ' closed' : 'All service desks open'}</p>
              <p>{Object.entries(trace.beliefs.queues).map(([id, count]) => `${officeName(id)} ${count}`).join(' · ')}</p>
            </div>
            <div className="bdi-layer"><span>Desire</span><p>Clearance by {clock(run.start_minute + trace.desire.deadline)} · minimize walking when feasible</p></div>
            <div className="bdi-layer intention"><span>Intention</span>
              <p>{trace.intention.stops.map(officeName).join(' → ')}</p>
              <p>Estimated {clock(run.start_minute + trace.intention.estimated_finish)} · buffered {clock(run.start_minute + trace.intention.buffered_finish)}</p>
            </div>
            <details><summary>Compare {trace.candidates.length} feasible route{trace.candidates.length === 1 ? '' : 's'} <HelpButton topic="bdi"/></summary>
              {trace.candidates.map((candidate, index) => <div className={`bdi-candidate${candidate.selected ? ' bdi-candidate--selected' : ''}`} key={index}>
                <strong>{candidate.stops.map(officeName).join(' → ')}</strong>
                <span>{candidate.distance} units · buffered {clock(run.start_minute + candidate.buffered_finish)}{candidate.selected ? ' · Selected' : ''}</span>
              </div>)}
              <p className="service-hint">Buffer reflects service duration variability and current workload.</p>
            </details>
          </div>}
        </>
      )}
      <div className="inspector-events">
        <h3>Recent activity <HelpButton topic="activity"/></h3>
        <EventList events={recent} campus={campus} run={run} />
      </div>
    </aside>
  )
}

function SetupDialog({ dialog, campus, config, onSubmit, busy }: {
  dialog: React.RefObject<HTMLDialogElement | null>; campus: Campus; config: RunConfig;
  onSubmit: (config: RunConfig) => Promise<boolean>; busy: boolean;
}) {
  const [draft, setDraft] = useState(config)
  const [failed, setFailed] = useState(false)
  useEffect(() => { setDraft(config); setFailed(false) }, [config])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFailed(false)
    if (await onSubmit(draft)) dialog.current?.close()
    else setFailed(true)
  }

  return (
    <dialog className="setup-dialog" ref={dialog} aria-labelledby="setup-heading">
      <form onSubmit={submit}>
        <div className="dialog-heading">
          <div><h2 id="setup-heading">Run setup <HelpButton topic="setup"/></h2><p>Configure arrivals, disruptions and counter allocation.</p></div>
          <button className="icon-button" aria-label="Close run setup" type="button" onClick={() => dialog.current?.close()}><X size={19} /></button>
        </div>
        <fieldset className="presets">
          <legend>Arrival pattern <HelpButton topic="arrival"/></legend>
          {campus.presets.map(preset => (
            <label className={draft.preset === preset.id ? 'chosen' : ''} key={preset.id}>
              <input type="radio" name="preset" checked={draft.preset === preset.id}
                onChange={() => setDraft({ ...draft, preset: preset.id, students: preset.students })} />
              <span><strong>{preset.name}</strong><small>{preset.description}</small></span>
            </label>
          ))}
        </fieldset>
        <div className="incident-field">
          <label>Office disruption
            <select value={draft.incident} onChange={event => setDraft({ ...draft, incident: event.target.value as RunConfig['incident'] })}>
              {campus.incidents.map(incident => <option value={incident.id} key={incident.id}>{incident.name}</option>)}
            </select>
          </label>
          <small>{campus.incidents.find(incident => incident.id === draft.incident)?.description}</small>
        </div>
        <fieldset className="run-strategies">
          <legend>Route strategy <span>7 available</span> <HelpButton topic="routeStrategies"/></legend>
          <div className="strategy-tiles">{(['adaptive','qlearning','deadline','greedy','aco','shortest','static'] as RunConfig['strategy'][]).map(id=>
            <label key={id} className={draft.strategy===id?'chosen':''}>
              <input type="radio" name="strategy" value={id} checked={draft.strategy===id} onChange={()=>setDraft({...draft,strategy:id})}/>
              <span><strong>{STRATEGY_LABEL[id]}</strong><small>{STRATEGY_DESC[id]}</small></span>
            </label>)}</div>
          {draft.strategy==='qlearning'&&<p className="service-notice">Uses the active trained policy from Experiments → Q-learning. No live API or retraining required.</p>}
        </fieldset>
        <div className="form-grid">
          <label>Deadline (minutes from 09:00)<input type="number" required min={20} max={220} step={1} value={Number.isNaN(draft.deadline) ? '' : draft.deadline} onChange={event => setDraft({ ...draft, deadline: event.target.valueAsNumber })} /></label>
          <label>Students<input type="number" required min={4} max={36} step={1} value={Number.isNaN(draft.students) ? '' : draft.students} onChange={event => setDraft({ ...draft, students: event.target.valueAsNumber })} /></label>
          <label>Random seed<input type="number" required min={0} max={999999} step={1} value={Number.isNaN(draft.seed) ? '' : draft.seed} onChange={event => setDraft({ ...draft, seed: event.target.valueAsNumber })} /></label>
        </div>
        <details className="case-details">
          <summary>Operating conditions <HelpButton topic="conditions"/></summary>
          <div className="form-grid lab-operating">
            <label>Service duration multiplier<input type="number" min={0.5} max={2} step={0.05} required value={draft.service_scale ?? 1} onChange={e => setDraft({ ...draft, service_scale: e.target.valueAsNumber })} /></label>
            <label>Walking speed multiplier<input type="number" min={0.5} max={2} step={0.05} required value={draft.pace_scale ?? 1} onChange={e => setDraft({ ...draft, pace_scale: e.target.valueAsNumber })} /></label>
            <label>Counter change per desk<input type="number" min={-1} max={2} step={1} required value={draft.capacity_delta ?? 0} onChange={e => setDraft({ ...draft, capacity_delta: e.target.valueAsNumber })} /></label>
          </div>
        </details>
        <details className="case-details" open={Object.values(draft.extra_counters||{}).some(v=>!!v)||undefined}>
          <summary>Targeted counter allocation · {Object.values(draft.extra_counters||{}).reduce<number>((a,v)=>a+(v||0),0)}/3 extra <HelpButton topic="targeted"/></summary>
          <div className="form-grid lab-operating">
            {campus.offices.filter(o=>campus.workflow.includes(o.id)||campus.workflow.includes(o.fulfills||'')).map(o=><label key={o.id}>{o.name} · extra counters
              <select value={draft.extra_counters?.[o.id]||0} onChange={e=>setDraft({...draft,extra_counters:{...draft.extra_counters,[o.id]:+e.target.value}})}>
                {[0,1,2].map(n=><option key={n} value={n} disabled={n+Object.entries(draft.extra_counters||{}).filter(([id])=>id!==o.id).reduce<number>((a,[,v])=>a+(v||0),0)>3}>{n}</option>)}
              </select></label>)}
          </div><small>Up to three total, added to the configured desk baseline.</small>
        </details>
        <label className="counter-toggle"><input type="checkbox" checked={draft.temporary_counter}
          onChange={event => setDraft({ ...draft, temporary_counter: event.target.checked })} />
          <span><strong>Negotiate a reserve counter</strong><small>Pause for approval when an office queue triggers a tender.</small></span>
        </label>
        {failed && <p className="form-error" role="alert">The run could not be prepared. Please try again.</p>}
        <div className="setup-submit"><span>Selected: <strong>{STRATEGY_LABEL[draft.strategy]}</strong></span><button type="submit" className="button button--primary" disabled={busy}><Play size={16} /> {busy ? 'Preparing run…' : 'Prepare run'}</button></div>
      </form>
    </dialog>
  )
}

function CounterReview({ decision, campus, busy, onChoose }: {
  decision: CounterDecision; campus: Campus; busy: boolean; onChoose: (action: CounterAction) => void;
}) {
  return (
    <aside id="counter-review" className="panel counter-review" aria-label="Counter approval">
      <div className="review-icon"><Radio size={22} strokeWidth={1.8} /></div>
      <h2>Counter approval <HelpButton topic="counter"/></h2>
      <p>Review the office bids and assign one reserve counter for {decision.duration} simulated minutes.</p>
      <ol className="bid-list">
        {decision.proposals.map(bid => (
          <li key={bid.office} className={bid.office === decision.winner ? 'bid-winner' : ''}>
            <div><strong>{eventName(campus, bid.office)}</strong><small>{bid.waiting} waiting{bid.office === decision.winner ? ' · Highest bid' : ''}</small></div>
            <div><strong>{bid.score.toFixed(1)}</strong><small>est. queue-min saved</small></div>
          </li>
        ))}
      </ol>
      <button className="button button--primary" disabled={busy} onClick={() => onChoose('approve')}><Check size={16} /> Approve counter</button>
      <button className="button button--secondary" disabled={busy} onClick={() => onChoose('decline')}><X size={16} /> Decline counter</button>
    </aside>
  )
}

function SimulationWorkspace({ active, theme, recommendation, clearRecommendation }: { active: boolean; theme: ThemeId; recommendation: {config:RunConfig;policyId:string|null} | null; clearRecommendation:()=>void }) {
  const [campus, setCampus] = useState<Campus | null>(null)
  const [run, setRun] = useState<Run | null>(null)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [student, setStudent] = useState('S-01')
  const [office, setOffice] = useState<string | null>(null)
  const [eventFilter, setEventFilter] = useState<'all' | 'student' | 'coordination'>('all')
  const dialog = useRef<HTMLDialogElement>(null)
  const playback = usePlayback(run?.duration ?? 0)

  useEffect(() => {
    if (!active) playback.pause()
  }, [active, playback.pause])

  async function initialize(signal?: AbortSignal) {
    setBusy(true)
    setError('')
    try {
      const [campusData, firstRun] = await Promise.all([getCampus(signal), getRun(DEFAULT_RUN, signal)])
      setCampus(campusData)
      setRun(firstRun)
    } catch (reason) {
      if (!signal?.aborted) setError(reason instanceof Error ? reason.message : 'CampusFlow could not start.')
    } finally {
      if (!signal?.aborted) setBusy(false)
    }
  }

  useEffect(() => {
    const controller = new AbortController()
    void initialize(controller.signal)
    return () => controller.abort()
  }, [])

  async function prepare(config: RunConfig, policyId?: string | null) {
    setBusy(true)
    setError('')
    playback.seek(0)
    try {
      const nextRun = await getRun(config,undefined,undefined,policyId??undefined)
      setRun(nextRun)
      setStudent(nextRun.profiles[0].id)
      setOffice(null)
      setEventFilter('all')
      return true
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The run could not be prepared.')
      return false
    } finally {
      setBusy(false)
    }
  }

  async function chooseCounter(action: CounterAction) {
    if (!run?.decision || busy) return
    const decision = run.decision
    setBusy(true)
    setError('')
    try {
      const resumed = await getRun(run.config, undefined, { id: decision.id, action }, run.policy_id)
      if (resumed.decision || resumed.duration <= decision.t) throw new Error('The counter decision could not be applied.')
      setRun(resumed)
      setOffice(decision.winner)
      playback.seek(decision.t + 1, resumed.duration)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The counter decision could not be applied.')
    } finally {
      setBusy(false)
    }
  }

  const tick = Math.min(Math.floor(playback.time), run?.duration ?? 0)
  const frame = run?.frames[tick]
  const revealed = useMemo(() => run?.events.filter(event => event.t <= tick) ?? [], [run, tick])
  const visibleEvents = useMemo(() => revealed.filter(event => eventFilter === 'all' || (eventFilter === 'student' ? event.student === student : event.protocol || event.kind === 'replanned' || event.kind === 'route_selected')).slice(-10).reverse(), [revealed, eventFilter, student])
  const progress = run ? playback.time / run.duration * 100 : 0
  const done = !!run && playback.time >= run.duration
  const awaitingDecision = !!run?.decision && done
  const closure = run?.events.find(event => event.status === 'closed')
  const state = awaitingDecision ? 'Approval required' : done ?
    run.all_completed ? 'Completed' : frame?.metrics.blocked ? 'Ended with blocked students' : 'Time limit reached' :
    playback.playing ? 'Playing' : playback.time > 0 ? 'Paused' : 'Ready'
  const selectStudent = (id: string) => { setStudent(id); setOffice(null) }
  const selectOffice = (id: string) => setOffice(id)

  return (
    <>
      <main className="workspace">
        <WorkspaceHeader title="Campus simulation" description="Explore student clearance, office queues, agent decisions and coordination." icon={MapPin} topic="simulation">
            <button className="button button--secondary" title="Download run trace" disabled={!run || busy} onClick={() => run && downloadRun(run)}><ArrowDownToLine size={16} /><span>Export run</span></button>
            <button className="button button--primary" disabled={!run || busy} onClick={() => { playback.seek(playback.time); dialog.current?.showModal() }}><Settings2 size={16} /> Run setup</button>
        </WorkspaceHeader>

        {recommendation&&<section className="panel service-card advisor-handoff"><div><h2>{Object.values(recommendation.config.extra_counters||{}).some(v=>!!v)?'Counter allocation handoff':'Experiment handoff'}</h2><p>{STRATEGY_LABEL[recommendation.config.strategy]} · {recommendation.config.students} students · Seed {recommendation.config.seed}{Object.entries(recommendation.config.extra_counters||{}).filter(([,v])=>v).map(([id,v])=>' · '+id+' +'+v).join('')}</p></div><button className="button button--primary" disabled={busy} onClick={async()=>{if(await prepare(recommendation.config,recommendation.config.strategy==="qlearning"?recommendation.policyId:null))clearRecommendation()}}>Prepare recommended run</button><button className="button button--secondary" onClick={clearRecommendation}>Dismiss</button></section>}
        {error && <div className="error-banner" role="alert"><CircleAlert size={18} /><span>{error}</span>{!run && <button className="button button--secondary" onClick={() => void initialize()}>Retry</button>}</div>}
        {(!campus || !run || !frame) && busy && <div className="panel loading">Preparing the campus run…</div>}
        {campus && run && frame && (
          <>
            <section className="metrics" aria-label="Metrics at current minute">
              <Metric label="On campus" value={frame.metrics.active} icon={UsersRound} note={`of ${run.config.students}`} />
              <Metric label="Waiting in queues" value={frame.metrics.waiting} icon={Hourglass} />
              <Metric label="Clearances issued" value={frame.metrics.completed} icon={BadgeCheck} note={`${frame.metrics.on_time} on time`} />
              <Metric label="Mean queue wait" value={frame.metrics.queue_samples ? frame.metrics.mean_wait.toFixed(1) : '—'} icon={Clock3} note={frame.metrics.queue_samples ? 'min' : undefined} />
            </section>

            <section className="studio" aria-label="Campus clearance simulation">
              <div className="panel map-panel">
                <div className="map-header">
                  <div><h2><MapPin size={17} /> Campus map <HelpButton topic="map"/></h2>
                    <p>{campus.presets.find(preset => preset.id === run.config.preset)?.name} <span>·</span> Seed {run.config.seed} <span>·</span> {STRATEGY_LABEL[run.config.strategy]}{Object.values(run.config.extra_counters||{}).some(v=>!!v)&&<span> · +{Object.values(run.config.extra_counters||{}).reduce<number>((a,v)=>a+(v||0),0)} targeted counters</span>}</p>
                  </div>
                  <div className="map-actions">
                    {closure && <button className="jump-button" onClick={() => {
                      playback.seek(closure.t)
                      if (closure.office) selectOffice(closure.office)
                    }}>Go to closure</button>}
                    {run.decision && <button className="jump-button" onClick={() => {
                      if (!run.decision) return
                      playback.seek(run.decision.t)
                      requestAnimationFrame(() => document.getElementById('counter-review')?.scrollIntoView({ block: 'nearest' }))
                    }}>Review bids</button>}
                    <div className={`run-status${playback.playing ? ' run-status--playing' : ''}${awaitingDecision ? ' run-status--approval' : ''}`}><i />{state}</div>
                  </div>
                </div>
                <div className="playback" aria-label="Simulation playback">
                  <div className="playback-controls">
                    <button className="icon-button" title="Restart run" aria-label="Restart run" disabled={busy} onClick={() => playback.seek(0)}><RotateCcw size={16} /></button>
                    <button className="icon-button step-button" title="Previous minute" aria-label="Previous minute" disabled={busy || tick === 0} onClick={() => playback.seek(tick - 1)}><SkipBack size={16} /></button>
                    <button className="play-button" title={playback.playing ? 'Pause simulation' : done ? 'Replay simulation' : 'Play simulation'} aria-label={playback.playing ? 'Pause simulation' : done ? 'Replay simulation' : 'Play simulation'} disabled={busy || awaitingDecision} onClick={playback.toggle}>
                      {playback.playing ? <Pause size={17} fill="currentColor" /> : <Play size={17} fill="currentColor" />}
                    </button>
                    <button className="icon-button step-button" title="Next minute" aria-label="Next minute" disabled={busy || done} onClick={() => playback.seek(tick + 1)}><SkipForward size={16} /></button>
                  </div>
                  <div className="playback-seek">
                    <div><time>{clock(run.start_minute + playback.time)}</time><span>of {clock(run.start_minute + run.duration)}</span></div>
                    <input type="range" style={{ '--progress': `${progress}%` } as React.CSSProperties}
                      aria-label="Simulation minute" min={0} max={run.duration} step={1} value={tick}
                      aria-valuetext={`${clock(run.start_minute + tick)}, minute ${tick}`}
                      disabled={busy} onChange={event => playback.seek(Number(event.target.value))} />
                  </div>
                  <HelpButton topic="playback"/><label className="speed-control">
                    <select aria-label="Playback speed" value={playback.speed} onChange={event => playback.setSpeed(Number(event.target.value))}>
                      <option value={0.5}>0.5×</option><option value={1}>1×</option><option value={2}>2×</option><option value={4}>4×</option>
                    </select>
                    <ChevronDown size={13} />
                  </label>
                </div>
                <CampusMap campus={campus} theme={theme} run={run} frame={frame} time={playback.time} selectedStudent={student}
                  selectedOffice={office} events={revealed} onStudent={selectStudent} onOffice={selectOffice} />
                <div className="map-legend">
                  <span><i className="legend-dot legend-walking" /> Walking</span>
                  <span><i className="legend-dot legend-queued" /> In queue</span>
                  <span><i className="legend-dot legend-serving" /> At counter</span>
                  <span className="legend-selected"><i /> Selected route</span>
                </div>
              </div>

              {awaitingDecision && run.decision ?
                <CounterReview decision={run.decision} campus={campus} busy={busy} onChoose={action => void chooseCounter(action)} /> :
                <Inspector campus={campus} run={run} frame={frame} student={student} office={office}
                  events={revealed} onStudent={selectStudent} onOffice={selectOffice} />}

            </section>

            <section className="below-map">
              <div className="panel queue-panel">
                <h2><Landmark size={17} /> Clearance offices <HelpButton topic="offices"/></h2>
                {campus.offices.filter(item => campus.workflow.includes(item.id) || item.fulfills).map(({ id }) => {
                  const details = campus.offices.find(item => item.id === id)!
                  const status = frame.offices.find(item => item.id === id)!
                  return (
                    <button className="office-row" key={id} aria-label={`Inspect ${details.name} office`} onClick={() => selectOffice(id)}>
                      <span className={`office-chip office-chip--${details.color}`}><Building2 size={17} /></span>
                      <span><strong>{details.name}</strong><small>{status.closed ? 'Closed' : `${status.queue.length} waiting · ${status.serving.length}/${status.capacity} counters busy`}</small></span>
                      <ArrowRight size={16} />
                    </button>
                  )
                })}
                <div className="rule-note"><GitBranch size={15} /><span>Registrar requires both fee and Library clearance.</span></div>
                <div className="run-totals"><span><strong>{frame.metrics.replanned}</strong> route changes</span><span><strong>{frame.metrics.blocked}</strong> blocked</span></div>
              </div>
              <div className="panel log-panel">
                <div className="log-heading">
                  <h2><Activity size={17} /> Run activity <HelpButton topic="activity"/></h2>
                  <div className="segmented"><button aria-pressed={eventFilter === 'all'} onClick={() => setEventFilter('all')}>All activity</button><button aria-pressed={eventFilter === 'coordination'} onClick={() => setEventFilter('coordination')}>Coordination</button><button aria-pressed={eventFilter === 'student'} onClick={() => setEventFilter('student')}>{student}</button></div>
                </div>
                <EventList events={visibleEvents} campus={campus} run={run} full />
              </div>
            </section>
            <ProtocolMonitor events={revealed} start={run.start_minute}/>
            <SetupDialog dialog={dialog} campus={campus} config={run.config} onSubmit={prepare} busy={busy} />
          </>
        )}
      </main>
    </>
  )
}

function App() {
  const [recommendation,setRecommendation]=useState<{config:RunConfig;policyId:string|null}|null>(null)
  const [mode, setMode] = useState(activeMode)
  const [experimentsVisited, setExperimentsVisited] = useState(mode === 'experiments')
  const [simulationVisited, setSimulationVisited] = useState(mode === 'simulation')
  const [servicesVisited, setServicesVisited] = useState(mode === 'services')
  const [theme, setTheme] = useState(getTheme)

  useLayoutEffect(() => {
    applyTheme(theme)
    saveTheme(theme)
  }, [theme])

  useEffect(() => {
    function handleHash() {
      const next = activeMode()
      setMode(next)
      if (next === 'simulation') setSimulationVisited(true)
      if (next === 'experiments') setExperimentsVisited(true)
      if (next === 'services') setServicesVisited(true)
    }
    window.addEventListener('hashchange', handleHash)
    return () => window.removeEventListener('hashchange', handleHash)
  }, [])

  return <>
    <header className="topbar dual-topbar">
      <div className="brand"><span className="brand-icon"><GraduationCap size={22} strokeWidth={1.75} /></span><b>CampusFlow <span>AI</span></b></div>
      <nav className="mode-nav" aria-label="CampusFlow mode">
        <a href="#simulation" onClick={e=>{if(mode==='simulation')e.preventDefault()}} aria-current={mode === 'simulation' ? 'page' : undefined}><MapPin size={17}/><span>Simulation</span></a>
        <a href="#services" onClick={e=>{if(mode==='services')e.preventDefault()}} aria-current={mode === 'services' ? 'page' : undefined}><GraduationCap size={17}/><span>Campus services</span></a>
        <a href="#experiments" onClick={e=>{if(mode==='experiments')e.preventDefault()}} aria-current={mode === 'experiments' ? 'page' : undefined}><FlaskConical size={17}/><span>Experiments</span></a>
      </nav>
      <div className="topbar-right">
        <div className="developer-credit">
          <span className="developer-monogram" aria-hidden="true">MN</span>
          <span className="developer-name">Developed by <strong>Minahil Noor</strong></span>
        </div>
        <ThemePicker value={theme} onChange={setTheme}/>
      </div>
    </header>
    {servicesVisited&&<div hidden={mode !== 'services'}><Portal active={mode==='services'}/></div>}
    {experimentsVisited && <div hidden={mode !== 'experiments'}><Experiments onApply={(config,policyId)=>{setRecommendation({config,policyId});location.hash="#simulation"}} /></div>}
    {simulationVisited && <div hidden={mode !== 'simulation'}><SimulationWorkspace active={mode === 'simulation'} theme={theme} recommendation={recommendation} clearRecommendation={()=>setRecommendation(null)} /></div>}
  </>
}

applyTheme(getTheme())
createRoot(document.getElementById('root')!).render(<HelpProvider><App/></HelpProvider>)
