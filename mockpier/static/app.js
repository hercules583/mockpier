'use strict'
const $=id=>document.getElementById(id)
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const json=o=>JSON.stringify(o,null,2)
const val=id=>$(id).value.trim()
const num=id=>Number(val(id))
const icons={
  lab:'M9 3h6m-5 0v7L4 20q0 1 1 1h14q1 0 1-1l-6-10V3M8 14h8',
  home:'M3 4h18v16H3zM3 9h18M9 9v11',logs:'M5 6h14M5 12h14M5 18h9',
  data:'M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0M4 6v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0',
  code:'M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16',plus:'M12 5v14M5 12h14',
  copy:'M8 8h12v13H8zM4 17V3h12',check:'M4 12l5 5L20 6',
  package:'M12 3l9 5v9l-9 5-9-5V8zM3 8l9 5 9-5m-9 5v9M7 6l9 5',
  send:'M3 3l18 9-18 9 4-9zM7 12h14',pay:'M3 5h18v14H3zM3 10h18M7 15h3',
  ship:'M2 6h12v11H7m-4 0H2V6m12 4h4l4 4v3h-2m-4 0h-2M7 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0M20 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  sign:'M4 16L17 3l4 4L8 20l-5 1zM14 6l4 4M13 21h8',
  job:'M4 3h10l6 6v12H4zM14 3v6h6M8 13h7m-7 4h5',
  time:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2',
  right:'M4 12h16m-6-6 6 6-6 6',download:'M12 3v12m-5-5l5 5 5-5M4 16v5h16v-5',
  reload:'M20 6v5h-5M20 11A8 8 0 1 0 19 16',
  play:'M7 4l13 8-13 8z',stop:'M5 5l14 14m0-14L5 19',pulse:'M2 12h5l3-8 4 16 3-8h5',
  stack:'M3 7l9-4 9 4-9 4zM3 12l9 4 9-4M3 17l9 4 9-4'
}
const icon=k=>k?`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${Object.hasOwn(icons,k)?icons[k]:icons.stack}"/></svg>`:''
let zh=(localStorage.mpLang||navigator.language).startsWith('zh')
let room='demo',slug='pay',resource='',tab='home',selected='',doc,svc,spec,toastId,working=false
const t=(a,b)=>zh?a:b
const label=c=>zh&&c.zh?c.zh:c.name
const url=()=>'/api/'+room
const endpoint=()=>'/s/'+room+'/'+slug
const root=()=>location.origin+endpoint()
const stateful=()=>!!spec.create
const btn=(action,text,ico='',cls='',arg='')=>`<button type="button" data-action="${action}" data-arg="${esc(arg)}" class="${cls}">${icon(ico)}${esc(text)}</button>`
const link=(op,txt,cls='btn')=>`<a class="${cls}" download href="${url()}/${op}/${slug}">${icon('download')}${esc(txt)}</a>`
const pill=(s,c='')=>`<span class="pill ${c}">${esc(s)}</span>`
const field=(title,id,value='',type="text",attrs="")=>`<label>${title}<input id="${id}" type="${type}" value="${esc(value)}" ${attrs}></label>`
const block=obj=>`<pre>${esc(typeof obj==='string'?obj:json(obj))}</pre>`
const opt=(value,name,choice)=>`<option value="${esc(value)}" ${value===choice?'selected':''}>${esc(name)}</option>`
const opts=(values,choice)=>values.map(x=>opt(x,x,choice)).join('')
const select=(name,id,options)=>`<label>${name}<select id="${id}">${options}</select></label>`
const time=ts=>new Date(ts*1000).toLocaleTimeString('en-GB',{hour12:false})
const empty=text=>`<div class="empty">${icon('stack')}${text}</div>`
const note=(text,c='')=>`<div class="note ${c}">${esc(text)}</div>`
const idFor=()=> 'DEMO-'+Math.random().toString(36).slice(2,8).toUpperCase()
const names=()=>({home:t('联调工作台','Workspace'),lab:t('异常演练','Scenarios'),data:t('批量造数','Fixtures'),package:t('制作交付包','Partner kits'),logs:t('请求与回调','Activity'),code:t('接入指南','Connect')})
function statusName(state){
  const map={pending:slug==='pay'?'待支付':'待处理',paid:'已支付',failed:'失败',cancelled:'已取消',refunding:'退款中',refunded:'已退款',refund_failed:'退款失败',draft:'草稿',sent:'已发送',signed:'已签署',declined:'已拒绝',expired:'已过期',voided:'已作废',created:'已创建',in_transit:'运输中',delivered:'已签收',returned:'已退回',exception:'配送异常',queued:'排队中',running:'识别中',completed:'已完成',rejected:'已驳回',succeeded:'已成功',issued:'已开票',reversing:'红冲中',reversal_failed:'红冲失败',reversed:'已红冲'}
  return zh&&Object.hasOwn(map,state)?map[state]:state
}
function notify(text,bad=false){
  const el=$('toast');el.className=bad?'bad':'';el.textContent=text;el.hidden=false
  clearTimeout(toastId);toastId=setTimeout(()=>el.hidden=true,4500)
}
async function api(path,body){
  const r=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-MockPier':'local'},body:json(body)})
  const data=await r.json()
  if(!r.ok)throw Error(data.error||r.status)
  return data
}
const cmd=(op,data={})=>api(url()+'/'+op,{service:slug,...(resource?{resource}:{}),...data})
const parentRef=()=>doc.services[slug].spec.links?.[resource]
function sampleBody(){
  const body={...spec.sample},ref=parentRef()
  if(ref){
    const candidate=Object.values(doc.services[slug].items).reverse().find(x=>!ref.states?.length||ref.states.includes(x.state))
    if(candidate)body[ref.field]=candidate.id
  }
  return body
}
function resourceMenu(){
  const service=doc.services[slug],children=Object.keys(service.resources||{})
  if(!children.length||tab==='package')return ''
  const names=['',...children].map(key=>{
    const item=key?service.resources[key]:service
    return btn('resource',item.spec.create+' · '+Object.keys(item.items).length,'',key===resource?'light':'flat',key)
  }).join('')
  const ref=parentRef()
  return '<div class="card pad col"><div class="row">'+names+'</div>'+
    (ref?note(t('关联主记录字段 ','Parent ID field ')+ref.field+' · '+service.spec.create+' '+(ref.states||[]).join('/')):'')+'</div>'
}
async function call(method,path,body){
  if(!/^\/[a-zA-Z0-9_.~{}\/-]+$/.test(path)||path.split('/').includes('..'))throw Error(t('请使用相对路径','Use a relative route'))
  const res=await fetch(endpoint()+path,{method,headers:{'Content-Type':'application/json'},body:method==='GET'?undefined:JSON.stringify(body)})
  const data=await res.text()
  return {status:res.status,body:data?JSON.parse(data):null}
}
function dialog(title,html){
  $('modal').innerHTML=`<div class="head"><h2>${esc(title)}</h2>${btn('close','×','','flat')}</div><div class="col">${html}<div id="dialogError" hidden class="note bad"></div></div>`
  if(!$('modal').open)$('modal').showModal()
}
async function load(){
  doc=await api(url())
  if(!Object.hasOwn(doc.services,slug))slug=Object.hasOwn(doc.services,'pay')?'pay':Object.keys(doc.services)[0]
  if(!Object.hasOwn(doc.services[slug].resources||{},resource)||tab==='package')resource=''
  svc=resource?doc.services[slug].resources[resource]:doc.services[slug]
  spec=svc.spec
  if(!Object.hasOwn(svc.items,selected))selected=Object.keys(svc.items).at(-1)||''
}
async function refresh(){await load();paint()}
function paint(){
  const nav=names()
  document.documentElement.lang=zh?'zh-CN':'en'
  $('nav').innerHTML=Object.entries(nav).map(([id,name])=>btn('tab',name,id,id===tab?'on':'',id)).join('')
  $('services').innerHTML=`<div class="sideTitle">${t('模拟服务','Services')}<span>${Object.keys(doc.services).length}</span></div>`+
    Object.entries(doc.services).map(([id,s])=>`<button type="button" data-action="switch" data-arg="${esc(id)}" class="${id===slug?'on':''}"><span class="svcIcon">${icon(id)}</span>${esc(label(s.spec))}</button>`).join('')+btn('tab',t('添加服务','Add service'),'plus','','package')
  $('foot').innerHTML=`<div><i class="dot"></i>${t('仅本机运行','Local only')}</div>MockPier · ${doc.persistent?t('已持久化','Persistent'):t('临时运行','Temporary')}`
  $('bar').innerHTML=`<button id="menu" data-action="menu" aria-label="Menu">${icon('logs')}</button><b>${nav[tab]}</b><span class="crumb">/</span><span class="crumb">${esc(label(spec))}</span><div class="spacer"></div>${btn('clock','+'+doc.offset+'s','time','flat clock')}<div class="sep"></div>${btn('room',room,'stack','room')}${btn('lang',zh?'EN':'中文','','flat')}${btn('refresh','↻','','flat')}`
  const page=({home:homePage,lab:labPage,data:dataPage,package:kitPage,logs:logPage,code:codePage})[tab]
  $('page').innerHTML=`<div class="stack">${doc.external?note(t('本空间已对接外部本机接收端。HTTP 应答只代表投递结果，请在你的业务系统核对最终状态。','Local receiver connected. Verify business outcomes in your client.')):''}${resourceMenu()}${page()}</div>`
  document.title='MockPier · '+label(spec)
}
function heading(h,p,actions=''){
  return `<div class="title"><div><h1>${esc(h)}</h1><p>${esc(p)}</p></div><div class="actions">${actions}</div></div>`
}
const address=()=>`<div class="url"><small>Base URL</small><code>${esc(root())}</code>${btn('copy',t('复制','Copy'),'copy','flat small',root())}</div>`
function flow(a,b,mid){
  return `<div class="flow"><div class="side"><small>${t('服务商','Provider')}</small><strong>${esc(a)}</strong></div><div class="path"><b>${esc(mid)}</b><div class="rail"><i></i><i></i><i></i></div></div><div class="side"><small>${t('示例客户','Demo client')}</small><strong>${esc(b)}</strong></div></div>`
}
function timeline(limit=7){
  const types={state:t('状态变更','Transition'),request:'HTTP',delivered:t('通知已送达','Delivered'),ignored:t('忽略','Ignored'),sync:t('对账','Sync'),retry:t('将重试','Retry'),error:t('失败','Failure'),dropped:t('丢弃','Dropped'),seed:t('预置','Fixture'),create:t('新建','Created'),applied:t('客户已处理','Client applied'),replay:t('幂等返回','Replay'),fault:t('故障','Fault')}
  const keys={applied:'check',ignored:'copy',dropped:'stop',state:'right',error:'stop',request:'code',retry:'reload',delivered:'send'}
  const rows=svc.trail.slice(0,limit).map(e=>`<div class="event"><i class="${esc(e.type)}">${icon(keys[e.type]||'pulse')}</i><div><h3>${esc(types[e.type]||e.type)} ${e.type==='request'?esc(e.status):''}</h3><span>${esc(e.text)} ${esc(e.id)}</span></div><time>${time(e.time)}</time></div>`)
  return rows.length?`<div class="timeline">${rows.join('')}</div>`:empty(t('发送一次请求，这里会显示每一步。','Send a request to see what happened.'))
}
function metrics(){
  const m=svc.metrics
  const fields=[[t('接口请求','API calls'),m.requests,'code'],[t('回调投递','Deliveries'),m.sent,'send'],[doc.external?t('重试','Retries'):t('客户写入','Client writes'),doc.external?m.retry:m.applied,'check'],[t('等待执行','Scheduled'),svc.jobs.length,'time']]
  return `<div class="card metrics">${fields.map(([n,v,i])=>`<div class="metric"><div class="label">${n}${icon(i)}</div><strong>${v}</strong></div>`).join('')}</div>`
}
const controls=()=>`<div class="row">${field(t('延迟回调（秒）','Delay (seconds)'),'delay',0,'number','min="0" max="604800"')}${select(t('通知次数','Copies'),'copies',[0,1,2,3,5].map(n=>opt(n,n||t('丢弃通知','Drop'),1)).join(''))}</div>`
function recordPanel(){
  const ob=svc.items[selected],dest=spec.states[ob.state],seen=svc.client[selected]
  return `<div class="card pad col">
  <div class="between"><h2>${t('业务状态','Record control')}</h2>${pill('v'+ob.version,'gray')}</div>
  <div class="object"><div class="record"><span class="mono">${esc(spec.server_id||spec.key)}</span><select id="record" aria-label="Record">${opts(Object.keys(svc.items).reverse(),selected)}</select></div>
    <div class="line"></div>${doc.external?pill(ob.state):flow(statusName(ob.state),seen?statusName(seen.state):t('未收到','No update'),seen&&seen.version===ob.version?t('已同步','In sync'):t('未同步','Pending'))}
    <div class="between"><code>${esc(ob.state)}</code><small>${doc.external?'HTTP':t('客户写入 ','Client writes ')+(seen?.writes||0)}</small></div>
  </div>
  ${dest.length?`<h3>${t('将这条记录更新为','Move this record to')}</h3>${controls()}<div class="row">${dest.map((d,i)=>btn('move',statusName(d),'right',i===0?'primary':'',d)).join('')}</div>`:note(t('已到终态。可以重发历史通知，或新建一条记录。','Final state. Replay an event or create a new record.'))}
  <div class="row">${btn('clock',t('快进时间','Fast-forward'),'time','small')}${doc.external?'':btn('sync',t('示例客户查单同步','Sync demo client'),'reload','small')}</div>
  ${!resource&&ob.changes?.length?btn('case',t('提取并复跑回归用例','Extract & replay regression'),'code','light'):''}
  <details><summary>${t('查看请求体','Inspect input')}</summary>${block(ob.input)}</details></div>`
}
function homePage(){
  const title=heading(label(spec),t('用本地接口代替第三方，自己控制业务结果。','Call the local API. Decide what happens next.'),
    btn('check',t('自检','Self-test'),'check')+btn('send',t('发送请求','Send request'),'send','primary'))
  const first=stateful()&&spec.states[spec.initial][0]
  const welcome=!selected&&first&&!doc.external?`<div class="hero card"><div><span class="tiny">Interactive demo</span><h2>${t('同一条通知发三次，会处理几次？','Three deliveries. How many writes?')}</h2><p>${t('创建一条模拟记录，连续发送三次相同的回调。看示例客户如何识别重复通知，全程不调用真实服务。','Create a test record and send the same event three times. See how the included client handles duplicates, without a live provider.')}</p>${btn('demo',t('一键试跑','Run example'),'play','primary')}</div>${flow(statusName(first),t('写入 1 次','1 write'),t('回调 × 3','3 deliveries'))}</div>`:''
  return title+address()+(svc.fault?note(t('已启用故障注入，剩余 ','Fault armed, remaining ')+svc.fault.left):'')+(svc.rule?note(t('新记录将自动变为 ','New records will move to ')+svc.rule.state):'')+welcome+metrics()+
    `<div class="split"><div class="stack">${selected?recordPanel():''}${routesPanel()}</div><div class="stack"><div class="card pad"><div class="head"><h2>${t('实时记录','Event timeline')}</h2>${btn('tab',t('全部','See all'),'right','flat small','logs')}</div>${timeline()}</div>
    <div class="card pad col"><h2>${t('发给联调方','Share with a partner')}</h2><p>${t('导出独立运行包，包含当前服务、启动程序和 Postman 集合。运行数据留在本机。','Export this service, launchers and Postman requests. Runtime records stay here.')}</p>${btn('tab',t('查看交付包','Review kit'),'package','','package')}</div></div></div>`
}
function routes(){
  const body=sampleBody(),id=selected||(!spec.server_id&&body[spec.key])
  const rows=[]
  if(stateful()){
    rows.push(['POST',spec.create,spec.server_id?body:{...body,[spec.key]:idFor()}])
    if(id)rows.push(['GET',spec.read.replace('{id}',id),{}],...spec.actions.map(r=>[r.method,r.path.replace('{id}',id),{}]))
  }
  return rows.concat(spec.routes.map(r=>[r.method,r.path.replace(/\{[^}]+\}/g,'sample'),r.sample||{}]))
}
function routesPanel(){
  return `<div class="card pad"><div class="head"><h2>${t('可调用接口','Available routes')}</h2>${pill(slug,'gray')}</div><div class="col">${routes().map(([method,path],i)=>`<div class="row">${pill(method,method==='GET'?'blue':'')}<code>${esc(path)}</code><div class="spacer"></div>${btn('send',t('试发','Try'),'play','small',i)}</div>`).join('')}</div></div>`
}
function labPage(){
  const next=stateful()?spec.states[spec.initial]:[]
  const cases=[
    ['dup',t('重复通知','Duplicates'),t('一条事件发三次，检查写入次数。','Send one event three times.')],
    ['drop',t('丢失通知','Lost notification'),t('服务商已更新，但客户收不到消息。','Update the provider without notifying the client.')],
    ['late',t('延迟半小时','Delayed delivery'),t('先查状态，再快进 30 分钟。','Check status, then jump ahead 30 minutes.')]
  ]
  if(!doc.external)cases.push(['retry',t('接收端故障','Retry after 503'),t('首次接收返回 503，2 秒后重试。','The first delivery fails. Retry after 2s.')])
  if(slug==='pay'&&spec.states?.refunding?.includes('refunded'))cases.push(['stale',t('先退款后到支付通知','Out of order'),t('先完成退款，再快进释放迟到的支付通知。','Refund first, then release delayed payment events.')])
  const intro=heading(t('异常演练','Scenarios'),label(spec)+t(' · 每次演练创建一条模拟记录。',' · Each scenario creates a new test record.'),btn('clock',t('快进时间','Fast-forward'),'time'))
  return intro+(next.length?`<div class="grid3">${cases.map(([k,h,p])=>`<div class="card pad col"><h2>${h}</h2><p>${p}</p><div>${btn('demo',t('运行','Run'),'play','light',k)}</div></div>`).join('')}</div>`:'')+
  `<div class="two"><div class="card pad col"><h2>${t('让下几次请求失败或变慢','Inject an HTTP fault')}</h2>
   ${svc.fault?block(svc.fault):''}
   <div class="row">${select('HTTP','status',opts([503,429,500,504,403,0],503))}${select(t('匹配','Method'),'verb',opts(['*','GET','POST','PUT','PATCH','DELETE']))}</div>
   <div class="row">${field(t('次数','Count'),'count',1,'number','min="1" max="50"')}${field(t('延迟毫秒','Latency in ms'),'lag',0,'number','min="0" max="10000"')}</div>
   <small>${t('状态码选 0 可只增加延迟。请求会正常执行业务。','Use status 0 for latency only. The request will still execute.')}</small>
   <div class="row">${btn('fault',t('启用故障','Arm fault'),'pulse','primary')}${btn('clearFault',t('清除','Disarm'))}</div></div>
   ${next.length?`<div class="card pad col"><h2>${t('自动处理新请求','Automate new records')}</h2>${svc.rule?block(svc.rule):''}
   <div class="row">${select(t('切换到','Move to'),'state',opts(next))}${field(t('等待秒数','Wait in seconds'),'wait',1,'number','min="0"')}</div>${controls()}
   <small>${t('仅影响之后新建的记录，手工操作过的记录会跳过。','Only future records. Manually updated records skip the automatic change.')}</small>
   <div class="row">${btn('rule',t('启用自动处理','Set rule'),'check','primary')}${btn('clearRule',t('关闭','Disable'))}</div></div>`:''}</div>`
}
function dataPage(){
  if(!stateful())return note(t('请先定义创建和查询接口。','Define create and read routes first.'))
  const status=spec.states[spec.initial][0]||spec.initial
  const example=slug==='pay'?t('准备10笔已支付订单，3笔用优惠券，2笔用积分','10 paid, 3 coupons, 2 points'):`5 ${status}`
  const table=Object.values(svc.items).reverse().map(ob=>`<tr><td>${btn('select',ob.id,'','flat small',ob.id)}</td><td>${pill(ob.state)}</td><td>${esc(svc.client[ob.id]?.state||'—')}</td><td class="wrap"><code>${esc(JSON.stringify(ob.input))}</code></td></tr>`).join('')
  return heading(t('批量准备测试数据','Prepare fixtures'),t('只写入当前沙箱，默认不推送通知。每批最多 100 条。','Only in this sandbox. No notifications by default. Up to 100 records per batch.'))+
  `<div class="two"><div class="card pad col"><h2>${t('按状态生成','Seed by state')}</h2>
  <div class="row">${select(t('目标状态','State'),'seedState',opts(Object.keys(spec.states),status))}${field(t('数量','Quantity'),'qty',5,'number','min="1" max="100"')}</div>
  <label>${t('额外字段（JSON）','Override fields (JSON)')}<textarea id="extra">{}</textarea></label>
  ${btn('seed',t('生成记录','Create records'),'plus','primary')}</div>
  <div class="card pad col"><h2>${t('一句话分组','Batch instructions')}</h2>
  <p>${t('本地规则支持一个状态、总数和优惠券、积分分组。先预览再执行。','Offline grammar supports one state, quantity, coupons and points. Preview before creating.')}</p>
  <textarea aria-label="Instruction" id="instruction">${esc(example)}</textarea>${btn('parse',t('预览分组','Preview groups'),'data')}</div></div>
  <div class="card pad col"><h2>${t('现有记录','Records')} · ${Object.keys(svc.items).length}</h2>${table?`<div class="scroll"><table><tr><th>ID</th><th>${t('服务商','Provider')}</th><th>${t('示例客户','Client')}</th><th>JSON</th></tr>${table}</table></div>`:empty(t('还没有记录','No records yet'))}</div>`
}
function kitPage(){
  const draft={...spec,slug:slug+'-v2',name:spec.name+' v2'}
  if(draft.zh)draft.zh+=' v2'
  return heading(t('制作联调包','Build a partner kit'),t('把可运行的服务和请求样例一起发给接入方。','Send a runnable service alongside your API examples.'))+
  `<div class="card pad col"><div class="between"><h2>${esc(label(spec))} · ${esc(slug)}</h2>${pill(t('当前服务','Active service'))}</div>
  <p>${t('包含启动脚本、服务定义、Postman 集合和自测工具。仅导出已添加的服务，不包含运行数据。分享前检查定义中的样例、字段和模板。','Includes launchers, reviewed contract, Postman collection and smoke checks. No runtime records. Review all examples and templates before sharing.')}</p>
  <div class="actions">${btn('check',t('自检','Self-test'),'check')}${link('kit',t('下载独立运行包','Download runnable ZIP'),'btn primary')}${link('postman','Postman')}${link('spec',t('服务定义','Contract'))}</div></div>
  <div class="two"><div class="card pad col">
  <h2>${t('1 · 导入接口说明','1 · Import API description')}</h2>
  <p>${t('粘贴单组 POST 报文、OpenAPI 或接口清单。也可导入脱敏 HAR 或 Postman 文件，保留创建、按编号查询这两条记录及响应。','Paste a POST sample, OpenAPI or routes. For HAR or Postman, keep one redacted create and lookup with saved responses.')}</p>
  <div>${btn('samplePair',t('填入印刷工单样例','Try a print job sample'),'job','small')}</div>
  <input type="file" aria-label="Import" id="file" accept=".json,.har,.txt,.md">
  ${field(t('服务代号','Service slug'),'newSlug','invoices')}
  <textarea id="source" rows="5" aria-label="Source">POST /invoices\nGET /invoices/{id}</textarea>
  <label class="check"><input type="checkbox" id="bind" checked>${t('关联每组支持的创建和查询接口','Link supported create/read pairs')}</label>
  ${btn('import',t('生成草稿','Generate draft'),'right','primary')}<div id="warnings"></div>
  </div><div class="card pad col"><h2>${t('2 · 审核并添加服务','2 · Review and add')}</h2>
  <p>${t('默认显示当前服务的可编辑副本。确认 key、states 和 response，新代号不会覆盖原服务。','Start with a copy or import a draft. Verify key, states and response. Use a unique slug.')}</p>
  <textarea id="draft" spellcheck="false" aria-label="Contract">${esc(json(draft))}</textarea>
  ${btn('install',t('添加为新服务','Add as new service'),'plus','dark')}</div></div>`
}
function logPage(){
  const history=svc.events.map(e=>`<div class="entry"><div class="between"><code>${esc(e.type)} · ${esc(e.id)} · v${e.version}</code>${btn('resend',t('重发','Resend'),'reload','small',e.event_id)}</div><details><summary>${esc(e.event_id)}</summary>${block(e.body)}</details></div>`).join('')
  const queued=svc.jobs.map(j=>`<div class="between">${pill(j.kind,'amber')}<code>${esc(j.id||j.event.id)}</code><small>${time(j.due)}</small></div>`).join('')
  return heading(t('请求与回调','Activity'),t('保留最近 350 条活动和 100 条事件。日志按新到旧排列。','Last 350 activity entries and 100 events, newest first.'),link('report',t('导出记录','Export trace')))+metrics()+
    `<div class="two"><div class="stack"><div class="card pad col"><h2>${t('等待执行','Scheduled')}</h2>${queued||empty(t('队列为空','Queue empty'))}${btn('clock',t('快进时间','Fast-forward'),'time')}</div>
    <div class="card pad col"><h2>${t('活动记录','Timeline')}</h2>${timeline(350)}</div></div>
    <div class="card pad col"><h2>${t('原始通知','Events')}</h2>${history||empty(t('试着更改一笔订单的状态','Try changing a record state'))}</div></div>`
}
function codePage(){
  const [method,path,body]=routes()[0]
  const quote=s=>"'"+s.replaceAll("'","'\\''")+"'"
  const curl=`curl -X ${method} ${quote(root()+path)}`+(method==='GET'?'':` \\\n  -H 'Content-Type: application/json' \\\n  -d ${quote(JSON.stringify(body))}`)
  const example=`from mockpier.client import Client\n\nc = Client(${json(room)}, ${json(slug)}, port=${location.port})\n`+
    `print(c.base_url)\nprint(c.command("check"))`
  return heading(t('接入自己的测试程序','Connect a test client'),t('测试环境需要允许修改第三方服务地址。请使用虚构数据。','Your test client must allow a configurable service URL. Use synthetic data.'))+
    address()+`<div class="two"><div class="stack"><div class="card pad col"><h2>1 · HTTP</h2><p>${t('把测试客户端的服务根地址改为上方 Base URL。使用示例命令或导入 Postman 集合进行调试。','Use the base URL above in your client. Try this shell example or import the Postman collection.')}</p>${block(curl)}<div class="row">${btn('copy',t('复制命令','Copy cURL'),'copy','',curl)}${link('postman','Postman')}</div><small>${t('Postman 的 base 已指向当前空间和端口。','The Postman base variable uses this room and port.')}</small></div>
    <div class="card pad col"><h2>2 · Python / CI</h2>${block(example)}${block(`python -m mockpier check --room ${room} --service ${slug} --port ${location.port} --junit report.xml`)}</div></div>
    <div class="stack"><div class="card pad col"><h2>3 · Webhook</h2><p>${t('先在本机启动测试接收程序。设置一次性环境变量 MOCKPIER_TEST_SECRET，长度至少 16 个字符，再用下列命令启动沙箱。','Start a local receiver and set MOCKPIER_TEST_SECRET to 16+ disposable characters. Launch the sandbox with:')}</p>
    ${block(`python -m mockpier serve --port ${location.port} --sink-room ${room} --sink http://127.0.0.1:9000/hook`)}
    ${note(t('仅支持本机测试地址，使用 MockPier 自有 HMAC 协议。不能直接用于正式支付验签。','Loopback only. MockPier uses its own test HMAC format. No production signatures.'))}</div>
    <div class="card pad col"><h2>4 · MCP / stdio</h2><p>${t('在项目目录运行以下命令，生成接入当前服务的绝对路径配置。省略端口时，MCP 会创建独立的临时沙箱。','Generate a config for this server from the checkout. Omit the port for a private temporary sandbox.')}</p>
    ${block(`python -m mockpier mcp --print-config --room ${room} --service ${slug} --port ${location.port}`)}</div></div></div>`
}
let groups
function requestBox(index){
  const [method,path,body]=routes()[index]
  dialog(t('发送请求','Send request'),`<code>${esc(root())}</code><div class="row"><select id="method" aria-label="Method" class="auto">${opts(['POST','GET','PUT','DELETE','PATCH'],method)}</select><input aria-label="Path" id="path" value="${esc(path)}"></div>
  <label>JSON<textarea rows="7" id="body">${esc(json(body))}</textarea></label>
  <div class="row">${btn('execute',t('发送','Send'),'send','primary')}${btn('close',t('返回工作台','Done'))}</div><div id="answer"></div>`)
}
function createdId(input,output){
  const id=spec.server_id?spec.server_id.split('.').reduce((o,k)=>o?.[k],output):input[spec.key]
  if(!id)throw Error(t('创建响应中没有编号','Missing record ID'))
  return id
}
async function demo(mode){
  if(svc.rule||svc.fault||svc.reject)throw Error(t('先关闭自动处理和故障注入，或使用新空间。','Clear active rules and faults first or use a new room.'))
  const body=sampleBody(),target=spec.states[spec.initial][0]
  if(!spec.server_id)body[spec.key]=idFor()
  const res=await call('POST',spec.create,body)
  if(res.status>=300)throw Error(json(res))
  const id=createdId(body,res.body)
  selected=id
  if(mode==='retry')await cmd('reject',{count:1})
  const delay=['late','stale'].includes(mode)?1800:0
  const copies=mode==='dup'?3:mode==='drop'?0:1
  await cmd('transition',{id,state:target,delay,copies})
  if(mode==='stale'){
    await cmd('transition',{id,state:'refunding'})
    await cmd('transition',{id,state:'refunded'})
  }
  tab='home';await refresh()
  if(delay)notify(t('已安排 30 分钟后投递。点击快进时间观察结果。','Scheduled for +30 minutes. Use Fast-forward to release it.'))
  else if(mode==='dup'&&!doc.external)notify(t('重复通知演练完成。查看客户写入次数。','Done. Compare deliveries with client writes.'))
}
async function action(k,a){
  if(k==='menu')return $('sidebar').classList.toggle('open')
  $('sidebar').classList.remove('open')
  if(k==='case')return deriveCase()
  if(k==='saveCase')return downloadCase()
  if(k==='close')return $('modal').close()
  if(k==='copy'){await navigator.clipboard.writeText(a);return notify(t('已复制','Copied'))}
  if(k==='lang'){zh=!zh;localStorage.mpLang=zh?'zh':'en';return paint()}
  if(k==='tab'){tab=a;window.scrollTo(0,0);return refresh()}
  if(k==='resource'){resource=a;selected='';return refresh()}
  if(k==='switch'){resource='';slug=a;selected='';tab='home';window.scrollTo(0,0);return refresh()}
  if(k==='select'){selected=a;tab='home';return refresh()}
  if(k==='room')return dialog(t('隔离测试空间','Isolated rooms'),note(t('每个空间拥有自己的记录、时钟和故障。新空间从启动模板开始。','Each room has independent records, time and faults. New rooms start with the launch templates.'))+
    field(t('选择或输入新空间名','Choose or type a room name'),'roomName',room,'text','list="rooms"')+`<datalist id="rooms">${opts(doc.rooms)}</datalist>`+btn('choose',t('进入空间','Open room'),'right','primary'))
  if(k==='choose'){
    const name=val('roomName')
    if(!/^[a-zA-Z0-9][\w-]{0,63}$/.test(name))throw Error(t('请用英文、数字、下划线或短横线','Use letters, numbers, underscore or hyphen'))
    await api('/api/'+name);room=name;resource='';selected='';tab='home';$('modal').close()
  }
  if(k==='clock')return dialog(t('快进沙箱时间','Advance sandbox time'),
    note(t('仅推进本空间的定时任务，其他程序的时间不变。','Only this room’s scheduler changes. Your application clock is unaffected.'))+
    field(t('快进秒数','Seconds'),'seconds',1800,'number','min="1" max="2592000"')+btn('advance',t('立即快进','Advance now'),'time','primary'))
  if(k==='advance'){await cmd('advance',{seconds:num('seconds')});$('modal').close()}
  if(k==='send')return requestBox(Number(a||0))
  if(k==='execute'){
    const method=val('method'),path=val('path'),body=method==='GET'?{}:JSON.parse(val('body'))
    const result=await call(method,path,body)
    $('answer').innerHTML=pill('HTTP '+result.status,result.status>=400?'red':'')+block(result.body)
    if(result.status<300&&method==='POST'&&path===spec.create)selected=createdId(body,result.body)
    tab='home'
  }
  if(k==='demo')return demo(a||'dup')
  if(k==='move')await cmd('transition',{id:selected,state:a,delay:num('delay'),copies:num('copies')})
  if(k==='sync')await cmd('sync',{id:selected})
  if(k==='resend')await cmd('resend',{event:a})
  if(k==='fault')await cmd('fault',{status:num('status'),ms:num('lag'),count:num('count'),method:val('verb')})
  if(k==='rule')await cmd('rule',{state:val('state'),wait:num('wait'),delay:num('delay'),copies:num('copies')})
  if(k==='clearFault')await cmd('fault',{clear:true})
  if(k==='clearRule')await cmd('rule',{clear:true})
  if(k==='parse'){
    groups=(await cmd('parse',{text:val('instruction')})).groups
    return dialog(t('检查分组','Review groups'),block(groups)+btn('groupSeed',t('按分组生成','Create batches'),'check','primary'))
  }
  if(k==='seed'||k==='groupSeed'){
    const res=await cmd('seed',{groups:k==='seed'?[{state:val('seedState'),count:num('qty'),set:JSON.parse(val('extra'))}]:groups})
    $('modal').close();selected='';notify(t('已生成记录 ','Records created: ')+res.count)
  }
  if(k==='samplePair'){
    $('newSlug').value='press'
    $('source').value=json({
      request:{method:'POST',path:'/v1/print-jobs',body:{job_id:'PRINT-109',copies:8,color:false}},
      response:{status:202,body:{data:{job_id:'PRINT-109',copies:8,color:false,status:'queued'}}}
    })
    $('bind').checked=true
    $('warnings').textContent=''
    return
  }
  if(k==='import'){
    const source=val('source')
    if(source.startsWith('{')){
      const input=JSON.parse(source)
      if(input.slug&&!input.paths&&!input.flows&&!input.request){$('draft').value=json(input);$('warnings').textContent='';return}
    }
    const res=await cmd('import',{source,slug:val('newSlug'),bind:$('bind').checked})
    $('draft').value=json(res.spec)
    if(res.sample){
      const links=Object.entries(res.sample.bindings).map(([out,field])=>field+' → '+out)
      const summary=[...links,...res.sample.state_fields.map(v=>t('状态','State')+' → '+v)]
      if(res.sample.unmapped.length)summary.push(t('未匹配字段','Unmapped')+' · '+res.sample.unmapped.join(', '))
      if(res.spec.server_id)summary.unshift(t('从创建响应取号','ID from create')+' → '+res.spec.server_id)
      if(res.sample.headers_ignored)summary.push(t('已忽略请求头和响应头','Headers ignored'))
      if(res.spec.key==='mockpier_id')summary.push(t('有多个候选编号或未识别到编号，暂用 mockpier_id','Temporary key used · mockpier_id'))
      if(!links.length)summary.push(t('未找到原样返回的字段，请核对响应映射','No echoed fields found'))
      const review=t('已替换请求值。请确认唯一编号、查询路径、字段要求和状态。业务验收请用 design。','Request values replaced. Review ID, lookup path, required fields and states. Use design for acceptance.')
      $('warnings').innerHTML=note(review)+block([(res.spec.server_id||res.spec.key)+' · GET '+res.spec.read,...summary].join('\n'))
    }else{
      $('warnings').innerHTML=note(t('已生成草稿，请审核字段、状态、返回值和鉴权约定。','Draft created. ')+res.warnings.join(' · '))
    }
    return
  }
  if(k==='install'){
    const res=await cmd('install',{spec:JSON.parse(val('draft'))})
    slug=res.service;selected='';notify(t('添加成功。自检后可下载运行包。','Service added. Run a self-test before sharing.'));window.scrollTo(0,0)
  }
  if(k==='check'){
    const translations={'Create':'创建记录','Idempotent replay':'相同请求幂等重放','Read':'按编号查询','Arm one failure':'设置单次故障','Outage':'触发服务不可用','Recovery':'恢复服务','Delay and repeat':'延迟并重复通知','No early webhook':'未提前投递','Advance one hour':'快进一小时','Exactly one example client write':'示例客户只写入一次'}
    const res=await cmd('check')
    return dialog(t('独立空间自检','Isolated self-test'),note(t('仅验证模拟服务和示例客户。外部业务系统未验证。','Sandbox and sample client only. Your own application was not tested.'))+
      (res.static_routes?.length?note(t('以下接口只返回固定样例 · ','Static samples only · ')+res.static_routes.join(', ')):'')+
      res.checks.map(r=>`<div class="between">${pill(r.ok?'PASS':'FAIL',r.ok?'':'red')}<b>${esc(zh&&Object.hasOwn(translations,r.name)?translations[r.name]:r.name)}</b><small>${r.ms} ms</small></div>${r.message?note(r.message,'bad'):''}`).join('')+
      `<div class="row">${btn('close',t('完成','Done'),'check','primary')}${res.ok?link('kit',t('下载运行包','Download ZIP')):''}</div>`)
  }
  await refresh()
}
function fail(err){
  if($('modal').open){$('dialogError').textContent=err.message;$('dialogError').hidden=false}
  else notify(err.message,true)
}
document.addEventListener('click',async e=>{
  const el=e.target.closest('[data-action]')
  if(!el||working)return
  working=true;el.disabled=true
  if($('dialogError'))$('dialogError').hidden=true
  try{await action(el.dataset.action,el.dataset.arg)}
  catch(err){fail(err)}
  finally{working=false;el.disabled=false}
})
document.addEventListener('change',async e=>{
  if(e.target.id==='record'){selected=val('record');paint()}
  if(e.target.id==='file'&&e.target.files.length){
    const f=e.target.files[0]
    if(f.size>1300000)return notify(t('文件过大，请分开导入。','File too large. Split the document.'),true)
    $('source').value=await f.text()
  }
})
setInterval(async()=>{
  if(!svc||working||$('modal').open||!['home','logs'].includes(tab)||document.hidden||document.activeElement.matches('input,select,textarea')||document.querySelector('details[open]'))return
  const before=svc,oldResource=resource,oldRoom=room,oldTab=tab,oldSlug=slug
  try{
    const fresh=await api(url())
    if(working||$('modal').open||oldRoom!==room||oldTab!==tab||oldSlug!==slug||oldResource!==resource)return
    const newer=resource?fresh.services[slug]?.resources?.[resource]:fresh.services[slug]
    if(!newer||JSON.stringify(newer)!==JSON.stringify(before)){
      const delay=$('delay')?.value,copies=$('copies')?.value
      await refresh()
      if($('delay')&&delay!==undefined){$('delay').value=delay;$('copies').value=copies}
    }
  }catch(err){notify(t('本地服务连接中断，请检查终端。','Connection lost. Check the local server.'),true)}
},2400)
refresh().catch(err=>{$('page').innerHTML=note(err.message,'bad')})
let savedCase
async function deriveCase(){
  const response=await cmd('case',{id:selected})
  savedCase=response.case
  const info=response.result
  const outcome=info.ok?t(`通过 · 已在空白测试空间复跑 ${info.checks.length} 步`,`Passed · ${info.checks.length} steps in a fresh room`):info.checks.at(-1).message
  dialog(t('提取回归用例','Extract regression'),
    note(outcome,info.ok?'good':'bad')+
    `<p>${t('使用服务定义中的样例替换原订单。保留状态切换、通知延迟和次数，最后核对服务商和示例客户。手动重发、原始操作间隔、外部回调和客户数据库不在复现范围内。','Uses the contract sample instead of the original input. Replays transitions, delays and copies. Excludes manual resends, operator timing, external receivers and application data.')}</p>`+
    `<details><summary>${t('检查要共享的内容','Inspect before sharing')}</summary>${block(savedCase)}</details>`+
    block(`python -m mockpier check --case ${slug}-case.json --junit report.xml`)+
    btn('saveCase',t('下载回归用例','Download case'),'download','primary'))
}
function downloadCase(){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([json(savedCase)],{type:'application/json'}))
  a.download=savedCase.service+'-case.json'
  document.body.append(a);a.click();a.remove()
  setTimeout(()=>URL.revokeObjectURL(a.href),10000)
}
