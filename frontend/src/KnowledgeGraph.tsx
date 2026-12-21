import { HelpButton } from './Help'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowRight, BookOpen, Braces, Building2, Check, Code2, Database, Download, GitBranch, GraduationCap, Network, Search } from 'lucide-react'
import { ReasoningInspector } from './ReasoningInspector'
import { ErrorNote } from './Requests'
import { readableError, serviceApi, type Catalog } from './serviceModel'

type QueryKind = 'workflow' | 'prerequisites' | 'prerequisite_chain' | 'dependents' | 'desk_services' | 'policies'

const QUERIES: Record<QueryKind, { name: string; subject: 'service' | 'course' | 'desk'; description: string }> = {
  workflow: { name: 'Service workflow', subject: 'service', description: 'Find review desks in their required order.' },
  prerequisites: { name: 'Direct prerequisites', subject: 'course', description: 'Find the courses directly required before this course.' },
  prerequisite_chain: { name: 'Full prerequisite chain', subject: 'course', description: 'Follow every prerequisite connection, including indirect dependencies.' },
  dependents: { name: 'Dependent courses', subject: 'course', description: 'Find courses that depend directly or indirectly on the selection.' },
  desk_services: { name: 'Desk responsibilities', subject: 'desk', description: 'Find the services reviewed by this desk at any workflow step.' },
  policies: { name: 'Service policy documents', subject: 'service', description: 'Find documents linked to this service and count their evidence passages.' },
}

interface GraphSummary {
  triples: number
  resources: number
  classes: number
  courses: number
  services: number
  desks: number
  policies: number
  passages: number
}

interface GraphRow {
  id: string
  label: string
  position?: number
  version?: string
  passages?: number
}
interface GraphResult {
  kind: QueryKind
  root: { id: string; label: string; kind: string }
  rows: GraphRow[]
  edges: { from: string; to: string; relation: string }[]
  query: string
  transport: string
}

function selections(catalog: Catalog, kind: QueryKind): { id: string; label: string }[] {
  const subject = QUERIES[kind].subject
  if (subject === 'course') return catalog.semester.courses.map(course => ({ id: course.code, label: `${course.code} · ${course.name}` }))
  if (subject === 'desk') return Object.entries(catalog.desks).map(([id, label]) => ({ id, label }))
  return catalog.services.map(service => ({ id: service.id, label: service.name }))
}

function defaultSelection(catalog: Catalog, kind: QueryKind) {
  const options = selections(catalog, kind)
  const preference = { course: 'CS311', service: 'clearance', desk: 'finance' }[QUERIES[kind].subject]
  return options.find(option => option.id === preference)?.id ?? options[0]?.id ?? ''
}

function dependencyLayers(result: GraphResult): GraphRow[][] {
  const records = new Map(result.rows.map(row => [row.id, row]))
  const seen = new Set([result.root.id])
  const levels: GraphRow[][] = [[result.root]]
  const reverse = result.kind === 'dependents'
  let frontier = [result.root.id]
  while (frontier.length) {
    const next = new Set<string>()
    for (const edge of result.edges) {
      const source = reverse ? edge.to : edge.from
      const target = reverse ? edge.from : edge.to
      if (frontier.includes(source) && !seen.has(target) && records.has(target)) next.add(target)
    }
    if (!next.size) break
    frontier = [...next].sort()
    frontier.forEach(id => seen.add(id))
    levels.push(frontier.map(id => records.get(id)!))
  }
  // A complete query should connect every record to its root. Retain any
  // returned records even if a revised catalog produces a disconnected row.
  const remaining = result.rows.filter(row => !seen.has(row.id))
  if (remaining.length) levels.push(remaining)
  return levels
}

function GraphView({ result, explore }: { result: GraphResult; explore: (kind: QueryKind, ident: string) => void }) {
  if (!result.rows.length) return <div className="empty">No linked records match this query. Try a different resource or relationship.</div>
  if (result.kind === 'workflow') return <div className="kg-workflow">
    {result.rows.map((row, index) => <div className="kg-workflow-segment" key={row.position}>
      {index > 0 && <ArrowRight className="kg-arrow" size={18} aria-hidden="true" />}
      <button className="kg-step" onClick={() => explore('desk_services', row.id)}>
        <span className="kg-step-order">Review {row.position}</span>
        <Building2 size={20} /><strong>{row.label}</strong>
        <span>Explore desk</span>
      </button>
    </div>)}
  </div>
  if (result.root.kind === 'course') {
    const layers = dependencyLayers(result)
    return <div className="kg-layers">
      {layers.map((layer, depth) => <section className="kg-layer" key={depth}>
        <h3>{depth === 0 ? 'Selected course' : depth === 1 ? 'Direct connections' : `Dependency depth ${depth}`}</h3>
        <div className="kg-node-grid">
          {layer.map(row => {
            const requirements = result.edges.filter(edge => edge.from === row.id).map(edge => edge.to)
            return <button className={`kg-node${depth === 0 ? ' kg-node--root' : ''}`} key={row.id}
              onClick={() => explore(result.kind, row.id)} disabled={depth === 0}>
              <span className="kg-node-code"><GraduationCap size={15} />{row.id}</span>
              <strong>{row.label}</strong>
              {!!requirements.length && <small>Requires {requirements.join(', ')}</small>}
            </button>
          })}
        </div>
      </section>)}
    </div>
  }
  return <div className="kg-node-grid">
    {result.rows.map(row => result.kind === 'policies' ?
      <a className="kg-node" key={row.id} href={`/api/services/documents/${encodeURIComponent(row.id)}`} download>
        <span className="kg-node-code"><BookOpen size={16} />Policy document</span><strong>{row.label}</strong>
        <small>Version {row.version} · {row.passages} passages</small><span className="kg-document-link"><Download size={14}/> Download source</span>
      </a> :
      <button className="kg-node" key={row.id} onClick={() => explore('workflow', row.id)}>
        <span className="kg-node-code"><GitBranch size={15} />Reviewed service</span><strong>{row.label}</strong><small>Explore review workflow</small>
      </button>)}
  </div>
}

export function KnowledgeGraph({ catalog }: { catalog: Catalog }) {
  const [kind, setKind] = useState<QueryKind>('workflow')
  const [ident, setIdent] = useState(() => defaultSelection(catalog, 'workflow'))
  const [summary, setSummary] = useState<GraphSummary | null>(null)
  const [result, setResult] = useState<GraphResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [summaryError, setSummaryError] = useState('')
  const [copied, setCopied] = useState(false)
  const controllerRef = useRef<AbortController | null>(null)

  async function run(nextKind: QueryKind, nextIdent: string) {
    controllerRef.current?.abort()
    const controller = new AbortController()
    controllerRef.current = controller
    setBusy(true)
    setError('')
    setCopied(false)
    setResult(null)
    try {
      const data = await serviceApi<GraphResult>('/knowledge/query', { body: { kind: nextKind, ident: nextIdent }, signal: controller.signal })
      if (!controller.signal.aborted) setResult(data)
    } catch (reason) { if (!controller.signal.aborted) setError(readableError(reason)) }
    finally { if (!controller.signal.aborted) setBusy(false) }
  }

  useEffect(() => {
    const controller = new AbortController()
    serviceApi<GraphSummary>('/knowledge/summary', { signal: controller.signal })
      .then(setSummary).catch(reason => { if (!controller.signal.aborted) setSummaryError(readableError(reason)) })
    void run('workflow', defaultSelection(catalog, 'workflow'))
    return () => { controller.abort(); controllerRef.current?.abort() }
  }, [catalog])

  function chooseKind(next: QueryKind) {
    controllerRef.current?.abort()
    setKind(next)
    setIdent(defaultSelection(catalog, next))
    setResult(null)
    setBusy(false)
    setError('')
  }

  function explore(nextKind: QueryKind, nextIdent: string) {
    setKind(nextKind)
    setIdent(nextIdent)
    void run(nextKind, nextIdent)
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    await run(kind, ident)
  }

  return <section className="knowledge-workspace">
    <div className="panel kg-overview">
      <div className="service-card-heading"><span className="experiment-emblem"><Network size={21}/></span><div>
        <h2>Campus knowledge graph <HelpButton topic="graph"/></h2><p>Explore RDF relationships using SPARQL over the local catalog.</p>
      </div></div>
      {summary && <div className="kg-metrics">
        <div><strong>{summary.triples.toLocaleString()}</strong><span>RDF triples</span></div>
        <div><strong>{summary.resources}</strong><span>Resources</span></div>
        <div><strong>{summary.classes}</strong><span>OWL classes</span></div>
      </div>}
      <ErrorNote error={summaryError} />
      <a className="button button--secondary kg-download" href="/api/services/knowledge/ontology.ttl" download><Download size={16}/> Export ontology (.ttl)</a>
    </div>
    <div className="service-columns knowledge-columns">
      <section className="panel service-card">
        <div className="service-card-heading"><span className="experiment-emblem"><Braces size={20}/></span><div><h2>Graph query <HelpButton topic="graphQuery"/></h2><p>Choose a relationship and resource.</p></div></div>
        <form className="service-form" onSubmit={submit}>
          <label>Relationship<select value={kind} onChange={e => chooseKind(e.target.value as QueryKind)}>
            {Object.entries(QUERIES).map(([id, option]) => <option key={id} value={id}>{option.name}</option>)}
          </select></label>
          <p className="service-hint">{QUERIES[kind].description}</p>
          <label>Resource<select value={ident} onChange={e => {
            controllerRef.current?.abort()
            setIdent(e.target.value); setResult(null); setBusy(false); setError('')
          }}>
            {selections(catalog, kind).map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
          </select></label>
          <button type="submit" className="button button--primary" disabled={busy || !ident}><Search size={16} />{busy ? 'Querying…' : 'Run SPARQL'}</button>
          <ErrorNote error={error} />
        </form>
        <div className="kg-technology"><Database size={15}/><div><strong>Local semantic tools</strong><p>OWL vocabulary · RDFS hierarchy · SPARQL 1.1 · MCP</p></div></div>
      </section>
      <section className="panel service-card kg-results" aria-live="polite">
        <div className="service-card-heading"><span className="experiment-emblem"><GitBranch size={20}/></span><div><h2>Linked resources <HelpButton topic="linked"/></h2>
          <p>{result ? `${result.rows.length} matching resource${result.rows.length === 1 ? '' : 's'} · ${result.transport}` : 'Course, service, and policy connections'}</p></div></div>
        {result ? <>
          <div className="kg-root"><Network size={17}/><div><span>{QUERIES[result.kind].name}</span><strong>{result.root.kind === 'course' ? `${result.root.id} · ` : ''}{result.root.label}</strong></div></div>
          <GraphView result={result} explore={explore} />
          <details className="kg-query-code">
            <summary><Code2 size={16} /> Executed SPARQL query <HelpButton topic="sparql"/></summary>
            <pre><code>{result.query}</code></pre>
            <button type="button" className="button button--secondary" onClick={async () => {
              try { await navigator.clipboard.writeText(result.query); setCopied(true) }
              catch { setCopied(false) }
            }}>{copied ? <><Check size={14}/> Copied</> : 'Copy query'}</button>
          </details>
        </> : <p className="empty">{busy ? 'Resolving graph relationships…' : 'Run a query to inspect its results.'}</p>}
      </section>
    </div>
    <ReasoningInspector catalog={catalog}/>
  </section>
}
