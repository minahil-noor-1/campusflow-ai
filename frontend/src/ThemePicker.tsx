import { useRef, type CSSProperties } from 'react'
import { Palette, X, Check, Moon, Sun } from 'lucide-react'
import { THEMES, themeById, type Appearance, type ThemeId } from './theme'
import { HelpButton } from './Help'

export function ThemePicker({value,onChange}:{value:ThemeId;onChange:(next:ThemeId)=>void}){
  const trigger=useRef<HTMLButtonElement>(null)
  const modal=useRef<HTMLDialogElement>(null)
  const theme=themeById(value)
  function close(){modal.current?.close()}
  return <>
    <button ref={trigger} type="button" className="appearance-button" title={'Change theme · '+theme.name} aria-label={'Change theme, current '+theme.name} aria-haspopup="dialog" onClick={()=>modal.current?.showModal()}>
      <Palette size={18}/><span>Appearance</span><i className="appearance-swatch" style={{background:theme.accent}} aria-hidden="true"/>
    </button>
    <dialog ref={modal} className="theme-dialog" aria-labelledby="theme-dialog-title" onClose={()=>trigger.current?.focus()} onClick={e=>{if(e.target===e.currentTarget)close()}}>
      <div className="theme-dialog-body">
        <header className="theme-dialog-header"><div className="workspace-symbol"><Palette size={22}/></div><div><h2 id="theme-dialog-title">Appearance <HelpButton topic="appearance"/></h2><p>Choose a palette for the entire workspace.</p></div><button type="button" className="icon-button" onClick={close} aria-label="Close appearance"><X size={20}/></button></header>
        {(['dark','light'] as Appearance[]).map(appearance=><fieldset className="theme-fieldset" key={appearance}>
          <legend>{appearance==='dark'?<Moon size={15}/>:<Sun size={15}/>} {appearance==='dark'?'Dark palettes':'Light palettes'}</legend>
          <div className="theme-grid">{THEMES.filter(t=>t.appearance===appearance).map(t=><label key={t.id} className={'theme-option'+(value===t.id?' theme-option--active':'')}>
            <input type="radio" name="appearance-theme" value={t.id} checked={value===t.id} onChange={()=>onChange(t.id)} aria-label={t.name+' · '+t.hue}/>
            <div className="theme-preview" aria-hidden="true" style={{'--preview-bg':t.colors['--bg'],'--preview-panel':t.colors['--panel'],'--preview-line':t.colors['--line'],'--preview-text':t.colors['--text'],'--preview-accent':t.accent} as CSSProperties}>
              <div className="theme-preview-top"><i/><i/><i/></div><div className="theme-preview-content"><div className="theme-preview-sidebar"><b/><b/><b/></div><div className="theme-preview-card"><b/><i/><i/></div></div>
            </div>
            <span className="theme-option-name"><span><strong>{t.name}</strong><small>{t.hue}</small></span>{value===t.id&&<Check size={17} aria-hidden="true"/>}</span>
          </label>)}</div>
        </fieldset>)}
        <div className="theme-footer"><p>Saved on this browser automatically.</p><button type="button" className="button button--primary" onClick={close}>Done</button></div>
      </div>
    </dialog>
  </>
}
