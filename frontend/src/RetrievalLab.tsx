import { HelpButton } from './Help'
import { useState } from 'react'
import { ChartNoAxesCombined, Database, Download, Layers3 } from 'lucide-react'
import { labApi, downloadData } from './LabModel'
import { ErrorNote } from './Requests'
import { readableError } from './serviceModel'

export type IndexInfo={model:string;storage:string;version:string;dimensions:number;vocabulary:number;vectors:number;size_bytes:number;index_id:string}
export type Ranking={index:IndexInfo;scope:string|null;query_intent:string|null;candidates:number;ranked:{id:string;bm25:number;cosine:number;overlap:string[];intent_match:boolean;bm25_rank:number;vector_rank:number;baseline_rank:number|null;fusion:number}[];method:string;evidence_gate:string;expansion?:string[]}
export function RankingAudit({ranking}:{ranking:Ranking}){
  return <details className="intel-section ranking-audit" open><summary><Layers3 size={16}/> Retrieval explainability <HelpButton topic="ranking"/></summary>
    <div className="policy-result-meta"><span><Database size={14}/> {ranking.index.storage}</span><span>{ranking.index.vectors} × {ranking.index.dimensions} dimensions</span></div>
    <p className="service-hint">{ranking.candidates} evidence-eligible passages · {ranking.query_intent||'General question'} · {ranking.index.model}</p>
    {!!ranking.expansion?.length&&<p className="service-hint">Expanded terms: {ranking.expansion.join(", ")}</p>}
    {ranking.ranked.map((row,i)=><article key={row.id} className="evidence-rank">
      <header><strong>{i+1}. {row.id}</strong><span>{row.intent_match?'Intent matched':'Supporting evidence'}</span></header>
      <div className="rank-metrics"><div><small>BM25 rank</small><b>#{row.bm25_rank}</b><small>{row.bm25.toFixed(2)} score</small></div><div><small>Vector rank</small><b>#{row.vector_rank}</b><small>{row.cosine.toFixed(3)} cosine</small></div><div><small>Fused score</small><b>{row.fusion.toFixed(3)}</b><small>Rank fusion</small></div></div>
      <small>Matched terms: {row.overlap.join(', ')||'category match'}</small>
    </article>)}
    <p className="service-hint">{ranking.evidence_gate} Scores are ranking signals, not probabilities.</p>
  </details>
}
type Method='local'|'bm25'|'vector'|'hybrid'
const names:Record<Method,string>={local:'TF-IDF',bm25:'BM25',vector:'LSA vector',hybrid:'Hybrid fusion'}
type Metric={method:Method;hit_at_1:number;hit_at_3:number;mrr:number;abstention:number}
type Result={dataset:string;total:number;answerable:number;unsupported:number;index:IndexInfo;summary:Metric[];cases:{id:string;question:string;expected:string[];methods:Record<Method,{retrieved:string[];rank:number|null;correct:boolean}>}[];note:string}
const percent=(value:number)=>(value*100).toFixed(1)+'%'
export function RetrievalLab(){
  const [dataset,setDataset]=useState('challenge'),[result,setResult]=useState<Result|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[errorsOnly,setErrorsOnly]=useState(false),[method,setMethod]=useState<Method>('hybrid')
  async function run(){setBusy(true);setError('');setResult(null);try{setResult(await labApi<Result>('/retrieval?dataset='+dataset))}catch(e){setError(readableError(e))}finally{setBusy(false)}}
  return <section className="panel service-card retrieval-lab"><div className="service-card-heading"><ChartNoAxesCombined size={21}/><div><h2>Retrieval evaluation <HelpButton topic="retrievalEval"/></h2><p>Compare sparse, latent vector and fused rankings on the same labelled questions.</p></div></div>
    <><div className="service-inline intelligence-controls"><label className="service-field">Dataset<select value={dataset} disabled={busy} onChange={e=>{setDataset(e.target.value);setResult(null)}}><option value="challenge">Phase 9 challenge · 48 queries</option><option value="original">Phase 8 benchmark · 104 queries</option></select></label><button className="button button--primary" disabled={busy} onClick={()=>void run()}>{busy?'Evaluating…':'Run retrieval comparison'}</button><button className="button button--secondary" disabled={!result} onClick={()=>downloadData('campusflow-retrieval.json',result)}><Download size={15}/> Export</button></div>
    <ErrorNote error={error}/>
    {result&&<><p className="service-hint">{result.total} queries · {result.answerable} answerable · {result.unsupported} unsupported · {result.index.model}, {result.index.dimensions} dimensions</p>
      <div className="intel-metric-grid">{result.summary.map(row=><article key={row.method} className={row.method==='hybrid'?'intel-metric highlight-metric':'intel-metric'}><h3>{names[row.method]}</h3><strong>{percent(row.hit_at_1)}</strong><small>Hit@1</small><meter min={0} max={1} value={row.hit_at_1}/><dl><div><dt>Hit@3</dt><dd>{percent(row.hit_at_3)}</dd></div><div><dt>MRR</dt><dd>{row.mrr.toFixed(3)}</dd></div><div><dt>Unsupported abstention</dt><dd>{percent(row.abstention)}</dd></div></dl></article>)}</div>
      <p className="service-hint">{result.note}</p><div className="service-inline"><a className="policy-download" href="/api/lab/retrieval/index.sqlite3"><Download size={15}/> Vector database</a><a className="policy-download" href={result.dataset==="challenge"?"/api/lab/datasets/retrieval_challenge":"/api/lab/datasets/evaluation_cases"}><Download size={15}/> Evaluation fixtures</a></div>
      <div className="service-inline intelligence-controls"><label className="service-field">Inspect method<select value={method} onChange={e=>setMethod(e.target.value as Method)}>{Object.entries(names).map(([id,name])=><option value={id} key={id}>{name}</option>)}</select></label><label className="check-label"><input type="checkbox" checked={errorsOnly} onChange={e=>setErrorsOnly(e.target.checked)}/> Errors only</label></div>
      <div className="retrieval-case-list">{result.cases.filter(c=>!errorsOnly||!c.methods[method].correct).map(c=><details key={c.id} className="intel-section"><summary><span className={c.methods[method].correct?'result-pass':'result-fail'}>{c.methods[method].correct?'Pass':'Miss'}</span> {c.question}</summary><p className="service-hint">Expected: {c.expected.join(', ')||'Abstain'}</p><p className="service-hint">Retrieved: {c.methods[method].retrieved.join(', ')||'No evidence'}</p></details>)}{errorsOnly&&result.cases.every(c=>c.methods[method].correct)&&<p className="service-notice">No misses on this fixture set.</p>}</div>
    </>}
    </>
  </section>
}
