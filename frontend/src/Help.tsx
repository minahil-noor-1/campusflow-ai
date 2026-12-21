import { createContext, useContext, useEffect, useRef, useState, type ReactNode, type ComponentType } from 'react'
import { CircleHelp, X, type LucideIcon } from 'lucide-react'
import { HELP, type HelpKey } from './helpContent'

const Context=createContext<(key:HelpKey)=>void>(()=>{})
export function HelpProvider({children}:{children:ReactNode}){
  const [key,setKey]=useState<HelpKey|null>(null)
  const dialog=useRef<HTMLDialogElement>(null)
  const previous=useRef<HTMLElement|null>(null)
  function open(topic:HelpKey){
    previous.current=document.activeElement instanceof HTMLElement?document.activeElement:null
    setKey(topic)
  }
  const entry=key?HELP[key]:null
  useEffect(()=>{
    if(key && dialog.current&&!dialog.current.open)dialog.current.showModal()
  },[key])
  function close(){dialog.current?.close()}
  return <Context.Provider value={open}>{children}
    <dialog ref={dialog} className="help-dialog" aria-labelledby="help-dialog-title" onClose={()=>{setKey(null);previous.current?.focus();previous.current=null}} onClick={e=>{if(e.target===e.currentTarget)close()}}>
      {entry&&<div className="help-dialog-body">
        <header><span className="help-emblem"><CircleHelp size={23}/></span><h2 id="help-dialog-title">{entry.title}</h2><button type="button" className="icon-button" aria-label="Close help" onClick={close}><X size={20}/></button></header>
        <section><h3>What it does</h3><p>{entry.purpose}</p></section>
        <section><h3>How to use</h3><ol>{entry.steps.map(step=><li key={step}>{step}</li>)}</ol></section>
        <section><h3>Technologies used</h3><ul className="help-technologies">{entry.technology.map(tech=><li key={tech}>{tech}</li>)}</ul></section>
        {entry.limit&&<section className="help-limit"><h3>Scope and limitations</h3><p>{entry.limit}</p></section>}
      </div>}
    </dialog>
  </Context.Provider>
}
export function HelpButton({topic,label}:{topic:HelpKey;label?:string}){
  const open=useContext(Context)
  const name=label||HELP[topic].title
  return <button type="button" className="help-trigger" title={'Help: '+name} aria-label={'Help: '+name} onClick={e=>{e.preventDefault();e.stopPropagation();open(topic)}}><CircleHelp size={16} strokeWidth={1.8}/></button>
}

export function WorkspaceHeader({title,description,icon:Icon,topic,children}:{title:string;description:string;icon:ComponentType<{size?:number;strokeWidth?:number}>;topic:HelpKey;children?:ReactNode}){
  return <header className="workspace-header">
    <div className="workspace-heading-content"><span className="workspace-symbol"><Icon size={26} strokeWidth={1.75}/></span><div><h1>{title} <HelpButton topic={topic}/></h1><p>{description}</p></div></div>
    {children&&<div className="workspace-actions">{children}</div>}
  </header>
}

export interface Tool {id:string;label:string;topic:HelpKey;icon:LucideIcon}
export interface ToolGroup {id:string;label:string;topic:HelpKey;icon:LucideIcon;tools:Tool[]}
export function ToolPanel({scope,id,active,children}:{scope:string;id:string;active:boolean;children?:ReactNode}){
  return <section id={scope+'-panel-'+id} role="tabpanel" aria-labelledby={scope+'-tab-'+id} hidden={!active} className="tool-panel" tabIndex={0}>{children}</section>
}
export function ToolNavigation({groups,value,onChange,label,scope}:{groups:ToolGroup[];value:string;onChange:(id:string)=>void;label:string;scope:string}){
  const group=groups.find(g=>g.tools.some(t=>t.id===value))||groups[0]
  const tool=group.tools.find(t=>t.id===value)||group.tools[0]
  const remembered=useRef<Record<string,string>>({})
  const tablist=useRef<HTMLDivElement>(null)
  const [focused,setFocused]=useState(value)
  useEffect(()=>{remembered.current[group.id]=value;setFocused(value)},[group.id,value])
  return <div className="tool-navigation">
    <nav className="group-nav" aria-label={label+' groups'}>{groups.map(g=><div key={g.id} className={'group-nav-item'+(group.id===g.id?' group-nav-active':'')}>
      <button type="button" className="group-nav-button" aria-pressed={group.id===g.id} onClick={()=>onChange(remembered.current[g.id]||g.tools[0].id)}><g.icon size={19}/><span>{g.label}</span></button>
      <HelpButton topic={g.topic}/>
    </div>)}</nav>
    <div className="tool-subnavigation">
      <div ref={tablist} role="tablist" aria-label={group.label+' tools'} className="tool-tabs" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))setFocused(value)}} onKeyDown={e=>{
        const keys=['ArrowLeft','ArrowRight','Home','End']
        if(!keys.includes(e.key))return
        const tabs=Array.from(tablist.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')||[])
        const index=tabs.indexOf(document.activeElement as HTMLButtonElement)
        if(index<0||!tabs.length)return
        e.preventDefault()
        const next=e.key==='Home'?0:e.key==='End'?tabs.length-1:(index+(e.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length
        tabs[next].focus()
      }}>
        {group.tools.map(t=><button key={t.id} type="button" role="tab" className="tool-tab" id={scope+'-tab-'+t.id} aria-controls={scope+'-panel-'+t.id}
          aria-selected={value===t.id} tabIndex={(group.tools.some(x=>x.id===focused)?focused:value)===t.id?0:-1} onFocus={()=>setFocused(t.id)} onClick={()=>onChange(t.id)}><t.icon size={16}/><span>{t.label}</span></button>)}
      </div>
      <div className="tool-context-help"><HelpButton topic={tool.topic} label={tool.label}/></div>
    </div>
  </div>
}
