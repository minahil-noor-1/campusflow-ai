/** Shared appearance tokens: one source of truth for the DOM and canvas map. */
export type Appearance = 'dark' | 'light'
interface Preset {
  id: string
  name: string
  hue: string
  appearance: Appearance
  base: string
  accent: string
  accentText: string
}
const PRESETS = [
  {id:'evergreen',name:'Evergreen',hue:'Green',appearance:'dark',base:'#101816',accent:'#a7e2b5',accentText:'#102519'},
  {id:'ocean',name:'Ocean',hue:'Blue',appearance:'dark',base:'#111b2b',accent:'#8fc6ff',accentText:'#0b2343'},
  {id:'amber',name:'Amber',hue:'Yellow',appearance:'dark',base:'#211b11',accent:'#f6cd79',accentText:'#312204'},
  {id:'crimson',name:'Crimson',hue:'Red',appearance:'dark',base:'#21151a',accent:'#ffafb9',accentText:'#39121d'},
  {id:'iris',name:'Iris',hue:'Purple',appearance:'dark',base:'#1b1729',accent:'#cfbaff',accentText:'#26163c'},
  {id:'graphite',name:'Graphite',hue:'Black',appearance:'dark',base:'#101114',accent:'#e1e4ec',accentText:'#17191f'},
  {id:'porcelain',name:'Porcelain',hue:'White',appearance:'light',base:'#f3f5f7',accent:'#354b63',accentText:'#ffffff'},
  {id:'sky',name:'Sky',hue:'Blue',appearance:'light',base:'#edf4fc',accent:'#17569e',accentText:'#ffffff'},
  {id:'sand',name:'Sand',hue:'Yellow',appearance:'light',base:'#f8f3e6',accent:'#80530b',accentText:'#ffffff'},
  {id:'rose',name:'Rose',hue:'Red',appearance:'light',base:'#fbf0f2',accent:'#9b304e',accentText:'#ffffff'},
  {id:'lilac',name:'Lilac',hue:'Purple',appearance:'light',base:'#f3eff9',accent:'#65439e',accentText:'#ffffff'},
  {id:'sage',name:'Sage',hue:'Green',appearance:'light',base:'#eff5ec',accent:'#30643b',accentText:'#ffffff'},
] as const satisfies readonly Preset[]
export type ThemeId = typeof PRESETS[number]['id']
export const DEFAULT_THEME: ThemeId = 'evergreen'
const KEY = 'campusflow-theme'
const channel=(hex:string,i:number)=>parseInt(hex.slice(i,i+2),16)
export function mix(a:string,b:string,portion:number) {
  return '#'+[1,3,5].map(i=>Math.round(channel(a,i)*(1-portion)+channel(b,i)*portion).toString(16).padStart(2,'0')).join('')
}
function tokens(p:Preset) {
  const dark=p.appearance==='dark'
  const bg=p.base, neutral=dark ? '#edf1f5':'#1d2835'
  const top=dark?mix(bg,'#ffffff',.025):mix(bg,'#ffffff',.78)
  const panel=dark?mix(bg,'#ffffff',.043):'#ffffff'
  const subtle=dark?mix(bg,'#ffffff',.071):mix(bg,'#ffffff',.36)
  const raised=dark?mix(bg,'#ffffff',.115):mix(bg,p.accent,.075)
  const line=dark?mix(bg,'#ffffff',.23):mix(bg,p.accent,.26)
  const lineSoft=dark?mix(bg,'#ffffff',.13):mix(bg,p.accent,.12)
  const text=dark ? '#edf1f5':'#202b38'
  const muted=dark?mix(bg,text,.76):mix(neutral,bg,.23)
  const quiet=dark?mix(bg,text,.72):mix(neutral,bg,.28)
  const accent=p.accent, accentSoft=dark?mix(panel,accent,.13):mix(panel,accent,.105)
  return {
    '--bg':bg,'--top':top,'--panel':panel,'--panel-subtle':subtle,'--raised':raised,
    '--line':line,'--line-soft':lineSoft,'--text':text,'--muted':muted,'--quiet':quiet,
    '--accent':accent,'--accent-text':p.accentText,'--accent-soft':accentSoft,
    '--mint':dark ? '#8ce6b7':'#12653f','--amber':dark ? '#ffcd89':'#8a4c05',
    '--danger':dark ? '#ffb2a9':'#a52d30',
    '--danger-bg':dark?mix(panel,'#b84b48',.20):'#fff0ef',
    '--shadow':dark ? '#00000030':'#1f293712',
    '--focus':p.accent,'--control-line':dark?mix(bg,text,.45):mix(bg,neutral,.52),
  }
}
export const THEMES=PRESETS.map(p=>({...p,colors:tokens(p)}))
export function themeById(id: ThemeId) { return THEMES.find(theme=>theme.id===id) || THEMES[0] }
export function getTheme(): ThemeId {
  try {
    const value=localStorage.getItem(KEY)
    if(value==='light')return 'sage' // preserve the previous light, green-tinted appearance
    if(value==='dark')return DEFAULT_THEME
    return THEMES.find(t=>t.id===value)?.id || DEFAULT_THEME
  } catch {return DEFAULT_THEME}
}
export function applyTheme(id: ThemeId) {
  const theme=themeById(id)
  const root=document.documentElement
  root.dataset.theme=theme.id
  root.dataset.appearance=theme.appearance
  root.style.colorScheme=theme.appearance
  for (const [key,value] of Object.entries(theme.colors))root.style.setProperty(key,value)
  const map=mapColors(id)
  const mapTokens={
    '--map-ground':map.palette.ground,'--map-text':theme.colors['--text'],'--map-muted':map.palette.label,
    '--map-selected':mix(map.palette.roof,map.palette.route,.12),
    '--map-busy':mix(map.palette.roof,map.students.queued,.15),
    '--map-closed':mix(map.palette.roof,map.students.blocked,.14),
    '--map-walking':map.students.walking,'--map-queued':map.students.queued,'--map-serving':map.students.serving,
    '--map-blocked':map.students.blocked,'--map-office-lime':map.offices.lime,'--map-office-mint':map.offices.mint,
    '--map-office-amber':map.offices.amber,'--map-office-neutral':map.offices.neutral,
    '--map-route':map.palette.route,'--map-scrollbar':map.palette.roadMark,
    '--chart-blue':theme.appearance==='dark'?'#95ccff':'#175d9e',
  }
  for (const [key,value] of Object.entries(mapTokens))root.style.setProperty(key,value)
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content',theme.colors['--top'])
}
export function saveTheme(id:ThemeId) {
  try{localStorage.setItem(KEY,id)}catch{/* private browsing: retain for this session */}
}
export function mapColors(id:ThemeId) {
  const theme=themeById(id),c=theme.colors,dark=theme.appearance==='dark'
  const ground=mix(c['--bg'],dark ? '#ffffff':'#0f2533',dark ? .06:.055)
  const wash=mix(ground,dark ? '#ffffff':'#ffffff',dark ? .045:.44)
  const roof=dark?mix(ground,'#ffffff',.095):mix(c['--panel'],ground,.14)
  const neutralRoof=dark?mix(ground,'#ffffff',.065):mix(c['--panel'],ground,.40)
  const road=mix(ground,dark ? '#ffffff':'#5e7084',dark ? .14:.21)
  const greenery=dark ? '#507d60':'#82a97f'
  const students=dark?{
    walking:'#a2d8ff',queued:'#ffce82',serving:'#91e7bd',holding:'#ffa886',blocked:'#ffaaa9',complete:'#aab8c5',
  }:{
    walking:'#00588b',queued:'#8d4d03',serving:'#006749',holding:'#943e0f',blocked:'#a72c36',complete:'#596b7a',
  }
  const offices=dark?{lime:'#b9e3a8',mint:'#8be0d0',amber:'#ffd09a',neutral:'#bbc5d0'}:
    {lime:'#365f25',mint:'#086a5b',amber:'#8d4e0b',neutral:'#536274'}
  const palette={
    ground,wash,edge:ground,grid:mix(ground,c['--text'],.12),
    bed:mix(ground,greenery,dark ? .16:.12),bedEdge:mix(ground,greenery,.30),
    roadEdge:mix(road,c['--text'],.10),road,roadMark:mix(road,c['--text'],.37),
    treeShadow:mix(ground,'#183b2a',dark ? .46:.26),tree:greenery,tree2:mix(greenery,ground,.19),treeEdge:mix(greenery,c['--text'],.16),
    shadow:mix(ground,'#000000',dark ? .34:.18),roof,neutralRoof,roofEdge:mix(roof,c['--text'],.29),
    neutralEdge:mix(neutralRoof,c['--text'],.18),roofLine:mix(roof,c['--text'],.10),neutralLine:mix(neutralRoof,c['--text'],.08),
    door:mix(road,c['--text'],.20),neutralDoor:mix(road,c['--text'],.08),label:c['--muted'],compass:c['--muted'],
    closure:students.blocked+'24',closureEdge:students.blocked,oldRoute:students.queued+'90',
    route:students.walking,halo:students.walking+'32',haloEdge:students.walking,dotEdge:dark ? '#111923':'#ffffff',pulse:students.serving,
  }
  return {palette,students,offices}
}
