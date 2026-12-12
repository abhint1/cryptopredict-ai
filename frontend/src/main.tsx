import React from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

function App(){
 const [markets,setMarkets]=React.useState<any[]>([]); const [query,setQuery]=React.useState(''); const [health,setHealth]=React.useState<any>(null);
 React.useEffect(()=>{const load=()=>{fetch('http://localhost:8000/api/markets?limit=100').then(r=>r.json()).then(d=>setMarkets(d.items||[])).catch(()=>{});fetch('http://localhost:8000/api/health').then(r=>r.json()).then(setHealth).catch(()=>{});};load();const id=setInterval(load,5000);return()=>clearInterval(id)},[]);
 const filtered=markets.filter(m=>m.symbol.toLowerCase().includes(query.toLowerCase()));
 return <main><header><div><div className="eyebrow">BINANCE USDⓈ-M FUTURES</div><h1>CryptoPredict <span>AI</span></h1><p>Market intelligence · Live public market data</p></div><div className="status"><i/> {health?.status==='ok'?'API CONNECTED':'CONNECTING API'}</div></header>
 <section className="stats"><article><small>ACTIVE CONTRACTS</small><strong>{health?.symbols??'—'}</strong></article><article><small>LIVE TICKERS</small><strong>{health?.tickers??'—'}</strong></article><article><small>STORED CANDLES</small><strong>{health?.candles??'0'}</strong></article><article><small>AI PREDICTIONS</small><strong>Coming in Phase 3</strong></article></section>
 <section className="panel"><div className="panelhead"><div><h2>USDT Perpetual Markets</h2><p>Live 24-hour market statistics · Refreshes every 5 seconds</p></div><input placeholder="Search symbol…" value={query} onChange={e=>setQuery(e.target.value)}/></div>
 <div className="tablewrap"><table><thead><tr><th>CONTRACT</th><th>LAST PRICE</th><th>24H CHANGE</th><th>24H VOLUME (USDT)</th><th>24H HIGH</th><th>24H LOW</th></tr></thead><tbody>{filtered.map(m=><tr key={m.symbol}><td><b>{m.base_asset}</b><small>{m.symbol}</small></td><td>{m.last_price?.toLocaleString(undefined,{maximumFractionDigits:8})??'—'}</td><td className={(m.price_change_percent||0)>=0?'up':'down'}>{m.price_change_percent?.toFixed(2)??'—'}%</td><td>{m.quote_volume?Number(m.quote_volume).toLocaleString(undefined,{maximumFractionDigits:0}):'—'}</td><td>{m.high_price?.toLocaleString()??'—'}</td><td>{m.low_price?.toLocaleString()??'—'}</td></tr>)}</tbody></table>{!filtered.length&&<div className="empty">No markets loaded yet. Start the API and refresh.</div>}</div></section>
 <footer>Research prototype · No trading execution · Predictions are not available yet</footer></main>
}

createRoot(document.getElementById('root')!).render(<App/>);
