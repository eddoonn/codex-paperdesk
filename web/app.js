"use strict";
const $ = id => document.getElementById(id);
const money = n => (n<0?"−":"")+"$"+Math.abs(n).toFixed(2);
const change = n => (n>0?"+":"")+money(n);
const pct = (n,d=2) => n==null ? "—" : (100*n).toFixed(d)+"%";
const tone = n => n>0?"positive":n<0?"negative":"";
const price = n => n<1?n.toFixed(5):n>=10000?n.toFixed(0):n.toFixed(3);
const time = t => new Date(t*1000).toISOString().slice(11,16);
const date = t => new Date(t*1000).toLocaleString("en-GB",{timeZone:"UTC",day:"numeric",month:"short"});
const stamp = t => date(t)+" "+time(t);
const esc = s => String(s).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;");
const side = d => d===1?"Long":d===-1?"Short":"Inside range";
const color = (v,s) => '<span class="'+tone(v)+'">'+s+'</span>';
const button = (key,label,on,css="") => '<button data-id="'+key+'" class="'+css+'" aria-pressed="'+on+'">'+label+'</button>';
const div = (a,b) => '<div class="line"><span>'+a+'</span><span class="mono">'+b+'</span></div>';
let feed, runs, run, screen="live", archive="review", symbol="SOL", period=72, tab="checks", cursor=-1;
let stopped=false, lastStamp="", timer, pending=false;
const offline=window.replayBundle;
const isPast=()=>screen==="past";
const get=async path=>{
  const response=await fetch(path,{cache:"no-store"});
  if(!response.ok)throw Error("Local service unavailable");
  return response.json();
};
function warn(message){
  $("warning").textContent=message;
  $("warning").hidden=!message;
}
async function poll(){
  if(stopped || pending)return;
  pending=true;
  try{
    if(!runs){runs=await get("/runs"); if(runs.sixRules)archive="sixRules";else if(runs.assisted)archive="assisted"}
    feed=await get("/state");
    const stamp=[feed.status,feed.live?.asof,feed.lastFetch,feed.codex,feed.alerts].join();
    warn(feed.message);
    if(stamp!==lastStamp){lastStamp=stamp;render();}
  }catch(err){
    warn("Desk offline. Displayed numbers are saved snapshots. Restart PaperDesk to resume.");
    $("feed").textContent="Disconnected";
    lastStamp="";
  }finally{ pending=false; }
}
function metrics(){
  const m=run.stats;
  const data=[
    ["Account equity",money(m.equity),"Started with $150.00"],
    ["Net P&L",color(m.pnl,change(m.pnl)),pct(m.roi)+" return"],
    ["Closed trades",m.closed,m.wins+" won · "+(m.closed-m.wins)+" lost"],
    ["Win rate",pct(m.winRate,1),m.closed?"After costs":"No closed trades"],
    ["Max drawdown",pct(m.dd),"10% pause threshold"]
  ];
  $("numbers").innerHTML=data.map(([k,v,h])=>'<div class="metric"><label>'+k+'</label><div>'+v+'</div><small>'+h+'</small></div>').join("");
}
function spark(values){
  const lo=Math.min(...values), hi=Math.max(...values);
  const pts=values.map((v,i)=>[i*90/(values.length-1),31-(v-lo)*27/((hi-lo)||1)].join(",")).join(" ");
  return '<svg viewBox="0 0 90 36" aria-hidden="true"><polyline fill="none" stroke="'+(values.at(-1)>=values[0]?"#63e4b9":"#ff8993")+'" stroke-width="1.5" points="'+pts+'"/></svg>';
}
function marketPanel(){
  const rows=feed.rows;
  const btc=run.scans[0].btc;
  const coins=run.scans.map(item=>{
    const values=rows.slice(-37).map(r=>r.bars[item.symbol][3]);
    const d=item.price/values[0]-1;
    const content='<span><b>'+item.symbol+'</b><small>PERP</small></span>'+spark(values)+
      '<span>'+price(item.price)+'<small>'+color(d,(d>0?"+":"")+pct(d))+'</small></span>';
    return button(item.symbol,content,item.symbol===symbol,"watch");
  }).join("");
  const p=run.position, q=run.pending;
  let info=div("Position",'<span class="pill">Flat</span>')+'<p>Waiting for a confirmed breakout.</p>';
  if(run.paused)info=div("Entries","Paused")+'<p>Drawdown limit reached.</p>';
  if(q)info=div("Planned",q.symbol+" "+side(q.side))+'<p>Entry at '+time(q.t+300)+' UTC · '+(q.confirm&&!q.confirmed?"Waiting for breakout confirmation":"Pending fill")+'</p>';
  if(p)info=div(p.symbol+" "+side(p.side)+" · "+p.size,color(p.unrealized,change(p.unrealized)))+
    div("Entry",price(p.entry))+div("Stop / target",price(p.stop)+" / "+price(p.target));
  if(feed.trend){
    const v=feed.trend.btc7,d=v>=.02?"Long":v<=-.02?"Short":"Neutral";
    info+=div("BTC · 7 days",d+" · "+pct(v,1))+div(symbol+" · 24h",symbol==="HYPE"?"Excluded":pct(feed.trend.daily[symbol],1));
  }
  if(screen==="ai"){
    const note=run.reviewAt&&run.reviewAt>=feed.reviewCheckAt?run.reviewStatus:
      feed.reviewCheck?"Test "+feed.reviewCheck:run.reviewStatus||"Waiting for a setup";
    info+=div("Reviewer",esc(note));
    if(run.calls>=6)info+='<p>Review limit reached until 00:00 UTC.</p>';
    else if(run.reviewAfter>run.asof)info+='<p>Review paused until '+time(run.reviewAfter)+' UTC.</p>';
  }
  return '<div class="heading"><h3>Watchlist</h3><small>3h change</small></div>'+coins+
    '<div class="info">'+div("BTC · 15 min",color(btc,(btc>0?"+":"")+pct(btc)))+'</div><div class="info">'+info+'</div>';
}
function replayPanel(){
  const m=run.stats;
  const quarter=["quarter","assisted","sixRules","sixCodex"].includes(archive);
  const line=(k,v)=>'<div class="compare">'+k+'<b>'+v+'</b></div>';
  const pilot=["review","base"].includes(archive);
  const details=pilot?div("Rules",color(runs.base.stats.pnl,change(runs.base.stats.pnl)))+
      div("Codex review",color(runs.review.stats.pnl,change(runs.review.stats.pnl)))+
      '<p>Same 36 hours. Rejecting a trade can free the account for another signal.</p>':
      div("Results by asset","Net P&L")+["SOL","SUI","HYPE"].map(s=>{
        const v=run.trades.filter(x=>x.symbol===s).reduce((a,b)=>a+b.net,0);
        return div(s,color(v,change(v)));
      }).join("");
  const study=div("Venue","Binance USD-M")+div("Review",["assisted","sixCodex"].includes(archive)?"Codex batches":"Fixed rules")+
    '<p>'+(run.paused?"10% drawdown brake engaged. New entries stopped at "+stamp(run.brakeAt)+" UTC.":"No drawdown pause.")+'</p>';
  return '<div class="heading"><h3>Replay details</h3><small>USD</small></div>'+
    line("Gross after slippage",change(m.pnl+m.fees-m.funding))+line("Trading fees",money(-m.fees))+
    line("Funding",change(m.funding))+line("Profit factor",m.profitFactor==null?"—":m.profitFactor.toFixed(2))+
    '<div class="info">'+(quarter?study:details)+'</div>';
}
function compare(){
  const past=isPast();
  const q=["quarter","assisted"].includes(archive);
  const six=["sixRules","sixCodex"].includes(archive);
  const keys=past?(six?["sixRules","sixCodex"]:q?["quarter","assisted"]:["base","review"]):["live","ai"];
  const data=past?runs:feed;
  const box=$("compare");
  box.hidden=!data[keys[1]]||(past&&!q&&!six&&!["base","review"].includes(archive));
  if(box.hidden)return;
  box.innerHTML=keys.map((key,i)=>{
    const b=data[key],m=b.stats,p=b.position,active=key===(past?archive:screen);
    const pos=b.paused?"Brake active":p?p.symbol+" "+side(p.side):b.pending?"Pending":"Flat";
    const counts=b.stats.reviews??b.signals.filter(s=>["Accept","Reject"].includes(s.decision)).length;
    const label=past?(six?"Adaptive · 6 months":q?"Binance · 3 months":"Hyperliquid · 36h"):"Since "+stamp(b.start);
    const detail=past?(i?counts+" reviews":"Baseline"):pos;
    const extra=!past&&i?" · "+(b.calls||0)+"/6 calls":!past?" · "+(b.bars||0)+" bars":"";
    return button(key,'<span class="bookname">'+(i?"Codex":"Rules")+'<small>'+label+'</small></span>'+
       '<span class="entry">'+money(m.equity)+'<small>'+color(m.pnl,change(m.pnl)+" · "+pct(m.roi))+'</small></span>'+
       '<span class="bookdetail">'+detail+'<small>'+m.closed+' closed'+extra+'</small></span>',active,"box book");
  }).join("");
}
function studyPanel(past){
  const study=runs.sixRules?.study, el=$("study");
  el.hidden=!past||!study||!["sixRules","sixCodex"].includes(archive);
  if(el.hidden||el.children.length)return;
  const returns=v=>color(v,(v>0?"+":"")+pct(v));
  const table=(head,rows)=>'<div class="study-scroll"><table><thead><tr>'+head.map(s=>'<th>'+s+'</th>').join("")+
    '</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(x=>'<td>'+x+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>';
  const rows=Object.entries(study.periods).map(([k,w])=>[
    {full:"6 months",bull:"Bull",bear:"Bear"}[k],date(w.start)+" – "+date(w.end),
    returns(w.btc),returns(w.runs.original.Rules.roi),returns(w.runs.original.Codex.roi),
    returns(w.runs.adaptive.Rules.roi),returns(w.runs.adaptive.Codex.roi)]);
  const labels={original:"Original",short:"Short only",all:"Adaptive with HYPE",adaptive:"Adaptive without HYPE"};
  const changes=Object.entries(study.periods.full.runs).map(([key,b])=>[labels[key],...[b.Rules,b.Codex].flatMap(x=>[returns(x.roi),x.closed,pct(x.dd)])]);
  const months=study.months.map(x=>[date(x.start)+" – "+date(x.end),returns(x.btc),returns(x.Rules),returns(x.Codex)]);
  const match=study.matched;
  const shadow=match?'<h3>How Codex classified the rules trades</h3>'+
    table(["Saved decision","Rules trades","Wins","Net P&L"],[["Accept",match.accept],["Reject",match.reject]].map(([label,x])=>[label,x.count,x.wins,color(x.net,change(x.net))]))+
    '<p>This comparison applies the saved reviews to trades the rules account took. It keeps the rules account’s fills and position sizes. The separate Codex simulation has its own limits, timing and balance.</p>':"";
  el.innerHTML='<h3>Bull and bear comparison <small>· 2026 · USD after costs</small></h3>'+
    table(["Window","Dates · UTC","BTC","Original rules","Original Codex","Adaptive rules","Adaptive Codex"],rows)+
    '<p>Each row starts with $150 per account. The six-month Codex account stopped opening positions on 30 October after a 10% drawdown. The fresh bear account could keep trading. BTC direction labels describe each quarter after the fact.</p>'+
    '<details><summary>Strategy changes, costs and monthly results</summary>'+
    table(["Six months","Rules","Trades","Drawdown","Codex","Trades","Drawdown"],changes)+
    '<p>With twice the fees and slippage, adaptive rules returned '+returns(study.stress.Rules.roi)+' and Codex returned '+returns(study.stress.Codex.roi)+'. The drawdown brake can change which trades occur.</p>'+
    table(["Continuous account","BTC","Adaptive rules","Adaptive Codex"],months)+
    '<p>Binance perpetuals · '+study.votes.toLocaleString("en-US")+' unique historical reviews · Up to six reviews per UTC day per simulation. Monthly returns follow equity without restarting. Charts sample hourly. All decisions use completed five-minute bars. Prior analysis of these dates informed the strategy, so fresh paper results matter.</p>'+shadow+'</details>';
}
function render(){
  const past=isPast();
  $("forward").setAttribute("aria-pressed",!past);
  $("past").setAttribute("aria-pressed",past);
  $("title").textContent=past?"Historical replays":feed?.live?.strategy==="adaptive"?"Adaptive forward test":"Forward test";
  $("selector").hidden=!past;
  $("books").hidden=true;
  if(!feed || !runs)return;
  if(feed.ai)$("books").innerHTML=button("live","Rules",screen==="live")+button("ai","Codex",screen==="ai");
  if(past)$("selector").innerHTML=Object.keys(runs).map(k=>{
    const r=runs[k], n=r.stats.pnl;
    return button(k,'<b>'+r.name+'</b><strong>'+color(n,change(n))+'</strong><small>'+r.stats.closed+' trades · '+pct(r.stats.roi)+'</small>',archive===k,"box rowbutton");
  }).join("");
  run=past?runs[archive]:feed[screen];
  $("dash").hidden=!run;
  if(!run)return;
  compare();
  studyPanel(past);
  $("source").textContent=(run.venue||"Hyperliquid")+" perpetuals · 5-minute candles · UTC";
  $("feed").innerHTML=past?stamp(run.start)+" – "+stamp(run.asof)+" "+new Date(run.asof*1000).getUTCFullYear()+" UTC":
    '<span class="dot '+(feed.status==="Connected"?"":"wait")+'"></span>'+esc(feed.status)+
    " · "+(feed.codex?(feed.ai?.calls>=6?"Codex daily limit":feed.ai?.reviewAfter>run.asof?"Codex paused":feed.reviewCheck==="Passed"&&!feed.ai?.reviewAt?"Codex test passed":"Codex on"):"Rules only")+" · Discord "+esc(feed.alerts||"off")+" · "+stamp(run.asof)+" UTC";
  $("alertsInfo").textContent=past?"Historical replays never send alerts.":"Discord · "+(feed.alerts||"Not configured")+". New simulated entries, exits, risk pauses and failed reviews are announced after the candle closes.";
  $("codexInfo").textContent=feed.codex?"Optional Codex CLI review is enabled for a separate book, with up to six requests per UTC day. Failed reviews skip the trade.":
    "Automatic Codex calls are off. To compare an additional paper account, stop this desk and use Start with Codex.cmd. This uses your Codex quota, up to six requests per UTC day.";
  metrics();
  $("rail").innerHTML=past?replayPanel():marketPanel();
  $("period").innerHTML=past?'<span class="badge">REPLAY</span>':[36,72,96].map(n=>button(n,n/12+"H",period===n)).join("");
  const c=run.scans.find(s=>s.symbol===symbol);
  $("chartTitle").textContent=past?"Account equity":symbol+"-PERP   ·   "+price(c.price);
  $("chartSub").textContent=past?(run.venue||"Hyperliquid")+(run.strategy==="adaptive"?" · hourly equity · USD":" · 5m · USD"):"Hyperliquid · 5m · USD";
  $("chartFoot").innerHTML=past?'<span>Start · '+stamp(run.start)+'</span><span>End · '+stamp(run.asof)+'</span>':
    '<span>Volume · '+c.volume.toFixed(2)+'×</span><span>15m range · '+price(c.low)+' – '+price(c.high)+'</span><span>'+c.reason+'</span>';
  $("download").href=offline?offline.csv[archive]:"/journal/"+(past?archive:screen)+".csv";
  $("download").download="paperdesk-"+(past?archive:screen)+".csv";
  records(); draw();
}
function records(){
  const choices=isPast()?[["trades","Trades"],["signals","Decisions"]]:[["checks","Signal checks"],["trades","Trades"],["signals","Decisions"]];
  $("tabs").innerHTML=choices.map(([id,n])=>button(id,n,id===tab)).join("");
  let heads, rows, empty="";
  if(tab==="checks"){
    heads=["Market","Close","15m floor","15m high","Volume / 2.5×","BTC · 15m","Setup"];
    rows=run.scans.map(s=>[s.symbol,price(s.price),price(s.low),price(s.high),color(s.volume>=2.5?1:0,s.volume.toFixed(2)+"×"),
      pct(s.btc),s.reason==="Qualified"?color(s.side,side(s.side)):s.reason]);
  }else if(tab==="trades"){
    heads=["Entry · UTC","Market","Side","Size","Entry","Exit","Fees","Funding","Net P&L","Exit reason","Closed · UTC"];
    rows=run.trades.slice().reverse().map(t=>[stamp(t.opened),t.symbol,color(t.side,side(t.side)),t.size,price(t.entry),price(t.exit),
       t.fees.toFixed(4),t.funding.toFixed(4),color(t.net,change(t.net)),t.result,stamp(t.closed)]);
    empty="No closed trades yet. Open positions appear by the watchlist.";
  }else{
    heads=["Signal · UTC","Market","Side","Volume","BTC · 15m","Decision","Reason"];
    rows=run.signals.slice().reverse().map(s=>[stamp(s.t),s.symbol,color(s.side,side(s.side)),s.volume.toFixed(2)+"×",
      pct(s.btc),esc(s.decision),esc(s.note)]);
    empty="No eligible entries yet. Each decision is recorded when a setup qualifies and the account is flat.";
  }
  $("records").innerHTML=rows.length?'<div class="scroll"><table><thead><tr>'+heads.map(h=>'<th scope="col">'+h+'</th>').join("")+
    '</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map((v,i)=>'<td class="'+(tab==="signals"&&i===6?"prose":"")+'">'+v+'</td>').join("")+'</tr>').join("")+
    '</tbody></table></div>':'<div class="empty">'+empty+'</div>';
}

const canvas=$("canvas"), tip=$("tip");
let chartSize={};
function draw(){
  if(!run||!canvas.clientWidth)return;
  const ctx=canvas.getContext("2d"), past=isPast();
  const w=canvas.clientWidth,h=canvas.clientHeight,dpr=window.devicePixelRatio||1;
  canvas.width=w*dpr;canvas.height=h*dpr;
  ctx.scale(dpr,dpr);
  ctx.font="11px Consolas,monospace";
  const bars=past?run.curve:feed.rows.slice(-period).map(r=>[r.t,...r.bars[symbol]]);
  const len=bars.length, right=w-(past?61:68), top=17, bottom=h-(past?33:68);
  const low=Math.min(...bars.map(r=>r[past?1:3])), high=Math.max(...bars.map(r=>r[past?1:2]));
  const dy=high-low||1, spacing=(right-8)/len;
  const x=i=>8+spacing*(i+.5), y=p=>top+(bottom-top)*(high-p)/dy;
  const label=v=>past?money(v):price(v);
  function line(x1,y1,x2,y2,c,dashed=false){
    ctx.strokeStyle=c;ctx.setLineDash(dashed?[4,4]:[]);ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();ctx.setLineDash([]);
  }
  for(let i=0;i<=4;i++){
    const p=high-dy*i/4, py=y(p);
    line(8,py,right,py,"#24303d");
    ctx.fillStyle="#9facc0";ctx.fillText(label(p),right+7,py+4);
  }
  const count=Math.max(2,Math.floor(right/94));
  for(let j=0;j<count;j++){
    const i=Math.floor((len-1)*j/count);
    ctx.fillStyle="#95a4b9";ctx.fillText(past&&len>600?date(bars[i][0]):time(bars[i][0]),Math.max(6,x(i)-15),h-10);
  }
  if(past){
    const stroke=run.stats.pnl>=0?"#63e4b9":"#ff8993";
    const fill=ctx.createLinearGradient(0,top,0,bottom+10);
    fill.addColorStop(0,stroke+"34");fill.addColorStop(1,stroke+"02");
    ctx.beginPath();bars.forEach(([t,v],i)=>ctx.lineTo(x(i),y(v)));
    ctx.strokeStyle=stroke;ctx.lineWidth=1.5;ctx.stroke();ctx.lineWidth=1;
    ctx.lineTo(x(len-1),bottom+10);ctx.lineTo(x(0),bottom+10);ctx.closePath();ctx.fillStyle=fill;ctx.fill();
    line(8,y(150),right,y(150),"#b2c0ff99",true);
  }else{
    const volMax=Math.max(1,...bars.map(r=>r[5]));
    const bw=Math.max(1.2,spacing*.67);
    bars.forEach(([t,o,hi,lo,c,v],i)=>{
      const col=c>=o?"#5fdab5":"#f47e8b";
      line(x(i),y(hi),x(i),y(lo),col);
      ctx.fillStyle=col;ctx.fillRect(x(i)-bw/2,y(Math.max(o,c)),bw,Math.max(1,Math.abs(y(c)-y(o))));
      ctx.fillStyle=col+"66";ctx.fillRect(x(i)-bw/2,h-27,bw,-32*v/volMax);
    });
    const last=bars.at(-1), lastY=y(last[4]);
    const c=last[4]>=last[1]?"#63e4b9":"#ff8993";
    line(8,lastY,right,lastY,c+"ad",true);
    ctx.fillStyle=c;ctx.fillRect(right+1,lastY-9,66,18);
    ctx.fillStyle="#0d1119";ctx.fillText(price(last[4]),right+7,lastY+4);
  }
  chartSize={len,spacing,right};
  canvas.setAttribute("aria-label",(past?"Paper equity":symbol+" price")+" from "+stamp(bars[0][0])+" UTC, low "+label(low)+", high "+label(high)+". Arrow keys inspect points.");
  tip.hidden=cursor<0;
  if(cursor>=0){
    const i=Math.min(len-1,cursor), r=bars[i];
    line(x(i),4,x(i),h-24,"#a9b9c9aa",true);
    tip.textContent=stamp(r[0])+" UTC\n"+(past?money(r[1]):"O "+price(r[1])+"  H "+price(r[2])+"\nL "+price(r[3])+"  C "+price(r[4]));
    tip.style.left=Math.max(0,Math.min(w-tip.offsetWidth,x(i)>w/2?x(i)-tip.offsetWidth-8:x(i)+8))+"px";
    tip.style.top="6px";
  }
}
new ResizeObserver(draw).observe(canvas);
canvas.onpointermove=e=>{cursor=Math.max(0,Math.min(chartSize.len-1,Math.floor((e.offsetX-8)/chartSize.spacing)));draw()};
canvas.onpointerleave=canvas.onblur=()=>{cursor=-1;draw()};
canvas.onkeydown=e=>{
  if(e.key==="Escape"){cursor=-1;draw()}
  if(["ArrowRight","ArrowLeft"].includes(e.key)){
    e.preventDefault();cursor=Math.max(0,Math.min(chartSize.len-1,(cursor<0?chartSize.len:cursor)+(e.key==="ArrowLeft"?-1:1)));draw();
  }
};
function delegate(id, action){
  const area=$(id);
  area.onclick=e=>{
    const btn=e.target.closest("button[data-id]");
    if(!btn)return;
    const key=btn.dataset.id;
    action(key);
    if(!e.detail)area.querySelector('[data-id="'+key+'"]')?.focus();
  }
}
function visit(mode){
  screen=mode;tab=isPast()?"trades":"checks";cursor=-1;render();
}
$("past").onclick=()=>visit("past");
$("forward").onclick=()=>visit("live");
delegate("selector",k=>{archive=k;visit("past")});
delegate("compare",k=>{if(isPast()){archive=k;visit("past")}else visit(k)});
delegate("books",visit);
delegate("period",k=>{period=Number(k);cursor=-1;render()});
delegate("rail",k=>{symbol=k;cursor=-1;render()});
delegate("tabs",k=>{tab=k;records()});
$("settings").onclick=()=>$("rules").showModal();
$("close").onclick=()=>$("rules").close();
$("stop").onclick=async()=>{
  if(!confirm("Stop this local paper session? Your simulated account will be saved."))return;
  try{
    const {token}=await get("/health");
    const res=await fetch("/stop",{method:"POST",headers:{"X-Desk":token}});
    if(!res.ok) throw Error();
    stopped=true;clearInterval(timer);$("rules").close();$("feed").textContent="Stopped";
    warn("Desk stopped. Launch PaperDesk again to resume this account.");
  }catch{warn("Desk unavailable. Check whether the process has already stopped.");$("rules").close()}
};
if(offline){
  feed={codex:false};
  runs=offline.runs;
  if(runs.sixRules)archive="sixRules";else if(runs.assisted)archive="assisted";
  $("forward").hidden=true;
  $("stop").parentElement.hidden=true;
  visit("past");
  $("codexInfo").textContent="This report contains fixed historical replays. The local PaperDesk app runs the forward test.";
}else{
  poll();
  timer=setInterval(poll,15000);
}
