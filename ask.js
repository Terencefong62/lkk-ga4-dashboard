(function(){
  const host=window.LKKAskHost;
  if(!host)return;
  const $=s=>document.querySelector(s);
  const input=$("#ask-input"),submit=$("#ask-submit"),form=$("#ask-form"),chips=$("#ask-chips"),context=$("#ask-context"),mode=$("#ask-mode");
  const follow=$("#ask-follow"),followInput=$("#ask-follow-input"),followSubmit=$("#ask-follow-submit");
  const drawer=$("#ask-drawer"),scrim=$("#ask-scrim"),thread=$("#ask-thread"),drawerContext=$("#ask-drawer-context"),fab=$("#ask-fab"),closeBtn=$("#ask-close"),chrome=$("#chrome-stack");
  let busy=false,chromeHidden=false,lastFocus=null,lastContext="",openaiReady=false;

  function fmt(n){return new Intl.NumberFormat("en",{notation:n>=100000?"compact":"standard",maximumFractionDigits:1}).format(Math.round(n||0))}
  function pct(n){return Number.isFinite(n)?Math.abs(n).toFixed(1)+"%":"—"}
  function durationFmt(n){if(!Number.isFinite(n))return"—";const s=Math.max(0,Math.round(n)),m=Math.floor(s/60),r=String(s%60).padStart(2,"0");return m+"m "+r+"s"}
  function esc(s){return String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]))}
  function contextLine(snap){
    if(!snap)return"Select a domain and data period first. Answers use the filters on this page.";
    const bits=[snap.domain,snap.periodLabel,snap.metricLabel,snap.botFilterOn?"Bot-like traffic filtered":"Bot-like traffic included"];
    if(snap.compareDomain)bits.push("Compared with "+snap.compareDomain);
    if(snap.comparePeriod)bits.push("Compared with "+snap.comparePeriod);
    return"Using "+bits.join(" · ");
  }
  function metricValue(snap,key){
    if(key==="users")return snap.kpis.users;
    if(key==="views")return snap.kpis.views;
    if(key==="rate")return snap.kpis.rate;
    if(key==="duration")return snap.kpis.duration;
    return snap.kpis.sessions;
  }
  function metricText(snap,key,value){
    if(key==="rate")return Number.isFinite(value)?value.toFixed(2):"—";
    if(key==="duration")return durationFmt(value);
    return fmt(value);
  }
  function findMarket(snap,q){
    return (snap.markets||[]).find(m=>q.includes(m.label.toLowerCase())||q.includes(String(m.host||"").toLowerCase()));
  }
  function listItems(items,unit){
    if(!items||!items.length)return"No ranked items are available for this view.";
    return items.slice(0,5).map((item,i)=>(i+1)+". "+item.title+(item.market?" ("+item.market+")":"")+" — "+fmt(item.value)+" "+unit+(Number.isFinite(item.pct)?" · "+item.pct.toFixed(1)+"%":"")).join("\n");
  }
  function localAnswer(question,snap){
    const q=question.toLowerCase();
    const metricKey=/page views?|views/.test(q)?"views":/active users?|users|visitors/.test(q)?"users":/page views? \/ session|per session/.test(q)?"rate":/time on site|duration/.test(q)?"duration":snap.metric;
    const metricName=metricKey==="views"?"page views":metricKey==="users"?"active users":metricKey==="rate"?"page views per session":metricKey==="duration"?"average time on site":"sessions";
    const market=findMarket(snap,q);
    const lines=[];

    if(/bot|spam|filter/.test(q)){
      lines.push(snap.botFilterOn?"Bot-like and spam traffic is currently removed from the figures on this page.":"The bot filter is off, so the figures on this page include bot-like and spam traffic.");
      lines.push(fmt(snap.bot.filteredSessions)+" sessions ("+pct(snap.bot.pct)+") and "+fmt(snap.bot.filteredViews)+" page views match the dashboard bot rules in this period. "+fmt(snap.bot.remainingSessions)+" sessions remain after those rules.");
    }else if(/product|recipe/.test(q)){
      lines.push("Top products for "+snap.domain+" · "+snap.periodLabel+":");
      lines.push(listItems(snap.products,"page views"));
      lines.push("Top recipes:");
      lines.push(listItems(snap.recipes,"page views"));
    }else if(/source|medium|channel|organic|direct/.test(q)){
      lines.push("Top source / medium groups by page views:");
      lines.push((snap.mix.sources||[]).map((x,i)=>(i+1)+". "+x.label+" — "+fmt(x.value)).join("\n")||"No source mix is available.");
    }else if(/country|demographic|device|mobile|desktop/.test(q)){
      const rows=/device|mobile|desktop/.test(q)?snap.mix.devices:snap.mix.countries;
      lines.push((/device|mobile|desktop/.test(q)?"Top devices":"Top countries")+" by page views:");
      lines.push((rows||[]).map((x,i)=>(i+1)+". "+x.label+" — "+fmt(x.value)).join("\n")||"No mix is available.");
    }else if(/which market|top market|grew the most|leading market|best market/.test(q)){
      const top=snap.markets[0];
      lines.push(top?top.label+" is the leading market with "+fmt(top.sessions)+" sessions in this period.":"No market ranking is available.");
      if(snap.movers&&(snap.movers.up||[]).length){
        const up=snap.movers.up[0];
        lines.push(up.label+" is the strongest mover in the latter half of the period ("+(up.pct>=0?"+":"")+up.pct.toFixed(1)+"%).");
      }
      lines.push("Top markets by sessions: "+snap.markets.slice(0,5).map(m=>m.label+" "+fmt(m.sessions)).join("; ")+".");
    }else if(market){
      lines.push(market.label+" has "+fmt(market.sessions)+" sessions, "+fmt(market.users)+" active users, and "+fmt(market.views)+" page views in this period.");
    }else if(/why|change|rise|rose|up|down|drop|trend|grew|growth/.test(q)){
      if(snap.insight)lines.push(snap.insight.replace(/\s+/g," "));
      else if(snap.trend)lines.push("Average daily "+snap.metricLabel.toLowerCase()+" are "+(snap.trend.pct>=0?"up":"down")+" "+pct(snap.trend.pct)+" in the latter half of this period.");
      else lines.push("There is not enough daily data in this period for a trend observation.");
      if(snap.comparison){
        const current=metricValue(snap,snap.metric),prev=snap.comparison[snap.metric],delta=prev?(current-prev)/prev*100:NaN;
        lines.push("Compared with "+(snap.compareDomain||snap.comparePeriod)+", "+snap.metricLabel.toLowerCase()+" are "+(Number.isFinite(delta)?(delta>=0?"up ":"down ")+pct(delta):"not comparable")+".");
      }
    }else if(/session|user|view|kpi|how many|total/.test(q)){
      lines.push(snap.domain+" has "+metricText(snap,metricKey,metricValue(snap,metricKey))+" "+metricName+" from "+snap.periodLabel+".");
      lines.push("Sessions "+fmt(snap.kpis.sessions)+" · Active users "+fmt(snap.kpis.users)+" · Page views "+fmt(snap.kpis.views)+" · Page views / session "+(Number.isFinite(snap.kpis.rate)?snap.kpis.rate.toFixed(2):"—")+" · Average time on site "+durationFmt(snap.kpis.duration)+".");
    }else{
      lines.push(snap.domain+" · "+snap.periodLabel+" · "+snap.metricLabel+".");
      lines.push("Sessions "+fmt(snap.kpis.sessions)+", active users "+fmt(snap.kpis.users)+", page views "+fmt(snap.kpis.views)+".");
      if(snap.markets[0])lines.push(snap.markets[0].label+" leads markets with "+fmt(snap.markets[0].sessions)+" sessions.");
      if(snap.insight)lines.push(snap.insight.replace(/\s+/g," "));
      lines.push("Ask about sessions, markets, products, recipes, source mix, devices, or bot-filtered traffic.");
    }

    lines.push("Based on the current dashboard view: "+snap.domain+" · "+snap.periodLabel+" · "+snap.metricLabel+" · "+(snap.botFilterOn?"bot filter on":"bot filter off")+".");
    return lines.join("\n\n");
  }
  function localHost(){
    return location.hostname==="127.0.0.1"||location.hostname==="localhost";
  }
  function hostedDashboard(){
    return location.hostname.endsWith(".workers.dev")||location.hostname.endsWith(".workers.dev.");
  }
  function askEndpoint(){
    if(localHost()||hostedDashboard())return location.origin.replace(/\/$/,"")+"/ask";
    const endpoint=host.endpoint||window.LKK_ASK_ENDPOINT||"";
    if(endpoint.startsWith("/"))return location.origin.replace(/\/$/,"")+endpoint;
    return endpoint;
  }
  function healthUrl(endpoint){
    return String(endpoint||"").replace(/\/ask\/?$/,"/ask/health");
  }
  async function probeOpenAI(){
    const endpoint=askEndpoint();
    if(!endpoint){openaiReady=false;syncAsk();return}
    try{
      const res=await fetch(healthUrl(endpoint),{method:"GET"});
      const data=res.ok?await res.json():{};
      openaiReady=!!data.openai;
    }catch(err){
      openaiReady=false;
    }
    syncAsk();
  }
  async function askOpenAI(question,snap){
    const endpoint=askEndpoint();
    if(!endpoint||!openaiReady)return null;
    const res=await fetch(endpoint,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question,context:snap})});
    if(!res.ok)throw new Error("Ask service returned "+res.status);
    const data=await res.json();
    const answer=data.answer||data.choices?.[0]?.message?.content;
    if(!answer)throw new Error("Ask service returned an empty answer");
    return String(answer).trim();
  }
  function setBusy(on){
    busy=on;
    const ready=host.isReady();
    input.disabled=!ready||on;
    submit.disabled=!ready||on;
    followInput.disabled=!ready||on;
    followSubmit.disabled=!ready||on;
    chips.querySelectorAll("button").forEach(btn=>btn.disabled=!ready||on);
    submit.textContent=on?"Asking…":"Ask";
    followSubmit.textContent=on?"Asking…":"Ask";
  }
  function openDrawer(){
    lastFocus=document.activeElement;
    drawer.hidden=false;scrim.hidden=false;fab.hidden=true;
    followInput.focus();
  }
  function closeDrawer(){
    drawer.hidden=true;scrim.hidden=true;
    syncFab();
    if(lastFocus&&lastFocus.focus)lastFocus.focus();
  }
  function syncFab(){
    fab.hidden=!(chromeHidden&&drawer.hidden);
  }
  function renderAnswer(question,answer,source,isError){
    thread.innerHTML='<p class="ask-q">'+esc(question)+'</p><div class="ask-a'+(isError?" ask-error":"")+'">'+answer.split(/\n{2,}/).map(p=>"<p>"+esc(p).replace(/\n/g,"<br>")+"</p>").join("")+'<p class="ask-src">'+esc(source)+"</p></div>";
  }
  async function runAsk(question){
    const q=String(question||"").trim();
    if(busy)return;
    if(!q){
      openDrawer();
      thread.innerHTML='<p class="ask-status">Type a question about the current dashboard view.</p>';
      return;
    }
    if(!host.isReady()){
      openDrawer();
      renderAnswer(q,"Select a domain and data period before asking.","The Ask Box uses the same filters as the dashboard.",true);
      return;
    }
    const snap=host.snapshot();
    input.value=q;
    followInput.value="";
    openDrawer();
    thread.innerHTML='<p class="ask-q">'+esc(q)+'</p><p class="ask-status">Reading the current dashboard view…</p>';
    setBusy(true);
    try{
      if(askEndpoint()&&!openaiReady)await probeOpenAI();
      let answer=null,source="Dashboard snapshot · OpenAI is not connected, so this reply uses the figures on this page.";
      try{
        answer=await askOpenAI(q,snap);
        if(answer)source="OpenAI · grounded in the current dashboard view: "+snap.domain+" · "+snap.periodLabel+" · "+snap.metricLabel+".";
      }catch(err){
        answer=localAnswer(q,snap);
        source="OpenAI is unavailable. This reply uses the current dashboard snapshot instead.";
      }
      if(!answer)answer=localAnswer(q,snap);
      renderAnswer(q,answer,source,false);
    }finally{
      setBusy(false);
    }
  }
  function syncAsk(){
    const ready=host.isReady(),snap=ready?host.snapshot():null,line=contextLine(snap);
    input.placeholder=ready?"Why did sessions change in this period?":"Select a domain and data period to ask";
    context.textContent=line;
    drawerContext.textContent=line;
    mode.textContent=openaiReady?"OpenAI + dashboard snapshot":"Dashboard snapshot";
    if(lastContext&&lastContext!==line&&thread.querySelector(".ask-q")){
      thread.innerHTML='<p class="ask-status">Filters changed. Ask again to use the current view.</p>';
    }
    lastContext=line;
    if(!busy)setBusy(false);
  }

  form.addEventListener("submit",e=>{e.preventDefault();runAsk(input.value)});
  follow.addEventListener("submit",e=>{e.preventDefault();runAsk(followInput.value)});
  chips.addEventListener("click",e=>{
    const btn=e.target.closest("[data-ask]");
    if(!btn||btn.disabled)return;
    runAsk(btn.getAttribute("data-ask"));
  });
  closeBtn.addEventListener("click",closeDrawer);
  scrim.addEventListener("click",closeDrawer);
  fab.addEventListener("click",()=>{
    openDrawer();
  });
  document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!drawer.hidden)closeDrawer()});
  window.LKKAskSync=syncAsk;
  window.LKKAskChrome=hide=>{chromeHidden=!!hide;syncFab()};
  syncAsk();
  syncFab();
  probeOpenAI();
})();
