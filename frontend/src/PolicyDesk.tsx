import { HelpButton } from './Help'
import { RankingAudit } from './RetrievalLab'
import { useState, type FormEvent } from 'react'
import { BookOpen, Download, Link2, Search } from 'lucide-react'
import { ErrorNote } from './Requests'
import { readableError, serviceApi, type Catalog, type PolicyAnswer } from './serviceModel'

const EXAMPLES = [
  { label: 'Clearance order', question: 'Which approvals do I need for campus clearance?' },
  { label: 'Fee verification', question: 'What do I provide for fee verification?' },
  { label: 'Semester credits', question: 'What is the maximum credit load for a semester plan?' },
  { label: 'Exam review window', question: 'What is the exam review submission deadline?' },
  { label: 'Residence transfer', question: 'What should I provide for a hostel transfer?' },
]

export function PolicyDesk({ catalog }: { catalog: Catalog }) {
  const [text, setText] = useState('')
  const [method, setMethod] = useState('hybrid')
  const [service, setService] = useState('')
  const [filter, setFilter] = useState('')
  const [category, setCategory] = useState('')
  const [answer, setAnswer] = useState<PolicyAnswer | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const categories = [...new Set(catalog.documents.map(document => document.category))]
  const documents = catalog.documents.filter(document =>
    (!category || category === document.category) && document.title.toLowerCase().includes(filter.trim().toLowerCase()))

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setAnswer(null)
    try { setAnswer(await serviceApi<PolicyAnswer>('/policy', { body: { text, method, service: service || null } })) }
    catch (reason) { setError(readableError(reason)) }
    finally { setBusy(false) }
  }

  return <>
    <div className="service-columns policy-columns">
      <section className="panel service-card">
        <div className="service-card-heading"><Search size={20} /><div><h2>Ask a policy question <HelpButton topic="policy"/></h2><p>Answers use the local campus policy library.</p></div></div>
        <form className="service-form" onSubmit={ask}>
          <label>Policy question<textarea required rows={4} minLength={4} maxLength={500} value={text} onChange={e => setText(e.target.value)} /></label>
          <div className="example-questions">
            {EXAMPLES.map(example => <button type="button" key={example.label} className="jump-button" onClick={() => { setText(example.question); setService('') }}>{example.label}</button>)}
          </div>
          <div className="service-form-grid">
            <label>Policy scope<select value={service} onChange={e => setService(e.target.value)}>
              <option value="">All policies</option>
              {catalog.services.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select></label>
            <label>Retrieval method<select value={method} onChange={e => setMethod(e.target.value)}>
              <option value="hybrid">Offline hybrid vector search</option>
              <option value="local">Local text search</option>
              <option value="semantic">Optional Chroma vector search</option>
            </select></label>
          </div>
          {method === 'semantic' && !catalog.semantic_ready && <p className="service-hint">Build the index with <code>enable_semantic_windows.bat</code> to use vector search.</p>}
          <ErrorNote error={error} />
          <button className="button button--primary" disabled={busy}><Search size={16} /> {busy ? 'Retrieving policy…' : 'Find policy'}</button>
        </form>
      </section>
      <section className="panel service-card policy-results" aria-live="polite">
        <div className="service-card-heading"><BookOpen size={20} /><div><h2>Policy evidence <HelpButton topic="evidence"/></h2><p>Versioned excerpts from the Cedar Valley library.</p></div></div><a className="policy-download" href="#retrieval">Evaluate retrieval <span aria-hidden="true">→</span></a>
        {answer ? <>
          <div className="policy-result-meta"><span><Link2 size={15} /> {answer.transport}</span><span>{answer.retrieval}</span></div>
          {answer.notice && <p className="service-notice">{answer.notice}</p>}
          {answer.guidance.length ? <div className="policy-guidance">
            <h3>Local answer <HelpButton topic="sources"/></h3>
            {answer.guidance.map(item => <p key={item.source}>{item.text} <a href={`#policy-${item.source}`} onClick={event => {
              event.preventDefault()
              document.getElementById(`policy-${item.source}`)?.scrollIntoView({ block: 'nearest' })
            }}>{item.source}</a></p>)}
          </div> : <p className="service-notice">{answer.answer}</p>}
          {answer.ranking && <RankingAudit ranking={answer.ranking}/>}
          {answer.sources.map(source => <article id={`policy-${source.id}`} key={source.id} className="policy-excerpt">
            <p className="case-ref">{source.id} · v{source.version}</p><h3>{source.title} · {source.section}</h3><p>{source.text}</p>
            <a className="policy-download" href={`/api/services/documents/${source.document}`}><Download size={15} /> Source document</a>
          </article>)}
        </> : <p className="empty">Ask a policy question to retrieve matching passages.</p>}
      </section>
    </div>
    <section className="panel service-card policy-library">
      <div className="service-card-heading"><BookOpen size={20} /><div><h2>Document library <HelpButton topic="library"/></h2><p>{catalog.documents.length} downloadable policies · {catalog.passages} indexed passages</p></div></div>
      <div className="service-form-grid">
        <label className="service-field">Search documents<input type="search" value={filter} onChange={e => setFilter(e.target.value)} /></label>
        <label className="service-field">Document category<select value={category} onChange={e => setCategory(e.target.value)}>
          <option value="">All categories</option>{categories.map(name => <option key={name}>{name}</option>)}
        </select></label>
      </div>
      <div className="policy-library-grid">
        {documents.map(document => <a key={document.id} href={`/api/services/documents/${document.id}`} className="policy-document">
          <div><strong>{document.title}</strong><small>{document.category} · v{document.version}</small></div><Download size={16} />
        </a>)}
      </div>
      {!documents.length && <p className="empty">No documents match the selected filters.</p>}
    </section>
  </>
}
