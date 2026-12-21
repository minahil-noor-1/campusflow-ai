export type Point = [number, number]
export type Preset = 'standard' | 'peak'
export type StudentState = 'walking' | 'queued' | 'serving' | 'holding' | 'blocked' | 'complete'
export type IncidentId = 'none' | 'finance_closure' | 'library_closure' | 'registrar_closure'
export type Strategy = 'adaptive' | 'static' | 'greedy' | 'aco' | 'shortest' | 'deadline' | 'qlearning'
export const STRATEGY_LABEL: Record<Strategy, string> = { adaptive: 'Adaptive', static: 'Static', greedy: 'Greedy', aco: 'Ant colony', shortest: 'Shortest walk', deadline: 'Deadline-aware BDI', qlearning: 'Q-learning' }
export type CounterAction = 'approve' | 'decline'

export interface CounterDecision {
  id: string
  t: number
  winner: string
  duration: number
  proposals: { office: string; waiting: number; score: number }[]
}
export type OfficeId = string

export interface Office {
  id: OfficeId
  name: string
  service: string
  color: 'neutral' | 'lime' | 'mint' | 'amber'
  building: [number, number, number, number]
  direction: -1 | 1
  capacity: number
  duration: [number, number]
  requires: string[]
  fulfills?: string
}

export interface Campus {
  name: string
  map: { width: number; height: number }
  nodes: Record<string, Point>
  paths: [string, string][]
  offices: Office[]
  workflow: string[]
  presets: { id: Preset; name: string; students: number; description: string }[]
  incidents: { id: IncidentId; name: string; description: string; office?: string; minute?: number; reopen?: number | null }[]
}

export interface RunConfig {
  seed: number
  preset: Preset
  students: number
  incident: IncidentId
  strategy: Strategy
  deadline: number
  temporary_counter: boolean
  service_scale?: number
  pace_scale?: number
  capacity_delta?: number
  extra_counters?: Partial<Record<string,number>>
}

export interface StudentProfile {
  id: string
  arrival: number
  gate: string
  plan: string[]
  legs: Record<string, Point[]>
}

export interface Student {
  id: string
  state: StudentState
  x: number
  y: number
  office: string | null
  approvals: string[]
  plan: string[]
  path: Point[]
  revisions: number
  reason: string | null
  wait: number
  walk_distance: number
  queued_at: number | null
  completed_at: number | null
  waypoint: number
}

export interface OfficeState {
  id: string
  queue: string[]
  serving: string[]
  served: number
  closed: boolean
  permanent: boolean
  congested: boolean
  capacity: number
  admission_capacity: number
  extra_until: number | null
}

export interface Frame {
  t: number
  students: Student[]
  offices: OfficeState[]
  metrics: { active: number; waiting: number; completed: number; mean_wait: number; queue_samples: number; blocked: number; replanned: number; on_time: number }
}

export interface RouteCandidate {
  stops: string[]
  estimated_finish: number
  buffered_finish: number
  distance: number
}
export interface DecisionTrace {
  beliefs: { approved: string[]; closed: string[]; queues: Record<string, number> }
  desire: { deadline: number; goal: string }
  intention: RouteCandidate
  candidates: (RouteCandidate & { selected: boolean })[]
}

export interface QTrace {
  policy_id: string; state: string; selected: string; method: string; queue_band: string; slack: number
  actions: { office: string; q: number | null; visits: number; estimated_cost: number; selected: boolean }[]
}

import type { ACLEnvelope } from "./ProtocolMonitor"

export interface FlowEvent {
  acl?: ACLEnvelope
  id: number
  t: number
  kind: 'arrival' | 'walking' | 'queued' | 'serving' | 'approved' | 'completed' | 'subscription' | 'office_status' | 'replanned' | 'holding' | 'blocked' | 'counter' | 'route_selected'
  student: string | null
  office: string | null
  sender: string
  receiver: string
  performative: string
  protocol?: 'subscribe' | 'contract-net'
  cause?: 'closure' | 'congestion'
  status?: 'closed' | 'open' | 'congested' | 'easing'
  expected_finish?: number
  previous?: string[]
  plan?: string[]
  previous_path?: Point[]
  decision_trace?: DecisionTrace
  q_trace?: QTrace
  text: string
}

export interface Run {
  config: RunConfig
  start_minute: number
  policy_id?: string | null
  profiles: StudentProfile[]
  frames: Frame[]
  events: FlowEvent[]
  duration: number
  all_completed: boolean
  decision: CounterDecision | null
}

type RecordLine =
  | ({ kind: 'run' } & Pick<Run, 'config' | 'start_minute' | 'profiles' | 'policy_id'>)
  | { kind: 'frame'; frame: Frame; events: FlowEvent[] }
  | ({ kind: 'end' } & Pick<Run, 'duration' | 'all_completed' | 'decision'>)

export async function getCampus(signal?: AbortSignal): Promise<Campus> {
  const response = await fetch('/api/campus', { signal })
  if (!response.ok) throw new Error('The campus map could not be loaded.')
  return response.json()
}

export async function getRun(
  config: RunConfig, signal?: AbortSignal, decision?: { id: string; action: CounterAction }, policyId?: string | null,
): Promise<Run> {
  const response = await fetch('/api/runs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...config, counter_decision: decision, policy_id: policyId }),
    signal,
  })
  if (!response.ok || !response.body) {
    const payload = await response.json().catch(() => null)
    throw new Error(typeof payload?.detail === 'string' ? payload.detail : 'The clearance run could not be generated. Check the run settings and try again.')
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let pending = ''
  let header: Extract<RecordLine, { kind: 'run' }> | undefined
  let end: Extract<RecordLine, { kind: 'end' }> | undefined
  const frames: Frame[] = []
  const events: FlowEvent[] = []
  const consume = (line: string) => {
    if (!line.trim()) return
    const record: RecordLine = JSON.parse(line)
    if (record.kind === 'run') header = record
    if (record.kind === 'frame') {
      if (record.frame.t !== frames.length) throw new Error('The simulation stream skipped a frame.')
      frames.push(record.frame)
      events.push(...record.events)
    }
    if (record.kind === 'end') end = record
  }
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      const lines = (pending + decoder.decode(value, { stream: true })).split('\n')
      pending = lines.pop() ?? ''
      for (const line of lines) consume(line)
    }
    consume(pending + decoder.decode())
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
  if (!header || !end || frames.length !== end.duration + 1) {
    throw new Error('The simulation stopped before its final frame. Try running it again.')
  }
  return {
    config: header.config, start_minute: header.start_minute, profiles: header.profiles, policy_id: header.policy_id,
    frames, events, duration: end.duration, all_completed: end.all_completed, decision: end.decision,
  }
}

export const STATE_LABEL: Record<StudentState, string> = {
  walking: 'Walking', queued: 'In queue', serving: 'At counter', holding: 'On hold', blocked: 'Blocked', complete: 'Cleared',
}

export function clock(minute: number): string {
  const whole = Math.floor(minute)
  return [Math.floor(whole / 60) % 24, whole % 60]
    .map(value => String(value).padStart(2, '0')).join(':')
}

export function downloadRun(run: Run) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(run, null, 2)], { type: 'application/json' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `campusflow-${run.config.preset}-${run.config.seed}.json`
  anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
