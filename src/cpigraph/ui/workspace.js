// A Streamlit component renders both the walkthrough and the live query surface.
// The server owns the plan, execution, evidence, and all resource limits.
const shapes = {
  settings:'<path d="M3 7h9m4 0h5M3 17h5m4 0h9"/><circle cx="14" cy="7" r="2.5"/><circle cx="10" cy="17" r="2.5"/>',
  db:'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/>',
  calendar:'<rect x="3.5" y="5" width="17" height="16" rx="2.5"/><path d="M8 3v4m8-4v4M4 10h16"/>',
  check:'<path d="m5 12 4 4L19 6"/>',
  verify:'<path d="M12 2 4 5v6q0 7 8 11 8-4 8-11V5z"/><path d="m8.5 11.5 2.5 2.5 4.5-5"/>',
  arrow:'<path d="M4 12h16m-7-7 7 7-7 7"/>',
  right:'<path d="m9 5 7 7-7 7"/>',down:'<path d="m5 9 7 7 7-7"/>',
  live:'<path d="M14 2 4 14h7l-1 8 10-12h-7z"/>',
  clock:'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
  replay:'<path d="M3 10a9 9 0 1 1 2 8M3 4v6h6M12 7v5l3 2"/>',
  spark:'<path d="m10 4 2.1 6L18 12l-5.9 2L10 20l-2.1-6L2 12l5.9-2zM19 2v6m-3-3h6M19 17v4m-2-2h4"/>',
  guide:'<circle cx="12" cy="12" r="9.5"/><path d="m16.5 7.5-3 6-6 3 3-6z"/>',
  lookup:'<path d="M3 4v16h18M6.5 14l4-4 3 2.5L20 6m-5 0h5v5"/>',
  drivers:'<path d="M5 20v-8m7 8V4m7 16V9" stroke-width="2.8"/>',
  oil:'<path d="m7 8 9 6m-9 2 9-8"/><circle cx="5" cy="6" r="2.5"/><circle cx="19" cy="6" r="2.5"/><circle cx="5" cy="18" r="2.5"/><circle cx="19" cy="16" r="2.5"/>',
  graph:'<path d="m7 17 4-10m2 0 5 10M8 19h8"/><circle cx="12" cy="5" r="2.8"/><circle cx="5" cy="19" r="2.8"/><circle cx="19" cy="19" r="2.8"/>',
  limit:'<path d="M12 2 4 5v6q0 7 8 11 8-4 8-11V5zM12 8v4m0 3v.1"/>',
  answer:'<path d="M4 19V5m0 14h16M9 15v-4m5 4V5m5 10V8" stroke-width="2"/>',
  data:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M3 14.5h18M9 9v11"/>',
  code:'<path d="m7 7-5 5 5 5m10 0 5-5-5-5m-3-13-4 16"/>',
  download:'<path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"/>',
  trace:'<path d="M6 7v9a3 3 0 0 0 3 3h6M6 8h9"/><circle cx="6" cy="5" r="2.5"/><rect x="15" y="5" width="6" height="6" rx="1"/><rect x="15" y="16" width="6" height="6" rx="1"/>',
  compare:'<path d="M3 8h17m-4-4 4 4-4 4M21 16H4m4-4-4 4 4 4"/>',
  semantic:'<path d="m3 7 9-5 9 5-9 5zM3 12l9 5 9-5M3 17l9 5 9-5"/>',
  synthesis:'<path d="M6 3h9l4 4v14H5V3zm8 0v6h5m-10 4h6m-6 4h4"/>',
  up:'<path d="M5 18 18 5M7 5h11v11"/>',
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.1"/>',
  book:'<path d="M3 5q4-2 9 1 5-3 9-1v14q-4-2-9 1-5-3-9-1zM12 6v14"/>',
  pin:'<path d="M20 10q0 5-8 12Q4 15 4 10a8 8 0 1 1 16 0"/><circle cx="12" cy="10" r="2.5"/>',
};
const icon=(name,size=17)=>`<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${shapes[name] || ''}</svg>`;
const logo=`<svg width="36" height="36" viewBox="0 0 36 36" aria-hidden="true">
<defs><linearGradient id="ink" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#8065ff"/><stop offset="1" stop-color="#4436d8"/></linearGradient></defs>
<rect width="36" height="36" rx="10" fill="url(#ink)"/>
<g stroke="#fff" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" fill="none"><path d="m7 23 11 6 11-6" opacity=".52"/><path d="m7 18 11 6 11-6" opacity=".83"/><path d="M7 13 18 7l11 6-11 6Z" fill="#fff" stroke-width="1.1"/></g></svg>`;
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(n,d=2)=>Number(n).toFixed(d), signed=(n,d=2)=>(n>0?'+':'')+fmt(n,d);
const month=(s,style='long')=>s?new Date(s+'-01T00:00:00').toLocaleDateString('en-GB',{month:style,year:'numeric'}):'';
const ms=n=>n>=1000?fmt(n/1000,2)+' s':n<1?'<1 ms':Math.round(n)+' ms';
const badge=(tone,text,mark)=>`<span class="badge ${tone}">${mark?icon(mark,14):''}${esc(text)}</span>`;
const btn=(id,label,ic='',cls='',attr='')=>`<button type="button" class="${cls}" data-act="${id}" ${attr}>${ic?icon(ic,16):''}${label}</button>`;
const choice=(id,label,selected,ic='',cls='')=>btn(id,label,ic,cls+(selected?' active':''),`aria-pressed="${selected}"`);
const toneFor=r=>r.status!=='ok'?'amber':['sql','dynamic_sql'].includes(r.route)?'blue':'violet';
const routeName=r=>r.route==='none'?'No route':r.route==='sql'?'SQL':r.route==='dynamic_sql'?'Dynamic SQL':r.route==='basket'?'SQL + hierarchy':'Knowledge graph';
const routeIcon=r=>['sql','dynamic_sql'].includes(r.route)?'db':'graph';
const routeBadge=r=>r.status==='ok'?badge(toneFor(r),routeName(r),routeIcon(r)):badge('amber',r.status==='blocked'?'Blocked':'Check input','limit');
const opNames={yoy:'Year-on-year inflation',index:'Index lookup',oil_path:'Oil transmission',decomposition:'Change in contributions',history:'Index history',mom:'Monthly change',change:'Percentage change',weight:'Basket weight',contribution:'Headline contribution'};

function mast(data){
  return `<header><div class="brand">${logo}<b>CPI Graph</b><span class="product">Semantic Layer</span><span class="layer">Layer B</span></div>
  <nav>${btn('checks',`<i class="pulse"></i>${data.checks.length} release checks passed`,'','verified')}
  ${btn('explore','Data explorer','db','secondary')}${btn('settings','','settings','secondary square','aria-label="Gemini settings" title="Gemini settings"')}</nav></header>`;
}
function command(data,s){
  const live=s.mode!=='replay';
  return `<div class="row title"><h1>Query workspace</h1>
  <div class="switch">${choice('replay','Deterministic replay',s.mode==='replay','replay')}${choice('live','Live run',s.mode==='live','live')}${choice('nl2sql','Dynamic SQL',s.mode==='nl2sql','db')}</div></div>
  <form>${icon('spark',23)}<textarea aria-label="Statistical question" rows="1" maxlength="600" required placeholder="Ask a question about CPI or WPI…" autocomplete="off">${esc(s.question)}</textarea>
  <button class="primary" type="submit">Run query ${icon('arrow',18)}</button></form>
  ${live?`<div class="privacy">${icon('info',15)} ${data.configured?'Gemini receives the question and catalogue. Local limits apply.':'Add a Gemini key for live planning. Known questions can fall back to replay.'}${btn('settings',data.configured?'Settings':'Add key','','link')}</div>`:''}
  <div class="guides">${btn('guide',`Guided walkthrough ${icon(s.guide?'down':'right',13)}`,'guide','guide',`aria-expanded="${s.guide}"`)}
  ${s.guide?`<div class="presets">${data.scenarios.map(([key,name,q])=>choice('run-'+key,name,s.question===q,key,'pill')).join('')}</div>`:'<span class="muted">Select a scenario to follow a question through Layer B.</span>'}</div>`;
}

function table(head,rows){
  return `<div class="scroll"><table><thead><tr>${head.map(t=>`<th>${esc(t)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(t=>`<td>${esc(t??'—')}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function records(r){
  if(r.query_columns)return [r.query_columns,r.query_rows];
  if(r.divisions) return [['Division','Change (pp)','Momentum','Base effect'],r.divisions.map(x=>[x.name,signed(x.delta,4),x.momentum==null?'—':signed(x.momentum,4),x.base==null?'—':signed(x.base,4)])];
  if(r.links) return [['Link','Lag (mo)','Pairs','Correlation'],r.links.map(l=>[l.link,l.lag_months,l.n_obs,l.correlation==null?'Withheld':fmt(l.correlation,3)])];
  if(r.series.length) return [['Month','Index','Published YoY','Archive file'],r.series.slice().reverse().map(x=>[x[0],x[1],x[2]===null?'—':fmt(x[2])+'%',x[3]])];
  return [['Calculation inputs'],r.refs.map(x=>[x])];
}
function csv(r){
  const [cols,rows]=records(r);
  const file=[cols,...rows].map(row=>row.map(t=>'"'+String(t).replaceAll('"','""')+'"').join(',')).join('\r\n');
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([file],{type:'text/csv;charset=utf-8'}));
  a.download='cpi-graph-'+(r.plan.end||'dynamic-sql')+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}

// Use real monthly coordinates. The accessible data table retains all observations.
function trend(r,s){
  const rates=r.published!=null, col=rates?2:1;
  const all=r.series.filter(x=>x[col]!=null), rows=r.plan.operation==='history'?all:all.slice(-s.range);
  if(rows.length<2)return '';
  const width=650, height=186, left=47, right=607, top=19, bottom=150;
  const vals=rows.map(x=>Number(x[col])), low=Math.min(...vals), high=Math.max(...vals);
  const raw=Math.max((high-low)/4,.01), mag=Math.pow(10,Math.floor(Math.log10(raw)));
  const step=([1,1.5,2,2.5,3,4,5,6,8,10].find(n=>n*mag>=raw)||10)*mag;
  const min=Math.floor(low/step)*step, max=Math.max(min+step,Math.ceil(high/step)*step);
  const x=i=>left+i*(right-left)/(rows.length-1), y=v=>bottom-(bottom-top)*(v-min)/(max-min);
  let grid='', dots='', labels='';
  for(let i=0;i<=Math.round((max-min)/step);i++){
    const v=min+i*step;
    grid+=`<line x1="${left}" x2="${right+15}" y1="${y(v)}" y2="${y(v)}" stroke="#dce2ee" stroke-dasharray="4 4"/><text x="${left-12}" y="${y(v)+4}" text-anchor="end">${+v.toFixed(3)}${rates?'%':''}</text>`;
  }
  const coords=vals.map((v,i)=>[x(i),y(v)]);
  const path='M'+coords.map(([x,y])=>x+','+y).join(' L');
  const unit=rates?'%':'';
  rows.forEach(([date],i)=>{
    const [xx,yy]=coords[i], last=i===rows.length-1;
    const label=month(date,'short').split(' ')[0];
    if(last || (i%Math.ceil(rows.length/10)===0 && (rows.length-i>2 || rows.length<=10)))labels+=`<text x="${xx}" y="175" text-anchor="middle">${label}</text>`;
    dots+=`<g class="pt" data-i="${i}" aria-label="${month(date)} · ${fmt(vals[i])}${unit}"><circle cx="${xx}" cy="${yy}" r="${last?10:7}" fill="#6554ef" opacity="${last?.16:0}"/><circle cx="${xx}" cy="${yy}" r="${last?5:3.6}" fill="${last?'#5c4ae8':'#fff'}" stroke="#5c4ae8" stroke-width="2.4"/></g>`;
  });
  return `<div class="row charttitle"><h3>${rates?'Year-on-year inflation':'Monthly index'}</h3>
  ${r.plan.operation==='history'?'':`<div class="smallSwitch">${choice('6','6M',s.range===6)}${choice('12',rates&&all.length===10?'YTD':'12M',s.range===12)}</div>`}</div>
  <div class="trend"><svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${month(rows[0][0])} to ${month(rows.at(-1)[0])}, ${fmt(vals[0])} to ${fmt(vals.at(-1))}${unit}">
  <defs><linearGradient id="wash" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#6b56ff" stop-opacity=".25"/><stop offset="1" stop-color="#6b56ff" stop-opacity=".015"/></linearGradient></defs>${grid}
  <path d="${path} L${right},${bottom} L${left},${bottom}Z" fill="url(#wash)"/>
  <path d="${path}" fill="none" stroke="#5b48e8" stroke-linejoin="round" stroke-linecap="round" stroke-width="3.3"/>
  ${dots}${labels}<line id="probe" y1="8" y2="150" stroke="#6554ef" stroke-dasharray="4 3" visibility="hidden"/>
  ${coords.map(([xx,yy],i)=>`<rect data-probe="${i}" data-tip="${month(rows[i][0],'short')} · ${fmt(vals[i])}${unit}" data-x="${xx}" data-y="${yy}" x="${xx-(right-left)/(rows.length-1)/2}" width="${(right-left)/(rows.length-1)}" height="175" fill="transparent"/>`).join('')}</svg>
  <div class="tooltip"></div></div>`;
}
function breakdown(r){
  const list=r.divisions, focus=r.plan.code==='GENERAL'?list.reduce((a,b)=>Math.sign(r.net||1)*(a.delta-b.delta)>=0?a:b):list.find(x=>x.code===r.plan.code);
  if(!focus) return `<p>${esc(r.answer)}</p>`;
  const pct=r.net?100*focus.delta/r.net:null;
  const rows=[...list.slice(0,3),{name:'Other divisions',delta:list.slice(3,-1).reduce((v,t)=>v+t.delta,0)},list.at(-1)];
  const scale=Math.min(65/Math.max(.001,...rows.map(x=>x.delta)),33/Math.max(.001,...rows.map(x=>-x.delta)));
  const short=t=>t.startsWith('Personal care')?'Personal care & other':t.startsWith('Housing')?'Housing & utilities':t;
  return `<div class="eyebrow">${esc(focus.name)} · ${month(r.plan.end)}</div>
  <div class="metric">${pct==null?signed(focus.delta,3)+' pp':fmt(pct,1)+'%'} ${badge('teal',signed(focus.delta,3)+' pp')}</div>
  <p>This division contributed <b>${signed(focus.delta,4)} pp</b> of the <b>${signed(r.net,4)} pp</b> net change in headline inflation.</p>
  <div class="barchart">${rows.map(x=>`<div title="${esc(x.name)}"><span>${esc(short(x.name))}</span><div class="bar"><i style="left:${34+Math.min(0,scale*x.delta)}%;width:${Math.abs(x.delta)*scale}%;background:${x.delta<0?'#df8552':x===focus?'#5c49e9':'#a59bf4'}"></i></div><b>${signed(x.delta,3)}</b></div>`).join('')}</div>
  <div class="row small">Rounding residual ${signed(r.residual,4)} pp ${btn('tomato','Trace a basket item →','','link')}</div>`;
}
function oil(r,s){
  const route=s.branch, first=r.links.find(x=>x.source_code==='1204010001'&&!x.lag_months);
  const second=r.links.find(x=>x.target_code===route&&!x.lag_months);
  if(!first||!second)return `<p>${esc(r.answer)}</p>`;
  const name=route==='07'?'Transport':'Housing';
  const detail=x=>x.correlation==null?`${x.n_obs} pairs · ${x.n_obs<r.minPairs?r.minPairs+' required':esc(x.status)}`:`r = ${fmt(x.correlation,3)} · ${x.n_obs} pairs`;
  return `<div class="row"><div class="eyebrow">Crude oil to CPI</div><div class="smallSwitch">${choice('07','Transport',route==='07')}${choice('04','Housing',route==='04')}</div></div>
  <h2>Can we isolate oil’s effect?</h2><p>These data support a possible route. They cannot tell us how much inflation crude oil caused.</p>
  <div class="network">${[['Crude oil','WPI'],['Fuel & power','WPI'],[name,'CPI division'],['Headline','CPI']].map(([name,source],i)=>`${i?`<span class="edge ${i===3?'solid':''}">${icon('arrow',23)}</span>`:''}<div><small>${source}</small>${name}</div>`).join('')}</div>
  <div class="links"><div>Crude oil → Fuel ${badge(first.correlation==null?'amber':'teal',detail(first))}</div><div>Fuel → ${name} ${badge(second.correlation==null?'amber':'teal',detail(second))}</div>
  <div>${name} → CPI ${badge('blue',route==='07'&&r.transport!=null?signed(r.transport,4)+' pp · all transport':'Basket weight')}</div></div>
  <p class="small">Dashed lines show hypotheses. The solid line follows the CPI basket. Correlations require ${r.minPairs} paired monthly changes.</p>`;
}
function mainAnswer(r,s){
  if(r.status==='blocked'&&r.requested)return `<div class="limit"><div class="guardicon">${icon('limit',32)}</div>
    <h2>Stopped before execution</h2><p>This request asks for <b>${r.requested} rows</b>. Layer B allows up to ${r.limits.rows} result rows per query. No observations were read and no model was called.</p>
    <div class="bound"><i></i></div><div class="row small"><span>0 rows read</span><b>Limit ${r.limits.rows}</b><span>${r.requested} requested</span></div>
    ${btn('safe','Retry with 12 months','replay','primary')}</div>`;
  if(r.status!=='ok')return `<div class="limit">${icon('info',32)}<h2>${r.status==='blocked'?'Execution stopped':'Question needs review'}</h2><p>${esc(r.answer)}</p>${btn('reset','Replay headline CPI','replay','primary')}</div>`;
  if(r.query_columns)return `<div class="eyebrow">Dynamic SQL · archive results</div><h2>${r.rows} result rows</h2><p>${r.completeness==='partial'?'Partial database evidence. External evidence was not retrieved.':'Read-only query executed. Review the query and semantic correctness before relying on the results.'}</p>${table(...records(r))}`;
  if(r.links)return oil(r,s);
  if(r.divisions&&r.divisions.length>=5)return breakdown(r);
  const p=r.plan, end=month(p.end), hist=p.operation==='history';
  const pub=r.published!=null, prev=r.series.at(-2);
  const delta=pub&&prev?.[2]!=null?r.published-Number(prev[2]):null;
  const title=(hist?'Headline CPI history':p.code==='GENERAL'?'Headline CPI':esc(r.name))+(pub?' inflation':'');
  if(r.route==='basket' && p.operation==='index'){
    return `<div class="row"><div class="eyebrow">${esc(r.name)} index · ${end}</div>
      ${r.items?`<select aria-label="Choose a basket item">${r.items.map(([code,name])=>`<option value="${esc(code)}" ${code===p.code?'selected':''}>${esc(name)}</option>`).join('')}</select>`:''}</div><div class="metric">${fmt(r.value)}${badge('violet',(r.paths.length-1)+' parent links','graph')}</div>
      <p>The basket already counts ${esc(r.name)} in headline CPI. Adding the item again would double-count its contribution.</p>
      <div class="basket">${r.paths.map((x,i)=>`<div><i>${i+1}</i>${esc(x)}</div>`).join('')}</div>`;
  }
  let number=pub?fmt(r.published)+'%':hist?r.series.length+' '+(r.series.length===1?'month':'months'):p.operation==='index'?fmt(r.value):r.value!=null&&p.operation!=='contribution'?signed(r.value)+'%':'';
  let text=esc(r.answer);
  if(hist){
    const first=r.series[0], latest=r.series.at(-1);
    const period=first[0]===latest[0]?end:month(first[0])+' to '+end;
    text=`<b>${period}</b> · Latest index: ${fmt(latest[1])} · ${btn('data','View monthly values →','','link')}`;
  }
  if(r.scoped_value!=null){
    number=fmt(r.scoped_value,p.operation==='contribution'?4:2)+' '+esc(r.unit);
    text=`${esc(r.name)} · ${esc(r.geography)} · ${esc(r.sector)} · ${esc(opNames[p.operation])}`;
  }
  if(p.operation==='contribution'&&r.value!=null){
    number=signed(r.value,4)+' pp';
    text=`${esc(r.name)}’s contribution to headline year-on-year inflation.`;
  }
  if(pub){
    text=delta==null?`The published year-on-year rate was <b>${number}</b> in ${end}.`:
      `${p.code==='GENERAL'?'Consumer prices':esc(r.name)+' prices'} ${r.published>=0?'rose':'fell'} <b>${fmt(Math.abs(r.published))}%</b> year on year, ${delta>0?'up from':delta<0?'down from':'unchanged from'} <b>${fmt(prev[2])}%</b> in ${month(prev[0]).split(' ')[0]}.`;
  }else if(p.operation==='index' && r.value!=null)text=`The ${esc(r.name)} index stood at <b>${number}</b> in ${end}.`;
  return `<div class="row"><div class="eyebrow">${title} <span>·</span> ${end}</div>${p.end==='2026-10'&&r.table==='cpi'?badge('slate','Provisional'):''}</div>
    ${number?`<div class="metric">${number} ${delta!=null?`<div class="delta">${icon('up',15)}${signed(delta)} pp</div><span class="versus">vs ${month(prev[0],'short')}</span>`:''}</div>`:''}
    <p>${text}</p>${trend(r,s)}
    ${!r.series.length?`<ul>${r.refs.slice(0,4).map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`:''}`;
}
function evidence(r,data){
  const published=r.published!=null;
  return `<h3 tabindex="-1" data-evidence-heading>Sources & calculation</h3>${published?`<p>The source reports <b>${fmt(r.published)}%</b>. Recomputing (current index ÷ year-ago index − 1) × 100 from rounded inputs gives <b>${fmt(r.value)}%</b>.</p>`:''}
  ${r.paths.length?`<p>${r.paths.map(esc).join(r.links?'<br>':' → ')}</p>`:''}
  ${r.series.length?`<p>${esc(r.table.toUpperCase())} · ${esc(r.geography)} · ${esc(r.series.at(-1)[3])}</p>`:''}
  <ul class="sources">${r.refs.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>${btn('explore','Open archive & official release','book','secondary')}`;
}

function queryText(r,lang){
  const p=r.plan||{}, code=p.code||'GENERAL';
  const sql=r.sql.length?r.sql.map(x=>x.trim()+';').join('\n\n'):'No SQL statements executed.';
  const isGraph=r.route==='graph', basket=r.route==='basket';
  const cypher=isGraph||basket?
    `MATCH path = (:Series {code: '${code}'})\n  -[:${isGraph?'HYPOTHESIS|IN_BASKET':'IN_BASKET'}*1..8]->\n  (:Series {code: 'GENERAL'})\nRETURN path LIMIT ${r.limits.rows}`:
    `MATCH (s:Series {code: '${code}'})-[:HAS_OBSERVATION]->(o)\nWHERE o.month <= '${p.end}'\nRETURN o.month, o.index\nORDER BY o.month DESC LIMIT ${p.count||12}`;
  const sparql=`PREFIX cpi: <urn:cpigraph:>\n`+(isGraph||basket?
    `ASK { <urn:cpigraph:${code}> ${isGraph?'(cpi:hypothesis|cpi:inBasket)':'cpi:inBasket'}+\n      <urn:cpigraph:GENERAL> }`:
    `SELECT ?month ?index WHERE {\n  <urn:cpigraph:${code}> cpi:observation ?o .\n  ?o cpi:month ?month ; cpi:index ?index .\n  FILTER (?month <= "${p.end}")\n} ORDER BY DESC(?month) LIMIT ${p.count||12}`);
  if(lang==='SQL')return ['Executed SQLite statements · distinct reads, data first',sql];
  if(lang==='Plan')return [r.route==='dynamic_sql'?'Generated SQL plan · read-only execution policy applied':'Validated operation · Python tools bind SQL parameters',JSON.stringify(p,null,2)];
  if(lang==='Graph')return ['Traversal used by the Python engine',isGraph?
    `graph = nx.DiGraph(edges)\nnx.all_simple_paths(graph, "${code}", "GENERAL")\n\n${r.paths.join('\n\n')}`:
    `Follow parent links from ${code}\n\n${r.paths.join(' → ')}`];
  return ['Illustrative translation only · '+(isGraph||basket?'relationship lookup':'series lookup')+' · never executed',lang==='Cypher'?cypher:sparql];
}
function queryView(r,s){
  const langs=r.mode==='nl2sql'?['SQL',...(r.status==='ok'?['Plan']:[])]:['SQL',...(r.status==='ok'?['Plan',...(['graph','basket'].includes(r.route)?['Graph']:[]),'Cypher','SPARQL']:[])];
  const [label,body]=queryText(r,s.lang);
  return `<div class="smallSwitch languages">${langs.map(x=>choice('lang-'+x,x,s.lang===x)).join('')}</div><p class="small">${label}</p><pre>${esc(body)}</pre>`;
}
function canvas(r,s,data){
  const content=s.tab==='answer'?mainAnswer(r,s):s.tab==='data'?table(...records(r)):s.tab==='query'?queryView(r,s):s.tab==='checks'?`<h3>October release · official checks</h3><p>MoSPI CPI, base 2024 = 100. The verification tolerance for rounded rates is 0.01 percentage point.</p>${table(Object.keys(data.checks[0]),data.checks.map(Object.values))}${btn('explore','Open official release','book','secondary')}`:evidence(r,data);
  const source=r.route==='dynamic_sql'?'Selected SQLite archive':r.links?'WPI · MoSPI CPI · RBI':r.table==='wpi'?'WPI · Base 2022–23':'MoSPI CPI · Base 2024';
  return `<section class="card canvas"><div class="barhead"><div class="tabs">
  ${choice('answer','Answer',s.tab==='answer','answer')}${r.status==='ok'?choice('data','Data',s.tab==='data','data'):''}${choice('query','Query',s.tab==='query','code')}
  </div>${r.status==='ok'?btn('csv','<span>CSV</span>','download','csv','title="Download CSV" aria-label="Download CSV"'):''}</div>
  <div class="inside" aria-live="polite">${content}</div>
  <div class="foot">${r.status==='ok'?`<span>${icon('db',15)}${source} <em>·</em> ${esc(r.geography)} ${r.sector==='WPI'?'':esc(r.sector)}</span>${btn(s.tab==='evidence'?'answer':'evidence',s.tab==='evidence'?'Back to answer':'View evidence →','','link')}`:
  `<span>${icon('verify')}No result released</span>${btn('guard','Inspect limits','','link')}`}</div></section>`;
}
function usage(r){
  const u=r.usage, count=u.totalTokenCount;
  if(!r.called)return '0 tokens · $0';
  return (count==null?'Tokens unreported':count.toLocaleString('en-US')+' tokens')+' · '+(u.estimate!=null?'~$'+u.estimate:'Cost unpriced');
}
function reason(r){
  if(r.status!=='ok')return r.requested?'The request exceeds the output limit.':'No verified answer was produced.';
  if(r.route==='dynamic_sql')return 'Execute a generated SELECT against the approved CPI catalogue.';
  if(r.route==='graph')return 'Follow transmission links across WPI and CPI.';
  if(r.route==='basket')return 'Fetch the value, then follow its parent links.';
  if(r.divisions)return 'Combine weighted division changes in SQL and Python.';
  if(r.plan.operation==='yoy')return 'Compare two indexed values a year apart.';
  if(r.plan.operation==='history')return 'Order observations and limit the result.';
  return 'Read keyed observations for one series.';
}
function modelCard(v){
  const status=v.fallback?'Fallback used':v.status==='ok'?'Accepted':'No answer';
  return `<div><b>${esc(v.model)}</b>${ms(v.planMs)} · ${status}<br>${esc(usage(v))}${v.plan?.sql?`<br>Generated SQL`:v.plan&&!v.fallback?`<br>${esc(v.plan.operation)} · ${esc(v.plan.code)}<br>${esc(v.plan.start?v.plan.start+' → ':'')}${esc(v.plan.end)}`:''}</div>`;
}
function models(r,data){
  const other=data.alternative;
  if(other)return `<h3>Live planners · same question</h3>
    <div class="pair">${modelCard(r)}${modelCard(other)}</div>
    <p class="small">${other.match==null?'No matched comparison. '+esc(other.error||other.fallback||r.fallback):other.match?'The validated plans agree.':'The validated plans differ.'} Both runs used the same local tools.</p>`;
  return `<h3>Planning options</h3>
  <div class="pair"><div><b>Deterministic</b>Saved or local plan<br>0 model tokens</div>${r.called?modelCard(r):`<div><b>Live Gemini</b>${esc(r.model)}<br>No live call this run</div>`}</div>
  ${r.called&&data.secondModel&&data.configured?
    `<p class="small">Send the last executed question and catalogue once to ${esc(data.secondModel)}.</p>${btn('alternate','Run second model','compare','secondary')}`:
    `<p class="small">Python executes the plan and formats the answer. Set a second model in ${btn('settings','Gemini settings','','link')} to compare after a live run.</p>`}`;
}
function compare(r,data){
  if(r.mode==='nl2sql')return `<div class="comparison">${models(r,data)}<p class="small">Historical held-out scores apply to the original typed query tools.</p></div>`;
  const {tools,graph,raw}=data.scores, score=obj=>obj.correct+'/'+obj.available;
  const isGraph=r.route==='graph'||r.route==='basket';
  return `<div class="comparison">
  <h3>Matched paths</h3><p class="small">Held-out questions · same plans and edges</p>
  <div class="twins">${[[tools,'SQL tools','blue','db'],[graph,'Graph','violet','graph']].map(([x,label,tone,mark])=>`<div class="${tone}">${icon(mark,19)}${label}<strong>${score(x)}</strong>correct</div>`).join('')}</div>
  <p>Both paths tied. ${r.status==='ok'?(isGraph?'This question follows relationships.':'This question needs a numerical lookup or calculation.'):'Validation stopped this request.'}</p>
  <p class="small">Raw Gemini on a table subset scored ${score(raw)}. One planner response is missing. These are saved results for one model family.</p>
  ${models(r,data)}</div>`;
}

function inspector(r,s,data){
  const ok=r.status==='ok', p=r.plan||{}, stop=r.status==='blocked', graph=r.route==='graph';
  const focus=!s.guide||!ok?'':r.divisions?'synthesis':r.route==='basket'?'map':'route';
  const step=(id,mark,tone,title,extra,body,detail)=>`<div class="stage ${s.detail===id?'open':''} ${focus===id?'focus '+tone+'Focus':''}">
   <button type="button" data-act="step-${id}" aria-expanded="${s.detail===id}">
     <i class="${tone}">${icon(mark,18)}</i>
     <div><div class="row"><h3>${title}</h3><span class="stamp">${extra} ${icon(s.detail===id?'down':'right',13)}</span></div>
     <div class="steptext">${body}</div></div>
   </button>${s.detail===id?`<div class="detail">${detail}</div>`:''}</div>`;
  const model=r.planner==='Live Gemini'?esc(r.model):esc(r.planner);
  const planning=step('plan','spark','violet','Query planning',ms(r.planMs),`${model}${!r.called&&r.planner==='Curated plan'?' · Gemini skipped':''} <span class="sep">·</span> ${esc(usage(r))}`,
    `${r.called?`Planner · ${esc(r.model)}<br>Input ${r.usage.promptTokenCount??'—'} · output ${r.usage.candidatesTokenCount??'—'} · thinking ${r.usage.thoughtsTokenCount??'—'}<br>Planning deadline ${r.limits.model} s. ${r.usage.estimate!=null?'Estimate uses configured rates.':'No price estimate available.'}`:
    r.requested?'The row policy runs before any model call.':r.planner==='Recorded Gemini plan'?'Reuses a stored Gemini response. The calculation runs again on the archive.':'No network call. A local plan supplies the operation and series.'} ${r.fallback?'Fallback used.':'No fallback.'}`);
  const mapping=step('map','semantic','teal','Semantic resolution',ok||r.requested?'Layer B':'Stopped',
    r.route==='dynamic_sql'?'Official category and scope catalogue':p.code?`${esc(opNames[p.operation])} <span class="sep">→</span> <code>${esc(p.code)}</code>`:'No approved plan',
    r.route==='dynamic_sql'?esc(r.query_tables.join(', ')):p.code?`${esc(r.name)} · ${esc(r.geography)} · ${esc(r.sector)}<br>${graph?'WPI source → CPI basket':r.table==='cpi'?'MoSPI CPI · 2024 = 100':'WPI · 2022–23 = 100'} ${p.end?'· '+month(p.end):''}${r.parents?'<br>'+r.parents+' certified parent links':''}${r.paths.length&&!graph?'<br>'+r.paths.map(esc).join(' → '):''}`:'Check the measure, geography and date.');
  const route=step('route',ok?routeIcon(r):'limit',toneFor(r),ok?'Execution route':'Execution gate',ok?routeBadge(r):'Stopped',reason(r),
   `${ok?(graph?'NetworkX walks the published links. SQLite supplies the monthly inputs.':r.route==='basket'?'SQLite lookup with Python parent traversal.':r.route==='dynamic_sql'?'The model generates SQL; SQLite authorizes only approved reads and functions.':'Python selects parameterized SQLite statements. The model never writes SQL.'):'The workspace withholds unverified output.'}
    ${r.sql.length?btn('query','Inspect query →','','link'):''}`);
  const synthesis=step('synthesis',ok?'synthesis':'verify',ok?'teal':'slate','Answer synthesis',ok?'Python':'Skipped',
    ok?(r.route==='dynamic_sql'?'Rows rendered directly from SQLite; semantic correctness not independently graded':graph?'Evidence check · causal effect withheld':r.published!=null?'Published rate + index cross-check':r.divisions?'Reconcile division weights and rounding.':r.requested?'Bounded time series':r.recovered?'Division check failed · headline fallback':'Deterministic calculation'):'No values returned.',
    `${ok?r.route==='dynamic_sql'?'Python renders database rows without generative numerical synthesis. Review semantic accuracy independently.':'Python formats the verified inputs and attaches sources. No generative model writes the figures.':'Validation ended before a result was released.'} ${ok?btn('evidence','See inputs →','','link'):''}`);
  const validation=stop?'Limit enforced':ok?r.route==='dynamic_sql'?'Read policy passed':r.recovered?'Partial result':'Checks passed':'Review needed';
  return `<section class="card inspector"><div class="barhead"><div class="traceTitle">${icon('trace',19)}<h2>Execution trace</h2></div>
  ${choice('compare',s.compare?'Trace':'Compare',s.compare,s.compare?'trace':'compare','secondary')}</div>
  ${s.compare?compare(r,data):`<div class="flow">
  <div class="row runmeta"><span><i class="pulse ${ok?'':'warn'}"></i>${r.fallback?'Replay fallback':stop?'Safely blocked':!ok?'Needs review':r.requested?'Local policy':r.called?'Live run complete':'Replay complete'}</span><span>${icon('clock',14)}${ms(r.totalMs)} total</span></div>
  ${planning}${mapping}${route}${synthesis}</div>
  <div class="guardbox ${stop&&s.guide?'refusal':''}"><button type="button" class="row" data-act="guard" aria-expanded="${s.guard}"><span>${icon('verify',17)}Bounded execution</span><span class="${ok?'pass':'caution'}">${validation} ${icon(s.guard?'down':'right',13)}</span></button>
  <div class="row statline"><span>${r.rows} / ${r.limits.rows} rows</span><span>${ms(r.localMs||0)} / ${r.limits.sql} s</span><span>Read-only</span></div>
  ${s.guard?`<div class="detail">${r.reads.toLocaleString('en-US')} of ${r.limits.reads.toLocaleString('en-US')} reads, including metadata. Local time excludes planning.<br>${ok?(r.requested?'Output limit validated.':r.route==='dynamic_sql'?'Read-only policy and result limits checked. Semantic accuracy needs review.':'Schema, series, date and result limits checked.') :esc(r.answer)}<br>Gemini planning deadline · ${r.limits.model} s.</div>`:''}</div>`}
  </section>`;
}

export default function(component){
  const {parentElement,data,setTriggerValue}=component;
  const root=parentElement.querySelector('#workspace');
  const r=data.result;
  const s=root._state||(root._state={guide:true,mode:r.mode,question:r.question});
  const reset=()=>Object.assign(s,{tab:'answer',detail:'',guard:false,compare:false,range:12,branch:'07',lang:'SQL'});
  if(s.id!==data.id){
    reset();
    if(data.alternative)s.compare=true;
    Object.assign(s,{id:data.id,question:r.question,mode:r.mode,busy:false});
  }
  function show(){
    root.innerHTML=mast(data)+`<main>${command(data,s)}
    <div class="edited" ${s.question===r.question||s.busy?'hidden':''}>Showing the previous result. Run your edited question to update it.</div>
    ${r.fallback?`<div class="notice">${icon('info')} ${esc(r.fallback)} Using the known local plan.</div>`:''}
    ${s.busy?`<div role="status" class="running"><i></i><div><h3>${s.mode!=='replay'&&data.configured?'Requesting a plan from '+esc(r.model):'Checking the plan against the archive'}</h3><p>${s.mode!=='replay'&&data.configured?`Planning deadline · ${r.limits.model} s. `:''}Retrieval and synthesis follow validation.</p></div></div>`:
    `<div class="compact"><span>${routeBadge(r)} ${ms(r.totalMs)} · ${r.called?'Gemini':'Local'}</span>${btn('jump','Execution trace ↓','trace','link')}</div>
    <div class="panels">${canvas(r,s,data)}${inspector(r,s,data)}</div>`}</main>`;
    const input=root.querySelector('textarea');
    function fit(){input.style.height='auto';input.style.height=Math.min(126,input.scrollHeight)+'px'}
    fit();
    input.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();submit(input.value)}};
    const select=root.querySelector('select');
    if(select)select.onchange=()=>submit(`Trace CPI item ${select.value} through the basket for ${r.plan.end}.`);
    input.oninput=()=>{fit();s.question=input.value;
      root.querySelector('.edited').hidden=s.question===r.question;root.querySelectorAll('.pill').forEach(b=>{b.classList.remove('active');b.setAttribute('aria-pressed','false')})};
    root.querySelector('form').onsubmit=e=>{e.preventDefault();submit(input.value)};
    if(s.busy)root.querySelectorAll('button,textarea').forEach(x=>x.disabled=true);
    const graph=root.querySelector('.trend');
    if(graph){
      const line=graph.querySelector('#probe'),tip=graph.querySelector('.tooltip');
      graph.onpointermove=e=>{
        const {x,y,tip:label}=e.target.dataset;if(!label)return;
        line.setAttribute('x1',x);line.setAttribute('x2',x);line.setAttribute('visibility','visible');
        tip.textContent=label;tip.style.display='block';
        tip.style.left=Math.min(graph.clientWidth-70,Math.max(70,graph.clientWidth*x/650))+'px';
        tip.style.top=(y*graph.clientHeight/186-39)+'px';
      };
      graph.onpointerleave=()=>{line.setAttribute('visibility','hidden');tip.style.display='none'};
    }
  }
  function submit(q){
    if(s.busy||!q.trim())return;
    s.question=q.trim();s.busy=true;
    show();
    setTriggerValue('submit',{mode:s.mode,question:s.question,id:String(Date.now())});
  }
  function tools(which){
    const section=Array.from(document.querySelectorAll('details')).find(d=>d.querySelector('summary')?.innerText.includes(which==='settings'?'Gemini settings':'Data explorer & review tools'));
    if(section){
      if(!section.open)section.querySelector('summary').click();
      section.scrollIntoView({behavior:'smooth',block:'start'});
    }
  }
  root.onclick=e=>{
    const target=e.target.closest('button[data-act]');if(!target||s.busy)return;
    const a=target.dataset.act;
    if(a==='alternate'){
      if(s.question!==r.question){
        target.textContent='Run your edited question first';return;
      }
      s.busy=true;target.disabled=true;target.textContent='Planning…';
      setTriggerValue('submit',{compare:true,primary:data.id,id:String(Date.now())});
      return;
    }
    if(a==='settings'||a==='explore')return tools(a);
    if(a==='jump'){root.querySelector('.inspector').scrollIntoView({behavior:'smooth',block:'start'});return}
    if(a==='csv')return csv(r);
    if(a.startsWith('run-'))return submit(data.scenarios.find(x=>x[0]===a.slice(4))[2]);
    if(a==='reset'){s.mode='replay';return submit(data.scenarios[0][2])}
    if(a==='safe'||a==='tomato')return submit(data[a]);
    if(['replay','live','nl2sql'].includes(a))s.mode=a;
    if(a==='guide'||a==='compare'||a==='guard')s[a]=!s[a];
    if(a==='guard')s.compare=false;
    if(a==='6'||a==='12')s.range=Number(a);
    if(a==='07'||a==='04')s.branch=a;
    if(a.startsWith('step-'))s.detail=s.detail===a.slice(5)?'':a.slice(5);
    if(a.startsWith('lang-'))s.lang=a.slice(5);
    if(['answer','data','query','evidence','checks'].includes(a)){
      s.tab=s.tab===a&&a==='checks'?'answer':a;
      if(a==='query')s.lang=r.route==='graph'?'Graph':'SQL';
    }
    show();
    if(a==='evidence'){
      const heading=root.querySelector('[data-evidence-heading]');
      heading.focus({preventScroll:true});
      heading.scrollIntoView({block:'start'});
      return;
    }
    if(e.detail===0)root.querySelector(`button[data-act="${a}"]`)?.focus({preventScroll:true});
  };
  show();
}
