import type { Ranking } from './RetrievalLab'
export interface Service {
  id: string
  name: string
  description: string
  route: string[]
  category: string
  checklist: string[]
  target_hours: number
}

export interface Section {
  id: string
  day: string
  start: number
  end: number
}

export interface Course {
  code: string
  name: string
  credits: number
  programs: string[]
  semesters: number[]
  prerequisites: string[]
  sections: Section[]
}

export interface PlanInput {
  program: string
  semester: number
  completed: string[]
  selections: { code: string; section: string }[]
}

export interface PlanReport {
  valid: boolean
  issues: string[]
  credits: number
  limit: number
  classes: { code: string; name: string; credits: number; section: Section }[]
  transport?: string
}

export interface PolicyDocument {
  id: string
  title: string
  category: string
  service: string | null
  version: string
}

export interface Catalog {
  services: Service[]
  desks: Record<string, string>
  semester: { programs: string[]; semesters: number[]; max_credits: number; courses: Course[] }
  semantic_ready: boolean
  llm_ready: boolean
  documents: PolicyDocument[]
  passages: number
}

export interface CaseEvent {
  seq: number
  kind: string
  desk: string | null
  note: string
  at: string
}

export interface CampusCase {
  id: string
  student_name: string
  student_ref: string
  service: string
  details: string
  plan: { input: PlanInput; report: PlanReport } | null
  route: string[]
  step: number
  desk: string | null
  status: 'review' | 'waiting' | 'resolved' | 'declined'
  version: number
  opened_at: string
  due_at: string
  overdue: boolean
  is_demo: boolean
  events: CaseEvent[]
}

export interface Receipt {
  id: string
  key: string
  service: string
}

export interface CreatedCase {
  case: CampusCase
  receipt: string
}

export interface PolicyAnswer {
  sources: { id: string; title: string; section: string; version: string; text: string; score: number; document: string }[]
  transport: string
  retrieval: string
  generation: string
  tool: string
  answer: string
  guidance: { text: string; source: string }[]
  notice?: string
  ranking?: Ranking
}

export async function serviceApi<T>(
  path: string,
  options: { body?: object; receipt?: string; signal?: AbortSignal } = {},
): Promise<T> {
  const headers = new Headers()
  if (options.body) headers.set('Content-Type', 'application/json')
  if (options.receipt) headers.set('X-Case-Receipt', options.receipt)
  const response = await fetch(`/api/services${path}`, {
    method: options.body ? 'POST' : 'GET',
    headers, body: options.body ? JSON.stringify(options.body) : undefined, signal: options.signal,
  })
  const result = await response.json()
  if (!response.ok) {
    const detail = result.detail
    const message = Array.isArray(detail) ? detail.map(item => item.msg).join(' ') : detail
    throw new Error(message || 'CampusFlow could not complete this action.')
  }
  return result
}

export const STATUS = {
  review: 'In review', waiting: 'Waiting for your reply', resolved: 'Resolved', declined: 'Declined',
}

export const EVENTS: Record<string, string> = {
  submitted: 'Submitted', approved: 'Approved', forwarded: 'Forwarded',
  information_requested: 'More information requested', student_reply: 'Student replied',
  resolved: 'Resolved', declined: 'Declined',
}

export function timeOf(minutes: number): string {
  return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`
}

export function storedReceipts(): Receipt[] {
  try {
    const value = JSON.parse(localStorage.getItem('campusflow-case-receipts') || '[]')
    return Array.isArray(value) ? value.filter(item => typeof item.id === 'string' && typeof item.key === 'string') : []
  } catch {
    return []
  }
}

export function storeReceipts(receipts: Receipt[]) {
  try { localStorage.setItem('campusflow-case-receipts', JSON.stringify(receipts)) }
  catch { /* The current tab still has its receipt. */ }
}

export function readableError(reason: unknown) {
  return reason instanceof Error ? reason.message : 'CampusFlow could not complete this action.'
}
