export type WorkspaceMode = 'simulation'|'services'|'experiments'
export const SERVICE_TOOLS=['requests','planner','staff','policy','knowledge'] as const
export const EXPERIMENT_TOOLS=['comparison','advisor','learning','allocate','validate','sensitivity','calibration','agents','retrieval'] as const
export function activeMode():WorkspaceMode{
  const hash=location.hash
  if(hash==='#services'||hash.startsWith('#services/'))return 'services'
  if(hash==='#experiments'||hash.startsWith('#experiments/')||hash==='#operations'||hash==='#retrieval')return 'experiments'
  return 'simulation'
}
export function routeTool<T extends string>(mode:'services'|'experiments',ids:readonly T[]):T|undefined{
  const hash=location.hash
  const tool=mode==='experiments'&&hash==='#operations'?'allocate':
    mode==='experiments'&&hash==='#retrieval'?'retrieval':
    hash.startsWith('#'+mode+'/')?hash.slice(mode.length+2):undefined
  return ids.find(id=>id===tool)
}
export function setToolRoute(mode:'services'|'experiments',id:string){
  // Async results in an inactive workspace may update their own state, but never
  // pull the user away from another workspace.
  if(activeMode()===mode&&location.hash!=='#'+mode+'/'+id)location.hash=mode+'/'+id
}

export function replaceToolRoute(mode:'services'|'experiments',id:string){
  if(activeMode()===mode&&location.hash!=='#'+mode+'/'+id){
    history.replaceState(history.state,'',location.pathname+location.search+'#'+mode+'/'+id)
  }
}
