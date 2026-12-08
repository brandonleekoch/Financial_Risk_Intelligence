import {useEffect, useRef} from 'react'
import {init, use, type EChartsCoreOption} from 'echarts/core'
import {LineChart, BarChart, ScatterChart, HeatmapChart} from 'echarts/charts'
import {AriaComponent, GridComponent, LegendComponent, TooltipComponent, VisualMapComponent} from 'echarts/components'
import {CanvasRenderer} from 'echarts/renderers'
import {day, label, numeric, type Row} from './data'

use([LineChart, BarChart, ScatterChart, HeatmapChart, AriaComponent, GridComponent, LegendComponent, TooltipComponent, VisualMapComponent, CanvasRenderer])
export const colors = ['#42d8bf','#81a2ff','#f3bc69','#f07f91','#aa9dec','#5cb4e7','#becb88']

export function Chart({option, name}: {option: EChartsCoreOption; name: string}) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!ref.current) return
    const el = ref.current
    const chart = init(el, undefined, {renderer: 'canvas'})
    chart.setOption({animation: false, color: colors, textStyle: {fontFamily: 'Inter, system-ui', color:'#91a1b8'},
      aria: {enabled: false}, tooltip: {trigger:'axis', backgroundColor:'#172335', borderColor:'#283850', textStyle:{color:'#eaf1fa'}},
      legend: {top: 0, textStyle:{color:'#91a1b8', fontSize: 11}, type:'scroll'},
      grid: {left: 64, right: 23, top: 39, bottom: 43}, ...option})
    const resize = new ResizeObserver(() => chart.resize())
    resize.observe(el)
    return () => {resize.disconnect(); chart.dispose()}
  }, [option])
  return <div className="chart" ref={ref} role="img" aria-label={name}/>
}

const axis = {axisLabel: {color:'#8494a9', fontSize:10, hideOverlap:true}, axisLine: {lineStyle:{color:'#2b3a4f'}}, splitLine:{lineStyle:{color:'#233044', type:'dashed'}}}
const scale = (unit: string) => (n: number) => unit === '%' ? (100*n).toFixed(1)+'%' : unit === 'USD' ? '$'+Intl.NumberFormat('en-US',{notation:'compact'}).format(n) : Number(n.toPrecision(4)).toString()
type Line = {key: string; name?: string; color?: string; dashed?: boolean; area?: boolean; kind?: 'line' | 'bar' | 'scatter'}

export function series(rows: Row[], x: string, lines: Line[], unit = '', dates = true): EChartsCoreOption {
  return {
    xAxis: {...axis, type:'category', boundaryGap: lines.some(l => l.kind === 'bar'), data: rows.map(r => dates ? day(r[x]) : label(r[x])),
      axisLabel:{...axis.axisLabel, rotate:rows.length <= 16 && !dates ? 16 : 0}},
    yAxis: {...axis, type:'value', axisLabel:{...axis.axisLabel, formatter:scale(unit)}, scale: lines.every(l => l.kind !== 'bar')},
    series: lines.map(l => ({name:l.name ?? label(l.key), type:l.kind ?? 'line', showSymbol:false, symbolSize:5,
      lineStyle:{width:1.8, type:l.dashed ? 'dashed' : 'solid'}, ...(l.color ? {color:l.color} : {}),
      ...(l.area ? {areaStyle:{opacity:.10}} : {}), data:rows.map(r => numeric(r[l.key]))})),
    tooltip: {trigger:'axis', valueFormatter: (v: number | null) => v === null ? 'Unavailable' : scale(unit)(v)},
  }
}

export function grouped(rows: Row[], x: string, group: string, y: string, unit: string, chosen?: string[]) {
  const dates = [...new Set(rows.map(r=>String(r[x])))].sort()
  const groups = chosen ?? [...new Set(rows.map(r=>String(r[group])))]
  const values = new Map(rows.map(r=>[String(r[x])+'|'+String(r[group]),r[y]]))
  return series(dates.map(d=>({[x]:d,...Object.fromEntries(groups.map(g=>[g,values.get(d+'|'+g) ?? null]))})),x,groups.map((g,i)=>({key:g,area:i===0})),unit)
}

export function forecast(rows: Row[]): EChartsCoreOption {
  const options = series(rows,'target_date',[{key:'first_release',name:'First release'},{key:'mean',name:'Forecast',dashed:true}],'%')
  return {...options, series:[
    {name:'Lower',type:'line', stack:'interval', stackStrategy:'all', symbol:'none', lineStyle:{opacity:0}, tooltip:{show:false}, data: rows.map(r=>r.lower90)},
    {name:'90% prediction interval',type:'line', stack:'interval', stackStrategy:'all', symbol:'none', lineStyle:{opacity:0},
      areaStyle:{color:'#81a2ff',opacity:.17}, tooltip:{show:false}, data:rows.map(r=>typeof r.upper90==='number' && typeof r.lower90==='number' ? r.upper90-r.lower90 : null)},
    ...(options.series as object[]),
  ], legend:{data:['First release','Forecast','90% prediction interval'],top:0,textStyle:{color:'#91a1b8',fontSize:10}}}
}

export function xy(rows: Row[], x: string, y: string, group?: string, percent = false): EChartsCoreOption {
  const groups = group ? [...new Set(rows.map(r=>String(r[group])))].slice(0,10) : ['Measured points']
  return {xAxis: {...axis,type:'value',name:label(x),nameLocation:'middle',nameGap:25,scale:true,axisLabel:{...axis.axisLabel,formatter:scale(percent?'%':'')}},
    yAxis:{...axis,type:'value',name:label(y),scale:true,axisLabel:{...axis.axisLabel,formatter:scale(percent?'%':'')}},
    tooltip:{trigger:'item'}, series: groups.map(g=>({name:label(g),type:group?'line':'scatter',symbolSize:6,showSymbol:!group,
      data:rows.filter(r=>!group||r[group]===g).filter(r=>numeric(r[x])!==null&&numeric(r[y])!==null)
        .map(r=>[r[x],r[y],r.name ?? r.strategy ?? '']).sort((a,b)=>Number(a[0])-Number(b[0]))}))}
}

export function heatmap(rows: Row[], x: string, y: string, value: string, correlation = false): EChartsCoreOption {
  const labelsX = [...new Set(rows.map(r=>String(r[x])))]
  const labelsY = [...new Set(rows.map(r=>String(r[y])))]
  return {grid:{top:10,left:70,right:24,bottom:70}, xAxis:{...axis,type:'category',data:labelsX},yAxis:{...axis,type:'category',data:labelsY},
    tooltip:{trigger:'item',formatter: (item: {value: [number,number,number]}) => `${labelsY[item.value[1]]} → ${labelsX[item.value[0]]}: ${item.value[2].toFixed(3)}`},
    visualMap:{min:correlation?-1:0,max:1,calculable:false,orient:'horizontal',left:'center',bottom:5,textStyle:{color:'#91a1b8'},
      inRange:{color:correlation?['#a94a64','#222e46','#42d8bf']:['#17243a','#257e86','#55e8ca']}},
    series:[{type:'heatmap',data:rows.map(r=>[labelsX.indexOf(String(r[x])),labelsY.indexOf(String(r[y])),r[value]])}]}
}
