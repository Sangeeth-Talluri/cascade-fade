"""Local dashboard server (stdlib http.server). Serves one self-contained
page — no external assets, no CDNs — plus /api/state JSON and /export/*
downloads. Binds 127.0.0.1 by default; set CASCADEFADE_BIND=0.0.0.0
(the Docker image does) to serve on all interfaces."""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>LIQ DESK — Hyperliquid Liquidation Hunter (PAPER)</title>
<style>
  :root{--bg:#0b0e13;--panel:#12161f;--line:#232a38;--txt:#d7dee9;--dim:#8a94a6;
        --grn:#2ebd85;--red:#f6465d;--yel:#f0b90b;--blu:#4da3ff}
  *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--txt);
    font:13px/1.45 "SF Mono",ui-monospace,Menlo,Consolas,monospace}
  header{display:flex;gap:14px;align-items:center;padding:10px 14px;border-bottom:1px solid var(--line)}
  header h1{font-size:16px;margin:0;letter-spacing:1px}
  .paper{background:var(--yel);color:#111;font-weight:700;padding:2px 8px;border-radius:3px}
  .est{color:var(--yel)} .dim{color:var(--dim)} .grn{color:var(--grn)} .red{color:var(--red)}
  .grid{display:grid;grid-template-columns:repeat(12,1fr);gap:10px;padding:10px}
  .panel{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:10px;min-height:80px}
  .panel h2{font-size:11px;letter-spacing:2px;color:var(--dim);margin:0 0 8px}
  .big{font-size:20px;font-weight:700} table{width:100%;border-collapse:collapse}
  td,th{padding:2px 4px;text-align:right} td:first-child,th:first-child{text-align:left}
  th{color:var(--dim);font-weight:400;border-bottom:1px solid var(--line)}
  .bar{height:8px;background:#1c2230;border-radius:4px;overflow:hidden}
  .bar>i{display:block;height:100%;background:var(--grn)}
  .bar.hot>i{background:var(--red)}
  .w3{grid-column:span 3}.w4{grid-column:span 4}.w6{grid-column:span 6}.w8{grid-column:span 8}.w12{grid-column:span 12}
  button{background:#1c2230;color:var(--txt);border:1px solid var(--line);border-radius:4px;
    padding:3px 9px;cursor:pointer;font:inherit} button.on{border-color:var(--yel);color:var(--yel)}
  .band{display:flex;align-items:center;gap:8px;margin:1px 0}
  .band .px{width:86px;text-align:right}.band .amt{width:74px;color:var(--dim)}
  .band .track{flex:1;height:10px;background:#1c2230;border-radius:2px;position:relative}
  .band .fill{position:absolute;top:0;bottom:0;border-radius:2px}
  .markline{border-top:1px dashed var(--yel);color:var(--yel);text-align:center;margin:3px 0;font-size:11px}
  .trace{white-space:pre-wrap;word-break:break-word;font-size:12px}
  .skip{color:var(--dim)} .enter{color:var(--grn)} canvas{width:100%;display:block}
  #demobanner{display:none;background:var(--blu);color:#06121f;font-weight:700;
    text-align:center;padding:6px 10px;letter-spacing:1px}
  @media(max-width:900px){.w3,.w4,.w6,.w8{grid-column:span 12}}
</style></head><body>
<header>
  <h1>LIQ DESK // HYPERLIQUID</h1><span class="paper">PAPER MODE</span>
  <span class="dim">liquidation-hunting desk — simulated fills at mark, no real orders, no wallet</span>
  <span id="feed" style="margin-left:auto"></span>
</header>
<div id="demobanner">DEMO MODE — SAMPLE DATA ONLY · NO LIVE FEED · NOTHING HERE IS A REAL MARKET</div>
<div style="padding:8px 14px 0" id="coins"></div>
<div class="grid">
  <div class="panel w3"><h2>WALLET (PAPER)</h2><div id="wallet"></div></div>
  <div class="panel w3"><h2>LIQ MATH — TOP CLUSTER <span class="est">(ESTIMATED)</span></h2><div id="liqmath"></div></div>
  <div class="panel w3"><h2>CASCADE METER <span class="est">(ESTIMATED FLOW)</span></h2><div id="meter"></div></div>
  <div class="panel w3"><h2>OUTCOMES</h2><div id="outcomes"></div></div>

  <div class="panel w12"><h2>SETTINGS — LIVE, LOCAL OPERATOR TOOL</h2>
    <div id="settings"><span class="dim">loading…</span></div>
    <div class="dim" style="margin-top:6px">Changes apply on the next tick and persist to data/settings.json.
    Anyone who can open this page can change them — keep the bind on 127.0.0.1, or set
    CASCADEFADE_SETTINGS_TOKEN on the server and paste it here:
    <input id="settoken" type="password" size="18" style="background:#1c2230;color:var(--txt);border:1px solid var(--line)">
    <span id="setmsg"></span></div>
  </div>

  <div class="panel w8"><h2>CHART — <span id="chartcoin"></span> CANDLES + EST. LIQ LEVELS
    <span style="float:right">
      <button data-tf="1" class="tfbtn on">1m</button>
      <button data-tf="5" class="tfbtn">5m</button>
      <button data-tf="15" class="tfbtn">15m</button>
    </span></h2>
    <canvas id="chart" height="240"></canvas></div>
  <div class="panel w4"><h2>CLUSTER BOARD — BEST CLUSTER PER COIN, RANKED BY PULL</h2><div id="board"></div></div>

  <div class="panel w4"><h2>LIQUIDATION MAP — <span id="mapcoin"></span> <span class="est">(ESTIMATED)</span></h2><div id="map"></div></div>
  <div class="panel w4"><h2>LEVERAGE STACK — <span id="stackcoin"></span></h2><div id="stack"></div></div>
  <div class="panel w4"><h2>EQUITY TODAY (PAPER)</h2><canvas id="eq" height="120"></canvas><div id="eqtxt" class="dim"></div></div>

  <div class="panel w12"><h2>DECISION TRACE</h2><div id="trace" class="trace"></div></div>
  <div class="panel w12"><h2>ENGINE LOG</h2><div id="log" class="trace dim"></div></div>
</div>
<script>
let SEL = null, S = null, TF = 1;
document.addEventListener("click", e => {
  const b = e.target.closest(".tfbtn"); if(!b) return;
  TF = Number(b.dataset.tf);
  document.querySelectorAll(".tfbtn").forEach(x => x.classList.toggle("on", x === b));
  if(S) render();
});
const $ = id => document.getElementById(id);
const fmt$ = v => v==null ? "—" : "$" + Number(v).toLocaleString(undefined,{maximumFractionDigits:0});
const fmtM = v => v==null ? "—" : "$" + (v/1e6).toFixed(1) + "M";
const px = v => v==null ? "—" : Number(v).toPrecision(6).replace(/\.?0+$/,"");

async function tick(){
  try{ S = await (await fetch("/api/state")).json(); }catch(e){ return; }
  if(!SEL || !S.coins[SEL]) SEL = Object.keys(S.coins)[0];
  render();
}
function render(){
  const f = S.feed;
  $("demobanner").style.display = S.demo ? "block" : "none";
  $("feed").innerHTML = (S.demo ? '<span style="color:var(--blu)">● DEMO FEED (SAMPLE DATA)</span>'
    : f.connected ? '<span class="grn">● LIVE FEED</span>' : '<span class="red">● FEED DOWN</span>')
    + ' <span class="dim">trades ' + ((f.msgs&&f.msgs.trades)||0) + ' · books ' + ((f.msgs&&f.msgs.l2Book)||0)
    + ' · reconnects ' + f.reconnects + '</span>';
  $("coins").innerHTML = Object.keys(S.coins).map(c =>
    `<button class="${c===SEL?'on':''}" onclick="SEL='${c}';render()">${c} ${px(S.coins[c].mark)}</button>`).join(" ");
  const w = S.wallet;
  $("wallet").innerHTML = `<div class="big">${fmt$(w.equity)}</div>
    <table>
    <tr><td>All-time PnL</td><td class="${w.pnl_all>=0?'grn':'red'}">${fmt$(w.pnl_all)}</td></tr>
    <tr><td>Today</td><td class="${w.pnl_today>=0?'grn':'red'}">${fmt$(w.pnl_today)}</td></tr>
    <tr><td>Unrealized</td><td class="${w.unrealized>=0?'grn':'red'}">${fmt$(w.unrealized)}</td></tr>
    <tr><td>Trades</td><td>${w.trades} (W ${w.wins} / L ${w.losses})</td></tr>
    <tr><td>Long / Short</td><td>${w.longs} / ${w.shorts}</td></tr>
    <tr><td>Open positions</td><td>${w.positions.length}</td></tr></table>`
    + w.positions.map(p=>`<div>${p.coin} <span class="${p.direction>0?'grn':'red'}">${p.direction>0?'LONG':'SHORT'}</span> @ ${px(p.entry)} · stop ${px(p.stop)} · tp ${px(p.tp)} · risk ${fmt$(p.risk_usd)}</div>`).join("");
  const t = S.top_cluster;
  if(t) $("liqmath").innerHTML = `<div><b>${t.coin}</b> ${t.side} cluster · ${t.leverage}x · <span class="est">est.</span> ${fmtM(t.amount_usd)} @ ${px(t.price)}</div>
    <div class="dim">mark ${px(t.mark)} · distance ${t.distance_pct.toFixed(2)}% · book depth ±2% ${fmtM(t.depth_usd)}</div>
    <div style="margin-top:6px">Pull = cluster ÷ (distance% × depth)<br>= ${fmtM(t.amount_usd)} ÷ (${t.distance_pct.toFixed(2)} × ${fmtM(t.depth_usd)}) = <b>${t.pull.toFixed(2)}</b></div>
    <div class="dim" style="margin-top:6px">liq px: long = entry×(1 − 1/lev + 0.5%) · short = entry×(1 + 1/lev − 0.5%)</div>`;
  const m = S.cascade_meter;
  if(m) $("meter").innerHTML = `<div><b>${m.coin}</b> ${m.side} cascade · level ${px(m.level)}</div>
    <div>burn <b>${m.burn.toFixed(2)}</b> / 1.00 — gate needs ≥ 0.80</div>
    <div class="bar ${m.burn>=0.8?'':'hot'}"><i style="width:${Math.min(m.burn*100,100)}%"></i></div>
    <div style="margin-top:6px">rate ${fmtM(m.rate_per_min)}/min vs peak ${fmtM(m.peak_rate_per_min)}/min = <b>${(m.rate_frac*100).toFixed(0)}%</b> — gate needs ≤ 25%</div>
    <div class="bar"><i style="width:${Math.min(m.rate_frac*100,100)}%"></i></div>
    <div class="dim">est. liquidated ${fmtM(m.liquidated_usd)} of ${fmtM(m.cluster_usd)} · pull ${m.pull.toFixed(2)} · extreme ${px(m.extreme)}</div>`;
  else $("meter").innerHTML = '<span class="dim">no active cascade — waiting for price to trade through a cluster level</span>';
  const o = S.outcomes;
  $("outcomes").innerHTML = `<table>
    <tr><td>Fades taken</td><td>${o.fades}</td></tr>
    <tr><td>Skips (gate said no)</td><td>${o.skips}</td></tr>
    <tr><td>Pulled cascades</td><td>${o.pulled}</td></tr>
    <tr><td>Cascades finished</td><td>${o.cascades_finished}</td></tr></table>`
    + o.recent_closed.map(c=>`<div class="dim">${c.coin} ${c.side} burn ${c.burn.toFixed(2)}${c.traded?' · PULLED':''}</div>`).join("");
  $("board").innerHTML = "<table><tr><th>coin</th><th>side</th><th>lev</th><th>level</th><th>est. $</th><th>dist%</th><th>pull</th></tr>"
    + S.cluster_board.map(r=>`<tr><td>${r.coin}</td><td class="${r.side==='long'?'red':'grn'}">${r.side}</td><td>${r.leverage}x</td><td>${px(r.price)}</td><td>${fmtM(r.amount_usd)}</td><td>${r.distance_pct.toFixed(2)}</td><td><b>${r.pull.toFixed(2)}</b></td></tr>`).join("") + "</table>";
  const C = S.coins[SEL];
  $("chartcoin").textContent = SEL; $("mapcoin").textContent = SEL; $("stackcoin").textContent = SEL;
  const cls = [...C.clusters].sort((a,b)=>b.price-a.price);
  const maxAmt = Math.max(...cls.map(c=>c.amount_usd), 1);
  let mapHtml = "";
  for(const c of cls){
    if(c.price < C.mark && cls.some(k=>k.price>C.mark) && !mapHtml.includes("markline") && c === cls.find(k=>k.price<C.mark))
      mapHtml += `<div class="markline">— MARK ${px(C.mark)} —</div>`;
    mapHtml += `<div class="band"><span class="px">${px(c.price)}</span>
      <span class="track"><span class="fill" style="left:0;width:${(c.amount_usd/maxAmt*100).toFixed(1)}%;background:${c.side==='long'?'var(--red)':'var(--grn)'}"></span></span>
      <span class="amt">${fmtM(c.amount_usd)}</span><span class="dim">${c.side} ${c.leverage}x</span></div>`;
  }
  $("map").innerHTML = mapHtml || '<span class="dim">building map…</span>';
  $("stack").innerHTML = "<table><tr><th>lev</th><th>long liq px</th><th>short liq px</th></tr>"
    + (C.stack||[]).map(r=>`<tr><td>${r.leverage}x</td><td class="red">${px(r.long_liq)}</td><td class="grn">${px(r.short_liq)}</td></tr>`).join("") + "</table>"
    + `<div class="dim">anchored at mark ${px(C.mark)}, mmr 0.50%, isolated</div>`;
  $("trace").innerHTML = S.decisions.map(d=>{
    const g = d.gate ? ` <span class="${d.gate.verdict==='enter'?'enter':'skip'}">[${d.gate.verdict.toUpperCase()}${d.gate.reason?' — '+d.gate.reason:''}]</span>` : "";
    const cl = d.cluster ? ` ${d.cluster.side} ${d.cluster.leverage}x est ${fmtM(d.cluster.amount_usd)} @ ${px(d.cluster.price)}` : "";
    const nums = d.burn!==undefined ? ` burn ${d.burn.toFixed(2)} · rate ${(d.rate_frac*100).toFixed(0)}% of peak · pull ${d.pull!==undefined?d.pull.toFixed(2):'—'}` : "";
    const ord = d.order ? ` → PAPER ${d.order.direction.toUpperCase()} @ ${px(d.order.entry)} risk ${fmt$(d.risk_usd)} tier ${d.tier}` : "";
    const pnl = d.pnl!==undefined ? ` PnL <span class="${d.pnl>=0?'grn':'red'}">${fmt$(d.pnl)}</span> (${d.reason})` : "";
    return `<div>${new Date(d.ts*1000).toLocaleTimeString()} <b>${d.coin}</b> ${d.type}${cl}${nums}${g}${ord}${pnl}</div>`;
  }).join("") || '<span class="dim">no decisions yet</span>';
  $("log").innerHTML = (S.log||[]).join("<br>");
  drawChart(C); drawEq();
}
function aggregate(cd, tf){
  if(tf <= 1 || !cd) return cd;
  const out = []; let cur = null;
  for(const c of cd){
    const bucket = Math.floor(c[0] / (tf * 60000)) * tf * 60000;
    if(!cur || cur[0] !== bucket){ cur = [bucket, c[1], c[2], c[3], c[4]]; out.push(cur); }
    else { cur[2] = Math.max(cur[2], c[2]); cur[3] = Math.min(cur[3], c[3]); cur[4] = c[4]; }
  }
  return out;
}
function drawChart(C){
  const cv = $("chart"), ctx = cv.getContext("2d");
  const W = cv.width = cv.clientWidth * devicePixelRatio, H = cv.height = 240 * devicePixelRatio;
  ctx.clearRect(0,0,W,H);
  const cd = aggregate(C.candles, TF); if(!cd || cd.length < 2) return;
  let lo = Math.min(...cd.map(c=>c[3])), hi = Math.max(...cd.map(c=>c[2]));
  for(const cl of C.clusters){ lo = Math.min(lo, cl.price); hi = Math.max(hi, cl.price); }
  const pad = (hi-lo)*0.05; lo -= pad; hi += pad;
  const X = i => i/(cd.length-1)*W, Y = p => H - (p-lo)/(hi-lo)*H;
  ctx.strokeStyle = "#232a38"; ctx.beginPath();
  cd.forEach((c,i)=>{ const x=X(i); ctx.moveTo(x,Y(c[2])); ctx.lineTo(x,Y(c[3])); });
  ctx.stroke();
  cd.forEach((c,i)=>{ const x=X(i); ctx.strokeStyle = c[4]>=c[1] ? "#2ebd85" : "#f6465d";
    ctx.beginPath(); ctx.moveTo(x,Y(c[1])); ctx.lineTo(x,Y(c[4])); ctx.lineWidth = Math.max(2, W/cd.length*0.5); ctx.stroke(); });
  ctx.lineWidth = 1;
  for(const cl of C.clusters){ const y=Y(cl.price); ctx.strokeStyle = cl.side==='long' ? "rgba(246,70,93,.55)" : "rgba(46,189,133,.55)";
    ctx.setLineDash([4,4]); ctx.beginPath(); ctx.moveTo(0,y); ctx.lineTo(W,y); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = "#8a94a6"; ctx.font = `${10*devicePixelRatio}px monospace`;
    ctx.fillText(`${cl.side} ${cl.leverage}x ${(cl.amount_usd/1e6).toFixed(0)}M`, 6, y-3); }
  const y = Y(C.mark); ctx.strokeStyle = "#f0b90b"; ctx.beginPath(); ctx.moveTo(0,y); ctx.lineTo(W,y); ctx.stroke();
  ctx.fillStyle = "#f0b90b"; ctx.fillText("MARK " + px(C.mark), W-140*devicePixelRatio, y-4);
}
function drawEq(){
  const cv = $("eq"), ctx = cv.getContext("2d");
  const W = cv.width = cv.clientWidth * devicePixelRatio, H = cv.height = 120 * devicePixelRatio;
  ctx.clearRect(0,0,W,H);
  const pts = S.equity_curve; if(!pts || pts.length < 2){ $("eqtxt").textContent = "collecting…"; return; }
  const vs = pts.map(p=>p[1]), lo = Math.min(...vs), hi = Math.max(...vs), pad = (hi-lo||1)*0.2;
  ctx.strokeStyle = "#4da3ff"; ctx.lineWidth = 1.5; ctx.beginPath();
  pts.forEach((p,i)=>{ const x=i/(pts.length-1)*W, y=H-(p[1]-(lo-pad))/((hi+pad)-(lo-pad))*H; i?ctx.lineTo(x,y):ctx.moveTo(x,y); });
  ctx.stroke();
  $("eqtxt").textContent = "equity " + fmt$(vs[vs.length-1]) + " · start " + fmt$(S.wallet.start_equity) + " · today " + fmt$(S.wallet.pnl_today);
}
const SETFIELDS = [
  ["gate.burn_min","Gate: burn min (0-1)","num"],["gate.rate_max_frac","Gate: rate max frac (0-1)","num"],
  ["gate.tier_burn","Gate: tier-1.5 burn (0-1)","num"],["gate.tier15_cluster_usd","Gate: tier-1.5 cluster $","num"],
  ["paper.risk_pct","Paper risk % (0-0.10)","num"],["exits.tp_retrace","Exits: TP retrace (0-1)","num"],
  ["exits.stop_buffer_pct","Exits: stop buffer %","num"],["exits.max_hold_seconds","Exits: max hold (s)","num"],
  ["alerts.cascade_min_cluster_usd","Alerts: cascade min cluster $","num"],["alerts.cascade_min_pull","Alerts: cascade min pull","num"],
  ["universe.disabled","Universe disabled (comma list)","txt"],["strategy.name","Strategy","sel"]];
async function loadSettings(){
  let s; try{ s = await (await fetch("/api/settings")).json(); }catch(e){ return; }
  if(!s.values){ $("settings").innerHTML = '<span class="dim">settings API unavailable</span>'; return; }
  const g = s.guardrails || {};
  let h = `<div style="margin-bottom:6px">guardrails: can_open <b>${g.can_open}</b>`
    + (g.halted ? ` · <span class="red">HARD STOP: ${g.halt_reason||""}</span> <button onclick="resumeGuard()">RESUME ENTRIES</button>` : "")
    + (g.daily_halted ? ` · <span class="red">daily-loss halt</span>` : "")
    + (g.manual_halt ? ` · <span class="red">operator halt (/stop)</span>` : "") + `</div>`;
  h += SETFIELDS.map(([k,label,kind]) => {
    const v = s.values[k];
    if(kind === "sel") return `<label style="margin-right:12px">${label} <select id="set_${k.replace(/\./g,"_")}" style="background:#1c2230;color:var(--txt)"><option ${v==="cascade_fade"?"selected":""}>cascade_fade</option><option ${v==="pullback"?"selected":""}>pullback</option></select></label>`;
    const val = Array.isArray(v) ? v.join(",") : v;
    return `<label style="margin-right:12px">${label} <input id="set_${k.replace(/\./g,"_")}" value="${val}" size="10" style="background:#1c2230;color:var(--txt);border:1px solid var(--line)"></label>`;
  }).join("") + `<button onclick="saveSettings()">APPLY LIVE</button>`;
  $("settings").innerHTML = h;
}
function setDeep(obj, dotted, val){ const p = dotted.split("."); let n = obj; p.slice(0,-1).forEach(k=>n=n[k]=n[k]||{}); n[p[p.length-1]] = val; }
async function postSettings(payload){
  const tok = $("settoken").value;
  const r = await fetch("/api/settings", {method:"POST", headers:{"Content-Type":"application/json", ...(tok?{"X-CascadeFade-Token":tok}:{})}, body: JSON.stringify(payload)});
  const j = await r.json().catch(()=>({}));
  $("setmsg").textContent = r.ok ? " applied ✓" : " error: " + (j.error || r.status);
  if(r.ok) loadSettings();
}
async function saveSettings(){
  const payload = {};
  for(const [k,,kind] of SETFIELDS){
    const el = $("set_" + k.replace(/\./g,"_")); if(!el) continue;
    setDeep(payload, k, kind === "txt" || kind === "sel" ? el.value : Number(el.value));
  }
  postSettings(payload);
}
async function resumeGuard(){ postSettings({_resume_guard: true}); }
tick(); setInterval(tick, 2000); loadSettings();
</script></body></html>
"""


def health_payload(snap: dict) -> dict:
    """Machine-readable health for monitors: is the process up, is the
    feed connected, how stale is the last message, what's the wallet."""
    feed = snap.get("feed", {}) or {}
    wallet = snap.get("wallet", {}) or {}
    demo = bool(snap.get("demo"))
    connected = bool(feed.get("connected"))
    age = feed.get("last_msg_age_s")
    stale = (age is not None and age > 120) and not demo
    return {
        "status": "ok" if (connected and not stale) or demo else "degraded",
        "paper": True,
        "demo": demo,
        "ts": snap.get("ts"),
        "uptime_s": snap.get("uptime_s"),
        "feed": {"connected": connected, "last_msg_age_s": age,
                 "reconnects": feed.get("reconnects", 0),
                 "msgs": feed.get("msgs", {})},
        "wallet": {"equity": wallet.get("equity"),
                   "open_positions": len(wallet.get("positions", []))},
        "strategy": snap.get("strategy"),
        "entries_halted": bool(snap.get("entries_halted")),
    }


def metrics_text(snap: dict) -> str:
    """Prometheus text exposition built from the dashboard snapshot."""
    w = snap.get("wallet", {}) or {}
    o = snap.get("outcomes", {}) or {}
    f = snap.get("feed", {}) or {}
    lines = []

    def gauge(name, helptext, value):
        if value is None:
            return
        lines.append(f"# HELP {name} {helptext}")
        lines.append(f"# TYPE {name} gauge")
        lines.append(f"{name} {float(value)}")

    def counter(name, helptext, value):
        if value is None:
            return
        lines.append(f"# HELP {name} {helptext}")
        lines.append(f"# TYPE {name} counter")
        lines.append(f"{name} {float(value)}")

    gauge("cascadefade_equity_usd", "Paper equity in USD (simulated).", w.get("equity"))
    gauge("cascadefade_pnl_all_usd", "All-time paper PnL in USD.", w.get("pnl_all"))
    gauge("cascadefade_pnl_today_usd", "Paper PnL since local midnight.", w.get("pnl_today"))
    gauge("cascadefade_unrealized_usd", "Unrealized paper PnL of open positions.", w.get("unrealized"))
    counter("cascadefade_trades_total", "Closed paper trades.", w.get("trades"))
    counter("cascadefade_wins_total", "Winning closed paper trades.", w.get("wins"))
    counter("cascadefade_losses_total", "Losing closed paper trades.", w.get("losses"))
    counter("cascadefade_fades_total", "Paper fades opened.", o.get("fades"))
    counter("cascadefade_gate_skips_total", "Gate evaluations that refused entry.", o.get("skips"))
    counter("cascadefade_cascades_finished_total", "Cascades that finished.", o.get("cascades_finished"))
    gauge("cascadefade_open_positions", "Open paper positions.", len(w.get("positions", [])))
    gauge("cascadefade_feed_connected", "1 if the market-data feed is connected.", 1 if f.get("connected") else 0)
    counter("cascadefade_feed_reconnects_total", "Feed reconnects.", f.get("reconnects"))
    gauge("cascadefade_uptime_seconds", "Seconds since the engine started.", snap.get("uptime_s"))
    for ch, n in sorted((f.get("msgs") or {}).items()):
        lines.append("# HELP cascadefade_feed_messages_total Messages per feed channel.")
        lines.append("# TYPE cascadefade_feed_messages_total counter")
        lines.append(f'cascadefade_feed_messages_total{{channel="{ch}"}} {float(n)}')
    return "\n".join(lines) + "\n"


def serve(snapshot_provider, port: int, data_dir: str = None,
          settings_api=None, signal_sink=None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body: bytes, ctype: str, extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            ctype = "application/json"
            if self.path.startswith("/api/state"):
                body = json.dumps(snapshot_provider()).encode()
                self.send_response(200)
            elif self.path == "/health":
                body = json.dumps(health_payload(snapshot_provider())).encode()
                self.send_response(200)
            elif self.path == "/metrics":
                body = metrics_text(snapshot_provider()).encode()
                ctype = "text/plain; version=0.0.4; charset=utf-8"
                self.send_response(200)
            elif self.path == "/api/settings":
                if settings_api is None:
                    self.send_response(404)
                    body = b"settings not configured"
                else:
                    body = json.dumps(settings_api["get"]()).encode()
                    self.send_response(200)
            elif self.path in ("/export/trades.csv", "/export/decisions.csv",
                               "/export/summary.html"):
                if not data_dir:
                    self.send_response(404)
                    body = b"exports not configured"
                else:
                    from .exports import (decisions_csv, load_store,
                                          summary_html, trades_csv)
                    store = load_store(data_dir)
                    name = self.path.rsplit("/", 1)[-1]
                    if name == "trades.csv":
                        body, ctype = trades_csv(store).encode(), "text/csv"
                    elif name == "decisions.csv":
                        body, ctype = decisions_csv(store).encode(), "text/csv"
                    else:
                        body, ctype = summary_html(store).encode(), "text/html; charset=utf-8"
                    self.send_response(200)
                    self.send_header("Content-Disposition",
                                     f'attachment; filename="{name}"')
            elif self.path == "/" or self.path.startswith("/?"):
                body = HTML.encode()
                ctype = "text/html; charset=utf-8"
                self.send_response(200)
            else:
                self.send_response(404)
                body = b"not found"
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            try:
                payload = json.loads(raw.decode() or "{}")
            except Exception:
                self._send(400, b'{"error": "invalid JSON"}', "application/json")
                return
            if self.path == "/api/settings":
                if settings_api is None:
                    self._send(404, b'{"error": "settings not configured"}',
                               "application/json")
                    return
                token = os.environ.get("CASCADEFADE_SETTINGS_TOKEN", "")
                if token and self.headers.get("X-CascadeFade-Token") != token:
                    self._send(403, b'{"error": "bad or missing settings token"}',
                               "application/json")
                    return
                try:
                    applied = settings_api["apply"](payload)
                except ValueError as e:
                    self._send(400, json.dumps({"error": str(e)}).encode(),
                               "application/json")
                    return
                self._send(200, json.dumps({"applied": applied}).encode(),
                           "application/json")
            elif self.path == "/signal":
                if signal_sink is None:
                    self._send(404, b'{"error": "signal intake not configured"}',
                               "application/json")
                    return
                token = os.environ.get("CASCADEFADE_SIGNAL_TOKEN", "")
                if token and self.headers.get("X-CascadeFade-Token") != token:
                    self._send(403, b'{"error": "bad or missing signal token"}',
                               "application/json")
                    return
                try:
                    rec = signal_sink(payload)
                except ValueError as e:
                    self._send(400, json.dumps({"error": str(e)}).encode(),
                               "application/json")
                    return
                self._send(202, json.dumps(
                    {"recorded": True, "annotation_only": True,
                     "note": "external signal recorded in the decision trace; "
                             "it does NOT open positions — the gate still decides",
                     "record": rec}).encode(), "application/json")
            else:
                self._send(404, b'{"error": "not found"}', "application/json")

    bind = os.environ.get("CASCADEFADE_BIND", "127.0.0.1")
    ThreadingHTTPServer((bind, port), Handler).serve_forever()
