import {useEffect, useState, type ComponentType, type MouseEvent} from 'react'
import {createRoot} from 'react-dom/client'
import {Activity, ArrowUpRight, BookOpen, ChartNoAxesCombined, ChevronDown, Database, Gauge, GitBranch, Globe2, Layers3, LayoutDashboard, Menu, Moon, ScanLine, ShieldCheck, Sun, X} from 'lucide-react'
import {Anomaly, Credit, Economic, Market, Operations, Overview, Portfolio, Research, Stress} from './pages'
import {day, label, useJson, type Bundle, type Entry, type Profile} from './data'
import {State} from './ui'
import './style.css'

const pages = [
  {key:'overview', name:'Executive Overview', icon:LayoutDashboard, component:Overview, group:'Workspace', description:'A consolidated view of credit exposure, market risk, and portfolio performance.'},
  {key:'economic', name:'Economic Intelligence', icon:Globe2, component:Economic, group:'Analysis', description:'Trace release-aware observations, macro forecasts, and rates across the synthetic economy.'},
  {key:'credit', name:'Credit Risk', icon:ShieldCheck, component:Credit, group:'Analysis', description:'Examine default models, loss projections, and migration across the synthetic loan book.'},
  {key:'market', name:'Market Risk', icon:Activity, component:Market, group:'Analysis', description:'Compare tail forecasts, conditional volatility, and portfolio exposures.'},
  {key:'portfolio', name:'Portfolio Intelligence', icon:ChartNoAxesCombined, component:Portfolio, group:'Analysis', description:'Inspect realized strategy performance, allocations, and the estimated efficient frontier.'},
  {key:'stress', name:'Stress Testing', icon:Gauge, component:Stress, group:'Analysis', description:'Compare hypothetical economic paths and their effects on the two research books.'},
  {key:'anomaly', name:'Anomaly Detection', icon:ScanLine, component:Anomaly, group:'Analysis', description:'Evaluate detectors, review capacity, and the signals behind synthetic transaction alerts.'},
  {key:'operations', name:'Model Operations', icon:Layers3, component:Operations, group:'Governance', description:'Inspect model approvals, reproducible inference, and distribution monitoring.'},
  {key:'research', name:'Data & Research', icon:Database, component:Research, group:'Governance', description:'Inspect source fingerprints, publication scope, observation coverage, and research methods.'},
]
const route = () => pages.find(p=>p.key===location.pathname.slice(1))?.key ?? 'overview'

function App() {
  const [page,setPage]=useState(route)
  const [menu,setMenu]=useState(false)
  const [compact,setCompact]=useState(()=>matchMedia('(max-width: 900px)').matches)
  useEffect(()=>{
    const query=matchMedia('(max-width: 900px)')
    const change=()=>{setCompact(query.matches);setMenu(false)}
    query.addEventListener('change',change)
    return ()=>query.removeEventListener('change',change)
  },[])
  useEffect(()=>{
    if(!menu) return
    document.querySelector<HTMLElement>('.sidebar nav a[aria-current]')?.focus()
    const onKey=(event:KeyboardEvent)=>{
      if(event.key==='Escape') {
        setMenu(false)
        document.querySelector<HTMLElement>('.mobile-menu')?.focus()
      }
    }
    document.addEventListener('keydown',onKey)
    return ()=>document.removeEventListener('keydown',onKey)
  },[menu])
  const [profile,setProfile]=useState<Profile>(()=>{const value=localStorage.getItem('fri-profile');return value==='development'||value==='research'?value:'small'})
  const [light,setLight]=useState(()=>localStorage.getItem('fri-theme')==='light')
  const bundle=useJson<Bundle>('/api/v1/metadata')
  const current=pages.find(p=>p.key===page)??pages[0]
  const Page:ComponentType<{profile:Profile;entry:Entry}>=current.component
  const entry=bundle.data?.profiles[profile]
  const mode=bundle.data?.mode
  useEffect(()=>{const fn=()=>{setPage(route());setMenu(false)}; window.addEventListener('popstate',fn);return()=>window.removeEventListener('popstate',fn)},[])
  useEffect(()=>{document.documentElement.dataset.theme=light?'light':'dark';localStorage.setItem('fri-theme',light?'light':'dark')},[light])
  useEffect(()=>{document.title=current.name+' · Financial Risk Terminal'},[current.name])
  function navigate(e:MouseEvent<HTMLAnchorElement>, key:string) {
    if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey) return
    e.preventDefault();history.pushState(null,'','/'+key);setPage(key);setMenu(false);window.scrollTo(0,0)
    requestAnimationFrame(()=>document.querySelector<HTMLElement>('main h1')?.focus())
  }
  const source=entry?.sources[({economic:'economic',credit:'credit',market:'market',portfolio:'portfolio',stress:'stress',anomaly:'anomaly',operations:'scoring',research:'credit',overview:'market'} as Record<string,string>)[page]]
  const scopeTable=entry?.tables[({economic:'economic_history',credit:'credit_behavioral_portfolio',market:'market_tail',portfolio:'portfolio_history',stress:'stress_paths',anomaly:'anomaly_alerts',operations:'anomaly_alerts',research:'portfolio_history',overview:'portfolio_history'} as Record<string,string>)[page]]
  return <div className="shell">
    <a className="skip" href="#main-content">Skip to analysis</a>
    {menu&&<button aria-label="Close navigation overlay" className="overlay" onClick={()=>setMenu(false)}/>}
    <aside inert={compact&&!menu} className={'sidebar '+(menu?'open':'')}>
      <a href="/overview" onClick={e=>navigate(e,'overview')} className="brand"><span className="brand-mark"><ChartNoAxesCombined size={22}/></span><span><b>Financial Risk</b><small>RESEARCH TERMINAL</small></span></a>
      <nav aria-label="Primary navigation">
        {['Workspace','Analysis','Governance'].map(group=><div className="nav-group" key={group}><div className="nav-label">{group}</div>{pages.filter(p=>p.group===group).map(p=><a key={p.key} href={'/'+p.key} aria-current={page===p.key?'page':undefined} onClick={e=>navigate(e,p.key)}><p.icon size={17} strokeWidth={1.7}/><span>{p.name}</span></a>)}</div>)}
      </nav>
      <div className="side-bottom">
        <div className="side-dataset"><i className={bundle.data?'dot':'dot inactive'}/><div><b>{bundle.data?'Dataset verified':'Dataset status'}</b><small>{mode==='local'?'Local research mode':'Synthetic research bundle'}</small></div></div>
        <a href="https://github.com/brandonleekoch/Financial_Risk_Intelligence" className="side-source"><BookOpen size={15}/> Repository <ArrowUpRight size={13}/></a>
      </div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="crumb"><button className="mobile-menu icon-link" aria-expanded={menu} aria-label={menu?'Close navigation':'Open navigation'} onClick={()=>setMenu(!menu)}>{menu?<X size={20}/>:<Menu size={20}/>}</button><span className="crumb-root">Risk Terminal</span><span className="slash">/</span><span>{current.name}</span></div>
        <div className="top-controls"><span className="mode"><span className="dot"/> {mode==='local'?'Local research':page==='economic'&&entry?.sources.treasury?'Synthetic + Treasury':'Synthetic research'}</span>
          <label className="profile"><span>Profile</span><select aria-label="Research profile" value={profile} onChange={e=>{const value=e.target.value as Profile;setProfile(value);localStorage.setItem('fri-profile',value)}}>{(['small','development','research'] as Profile[]).map(p=><option key={p} disabled={!!bundle.data&&!bundle.data.profiles[p]} value={p}>{label(p)}</option>)}</select><ChevronDown size={13}/></label>
          <button className="icon-link theme" aria-label={light?'Switch to dark theme':'Switch to light theme'} onClick={()=>setLight(!light)}>{light?<Moon size={17}/>:<Sun size={17}/>}</button>
        </div>
      </header>
      <main id="main-content">
        <div className="page-head"><div><h1 tabIndex={-1}>{current.name}</h1><p>{current.description}</p></div>
          {source&&<div className="source-chip"><GitBranch size={15}/><span><b>{mode==='local'?'Local research':'Portable demo'}</b><small>{source.fingerprint.slice(0,8)} · {label(profile)}</small></span></div>}
        </div>
        {!entry ? <State error={bundle.error??(bundle.data?'The selected profile is unavailable. Choose a supported profile.':undefined)} retry={bundle.retry}/> : <Page key={page+profile} profile={profile} entry={entry}/>}
        <footer><span>Educational financial research · fictional exposures</span>{scopeTable&&<span>Source coverage {day(scopeTable.first)} — {day(scopeTable.last)}</span>}</footer>
      </main>
    </div>
  </div>
}

createRoot(document.getElementById('root')!).render(<App/>)
