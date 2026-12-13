import React from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';
import DataManager from './DataManager';
import PredictionPanel from './PredictionPanel';

const API='http://localhost:8000';
type Market={symbol:string;base_asset:string;quote_asset:string;status:string;last_price:number|null;price_change_percent:number|null;quote_volume:number|null;high_price:number|null;low_price:number|null};
type Candle={open_time:number;open:number;high:number;low:number;close:number;volume:number};
type Indicators={ema20:number|null;ema50:number|null;ema200:number|null;rsi14:number|null;macd:number|null;macd_signal:number|null;macd_histogram:number|null;bollinger_upper:number|null;bollinger_middle:number|null;bollinger_lower:number|null;atr14:number|null;samples:number};

const money=(v:number|null|undefined)=>v==null?'—':v.toLocaleString(undefined,{maximumFractionDigits:8});
const compact=(v:number|null|undefined)=>v==null?'—':Intl.NumberFormat('en-US',{notation:'compact',maximumFractionDigits:2}).format(v);
const pct=(v:number|null|undefined)=>v==null?'—':(v>0?'+':'')+v.toFixed(2)+'%';

function CandleChart({items}:{items:Candle[]}){
 if(!items.length)return <div className="chart-empty">No stored candles for this interval yet.</div>;
 const visible=items.slice(-120), max=Math.max(...visible.map(x=>x.high)), min=Math.min(...visible.map(x=>x.low));
 const span=max-min||1, xStep=1000/visible.length, y=(v:number)=>292-(v-min)/span*264;
 return <svg className="candle-chart" viewBox="0 0 1000 320" preserveAspectRatio="none" role="img" aria-label="Candlestick chart">
  {[0,1,2,3].map(i=><g key={i}><line x1="0" x2="1000" y1={28+i*88} y2={28+i*88} stroke="#253249" strokeDasharray="4 5"/><text x="995" y={23+i*88} textAnchor="end" fill="#7586a2" fontSize="11">{(max-(span*i/3)).toPrecision(6)}</text></g>)}
  {visible.map((c,i)=>{const x=i*xStep+xStep/2,up=c.close>=c.open,top=y(Math.max(c.open,c.close)),bottom=y(Math.min(c.open,c.close));return <g key={c.open_time}><line x1={x} x2={x} y1={y(c.high)} y2={y(c.low)} stroke={up?'#35d39a':'#fb7185'} strokeWidth="1.4"/><rect x={x-xStep*.29} y={top} width={Math.max(2,xStep*.58)} height={Math.max(1,bottom-top)} fill={up?'#35d39a':'#fb7185'} /></g>})}
 </svg>;
}

function App(){
 const [markets,setMarkets]=React.useState<Market[]>([]),[query,setQuery]=React.useState(''),[sort,setSort]=React.useState('quote_volume'),[health,setHealth]=React.useState<any>(null);
 const [selected,setSelected]=React.useState<string|null>(null),[detail,setDetail]=React.useState<any>(null),[interval,setIntervalValue]=React.useState<'5m'|'15m'>('5m'),[candles,setCandles]=React.useState<Candle[]>([]),[ind,setInd]=React.useState<Indicators|null>(null),[error,setError]=React.useState('');
 React.useEffect(()=>{let alive=true;const load=()=>{fetch(API+'/api/markets?limit=500&sort='+sort+'&order=desc&q='+encodeURIComponent(query)).then(r=>r.json()).then(d=>{if(alive)setMarkets(d.items||[])}).catch(()=>{});fetch(API+'/api/health').then(r=>r.json()).then(d=>{if(alive)setHealth(d)}).catch(()=>{});};load();const id=setInterval(load,5000);return()=>{alive=false;clearInterval(id)}},[query,sort]);
 React.useEffect(()=>{if(!selected)return;let alive=true;setError('');Promise.all([fetch(API+'/api/markets/'+selected),fetch(API+'/api/markets/'+selected+'/candles?interval='+interval+'&limit=500'),fetch(API+'/api/markets/'+selected+'/indicators?interval='+interval+'&limit=500')]).then(async ([a,b,c])=>{if(!a.ok)throw new Error('Could not load market details');const [d,e,f]=await Promise.all([a.json(),b.json(),c.json()]);if(alive){setDetail(d);setCandles(e.items||[]);setInd(f)}}).catch(e=>{if(alive)setError(e.message)});return()=>{alive=false}},[selected,interval]);
 const current=markets.find(m=>m.symbol===selected);
 if(selected)return <main><button className="back" onClick={()=>{setSelected(null);setDetail(null)}}>← Back to markets</button><header><div><div className="eyebrow">BINANCE USDⓈ-M FUTURES / MARKET DETAIL</div><h1>{detail?.base_asset||selected} <span>{selected}</span></h1><p>Perpetual contract analytics · Public market data</p></div><div className="status"><i/> LIVE MARKET DATA</div></header>
  {error&&<div className="error">{error}</div>}
  <section className="stats"><article><small>LAST PRICE</small><strong>{money(detail?.last_price)}</strong></article><article><small>24H CHANGE</small><strong className={(detail?.price_change_percent||0)>=0?'up':'down'}>{pct(detail?.price_change_percent)}</strong></article><article><small>24H VOLUME (USDT)</small><strong>{compact(detail?.quote_volume)}</strong></article><article><small>CONTRACT STATUS</small><strong>{detail?.status||'Loading…'}</strong></article></section>
  <section className="panel"><div className="panelhead"><div><h2>Price chart</h2><p>{selected} · Stored OHLC candles · Latest {candles.length} records</p></div><div className="tabs"><button className={interval==='5m'?'active':''} onClick={()=>setIntervalValue('5m')}>5 MIN</button><button className={interval==='15m'?'active':''} onClick={()=>setIntervalValue('15m')}>15 MIN</button></div></div><CandleChart items={candles}/><div className="chart-legend"><span><i className="green"/> Bullish</span><span><i className="red"/> Bearish</span><span>Showing up to 120 latest candles</span></div></section>
  <section className="panel"><div className="panelhead"><div><h2>Technical indicators</h2><p>Calculated from locally stored {interval} candles; unavailable values need more history.</p></div></div><div className="indicator-grid">{[['EMA 20',ind?.ema20],['EMA 50',ind?.ema50],['EMA 200',ind?.ema200],['RSI 14',ind?.rsi14],['MACD',ind?.macd],['MACD Signal',ind?.macd_signal],['MACD Histogram',ind?.macd_histogram],['ATR 14',ind?.atr14],['Bollinger Upper',ind?.bollinger_upper],['Bollinger Middle',ind?.bollinger_middle],['Bollinger Lower',ind?.bollinger_lower]].map(([label,value])=><article key={String(label)}><small>{label}</small><strong>{typeof value==='number'?money(value as number):'Collect more candles'}</strong></article>)}</div><p className="hint">Indicator values are descriptive calculations, not buy/sell signals or predictions.</p></section>
  <section className="panel"><div className="panelhead"><div><h2>Recent candles</h2><p>Timestamp is UTC epoch milliseconds.</p></div></div><div className="tablewrap"><table><thead><tr><th>OPEN TIME</th><th>OPEN</th><th>HIGH</th><th>LOW</th><th>CLOSE</th><th>VOLUME</th></tr></thead><tbody>{candles.slice(-12).reverse().map(c=><tr key={c.open_time}><td>{new Date(c.open_time).toLocaleString()}</td><td>{money(c.open)}</td><td>{money(c.high)}</td><td>{money(c.low)}</td><td className={c.close>=c.open?'up':'down'}>{money(c.close)}</td><td>{compact(c.volume)}</td></tr>)}</tbody></table></div></section><footer>Research prototype · No trading execution · Indicators are not investment advice</footer></main>;
 return <main><header><div><div className="eyebrow">BINANCE USDⓈ-M FUTURES</div><h1>CryptoPredict <span>AI</span></h1><p>Market intelligence · Live public market data</p></div><div className="status"><i/> {health?.status==='ok'?'API CONNECTED':'CONNECTING API'}</div></header>
 <section className="stats"><article><small>ACTIVE CONTRACTS</small><strong>{health?.symbols??'—'}</strong></article><article><small>LIVE TICKERS</small><strong>{health?.tickers??'—'}</strong></article><article><small>STORED CANDLES</small><strong>{health?.candles??'0'}</strong></article><article><small>AI PREDICTIONS</small><strong>Phase 3</strong></article></section>
 <section className="panel"><div className="panelhead"><div><h2>USDT Perpetual Markets</h2><p>{markets.length} contracts loaded · Live statistics refresh every 5 seconds · Select a row for analytics</p></div><div className="filters"><input placeholder="Search all symbols…" value={query} onChange={e=>setQuery(e.target.value)}/><select value={sort} onChange={e=>setSort(e.target.value)}><option value="quote_volume">Sort: Volume</option><option value="price_change_percent">Sort: 24h change</option><option value="last_price">Sort: Price</option><option value="symbol">Sort: Symbol</option></select></div></div>
 <div className="tablewrap"><table><thead><tr><th>CONTRACT</th><th>LAST PRICE</th><th>24H CHANGE</th><th>24H VOLUME (USDT)</th><th>24H HIGH</th><th>24H LOW</th></tr></thead><tbody>{markets.map(m=><tr className="clickable" key={m.symbol} onClick={()=>setSelected(m.symbol)}><td><b>{m.base_asset}</b><small>{m.symbol}</small></td><td>{money(m.last_price)}</td><td className={(m.price_change_percent||0)>=0?'up':'down'}>{pct(m.price_change_percent)}</td><td>{compact(m.quote_volume)}</td><td>{money(m.high_price)}</td><td>{money(m.low_price)}</td></tr>)}</tbody></table>{!markets.length&&<div className="empty">No markets found. Check that the backend is running.</div>}</div><div className="tablefoot">Showing {markets.length} matching contracts. Search filters the full exchange symbol list.</div></section>
 <PredictionPanel/>
 <DataManager/>
 <footer>Research prototype · No trading execution · Predictions are not available yet</footer></main>;
}

createRoot(document.getElementById('root')!).render(<App/>);
