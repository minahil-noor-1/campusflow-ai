import { HelpButton } from './Help'
import { AgentAssistant } from './AgentAssistant'
import { useState, type FormEvent } from 'react'
import { BookOpen, CalendarDays, CheckCircle2, ListChecks, Send, WandSparkles } from 'lucide-react'
import { ErrorNote, PlanSummary, StudentFields } from './Requests'
import { readableError, serviceApi, timeOf, type Catalog, type CreatedCase, type PlanInput, type PlanReport } from './serviceModel'

export function Planner({ catalog, onCreated }: { catalog: Catalog; onCreated: (created: CreatedCase) => void }) {
  const [plan, setPlan] = useState<PlanInput>({ program: 'BSCS', semester: 3, completed: [], selections: [] })
  const [report, setReport] = useState<PlanReport | null>(null)
  const [busy, setBusy] = useState<'check' | 'suggest' | 'submit' | ''>('')
  const [error, setError] = useState('')
  const [name, setName] = useState('')
  const [reference, setReference] = useState('')
  const [completedFilter, setCompletedFilter] = useState('')
  const [eligibleOnly, setEligibleOnly] = useState(false)
  const programCourses = catalog.semester.courses.filter(course => course.programs.includes(plan.program))
  const offered = programCourses.filter(course => course.semesters.includes(plan.semester) && !plan.completed.includes(course.code))
  const visibleCourses = eligibleOnly ? offered.filter(course =>
    course.prerequisites.every(code => plan.completed.includes(code)) ||
    plan.selections.some(item => item.code === course.code)) : offered
  const chosenCredits = plan.selections.reduce((sum, item) => sum + (offered.find(course => course.code === item.code)?.credits ?? 0), 0)

  function edit(next: PlanInput) {
    setPlan(next)
    setReport(null)
    setError('')
  }

  async function check(mode: 'check' | 'suggest') {
    setBusy(mode)
    setError('')
    try {
      if (mode === 'suggest') {
        const result = await serviceApi<{ plan: PlanInput; report: PlanReport }>('/planner/suggest', { body: plan })
        setPlan(result.plan)
        setReport(result.report)
      } else setReport(await serviceApi<PlanReport>('/planner/validate', { body: plan }))
    } catch (reason) { setError(readableError(reason)) }
    finally { setBusy('') }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy('submit')
    setError('')
    try {
      onCreated(await serviceApi<CreatedCase>('/cases', {
        body: {
          student_name: name, student_ref: reference, service: 'semester_plan',
          details: `Review my ${plan.program} semester ${plan.semester} course selection.`, plan,
        },
      }))
    } catch (reason) { setError(readableError(reason)) }
    finally { setBusy('') }
  }

  return <div className="service-columns planner-columns">
    <section className="panel service-card">
      <div className="service-card-heading"><CalendarDays size={20} /><div><h2>Build a semester plan <HelpButton topic="planner"/></h2><p>{catalog.semester.courses.length} courses · {catalog.semester.programs.length} programs · {catalog.semester.semesters.length} semesters</p></div></div>
      <fieldset className="planner-fields" disabled={!!busy}>
        <div className="service-form-grid">
          <label>Program<select value={plan.program} onChange={e => edit({ ...plan, program: e.target.value, completed: [], selections: [] })}>
            {catalog.semester.programs.map(program => <option key={program}>{program}</option>)}
          </select></label>
          <label>Semester<select value={plan.semester} onChange={e => edit({ ...plan, semester: Number(e.target.value), selections: [] })}>
            {catalog.semester.semesters.map(term => <option key={term} value={term}>Semester {term}</option>)}
          </select></label>
        </div>
        <details className="case-details completed-picker">
          <summary>Completed courses · {plan.completed.length} <HelpButton topic="completedCourses"/></summary>
          <label className="service-field compact-field">Search completed courses
            <input type="search" value={completedFilter} onChange={e => setCompletedFilter(e.target.value)} />
          </label>
          <div className="completed-grid">
            {programCourses.filter(course => `${course.code} ${course.name}`.toLowerCase().includes(completedFilter.trim().toLowerCase())).map(course => <label key={course.code} className="check-label">
              <input type="checkbox" checked={plan.completed.includes(course.code)} onChange={e => {
                const code = course.code
                edit({
                  ...plan, completed: e.target.checked ? [...plan.completed, code] : plan.completed.filter(value => value !== code),
                  selections: plan.selections.filter(item => item.code !== code),
                })
              }} /><span><strong>{course.code}</strong> {course.name}</span>
            </label>)}
          </div>
        </details>
        <div className="course-section-label"><h3>Available courses <HelpButton topic="availableCourses"/></h3><span>{chosenCredits}/{catalog.semester.max_credits} credits</span></div>
        <label className="check-label">
          <input type="checkbox" checked={eligibleOnly} onChange={e => setEligibleOnly(e.target.checked)} />
          <span>Show courses with prerequisites met</span>
        </label>
        <div className="course-options">
          {visibleCourses.map(course => {
            const missing = course.prerequisites.filter(code => !plan.completed.includes(code))
            return <div className="course-option" key={course.code}>
              <div><strong>{course.code} · {course.name}</strong><small>{course.credits} credits
                {missing.length ? ` · Requires ${missing.join(', ')}` : ''}</small></div>
              <select aria-label={`Section for ${course.code}`} value={plan.selections.find(item => item.code === course.code)?.section ?? ''} onChange={e => {
                const section = e.target.value
                const selections = plan.selections.filter(item => item.code !== course.code)
                if (section) selections.push({ code: course.code, section })
                edit({ ...plan, selections })
              }}>
                <option value="">Skip course</option>
                {course.sections.map(section => <option key={section.id} value={section.id}>
                  {section.id} · {section.day} {timeOf(section.start)}–{timeOf(section.end)}
                </option>)}
              </select>
            </div>
          })}
          {!visibleCourses.length && <p className="empty">{eligibleOnly && offered.length ?
            'Mark completed prerequisites to see eligible courses.' : 'There are no remaining courses for the selected term.'}</p>}
        </div>
        <div className="service-inline planner-actions">
          <button className="button button--secondary" type="button" onClick={() => void check('suggest')}><WandSparkles size={15} /> {busy === 'suggest' ? 'Building…' : 'Suggest plan'}</button>
          <button className="button button--primary" type="button" onClick={() => void check('check')}><ListChecks size={16} /> {busy === 'check' ? 'Validating…' : 'Validate plan'}</button>
        </div>
      </fieldset>
    </section>

    <section className="panel service-card">
      <div className="service-card-heading"><BookOpen size={20} /><div><h2>Timetable and review <HelpButton topic="timetable"/></h2><p>Send a valid selection to Academic Advising.</p></div></div>
      <AgentAssistant role="planner" path="/planner" body={plan} catalog={catalog} disabled={!!busy}
        onPlan={(next, checks) => { setPlan(next); setReport(checks); setError('') }} />
      <ErrorNote error={error} />
      {!report && <p className="empty">Choose sections and validate your plan to see the timetable.</p>}
      {report && <>
        <div className={`plan-feedback ${report.valid ? 'plan-valid' : 'plan-issues'}`} role="status">
          {report.valid ? <><CheckCircle2 size={16} /> Valid plan · {report.credits} credits</> : <><strong>Review these issues</strong><ul>{report.issues.map((issue, index) => <li key={index}>{issue}</li>)}</ul></>}
        </div>
        {report.transport && <p className="service-hint">check_semester_plan · {report.transport}</p>}
        <PlanSummary report={report} />
      </>}
      {report?.valid && <form className="service-form plan-submit" onSubmit={submit}>
        <StudentFields name={name} reference={reference} setName={setName} setReference={setReference} />
        <button className="button button--primary" disabled={!!busy}><Send size={16} /> {busy === 'submit' ? 'Sending…' : 'Send to advising'}</button>
      </form>}
    </section>
  </div>
}
