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
 const [researchSymbol,setResearchSymbol]=React.useState('BTCUSDT'),[researchInterval,setResearchInterval]=React.useState<'5m'|'15m'>('5m'),[research,setResearch]=React.useState<any>(null),[researchBusy,setResearchBusy]=React.useState(false),[researchMessage,setResearchMessage]=React.useState('');
 const runResearch=async()=>{setResearchBusy(true);setResearchMessage('');try{const url=API+'/api/research/walk-forward?symbol='+encodeURIComponent(researchSymbol.trim().toUpperCase())+'&interval='+researchInterval+'&limit=1000&min_train=60';const r=await fetch(url);const d=await r.json();if(!r.ok)throw new Error(d.detail||'Research request failed');setResearch(d);if(!d.tested_forecasts)setResearchMessage(d.message||'Not enough history yet.')}catch(e:any){setResearchMessage(e.message);setResearch(null)}finally{setResearchBusy(false)}};
 const [ml,setMl]=React.useState<any>(null),[mlBusy,setMlBusy]=React.useState(false),[mlMessage,setMlMessage]=React.useState('');
 const runMl=async()=>{setMlBusy(true);setMlMessage('');try{const url=API+'/api/research/ml-walk-forward?symbol='+encodeURIComponent(researchSymbol.trim().toUpperCase())+'&interval='+researchInterval+'&limit=1000&min_train=120&refit_every=12';const r=await fetch(url);const d=await r.json();if(!r.ok)throw new Error(d.detail||'ML research request failed');setMl(d);if(!d.tested_forecasts)setMlMessage(d.message||'Not enough history yet.')}catch(e:any){setMlMessage(e.message);setMl(null)}finally{setMlBusy(false)}};
 const [universeSymbols,setUniverseSymbols]=React.useState('BTCUSDT,ETHUSDT,SOLUSDT'),[universeInterval,setUniverseInterval]=React.useState<'5m'|'15m'>('5m'),[universe,setUniverse]=React.useState<any>(null),[universeBusy,setUniverseBusy]=React.useState(false),[universeMessage,setUniverseMessage]=React.useState('');
 const runUniverse=async()=>{universeMessage&&setUniverseMessage('');setUniverseBusy(true);try{const url=API+'/api/research/universe-ml?symbols='+encodeURIComponent(universeSymbols.trim())+'&interval='+universeInterval+'&limit=1000&min_train=120&refit_every=12';const r=await fetch(url);const d=await r.json();if(!r.ok)throw new Error(d.detail||'Multi-symbol benchmark failed');setUniverse(d)}catch(e:any){setUniverseMessage(e.message);setUniverse(null)}finally{setUniverseBusy(false)}};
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
  <h3 className="subheading">Walk-forward model comparison · Phase 5</h3>
  <p className="hint">Chronological rolling-origin evaluation. Every forecast is built only from candles before its target.</p>
  <div className="filters">
   <input aria-label="Research symbol" value={researchSymbol} onChange={e=>setResearchSymbol(e.target.value.toUpperCase())} placeholder="BTCUSDT"/>
   <select value={researchInterval} onChange={e=>setResearchInterval(e.target.value as '5m'|'15m')}><option value="5m">5 minute</option><option value="15m">15 minute</option></select>
   <button className="primary-action" disabled={researchBusy||!researchSymbol.trim()} onClick={runResearch}>{researchBusy?'Evaluating…':'Run historical comparison'}</button>
  </div>
  {researchMessage&&<p className="hint">{researchMessage}</p>}
  {research&&<><p className="hint">{research.symbol} · {research.interval} · {research.candles} closed candles · {research.tested_forecasts} walk-forward forecasts</p>
   <div className="tablewrap"><table><thead><tr><th>MODEL</th><th>FORECASTS</th><th>DIRECTION</th><th>CLOSE ERROR</th><th>OHLC ERROR</th><th>RANGE COVERAGE</th></tr></thead><tbody>{research.models.map((m:any)=><tr key={m.model}><td>{m.model}</td><td>{m.forecasts}</td><td>{n(m.direction_accuracy_pct,1)}%</td><td>{n(m.mean_close_error_pct,4)}%</td><td>{n(m.mean_ohlc_error_pct,4)}%</td><td>{n(m.range_coverage_pct,1)}%</td></tr>)}</tbody></table></div>
   <p className="hint">{research.methodology} {research.warning}</p>
   {research.latest_features&&<div className="indicator-grid">{Object.entries(research.latest_features).filter(([k,v])=>k!=='samples'&&v!=null).map(([k,v])=><article key={k}><small>{k.replaceAll('_',' ').toUpperCase()}</small><strong>{typeof v==='number'?v.toPrecision(6):String(v)}</strong></article>)}</div>}
  </>}
  <h3 className="subheading">Machine-learning benchmark · Random Forest vs LightGBM</h3>
  <p className="hint">Expanding-window evaluation. Random Forest and LightGBM are periodically refit using only earlier closed candles and scored on identical target candles. Compare both with the baseline section above; these are not trading signals.</p>
  <div className="filters">
   <button className="primary-action" disabled={mlBusy||!researchSymbol.trim()} onClick={runMl}>{mlBusy?'Training / evaluating…':'Run ML walk-forward'}</button>
  </div>
  {mlMessage&&<p className="hint">{mlMessage}</p>}
  {ml&&<><p className="hint">{ml.symbol} · {ml.interval} · {ml.candles} closed candles · {ml.tested_forecasts} out-of-sample forecasts · {ml.refits} refits</p>
   {ml.models?.length>0&&<div className="tablewrap"><table><thead><tr><th>MODEL</th><th>FORECASTS</th><th>DIRECTION</th><th>CLOSE ERROR</th><th>OHLC ERROR</th><th>RANGE COVERAGE</th></tr></thead><tbody>{ml.models.map((m:any)=><tr key={m.model}><td>{m.model}</td><td>{m.forecasts}</td><td>{n(m.direction_accuracy_pct,1)}%</td><td>{n(m.mean_close_error_pct,4)}%</td><td>{n(m.mean_ohlc_error_pct,4)}%</td><td>{n(m.range_coverage_pct,1)}%</td></tr>)}</tbody></table></div>}
   <p className="hint">{ml.methodology} {ml.warning}</p>
  </>}
  <h3 className="subheading">Multi-symbol validation · Phase 7</h3>
  <p className="hint">Run the same walk-forward benchmark across several active contracts. Symbols with insufficient history or invalid coverage are reported separately rather than silently excluded.</p>
  <div className="filters">
   <input aria-label="Validation symbols" value={universeSymbols} onChange={e=>setUniverseSymbols(e.target.value.toUpperCase())} placeholder="BTCUSDT,ETHUSDT,SOLUSDT"/>
   <select value={universeInterval} onChange={e=>setUniverseInterval(e.target.value as '5m'|'15m')}><option value="5m">5 minute</option><option value="15m">15 minute</option></select>
   <button className="primary-action" disabled={universeBusy||!universeSymbols.trim()} onClick={runUniverse}>{universeBusy?'Benchmarking…':'Run multi-symbol benchmark'}</button>
  </div>
  {universeMessage&&<p className="hint">{universeMessage}</p>}
  {universe&&<><p className="hint">{universe.interval} · {universe.results?.length||0} requested symbols</p>
   <div className="tablewrap"><table><thead><tr><th>SYMBOL</th><th>MODEL</th><th>FORECASTS</th><th>DIRECTION</th><th>DIRECTION COVERAGE</th><th>CLOSE ERROR</th><th>OHLC ERROR</th><th>RANGE COVERAGE</th></tr></thead><tbody>{universe.results?.flatMap((item:any)=>(item.benchmark?.models||[]).map((m:any)=><tr key={item.symbol+m.model}><td>{item.symbol}</td><td>{m.model}</td><td>{m.forecasts}</td><td>{n(m.direction_accuracy_pct,1)}%</td><td>{n(m.directional_coverage_pct,1)}%</td><td>{n(m.mean_close_error_pct,4)}%</td><td>{n(m.mean_ohlc_error_pct,4)}%</td><td>{n(m.range_coverage_pct,1)}%</td></tr>))}</tbody></table></div>
   {universe.results?.filter((item:any)=>item.error||!item.benchmark?.tested_forecasts).map((item:any)=><p className="hint" key={item.symbol}>{item.symbol}: {item.error||item.benchmark?.message||'No usable benchmark result'}</p>)}
   <p className="hint">{universe.warning}</p>
  </>}
  {message&&<p className="success-note">{message}</p>}
 </section>;
}
