import {useState} from 'react'
import {Activity, ArrowUpRight, Database, Gauge, Landmark, ScanLine, ShieldCheck, TrendingUp, Wallet} from 'lucide-react'
import {Chart, forecast, grouped, heatmap, series, xy} from './chart'
import {day, label, num, pct, usd, useCatalog, useTable, type Entry, type Profile, type Row} from './data'
import {DataTable, Notice, Panel, Readout, Select, State, Table, Visual} from './ui'

type Props = {profile:Profile; entry: Entry}
const perc = (v:unknown)=>pct(v)
const dollars = (v:unknown)=>usd(v)
const repo='https://github.com/brandonleekoch/Financial_Risk_Intelligence/blob/main/'

export function Overview({profile,entry}:Props) {
  const credit=useTable(profile,'credit_behavioral_portfolio',{segment:'all',group:'all'})
  const market=useTable(profile,'market_backtest',{portfolio:'equal',model:'historical',confidence:'0.95'})
  const fallback=useTable(profile,'market_backtest',{model:'historical',confidence:'0.95'})
  const stress=useTable(profile,'stress_credit',{product:'all'})
  const portfolio=useTable(profile,'portfolio_performance')
  const economy=useTable(profile,'economic_forecasts',{series:'growth',model:'arima_100',horizon:'1',split:'test'})
  const anomaly=useTable(profile,'anomaly_metrics',{model:'ridge',split:'test'})
  const hero=useTable(profile,'portfolio_history',{strategy:'equal'})
  const creditRow=credit.data?.rows.find(r=>r.realized_loss_usd!==null)??credit.data?.rows[0]
  const marketRow=market.data?.rows[0]??fallback.data?.rows[0]
  const macro=economy.data?.rows.filter(r=>r.mean!==null).at(-1)
  const anomalyRow=anomaly.data?.rows[0]
  const selected=['equal','buy_hold','gmv','robust']
  const buy=useTable(profile,'portfolio_history',{strategy:'buy_hold'})
  const min=useTable(profile,'portfolio_history',{strategy:'gmv'})
  const robust=useTable(profile,'portfolio_history',{strategy:'robust'})
  const h=hero.data ? [...hero.data.rows,...(buy.data?.rows??[]),...(min.data?.rows??[]),...(robust.data?.rows??[])] : undefined
  const holdings=portfolio.data?.rows.filter(r=>['equal','buy_hold','gmv','robust','risk_parity'].includes(String(r.strategy)))??[]
  return <>
    <div className="kpi-grid">
      <Readout title="Credit exposure" value={usd(creditRow?.balance_usd,true)} detail={creditRow?`${num(creditRow.loans,0)} loans · ${day(creditRow.cutoff)}`:'Behavioral portfolio'} icon={<Landmark size={16}/>}/>
      <Readout title="Expected credit loss" value={usd(creditRow?.ecl_usd,true)} detail={`Behavioral PD · ${day(creditRow?.cutoff)}`} icon={<ShieldCheck size={16}/>} kind="amber"/>
      <Readout title="Historical VaR · 95%" value={pct(marketRow?.mean_var)} detail={`${label(marketRow?.portfolio)} · test mean`} icon={<Activity size={16}/>} kind="violet"/>
      <Readout title="Ridge alert rate" value={typeof anomalyRow?.alerts_per_1000==='number'?pct(anomalyRow.alerts_per_1000/1000):'—'} detail={`${num(anomalyRow?.n,0)} evaluated transactions`} icon={<ScanLine size={16}/>} kind="blue"/>
    </div>
    <div className="overview-grid">
      <Panel title="Portfolio performance" sub="Out-of-time wealth · USD" action={<a className="icon-link" href="/portfolio" aria-label="Open portfolio intelligence"><ArrowUpRight size={18}/></a>}>
        {h?<Chart name="Portfolio wealth comparison" option={grouped(h,'date','strategy','value','USD',selected)}/>:<State error={hero.error} retry={hero.retry}/>}
        <div className="chart-foot"><span>After measured trading costs</span><span>{entry.tables.portfolio_history.first} — {entry.tables.portfolio_history.last}</span></div>
      </Panel>
      <Panel title="Risk brief" sub="Independent research books" action={<Gauge size={19} className="muted"/>}>
        <div className="brief">
          <div><span><TrendingUp size={16}/> One-month growth forecast</span><strong>{pct(macro?.mean)}</strong><small>{day(macro?.target_date)} · synthetic ARIMA</small></div>
          <div><span><Activity size={16}/> Expected shortfall · 95%</span><strong>{pct(marketRow?.mean_es)}</strong><small>Historical method · test mean</small></div>
          <div><span><ScanLine size={16}/> Anomaly average precision</span><strong>{num(anomalyRow?.average_precision,4)}</strong><small>{pct(anomalyRow?.prevalence)} injected prevalence</small></div>
          <div><span><ShieldCheck size={16}/> Registry snapshot</span><strong>{entry.operations.aliases?.champion ? `v${entry.operations.aliases.champion}` : '—'}</strong><small>{entry.operations.aliases ? 'Approved research champion' : 'No approval snapshot for this profile'}</small></div>
        </div>
      </Panel>
    </div>
    <div className="overview-grid lower-grid">
      <Visual title="Credit losses by scenario" sub="Expected credit loss · USD · fixed eligible cohort" rows={stress} make={r=>series(r,'scenario',[{key:'ecl_usd',name:'Expected credit loss',kind:'bar',color:'#4db9ab'}],'USD',false)}/>
      <Panel title="Strategy comparison" sub="Realized test-period results" action={<Wallet size={18} className="muted"/>}><Table rows={holdings} fields={['strategy','net_return','max_drawdown','sharpe']} format={{net_return:perc,max_drawdown:perc}}/></Panel>
    </div>
  </>
}

export function Economic({profile,entry}:Props) {
  const [indicator,setIndicator]=useState('growth')
  const [model,setModel]=useState('arima_100')
  const [horizon,setHorizon]=useState('1')
  const [yieldDate,setYieldDate]=useState('')
  const [historyIndicator,setHistoryIndicator]=useState('policy')
  const [treasurySeries,setTreasurySeries]=useState('ust_10y')
  const [recession,setRecession]=useState('prevalence')
  const catalog=useCatalog(profile,'economic_forecasts').data
  const rec=useCatalog(profile,'economic_recession').data
  const hist=useTable(profile,'economic_history',{series:historyIndicator})
  const historyChoices=useCatalog(profile,'economic_history').data
  const treasury=useTable(profile,'treasury_actual',{series:treasurySeries})
  const treasuryChoices=useCatalog(profile,'treasury_actual').data
  const prediction=useTable(profile,'economic_forecasts',{series:indicator,model,horizon,split:'test'})
  const yields=useTable(profile,'economic_yields')
  const recessionRows=useTable(profile,'economic_recession',{model:recession,horizon:'3'})
  const curve=yields.data?.rows.find(r=>r.observation===yieldDate)??yields.data?.rows.at(-1)
  return <>
    <div className="controls"><Select name="Indicator" value={indicator} values={catalog?.filters.series??[indicator]} onChange={setIndicator}/><Select name="Forecast model" value={model} values={catalog?.filters.model??[model]} onChange={setModel}/><Select name="Horizon (months)" value={horizon} values={catalog?.filters.horizon??[horizon]} onChange={setHorizon}/></div>
    <div className="grid-two">
      <Panel title="Synthetic economic observations" sub="First published simulated release" action={<Select name="Historical series" value={historyIndicator} values={historyChoices?.filters.series??[historyIndicator]} onChange={setHistoryIndicator}/>}>
        {hist.data?<Chart name="Synthetic economic observations" option={series(hist.data.rows,'observation',[{key:'value',name:label(historyIndicator),area:true}],['price_index','housing_index','output_index','financial_conditions','gdp_quarterly'].includes(historyIndicator)?'':'%')}/>:<State error={hist.error}/>}
      </Panel>
      <Visual title="Forecast and uncertainty" sub="Held-out targets · first release versus forecast" rows={prediction} make={forecast}/>
      <Panel title="Treasury curve" sub="Synthetic yields · annual nominal rates" action={<Select name="Observation" value={yieldDate} values={['',...(yields.data?.rows??[]).map(r=>String(r.observation))]} onChange={setYieldDate}/>}>
        {curve?<><Chart name="Treasury curve" option={series(['3m','2y','10y'].map(k=>({maturity:k,yield:curve[k]})),'maturity',[{key:'yield',area:true}], '%',false)}/><div className="chart-foot"><span>{day(curve.observation)}</span><span>10y–2y {num(curve['10y_2y_bp'])} bp · {num(curve['10y_2y_bp_inversion_streak'])} months inverted</span></div></>:<State error={yields.error}/>}
      </Panel>
      <Panel title="Recession onset" sub="Three-month synthetic outcome" action={<Select name="Recession model" value={recession} values={rec?.filters.model??[recession]} onChange={setRecession}/>}>
        {recessionRows.data?.rows.length?<Chart name="Recession probabilities and outcomes" option={series(recessionRows.data.rows,'origin',[{key:'outcome',color:'#78889f'},{key:'probability'}],'%')}/>:<State error={recessionRows.error} empty={!!recessionRows.data}/>}
      </Panel>
    </div>
    {entry.sources.treasury&&<Panel title="U.S. Treasury par yields" sub="Actual latest-snapshot observations · native percent · dated availability unknown" action={<Select name="Treasury maturity" value={treasurySeries} values={treasuryChoices?.filters.series??[treasurySeries]} onChange={setTreasurySeries}/>}>
      {treasury.data?<Chart name="Actual Treasury par yield observations" option={series(treasury.data.rows,'observation',[{key:'value',name:label(treasurySeries),area:true}], '')}/>:<State error={treasury.error}/>}
      <div className="chart-foot"><span>Publisher U.S. Department of the Treasury</span><span>{treasury.data?.table.first} — {treasury.data?.table.last}</span></div>
    </Panel>}
    <Notice>Recession discrimination was weak and varied across horizons. Synthetic release-aware forecasts are separate from the latest government snapshots documented in Data &amp; Research.</Notice>
    <DataTable title="Forecast error comparison" exportable profile={profile} name="economic_errors" filters={{series:indicator,horizon,split:'test',target_release:'first_release'}} fields={['model','forecasts','mae','rmse','mase','coverage90']} format={{coverage90:perc}} max={28}/>
    <DataTable title="Recession evaluation" profile={profile} name="economic_recession_metrics" fields={['model','horizon','events','roc_auc','average_precision','brier','status']} max={18}/>
    <DataTable title="Fixed-income sensitivity" profile={profile} name="economic_bonds" fields={['shock_bp','price','modified','convexity','dv01','repriced','exact_change','approximate_change']} format={{exact_change:perc,approximate_change:perc}}/>
  </>
}

export function Credit({profile}:Props) {
  const [cohort,setCohort]=useState('behavioral')
  const [product,setProduct]=useState('')
  const [model,setModel]=useState('')
  const [cutoff,setCutoff]=useState('')
  const [vintage,setVintage]=useState('all')
  const base='credit_'+cohort+'_'
  const c=useCatalog(profile,base+'portfolio').data
  const models=useCatalog(profile,base+'roc').data
  const pf={segment:product?'product':'all',group:product||'all',cutoff}
  const book=useTable(profile,base+'portfolio',pf)
  const curve=useTable(profile,base+'roc',{model})
  const pr=useTable(profile,base+'pr',{model})
  const cal=useTable(profile,base+'calibration',{model})
  const migrationOptions=useCatalog(profile,'credit_migration').data
  const migration=useTable(profile,'credit_migration',{product:product||'all',vintage})
  const survival=useTable(profile,base+'survival',{product:product||'all'})
  return <>
    <div className="controls"><Select name="Cohort" value={cohort} values={['behavioral','origination']} onChange={v=>{setCohort(v);setCutoff('');setModel('')}}/><Select name="Loan product" value={product} values={['',...(c?.filters.group??[]).filter(v=>['auto','business','mortgage','personal','revolving','student'].includes(v))]} onChange={setProduct}/><Select name="PD model" value={model} values={['',...(models?.filters.model??[])]} onChange={setModel}/><Select name="Cutoff" value={cutoff} values={['',...(c?.filters.cutoff??[])]} onChange={setCutoff}/><Select name="Migration vintage" value={vintage} values={migrationOptions?.filters.vintage??[vintage]} onChange={setVintage}/></div>
    <Notice>Expected loss exceeded realized losses at a mature development cutoff. Blank realized values indicate outcomes that had not matured in the research panel.</Notice>
    <div className="grid-two">
      <Visual title="Expected and realized loss" sub="Separate measures at each evaluation cutoff · USD" rows={book} make={r=>series(r,'cutoff',[{key:'ecl_usd',name:'Expected loss',area:true},{key:'realized_loss_usd',name:'Realized loss',kind:'bar'}],'USD')}/>
      <Visual title="Credit migration" sub="Observed transition probabilities by opening state" rows={migration} make={r=>heatmap(r,'to_state','from_state','probability')}/>
      <Visual title="Receiver operating characteristic" sub="False-positive rate versus true-positive rate" rows={curve} make={r=>xy(r,'fpr','tpr','model',true)}/>
      <Visual title="Precision–recall" sub="Out-of-time probability of default models" rows={pr} make={r=>xy(r,'recall','precision','model',true)}/>
      <Visual title="PD calibration" sub="Mean predicted probability against observed default rate" rows={cal} make={r=>xy(r,'predicted','observed','model',true)}/>
      <Visual title="Survival and competing risks" sub="Event-free survival and cumulative incidence · months" rows={survival} make={r=>series(r,'month',[{key:'event_free_survival'},{key:'cif_defaulted'},{key:'cif_prepaid'},{key:'cif_paid'}],'%',false)}/>
    </div>
    <DataTable title="Credit book reconciliation" profile={profile} name={base+'portfolio'} filters={pf} fields={['cutoff','loans','balance_usd','ecl_usd','realized_loss_usd','mean_pd']} format={{balance_usd:dollars,ecl_usd:dollars,realized_loss_usd:dollars,mean_pd:perc}}/>
    <DataTable title="PD evaluation by segment" profile={profile} name={base+'segments'} filters={{model}} fields={['segment','group','model','n','events','roc_auc','average_precision','brier']} max={20}/>
    <div className="grid-two"><DataTable title="LGD and EAD conditional error" profile={profile} name={base+'conditional'} filters={{product}}/><DataTable title="Scorecard points and weight of evidence" profile={profile} name={base+'scorecard'}/></div>
  </>
}

export function Market({profile,entry}:Props) {
  const options=useCatalog(profile,'market_tail').data
  const [book,setBook]=useState('equal')
  const [method,setMethod]=useState('historical')
  const [confidence,setConfidence]=useState('0.95')
  const [start,setStart]=useState('')
  const [end,setEnd]=useState('')
  const [factor,setFactor]=useState('')
  const [asset,setAsset]=useState('SYN01')
  const dates={...(start?{start}:{}),...(end?{end}:{})}
  const tail=useTable(profile,'market_tail',{portfolio:book,model:method,confidence},5100,dates)
  const hist=useTable(profile,'market_history',{portfolio:book},5100,dates)
  const vol=useTable(profile,'market_volatility',{portfolio:book},5100,dates)
  const matrix=useTable(profile,'market_matrix')
  const risk=useTable(profile,'market_risk_share',{portfolio:book,method:'sample'})
  const factorOptions=useCatalog(profile,'market_factors').data
  const assets=useCatalog(profile,'market_returns').data
  const assetReturns=useTable(profile,'market_returns',{asset},5100,dates)
  return <>
    <div className="controls"><Select name="Portfolio" value={book} values={options?.filters.portfolio??[book]} onChange={setBook}/><Select name="Tail method" value={method} values={options?.filters.model??[method]} onChange={setMethod}/><Select name="Confidence" value={confidence} values={options?.filters.confidence??[confidence]} onChange={setConfidence}/><label className="select"><span>From</span><input aria-label="From" type="date" value={start} onChange={e=>setStart(e.target.value)}/></label><label className="select"><span>To</span><input aria-label="To" type="date" value={end} onChange={e=>setEnd(e.target.value)}/></label></div>
    <Notice>Loss-positive tail measures use a {num(entry.sources.market.scope.horizon_trading_days,0)}-observation forecast horizon. Amber markers identify every breach in the selected sample.</Notice>
    <div className="grid-two">
      <Visual title="Realized loss and tail forecasts" sub="Loss-positive returns · exceptions shown in amber" rows={tail} make={r=>series(r.map(x=>({...x,breach:x.exception?x.loss:null})),'date',[{key:'loss',name:'Realized loss',color:'#758aa7'},{key:'var',name:'VaR'},{key:'es',name:'Expected shortfall',dashed:true},{key:'breach',name:'Exception',kind:'scatter',color:'#f3bc69'}],'%')}/>
      <Visual title="Conditional volatility" sub="Square root of the forecast horizon variance" rows={vol} make={r=>series(r.map(x=>({...x,...Object.fromEntries(['rolling','ewma','arch','garch','garch_t'].map(k=>[k,typeof x[k]==='number'?Math.sqrt(x[k]):null]))})),'date',[{key:'rolling'},{key:'ewma'},{key:'arch'},{key:'garch'},{key:'garch_t',name:'Student-t GARCH'}],'%')}/>
      <Visual title="Asset correlation" sub="Last dated rolling estimate" rows={matrix} make={r=>heatmap(r,'asset','other','correlation',true)}/>
      <Visual title="Portfolio drawdown" sub="Relative to prior peak wealth" rows={hist} make={r=>series(r,'date',[{key:'drawdown',color:'#d78396',area:true}],'%')}/>
      <Visual title="Risk contribution" sub="Sample covariance · share of portfolio risk" rows={risk} make={r=>series(r,'asset',[{key:'risk_share',kind:'bar'}],'%',false)}/>
      <Visual title="Portfolio returns" sub="Synthetic realized portfolio returns" rows={hist} make={r=>series(r,'date',[{key:'return',kind:'bar'}],'%')}/>
    </div>
    <div className="controls"><Select name="Synthetic asset" value={asset} values={assets?.filters.asset??[asset]} onChange={setAsset}/></div>
    <div className="grid-two">
      <Visual title="Asset return history" sub="Synthetic weekday total returns" rows={assetReturns} make={r=>series(r,'date',[{key:'return_decimal',name:asset}],'%')}/>
      <Visual title="Return histogram" sub="Equal-width bins span the observed minimum and maximum" rows={assetReturns} make={r=>{
        const values=r.map(x=>Number(x.return_decimal))
        const min=Math.min(...values), max=Math.max(...values)
        const width=(max-min)/16||1
        const bins=Array.from({length:16},(_,i)=>({returns:pct(min+width*(i+.5),1),observations:0}))
        for(const value of values) bins[Math.min(15,Math.floor((value-min)/width))].observations++
        return series(bins,'returns',[{key:'observations',kind:'bar'}],'',false)
      }}/>
    </div>
    <DataTable title="VaR backtesting" profile={profile} name="market_backtest" filters={{portfolio:book,confidence}} fields={['model','n','exceptions','expected_exceptions','exception_rate','mean_var','mean_es','conditional_p']} format={{exception_rate:perc,mean_var:perc,mean_es:perc}} exportable max={20}/>
    <div className="controls"><Select name="Factor regression" value={factor} values={['',...(factorOptions?.filters.model??[])]} onChange={setFactor}/></div>
    <DataTable title="Factor coefficients" sub="Synthetic factor returns · research regressions" profile={profile} name="market_factors" filters={{model:factor}} max={24}/>
  </>
}

function Sensitivity({profile, assets}: {profile:Profile; assets:string[]}) {
  const [weights,setWeights]=useState(()=>Object.fromEntries(assets.map(a=>[a,String(100/assets.length)])))
  const [output,setOutput]=useState<Row>()
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  async function calculate() {
    setError(''); setOutput(undefined); setBusy(true)
    try {
      const res=await fetch(`/api/v1/${profile}/calculate/portfolio`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({weights:Object.fromEntries(assets.map(a=>[a,Number(weights[a])/100]))})})
      if(!res.ok) throw Error('Enter long-only weights totaling 100%.')
      setOutput(await res.json())
    } catch (e) {setError((e as Error).message)} finally {setBusy(false)}
  }
  return <Panel title="Allocation sensitivity" sub="First test-origin expected returns and covariance · long-only">
    <form className="calculator" onSubmit={e=>{e.preventDefault(); void calculate()}}>
      {assets.map(a=><label className="select" key={a}><span>{a} weight (%)</span><input type="number" required min="0" max="100" step="any" value={weights[a]} onChange={e=>{setWeights({...weights,[a]:e.target.value});setOutput(undefined)}}/></label>)}
      <button type="submit" className="primary" disabled={busy||!assets.length}>{busy?'Calculating…':'Estimate risk'}</button>
      <button type="button" onClick={()=>{setWeights(Object.fromEntries(assets.map(a=>[a,String(100/assets.length)])));setOutput(undefined);setError('')}}>Reset weights</button>
    </form>
    {error&&<p className="form-message" role="alert">{error}</p>}
    {output&&<p className="form-message" role="status">Estimated daily return <b>{pct(output.daily_return,3)}</b> · Annualized volatility <b>{pct(output.annualized_volatility)}</b> · {day(output.date)}</p>}
  </Panel>
}

export function Portfolio({profile}:Props) {
  const [strategy,setStrategy]=useState('equal')
  const [benchmark,setBenchmark]=useState('buy_hold')
  const [frontier,setFrontier]=useState('')
  const [cost,setCost]=useState('')
  const catalog=useCatalog(profile,'portfolio_performance').data
  const frontierCatalog=useCatalog(profile,'portfolio_frontier').data
  const costCatalog=useCatalog(profile,'portfolio_costs').data
  const performance=useTable(profile,'portfolio_performance')
  const a=useTable(profile,'portfolio_history',{strategy})
  const b=useTable(profile,'portfolio_history',{strategy:benchmark})
  const points=useTable(profile,'portfolio_frontier')
  const weights=useTable(profile,'portfolio_frontier_weights',{name:frontier||frontierCatalog?.filters.name[0]||'not_selected'})
  const alloc=useTable(profile,'portfolio_allocations',{strategy})
  const cov=useTable(profile,'portfolio_covariance')
  const portfolios=catalog?.filters.strategy??['equal','buy_hold']
  const histories=a.data&&b.data?[...a.data.rows,...b.data.rows]:null
  const initial=alloc.data?.rows[0]?.date
  const holdings=alloc.data?.rows.filter(r=>r.date===initial)??[]
  const assets=[...new Set(cov.data?.rows.map(r=>String(r.asset))??[])].sort()
  return <>
    <div className="controls"><Select name="Strategy" value={strategy} values={portfolios} onChange={setStrategy}/><Select name="Comparison strategy" value={benchmark} values={portfolios} onChange={setBenchmark}/><Select name="Frontier allocation" value={frontier} values={['',...(frontierCatalog?.filters.name??[])]} onChange={setFrontier}/></div>
    <div className="grid-two">
      <Panel title="Portfolio wealth" sub="Net of transaction costs · USD">
        {histories?<Chart name="Portfolio wealth" option={grouped(histories,'date','strategy','value','USD',[...new Set([strategy,benchmark])])}/>:<State error={a.error??b.error}/>}
      </Panel>
      <Visual title="Efficient frontier" sub="Estimated daily return and volatility · first test origin" rows={points} make={r=>xy(r,'estimated_volatility','estimated_return',undefined,true)}/>
      <Panel title="Portfolio drawdown" sub="Realized loss from previous peak">
        {histories?<Chart name="Portfolio drawdown" option={grouped(histories,'date','strategy','drawdown','%',[...new Set([strategy,benchmark])])}/>:<State error={a.error??b.error}/>}
      </Panel>
      <Visual title="Risk–return comparison" sub="Realized annualized volatility and net return" rows={performance} make={r=>xy(r,'annualized_volatility','annualized_return',undefined,true)}/>
      <Panel title="Executed allocation" sub={`First rebalance · ${day(initial)}`}>
        {holdings.length?<Chart name="Executed allocation and risk share" option={series(holdings,'asset',[{key:'executed_weight',kind:'bar'},{key:'risk_share',kind:'bar'}],'%',false)}/>:<State error={alloc.error} empty={!!alloc.data}/>}
      </Panel>
      <Visual title="Frontier point weights" sub="Weights from the evaluated optimizer solution" rows={weights} make={r=>series(r,'asset',[{key:'weight',kind:'bar'}],'%',false)}/>
    </div>
    <Sensitivity key={assets.join()} profile={profile} assets={assets}/>
    <DataTable title="Portfolio strategy results" sub="Benchmark-relative measures use the original equal-weight baseline" profile={profile} name="portfolio_performance" exportable max={20} fields={['strategy','ending_value','net_return','annualized_volatility','sharpe','max_drawdown','trading_cost','annualized_one_way_turnover','tracking_error','information_ratio']} format={{ending_value:dollars,net_return:perc,annualized_volatility:perc,max_drawdown:perc,trading_cost:dollars,annualized_one_way_turnover:perc,tracking_error:perc}}/>
    <div className="controls"><Select name="Measured cost (bp)" value={cost} values={['',...(costCatalog?.filters.cost_bps??[])]} onChange={setCost}/></div>
    <DataTable title="Transaction-cost sensitivity grid" profile={profile} name="portfolio_costs" filters={{strategy,cost_bps:cost}} format={{net_return:perc,trading_cost:dollars,annualized_one_way_turnover:perc}}/>
    <Panel title="Estimated factor exposure by holding" sub="Market beta at the first rebalance"><Table rows={holdings} fields={['asset','executed_weight','factor_Mkt-RF','risk_share']} format={{executed_weight:perc,risk_share:perc}}/></Panel>
  </>
}

function BondCalculator() {
  const [ytm,setYtm]=useState('4')
  const [shock,setShock]=useState('100')
  const [result,setResult]=useState<Row>()
  const [error,setError]=useState('')
  async function calculate() {
    setResult(undefined);setError('')
    try {
      const res=await fetch('/api/v1/calculate/bond',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({annual_yield:Number(ytm)/100,shock_bp:Number(shock)})})
      if(!res.ok) throw Error('Yield or shock is outside the calculator bounds.')
      setResult(await res.json())
    }catch(e){setError((e as Error).message)}
  }
  return <Panel title="Bond repricing" sub="USD 1,000 face · 4% semiannual coupon · 10 years">
    <form className="calculator" onSubmit={e=>{e.preventDefault();void calculate()}}>
      <label className="select"><span>Nominal yield (%)</span><input type="number" step="0.01" min="0" max="35" required value={ytm} onChange={e=>{setYtm(e.target.value);setResult(undefined)}}/></label>
      <label className="select"><span>Yield shock (bp)</span><input type="number" min="-500" max="1500" required value={shock} onChange={e=>{setShock(e.target.value);setResult(undefined)}}/></label>
      <button className="primary" type="submit">Reprice bond</button>
    </form>
    {error&&<p className="form-message" role="alert">{error}</p>}
    {result&&<p className="form-message" role="status">Price {usd(result.price)} → {usd(result.repriced)} · Exact change {pct(result.exact_change)} · Modified duration {num(result.modified)} · Convexity {num(result.convexity)} · DV01 ${num(result.dv01,4)}</p>}
  </Panel>
}

export function Stress({profile}:Props) {
  const [scenario,setScenario]=useState('severe_adverse')
  const [baseline,setBaseline]=useState('baseline')
  const [variable,setVariable]=useState('unemployment')
  const [strategy,setStrategy]=useState('equal')
  const catalog=useCatalog(profile,'stress_paths').data
  const strat=useCatalog(profile,'stress_investment').data
  const a=useTable(profile,'stress_paths',{scenario,variable})
  const b=useTable(profile,'stress_paths',{scenario:baseline,variable})
  const cr=useTable(profile,'stress_credit',{product:'all'})
  const mr=useTable(profile,'stress_investment',{strategy})
  const rows=a.data&&b.data?[...a.data.rows,...b.data.rows]:null
  const book=cr.data?.rows.find(r=>r.scenario===scenario)
  const inv=mr.data?.rows.find(r=>r.scenario===scenario)
  const comparator=cr.data?.rows.find(r=>r.scenario===baseline)
  return <>
    <div className="controls"><Select name="Scenario" value={scenario} values={catalog?.filters.scenario??[scenario]} onChange={setScenario}/><Select name="Compare with" value={baseline} values={catalog?.filters.scenario??[baseline]} onChange={setBaseline}/><Select name="Transmission variable" value={variable} values={catalog?.filters.variable??[variable]} onChange={setVariable}/><Select name="Investment strategy" value={strategy} values={strat?.filters.strategy??[strategy]} onChange={setStrategy}/></div>
    <div className="kpi-grid compact">
      <Readout title="Credit book" value={usd(book?.exposure_usd,true)} detail={`${num(book?.loans,0)} eligible loans`} icon={<Landmark size={16}/>}/>
      <Readout title="Credit expected loss" value={usd(book?.ecl_usd,true)} detail={`Δ ${typeof book?.ecl_usd==='number'&&typeof comparator?.ecl_usd==='number'?usd(book.ecl_usd-comparator.ecl_usd):'—'} vs ${label(baseline)}`} icon={<ShieldCheck size={16}/>} kind="amber"/>
      <Readout title="Investment notional" value={usd(inv?.notional_usd,true)} detail={label(strategy)} icon={<Wallet size={16}/>} kind="violet"/>
      <Readout title="Investment path loss" value={usd(inv?.scenario_loss_usd,true)} detail={`${num(inv?.horizon_months,0)} months · ${day(inv?.macro_origin)} origin`} icon={<Activity size={16}/>} kind="blue"/>
    </div>
    <div className="grid-two">
      <Panel title="Economic scenario paths" sub={`Central paths · ${label(variable)}`}>{rows?<Chart name="Economic scenario paths" option={grouped(rows,'date','scenario','central','%',[...new Set([scenario,baseline])])}/>:<State error={a.error??b.error}/>}</Panel>
      <Visual title="Credit expected loss by scenario" sub="Fixed eligible credit book · USD" rows={cr} make={r=>series(r,'scenario',[{key:'ecl_usd',kind:'bar'}],'USD',false)}/>
    </div>
    <Notice>Credit expected loss, investment path loss, VaR and expected shortfall describe different quantities. The calculations preserve the separate credit and investment books.</Notice>
    <DataTable title="Stressed credit transmission" exportable profile={profile} name="stress_credit" filters={{scenario}} fields={['product','loans','mean_pd','ead_weighted_lgd','conditional_ead_usd','ecl_usd','incremental_ecl_usd']} format={{mean_pd:perc,ead_weighted_lgd:perc,conditional_ead_usd:dollars,ecl_usd:dollars,incremental_ecl_usd:dollars}}/>
    <DataTable title="Investment strategy sensitivity" profile={profile} name="stress_investment" filters={{scenario}} fields={['strategy','notional_usd','scenario_loss_usd','incremental_scenario_loss_usd','horizon_mc_var95_usd','horizon_mc_es95_usd','path_drawdown']} format={{notional_usd:dollars,scenario_loss_usd:dollars,incremental_scenario_loss_usd:dollars,horizon_mc_var95_usd:dollars,horizon_mc_es95_usd:dollars,path_drawdown:perc}}/>
    <DataTable title="Bond scenario transmission" profile={profile} name="stress_bonds" filters={{scenario}}/>
    <BondCalculator/>
    <DataTable title="Measured sensitivity grid" profile={profile} name="stress_sensitivity" format={{credit_ecl_usd:dollars,investment_mc_es95_usd:dollars,investment_path_loss_usd:dollars}}/>
  </>
}

export function Anomaly({profile,entry}:Props) {
  const [model,setModel]=useState('ridge')
  const [budget,setBudget]=useState('0.01')
  const [cost,setCost]=useState('5')
  const [offset,setOffset]=useState(0)
  const [alertStart,setAlertStart]=useState('')
  const [alertEnd,setAlertEnd]=useState('')
  const catalog=useCatalog(profile,'anomaly_metrics').data
  const curves=useTable(profile,'anomaly_curves',{kind:'pr',model})
  const roc=useTable(profile,'anomaly_curves',{kind:'roc',model})
  const distribution=useTable(profile,'anomaly_distribution',{model})
  const capacity=useTable(profile,'anomaly_capacity',{model,window:'overall',setting_type:'fraction'})
  const alerts=useTable(profile,'anomaly_alerts',{},15,{offset:String(offset),...(alertStart?{start:alertStart}:{}),...(alertEnd?{end:alertEnd}:{})})
  const chosen=capacity.data?.rows.find(r=>String(r.setting)===budget)
  const amount=typeof chosen?.alerts==='number'&&Number(cost)>=0&&Number(cost)<=1000?chosen.alerts*Number(cost):null
  const speed=entry.sources.scoring.scope.rows_per_second
  return <>
    <div className="controls"><Select name="Detector" value={model} values={catalog?.filters.model??[model]} onChange={setModel}/></div>
    <div className="grid-two">
      <Visual title="Precision–recall curve" sub={`Held-out synthetic labels · ${label(model)}`} rows={curves} make={r=>xy(r,'x','y','model',true)}/>
      <Visual title="Receiver operating characteristic" sub="False-positive rate versus true-positive rate" rows={roc} make={r=>xy(r,'x','y','model',true)}/>
      <Visual title="Score distribution by class" sub="Empirical score quantiles" rows={distribution} make={r=>xy(r,'quantile','score','class')}/>
      <Visual title="Review capacity" sub="Retrospective top-K · measured settings" rows={capacity} make={r=>xy(r,'setting','precision',undefined,true)}/>
    </div>
    <DataTable title="Detector evaluation" sub="Natural prevalence test cohort · evaluation truth joined after scoring" profile={profile} name="anomaly_metrics" filters={{split:'test'}} fields={['model','n','positives','prevalence','average_precision','roc_auc','precision','recall','alerts_per_1000','tp','fp','fn','tn']} format={{prevalence:perc,precision:perc,recall:perc}} exportable max={20}/>
    <Panel title="Alert review budget" sub="Measured retrospective ranking · review costs are hypothetical">
      <div className="calculator"><Select name="Review fraction" value={budget} values={(capacity.data?.rows??[]).map(r=>String(r.setting))} onChange={setBudget}/><label className="select"><span>Cost per review (USD)</span><input type="number" min="0" max="1000" value={cost} onChange={e=>setCost(e.target.value)}/></label></div>
      {chosen?<><Table rows={[{...chosen,hypothetical_review_cost:amount}]} fields={['alerts','detected','false_alerts','missed','precision','recall','hypothetical_review_cost']} format={{precision:perc,recall:perc,hypothetical_review_cost:dollars}}/><p className="footnote">The ranking experiment applies to a completed test window. Review costs model staff time only.</p></>:<State error={capacity.error} empty={!!capacity.data}/>}
    </Panel>
    <Panel title="Transaction alert explorer" sub={`Registered inference · ${entry.tables.anomaly_alerts.sampling} · ${num(speed,0)} scored rows/s`}>
      <div className="calculator"><label className="select"><span>Alert from</span><input type="date" aria-label="Alert from" value={alertStart} onChange={e=>{setOffset(0);setAlertStart(e.target.value)}}/></label><label className="select"><span>Alert to</span><input type="date" aria-label="Alert to" value={alertEnd} onChange={e=>{setOffset(0);setAlertEnd(e.target.value)}}/></label><button onClick={()=>{setOffset(0);setAlertStart('');setAlertEnd('')}}>Reset dates</button></div>
      {alerts.data?<><Table rows={alerts.data.rows} fields={['transaction_id','event_timestamp','amount_usd','model_version','raw_anomaly_score','threshold','alert_rank','reason_codes']} format={{amount_usd:dollars}} max={15}/><div className="pagination"><button disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-15))}>Previous</button><span>{alerts.data.total ? `${offset+1}–${Math.min(offset+15,alerts.data.total)} of ${num(alerts.data.total,0)}` : '0 alerts'}</span><button disabled={offset+15>=alerts.data.total} onClick={()=>setOffset(offset+15)}>Next</button></div></>:<State error={alerts.error} retry={alerts.retry}/>}
    </Panel>
    <div className="grid-two"><DataTable title="Detection by anomaly family" profile={profile} name="anomaly_families" filters={{model,kind:'scenario'}} format={{alert_rate:perc}}/><DataTable title="Held-out family generalization" profile={profile} name="anomaly_unseen" fields={['model','family','positives','average_precision','precision','recall']} format={{precision:perc,recall:perc}} max={20}/></div>
  </>
}

export function Operations({profile,entry}:Props) {
  const {operations:o}=entry
  const drift=(o.drift??[]).filter(r=>!r.rejected)
  const features=o.features?.filter(r=>r.psi).map(r=>({...r,psi:Number(r.psi)})).sort((a,b)=>b.psi-a.psi).slice(0,12)
  return <>
    <Notice>These receipts reflect local research approvals. Current production service status and registry mutations are outside the terminal.</Notice>
    <div className="kpi-grid">
      <Readout title="Champion" value={o.aliases?.champion?`v${o.aliases.champion}`:'—'} detail="Approved research alias" icon={<ShieldCheck size={16}/>}/>
      <Readout title="Challenger" value={o.aliases?.challenger?`v${o.aliases.challenger}`:'—'} detail="Research comparison alias" icon={<Activity size={16}/>} kind="violet"/>
      <Readout title="Registered versions" value={num(o.versions?.length,0)} detail="Sanitized registry snapshot" icon={<Database size={16}/>} kind="blue"/>
      <Readout title="Inference replay" value={o.replay?.identical?'Matched':'—'} detail={o.replay?`${num(o.replay.rows,0)} development predictions`:'No replay receipt for this profile'} icon={<ScanLine size={16}/>} kind="amber"/>
    </div>
    {!o.versions&&<Notice>The approval, registry, and drift exercise is attached to the Small profile. This profile supplies detector fit history below.</Notice>}
    {o.versions&&<><Panel title="Registry inventory" sub="Local model metadata snapshot · trusted model artifact hashes"><Table rows={o.versions} fields={['version','validation','status','schema','model_sha256','run_id']}/></Panel>
      <Panel title="Approval and rollback history" sub="Includes the blocked candidate and the earlier credit PD lineage"><Table rows={o.decisions??[]} fields={['event','actor','reason','previous','new','candidate','current_champion','run_id']}/></Panel></>}
    {!!drift.length&&<><div className="grid-two"><Panel title="Alert and prediction drift" sub="Paired controlled intervention"><Chart name="Alert and prediction drift" option={series(drift,'mode',[{key:'alert_rate',kind:'bar'},{key:'alert_disagreement',kind:'bar'}],'%',false)}/></Panel>
      <Panel title="Largest feature drift" sub="Population stability index · fixed reference bins">{features&&<Chart name="Largest feature drift" option={series(features,'feature',[{key:'psi',kind:'bar'}],'',false)}/>}</Panel></div>
      <Panel title="Mature label outcome" sub="Comparison windows use a declared label-availability delay"><Table rows={drift.map(r=>({mode:r.mode,n:r.n,population:r.population,drift_flags:r.drift_flags,...r.matured_performance}))} fields={['mode','n','population','eligible','positives','precision','recall','average_precision','brier','false_positive_rate','drift_flags']} format={{precision:perc,recall:perc,false_positive_rate:perc}}/></Panel></>}
    <DataTable title="Detector experiments" profile={profile} name="ops_runs" max={20}/>
  </>
}

export function Research({profile,entry}:Props) {
  const sourceRows=Object.entries(entry.sources).map(([name,s])=>({domain:name,classification:s.classification,model:s.model_version,fingerprint:s.fingerprint,code:s.code_sha,publication:s.publication}))
  const coverage=Object.entries(entry.tables).filter(([,t])=>t.first).map(([resource,t])=>({resource,rows:t.rows,first:t.first,last:t.last,source:t.source_file,sampling:t.sampling}))
  return <>
    <div className="grid-two">
      <Panel title="Source policy" sub="Publication eligibility and historical availability">
        <ul className="policy">
          <li><b>Project-generated synthetic data</b><span>Credit, market, portfolio, macro, stress and transaction results in this application.</span></li>
          <li><b>Direct government observations</b><span>BLS, U.S. Treasury and Federal Reserve Board latest snapshots were acquired in Milestone 5. Historical vintages were unavailable. Only the bounded Treasury par-yield publication is included for description.</span></li>
          <li><b>SEC EDGAR</b><span>Prior filings research preserves filing and availability dates. Review incorporated content rights before publication.</span></li>
          <li><b>Restricted and deferred sources</b><span>French Library private descriptive research, Freddie Mac, FRED/ALFRED, Alpha Vantage and deferred BEA acquisition stay outside the terminal.</span></li>
        </ul>
      </Panel>
      <Panel title="Research documentation" sub="Assumptions, testing, and reproduction">
        <ul className="policy">
          {['Financial assumptions','Research integrity','Data licensing','Financial data dictionary','Point-in-time research'].map(doc=><li key={doc}><a href={repo+'docs/'+doc.toLowerCase().replaceAll(' ','_')+'.md'}>{doc} <ArrowUpRight size={13}/></a></li>)}
          {[1,2,3,4,5,6].map(n=><li key={n}><a href={repo+`reports/milestone_${n}_validation.md`}>Milestone {n} validation <ArrowUpRight size={13}/></a></li>)}
        </ul>
      </Panel>
    </div>
    <Panel title="Profile and source fingerprints" sub={`${label(profile)} · origin identities and model versions`}><Table rows={sourceRows} max={20}/></Panel>
    <Panel title="Observation coverage" sub="Dates belong to the source series and do not imply cross-domain alignment"><Table rows={coverage} max={60}/></Panel>
    <Panel title="Reproduce locally" sub="From your repository checkout"><pre>uv sync --locked --extra terminal{'\n'}npm --prefix terminal-web ci{'\n'}npm --prefix terminal-web run build{'\n'}uv run --locked --extra terminal uvicorn financial_risk_intelligence.terminal.api:create_app --factory --port 3000</pre></Panel>
  </>
}
