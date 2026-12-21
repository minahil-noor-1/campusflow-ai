import type { Strategy } from './model'

export interface Scenario {
  seed: number
  preset: string
  students: number
  incident: string
  deadline: number
  service_scale: number
  pace_scale: number
  capacity_delta: number
}

export const DEFAULT_SCENARIO: Scenario = { seed: 42, preset: 'peak', students: 24, incident: 'finance_closure', deadline: 90, service_scale: 1, pace_scale: 1, capacity_delta: 0 }
export const INCIDENT_LABEL: Record<string,string> = { none: 'No disruption', finance_closure: 'Finance closure', library_closure: 'Library closure', registrar_closure: 'Registrar unavailable' }

export interface Summary {
  strategy: Strategy
  completed_pct: number
  on_time_pct: number
  blocked_pct: number
  unfinished_pct: number
  mean_wait: number
  p90_minutes: number | null
  mean_replans: number
  mean_walk: number
  verified_runs: number
  learned_pct: number | null
  mean_reward: number | null
}

export interface RunRow {
  strategy: Strategy; seed: number; students: number; completed: number; on_time: number; blocked: number; unfinished: number
  mean_wait: number; queue_samples: number; p90_minutes: number | null; replanned: number; mean_walk: number
  verified: boolean; violations: string[]; policy_id: string | null; training_seed_overlap: boolean
  q_decisions: number; learned_decisions: number; mean_reward: number | null
}

export interface Comparison {
  seeds: number[]
  summary: Summary[]
  runs: RunRow[]
  paired: { strategy: Strategy; baseline: Strategy; pairs: number; delta_pp: number; interval: number[] | null; differences: number[] }[]
  verification: { passed: number; total: number; violations: string[] }
  training_overlap: boolean
  policy: { id: string; seed_start: number; episodes: number; origin: string } | null
}

export interface Policy {
  id: string; schema: number; origin: string; notice?: string; episodes: number; seed_start: number; alpha: number; gamma: number
  states: number; actions: number; updates: number
  curve: { episode: number; reward: number; on_time_pct: number; epsilon: number }[]
  training_runs: { episode: number; seed: number; incident: string; students: number; epsilon: number; reward: number; on_time_pct: number; completed_pct: number }[]
}

export interface Sweep {
  factor: keyof Scenario
  scenario: Scenario
  baseline: number
  levels: (Comparison & { value: number })[]
  strategies: Strategy[]
  total_runs: number
}
export interface Calibration {
  scenario: Scenario; strategy: Strategy; targets: {mean_wait:number; on_time_pct:number}
  grid: (Fit & { service_scale: number; capacity_delta: number })[]
  calibration_seeds: number[]; holdout_seeds: number[]; holdout: Fit; baseline_holdout: Fit
  policy_id: string | null; training_overlap: boolean
}
interface Fit {loss:number; mean_wait:number; on_time_pct:number; verified:{passed:number;total:number;violations:string[]}; runs:RunRow[]}
export const FACTOR_LABEL: Record<string,string> = {students:'Number of students', service_scale:'Service duration multiplier', pace_scale:'Walking speed multiplier', capacity_delta:'Counter change per desk', deadline:'Deadline (min)'}

export async function labApi<T>(path: string, body?: object): Promise<T> {
  const response = await fetch(`/api/lab${path}`, body ? { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body) } : undefined)
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : 'Check the lab parameters and try again.')
  return data
}

export function downloadData(filename: string, data: unknown, csv = false) {
  const text = csv ? String(data) : JSON.stringify(data, null, 2)
  const url = URL.createObjectURL(new Blob([text], {type:csv ? 'text/csv' : 'application/json'}))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function csvRows(rows: Record<string,unknown>[]): string {
  if (!rows.length) return ''
  const columns = [...new Set(rows.flatMap(row => Object.keys(row)))]
  const cell = (v: unknown) => {
    const raw = v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v)
    return '"' + raw.replaceAll('"','""') + '"'
  }
  return [columns.map(cell).join(','), ...rows.map(row => columns.map(k=>cell(row[k])).join(','))].join('\n')+'\n'
}
