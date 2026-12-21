import { HelpButton } from './Help'
import { useMemo, useState } from 'react'
import { ArrowRight, Braces, Download, Radio, ShieldCheck } from 'lucide-react'
import { clock, type FlowEvent } from './model'
import { downloadData } from './LabModel'

export interface ACLEnvelope {
  message_id:string; performative:string; sender:string; receiver:string; conversation_id:string; protocol:string;
  language:string; ontology:string; reply_with:string; in_reply_to:string|null; content:Record<string,unknown>; state:string; validated:boolean; kqml?:string
}
export function ProtocolMonitor({events,start}:{events:FlowEvent[];start:number}) {
  const [conversation,setConversation]=useState('')
  const [selected,setSelected]=useState('')
  const [format,setFormat]=useState<'acl'|'kqml'>('acl')
  const messages=useMemo(()=>events.filter(e=>e.protocol&&e.acl),[events])
  const groups=useMemo(()=>{
    const m=new Map<string,FlowEvent[]>()
    for(const e of messages) {
      const id=e.acl!.conversation_id
      m.set(id,[...(m.get(id)||[]),e])
    }
    return m
  },[messages])
  const keys=[...groups.keys()]
  const active=groups.has(conversation)?conversation:keys[0]
  const stream=groups.get(active)||[]
  const event=stream.find(e=>e.acl?.message_id===selected)||stream[stream.length-1]
  const display=event?.acl
  return <section className="panel service-card protocol-monitor">
    <div className="service-card-heading"><Radio size={21}/><div><h2>Agent communications <HelpButton topic="communications"/></h2><p>Actual protocol messages revealed at the simulation's current time.</p></div></div>
    <div className="lab-stat-grid"><div className="lab-stat"><span>Messages</span><strong>{messages.length}</strong></div><div className="lab-stat"><span>Conversations</span><strong>{keys.length}</strong></div><div className="lab-stat"><span>Validated envelopes</span><strong>{messages.filter(e=>e.acl?.validated).length}</strong></div><div className="lab-stat"><span>Active subscriptions</span><strong>{keys.filter(k=>k.startsWith('subscribe/')&&groups.get(k)?.at(-1)?.acl?.state==='active').length}</strong></div></div>
    {keys.length?<div className="protocol-layout">
      <div className="protocol-conversations"><label className="service-field">Conversation<select value={active} onChange={e=>{setConversation(e.target.value);setSelected('')}}>{keys.map(k=><option key={k} value={k}>{k.replaceAll('/',' · ')}</option>)}</select></label>
        <div className="protocol-sequence" aria-label="Messages in conversation">
          {stream.map(e=><button key={e.id} className={'protocol-message'+(e.id===event?.id?' active':'')} onClick={()=>setSelected(e.acl!.message_id)}>
            <span className="protocol-parties"><strong>{e.sender}</strong><ArrowRight size={16}/><strong>{e.receiver}</strong></span>
            <span className="protocol-act">{e.performative.replaceAll('_',' ')}<small>{clock(start+e.t)}</small></span>
            <small>{e.acl!.state} · {e.acl!.message_id}</small>
          </button>)}
        </div>
      </div>
      {display&&<div className="protocol-envelope">
        <div className="lab-inline-head"><h3><Braces size={16}/> Message envelope <HelpButton topic="envelope"/></h3><div className="segmented"><button aria-pressed={format==='acl'} onClick={()=>setFormat('acl')}>FIPA ACL</button><button aria-pressed={format==='kqml'} onClick={()=>setFormat('kqml')}>KQML</button></div></div>
        <div className="lab-verification"><ShieldCheck size={17}/><div><strong>Transition accepted · {display.state}</strong><small>{display.protocol} · {display.conversation_id}</small></div></div>
        <pre aria-label="Message representation">{format==='acl'?JSON.stringify(Object.fromEntries(Object.entries(display).filter(([key])=>key!=='kqml')),null,2):display.kqml||'No supported KQML equivalent is asserted for this performative.'}</pre>
        <p className="service-hint">FIPA-style local state machine; limited KQML serialization for SUBSCRIBE, INFORM and REQUEST. Not an external agent-platform implementation.</p>
      </div>}
    </div>:<p className="empty">Start a run to inspect coordination messages.</p>}
    <button className="button button--secondary" disabled={!messages.length} onClick={()=>downloadData('campusflow-protocol-messages.json',messages.map(e=>({minute:e.t,...e.acl})))}><Download size={15}/> Export messages</button>
  </section>
}
