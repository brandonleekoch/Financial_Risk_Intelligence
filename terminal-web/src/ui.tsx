import {ArrowDownToLine, Info, RefreshCw} from 'lucide-react'
import type {ReactNode} from 'react'
import {label, num, type Profile, type Row, useTable} from './data'
import {Chart} from './chart'
import type {EChartsCoreOption} from 'echarts/core'

export function Panel({title, sub, action, children, className=''}:{title:string;sub?:string;action?:ReactNode;children:ReactNode;className?:string}) {
  return <section className={'panel '+className}><div className="panel-head"><div><h2>{title}</h2>{sub&&<p>{sub}</p>}</div>{action}</div>{children}</section>
}

export function Select({name, value, values, onChange}: {name:string;value:string;values:string[];onChange:(v:string)=>void}) {
  return <label className="select"><span>{name}</span><select aria-label={name} value={value} onChange={e=>onChange(e.target.value)}>{values.map(v=><option key={v} value={v}>{v ? label(v) : 'All'}</option>)}</select></label>
}

export function Notice({children}:{children:ReactNode}) {return <div className="notice"><Info size={16}/><span>{children}</span></div>}

export function State({error,retry,empty}:{error?:string;retry?:()=>void;empty?:boolean}) {
  return <div className="data-state" role={error?'alert':'status'}>{error ?? (empty?'No observations match the selected filters.':'Loading research data…')}{error&&retry&&<button onClick={retry}><RefreshCw size={13}/> Retry</button>}</div>
}

export function Table({rows,fields,format={},max=20}: {rows:Row[];fields?:string[];format?:Record<string,(v:unknown)=>string>;max?:number}) {
  if (!rows.length) return <State empty/>
  const cols=fields??Object.keys(rows[0])
  return <div className="table-scroll" tabIndex={0} role="region" aria-label="Analytical data table"><table><thead><tr>{cols.map(k=><th key={k} scope="col">{label(k)}</th>)}</tr></thead><tbody>{rows.slice(0,max).map((row,i)=><tr key={i}>{cols.map(k=><td key={k}>{format[k]?.(row[k]) ?? (typeof row[k]==='number'?num(row[k],5):Array.isArray(row[k])?row[k].join(' · '):String(row[k]??'—'))}</td>)}</tr>)}</tbody></table></div>
}

export function Visual({title,sub,rows,make}:{title:string;sub?:string;rows:ReturnType<typeof useTable>;make:(r:Row[])=>EChartsCoreOption}) {
  return <Panel title={title} sub={sub}>{rows.data?.rows.length ? <Chart name={title} option={make(rows.data.rows)}/> : <State error={rows.error} retry={rows.retry} empty={!!rows.data}/>}</Panel>
}

export function Readout({title,value,detail,icon,kind='teal'}:{title:string;value:string;detail:string;icon:ReactNode;kind?:string}) {
  return <article className="kpi"><div className="kpi-label"><span className={'kpi-icon '+kind}>{icon}</span>{title}</div><strong>{value}</strong><span className="kpi-detail">{detail}</span></article>
}

export function DataTable({title,sub,profile,name,filters={},fields,format,max=12,exportable=false}:{title:string;sub?:string;profile:Profile;name:string;filters?:Record<string,string>;fields?:string[];format?:Record<string,(v:unknown)=>string>;max?:number;exportable?:boolean}) {
  const q=useTable(profile,name,filters,Math.min(max,100))
  const params=new URLSearchParams()
  Object.entries(filters).forEach(([k,v])=>{if(v)params.append('filter',k+'='+v)})
  return <Panel title={title} sub={sub} action={exportable?<a className="button" href={`/api/v1/${profile}/export/${name}?${params}`}><ArrowDownToLine size={14}/> CSV</a>:undefined}>
    {q.data?<Table rows={q.data.rows} fields={fields} format={format} max={max}/>:<State error={q.error} retry={q.retry}/>}
    {q.data&&q.data.total>max&&<p className="footnote">Showing the first {max} of {num(q.data.total,0)} matching rows.</p>}
  </Panel>
}
