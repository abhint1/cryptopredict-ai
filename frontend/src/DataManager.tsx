import React from 'react';

const API = 'http://localhost:8000';
type Status = { total_symbols:number; statuses:Record<string,{jobs:number;candles:number}>; recent_jobs:Array<{symbol:string;interval:string;status:string;candles_saved:number;last_error?:string|null}>; coverage:Array<{interval:string;symbols:number;candles:number;oldest_open_time:number|null;newest_open_time:number|null}>; coverage_details:Array<{symbol:string;interval:string;candles:number;closed_candles:number|null;history_days:number;coverage_pct:number;estimated_missing_candles:number}> };

export default function DataManager(){
 const [days,setDays]=React.useState(7);
 const [intervals,setIntervals]=React.useState<string[]>(['5m','15m']);
 const [status,setStatus]=React.useState<Status|null>(null);
 const [busy,setBusy]=React.useState(false);
 const [message,setMessage]=React.useState('');
 const [error,setError]=React.useState('');
 const [coverageInterval,setCoverageInterval]=React.useState('5m');
 const [coverageSearch,setCoverageSearch]=React.useState('');
 const refresh=React.useCallback(()=>fetch(API+'/api/admin/backfill/status').then(r=>{if(!r.ok)throw new Error('Could not load backfill status');return r.json()}).then(setStatus).catch(e=>setError(e.message)),[]);
 React.useEffect(()=>{refresh();const timer=setInterval(refresh,4000);return()=>clearInterval(timer)},[refresh]);
 const start=async()=>{setBusy(true);setError('');setMessage('');try{const r=await fetch(API+'/api/admin/backfill/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({days,intervals})});const data=await r.json();if(!r.ok)throw new Error(data.detail||'Could not start backfill');setMessage(data.queued_jobs?data.queued_jobs+' symbol/interval jobs queued.':'No new jobs needed; existing jobs are already queued or completed.');refresh()}catch(e:any){setError(e.message)}finally{setBusy(false)}};
 const retry=async()=>{setBusy(true);setError('');try{const r=await fetch(API+'/api/admin/backfill/retry-failed',{method:'POST'});const data=await r.json();if(!r.ok)throw new Error(data.detail||'Retry failed');setMessage(data.retried_jobs+' failed jobs queued for retry.');refresh()}catch(e:any){setError(e.message)}finally{setBusy(false)}};
 const totals=(key:string)=>Object.values(status?.statuses||{}).reduce((n,x)=>n+x[key as 'jobs'|'candles'],0);
 const jobs=status?.statuses||{};
 return <section className="panel data-manager">
  <div className="panelhead"><div><h2>Historical data manager</h2><p>Queue resumable Binance candle downloads across all active USDT perpetual contracts.</p></div><div className="status"><i/> Live kline ingestion enabled</div></div>
  <div className="data-controls">
   <label>History window<select value={days} onChange={e=>setDays(Number(e.target.value))}><option value={1}>Last 1 day</option><option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option><option value={365}>Last 365 days</option></select></label>
   <div className="interval-picks"><label><input type="checkbox" checked={intervals.includes('5m')} onChange={e=>setIntervals(v=>e.target.checked?[...v,'5m']:v.filter(x=>x!=='5m'))}/> 5-minute</label><label><input type="checkbox" checked={intervals.includes('15m')} onChange={e=>setIntervals(v=>e.target.checked?[...v,'15m']:v.filter(x=>x!=='15m'))}/> 15-minute</label></div>
   <button disabled={busy||!intervals.length} onClick={start}>{busy?'Working…':'Start / resume download'}</button>
   <button className="secondary-action" disabled={busy||!(jobs.failed?.jobs)} onClick={retry}>Retry failed ({jobs.failed?.jobs||0})</button>
   <button className="secondary-action" disabled={busy||!intervals.length} onClick={async()=>{setBusy(true);setError('');setMessage('');try{const r=await fetch(API+'/api/admin/backfill/undercovered',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({days,intervals})});const data=await r.json();if(!r.ok)throw new Error(data.detail||'Could not queue under-covered symbols');setMessage(data.undercovered_symbols+' under-covered symbols found; '+data.queued_jobs+' jobs queued.');refresh()}catch(e:any){setError(e.message)}finally{setBusy(false)}}}>Backfill under-covered</button>

  </div>
  {message&&<p className="success-note">{message}</p>}{error&&<p className="error">{error}</p>}
  <div className="data-stats">
   <article><small>ACTIVE CONTRACTS</small><strong>{status?.total_symbols??'—'}</strong></article>
   <article><small>QUEUED</small><strong>{jobs.queued?.jobs||0}</strong></article>
   <article><small>RUNNING</small><strong>{jobs.running?.jobs||0}</strong></article>
   <article><small>COMPLETED</small><strong>{jobs.completed?.jobs||0}</strong></article>
   <article><small>FAILED</small><strong>{jobs.failed?.jobs||0}</strong></article>
   <article><small>BACKFILLED CANDLES</small><strong>{totals('candles').toLocaleString()}</strong></article>
  </div>
  <h3 className="subheading">Stored candle coverage</h3>
  <div className="coverage-grid">{(status?.coverage||[]).map(c=><article key={c.interval}><b>{c.interval}</b><strong>{c.candles.toLocaleString()}</strong><small>{c.symbols} symbols with stored candles</small></article>)}{!status?.coverage?.length&&<p className="hint">No stored candles yet.</p>}</div>
  <h3 className="subheading">Per-symbol historical coverage</h3>
  <div className="data-controls">
   <label>Timeframe<select value={coverageInterval} onChange={e=>setCoverageInterval(e.target.value)}><option value="5m">5-minute</option><option value="15m">15-minute</option></select></label>
   <label>Search symbol<input value={coverageSearch} onChange={e=>setCoverageSearch(e.target.value.toUpperCase())} placeholder="e.g. BTCUSDT"/></label>
  </div>
  <div className="tablewrap"><table><thead><tr><th>SYMBOL</th><th>CANDLES</th><th>CLOSED</th><th>HISTORY DAYS</th><th>OBSERVED COVERAGE</th><th>EST. MISSING</th></tr></thead><tbody>{(status?.coverage_details||[]).filter(x=>x.interval===coverageInterval&&x.symbol.includes(coverageSearch)).slice(0,100).map(x=><tr key={x.symbol+x.interval}><td>{x.symbol}</td><td>{x.candles.toLocaleString()}</td><td>{(x.closed_candles||0).toLocaleString()}</td><td>{x.history_days.toFixed(1)}</td><td>{x.coverage_pct.toFixed(1)}%</td><td>{x.estimated_missing_candles.toLocaleString()}</td></tr>)}</tbody></table>{!status?.coverage_details?.length&&<p className="hint">Per-symbol coverage is loading…</p>}</div>
  <p className="hint">Observed coverage measures gaps only between each symbol's oldest and newest stored candles. It does not measure missing history before or after that range. Showing up to 100 matching symbols.</p>
  <h3 className="subheading">Latest jobs</h3>
  <div className="tablewrap"><table><thead><tr><th>SYMBOL</th><th>INTERVAL</th><th>STATUS</th><th>CANDLES SAVED</th><th>ERROR</th></tr></thead><tbody>{(status?.recent_jobs||[]).map((j,i)=><tr key={j.symbol+j.interval+i}><td>{j.symbol}</td><td>{j.interval}</td><td>{j.status}</td><td>{j.candles_saved.toLocaleString()}</td><td>{j.last_error||'—'}</td></tr>)}</tbody></table>{!status?.recent_jobs?.length&&<p className="hint">No backfill jobs yet. Start a download to populate history.</p>}</div>
  <p className="hint">Downloads run locally with three workers. Start with 7 days; larger all-market backfills can take substantial time and disk space. Jobs resume from their saved cursor after a backend restart.</p>
 </section>
}
