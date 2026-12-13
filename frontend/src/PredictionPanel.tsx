import React from 'react';

const API = 'http://localhost:8000';
type Row = {symbol:string;interval:string;forecasts:number;direction_accuracy_pct:number;mean_close_error_pct:number;mean_ohlc_error_pct:number;range_coverage_pct:number};
type Prediction = {symbol:string;interval:string;status:string;created_at:number;target_open_time:number;predicted_open:number;predicted_high:number;predicted_low:number;predicted_close:number;actual_open:number|null;actual_high:number|null;actual_low:number|null;actual_close:number|null;close_error_pct:number|null;direction_correct:number|null;range_covered:number|null};
const n=(v:number|null|undefined,d=5)=>v==null?'—':v.toFixed(d);
export default function PredictionPanel(){
 const [data,setData]=React.useState<any>(null),[busy,setBusy]=React.useState(false),[message,setMessage]=React.useState('');
 const refresh=React.useCallback(()=>fetch(API+'/api/predictions/summary').then(r=>r.json()).then(setData).catch(()=>{}),[]);
 React.useEffect(()=>{refresh();const t=setInterval(refresh,10000);return()=>clearInterval(t)},[refresh]);
 const generate=async()=>{setBusy(true);setMessage('');try{const r=await fetch(API+'/api/predictions/generate',{method:'POST'});const d=await r.json();if(!r.ok)throw new Error(d.detail||'Generation failed');setMessage('Created '+d.created+' new forecasts; evaluated '+d.evaluated+' completed forecasts.');refresh()}catch(e:any){setMessage(e.message)}finally{setBusy(false)}};
 const overall=data?.overall||{};
 return <section className="panel prediction-panel">
  <div className="panelhead"><div><h2>Prediction lab</h2><p>Next-candle forecasts for 5m and 15m markets · baseline model v1</p></div><button className="primary-action" disabled={busy} onClick={generate}>{busy?'Generating…':'Generate / evaluate now'}</button></div>
  <div className="data-stats">
   <article><small>PENDING</small><strong>{data?.counts?.pending||0}</strong></article>
   <article><small>EVALUATED</small><strong>{overall.evaluated||0}</strong></article>
   <article><small>DIRECTION ACCURACY</small><strong>{n(overall.direction_accuracy_pct,1)}%</strong></article>
   <article><small>MEAN CLOSE ERROR</small><strong>{n(overall.mean_close_error_pct,3)}%</strong></article>
   <article><small>OHLC MAE</small><strong>{n(overall.mean_ohlc_error_pct,3)}%</strong></article>
   <article><small>RANGE COVERAGE</small><strong>{n(overall.range_coverage_pct,1)}%</strong></article>
  </div>
  <p className="hint">{data?.note||'Collecting data…'} Generation also runs automatically in the backend.</p>
  <h3 className="subheading">Leaderboard · minimum 5 evaluated forecasts</h3>
  <div className="tablewrap"><table><thead><tr><th>SYMBOL</th><th>INTERVAL</th><th>FORECASTS</th><th>DIRECTION</th><th>CLOSE ERROR</th><th>OHLC ERROR</th><th>RANGE COVERAGE</th></tr></thead><tbody>{(data?.leaderboard||[]).map((r:Row)=><tr key={r.symbol+r.interval}><td>{r.symbol}</td><td>{r.interval}</td><td>{r.forecasts}</td><td>{n(r.direction_accuracy_pct,1)}%</td><td>{n(r.mean_close_error_pct,3)}%</td><td>{n(r.mean_ohlc_error_pct,3)}%</td><td>{n(r.range_coverage_pct,1)}%</td></tr>)}</tbody></table>{!data?.leaderboard?.length&&<p className="hint">Leaderboard appears after each symbol/timeframe has at least five evaluated forecasts.</p>}</div>
  <h3 className="subheading">Latest forecasts</h3>
  <div className="tablewrap"><table><thead><tr><th>SYMBOL</th><th>TIMEFRAME</th><th>STATUS</th><th>TARGET UTC</th><th>PREDICTED O/H/L/C</th><th>ACTUAL CLOSE</th><th>CLOSE ERROR</th></tr></thead><tbody>{(data?.recent||[]).map((p:Prediction)=><tr key={p.symbol+p.interval+p.target_open_time}><td>{p.symbol}</td><td>{p.interval}</td><td>{p.status}</td><td>{new Date(p.target_open_time).toLocaleString()}</td><td>{[p.predicted_open,p.predicted_high,p.predicted_low,p.predicted_close].map(x=>n(x,6)).join(' / ')}</td><td>{n(p.actual_close,6)}</td><td>{p.close_error_pct==null?'—':n(p.close_error_pct,3)+'%'}</td></tr>)}</tbody></table>{!data?.recent?.length&&<p className="hint">No forecasts yet. At least 25 closed candles are required per symbol and timeframe.</p>}</div>
  {message&&<p className="success-note">{message}</p>}
 </section>;
}
