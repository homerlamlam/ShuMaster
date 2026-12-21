(()=>{
const forms={
 screen:['极速体检',3,'初步定位有差异的任务','9 分钟','106 万','9–30 分钟 · 88–426 万'],
 quick:['快速跑分',23,'选自 30 题专业卷，按本卷计分','1 小时 8 分','822 万','53–185 分钟 · 598–2,799 万'],
 pro:['专业测评',30,'原版 30 题综合对照','1 小时 40 分','1,172 万','77–310 分钟 · 809–5,201 万']}
const papers=__PAPERS__,previews=__PREVIEWS__,topic=$('topic')
const videoTier=id=>id.startsWith('video-')
const skillBox=$('skill')
for(const name of __SKILLS__)add(skillBox,'option',name).value=name
const videoText={'video-screen':'去静音、字幕返修和录屏脱敏','video-quick':'5 道实战题与 5 道技术题','video-pro':'增加分轨、裁切、遮挡与套底','video-all':'覆盖全部 35 道视频题'}
add(topic,'option','视频剪辑 · 4 档').value='video'
for(const [id,paper] of Object.entries(papers)){
 const n=paper.chosen.length
 if(id!=='all'&&!videoTier(id))add(topic,'option',paper.title+' · '+n+' 题').value=id
 forms[id]=[paper.title,n,paper.description||videoText[id]||(id==='all'?'覆盖全部 9 个专项':'仅测该类型的实际交付')]
}
const clients={agy:'Antigravity',codex:'Codex',gemini:'Gemini CLI',claude:'Claude Code'}
const buttons=[],live=location.protocol==='http:'&&location.hostname==='127.0.0.1'
let snapshot=null,request=null,posting=false,timer
let catalog=__MODELS__,available=[],synced={},failed=[],syncing=false
const familyBox=$('family'),modelBox=$('model'),levelBox=$('effort'),clientBox=$('client')
const levels={default:'客户端默认',none:'关闭',minimal:'最低',low:'低',medium:'中',high:'高',xhigh:'极高',max:'最高',ultra:'超高',persistent:'持续'}
function lock(active){
 for(const e of buttons)e.disabled=active||syncing||!selected().entry
 topic.disabled=skillBox.disabled=!!snapshot?.busy||posting
 for(const e of [familyBox,clientBox,modelBox,levelBox])e.disabled=(live&&(active||syncing))||(e!==familyBox&&!routes().length)
 $('syncModels').disabled=!live||!snapshot||snapshot.busy||posting||syncing
 $('stop').disabled=posting||!snapshot?.busy
 $('pastToggle').disabled=!snapshot
}
// A model can have multiple routes. Keep the exact CLI arguments on each one.
const families=new Map()
const familyOrder=__FAMILIES__
function normalize(value){
 return value.toLowerCase().replace(/[ _.-]+/g,'-')
}
function setup(list){
 available=list
 const previous=familyBox.value
 families.clear()
 familyBox.replaceChildren()
 if(!list.length){
  add(familyBox,'option','未检测到客户端').value=''
  showModels()
  return
 }
 const rank=k=>failed.includes(k)?2:synced[k]?0:1
 const agents=Object.keys(catalog).filter(k=>list.includes(k)).sort((a,b)=>rank(a)-rank(b))
 for(const agent of agents){
  for(const [key,entry] of Object.entries(catalog[agent])){
   if(key==='default')continue
   const family=entry.family||'其他'
   if(!families.has(family))families.set(family,new Map())
   const models=families.get(family)
   const id=key,label=normalize(entry.label)
   const model=models.get(id)||[...models.values()].find(m=>normalize(m.label)===label&&!id.includes('/')&&!m.id.includes('/')&&!m.routes.some(r=>r.agent===agent))
   const route={agent,entry}
   if(model)model.routes.push(route)
   else models.set(id,{id,label:entry.label,routes:[route]})
  }
 }
 for(const name of [...familyOrder,'其他']){
  if(families.has(name))add(familyBox,'option',name).value=name
 }
 const pending=add(familyBox,'optgroup')
 pending.label='待接入 · 当前客户端未提供'
 for(const name of familyOrder){
  if(!families.has(name))add(pending,'option',name+' · 待接入').value=name
 }
 if(families.has(previous)||familyOrder.includes(previous))familyBox.value=previous
 showModels(previous===familyBox.value)
}
function showModels(keep=false){
 const old=modelBox.value
 modelBox.replaceChildren()
 const models=families.get(familyBox.value)
 if(models){
  for(const [id,m] of models){
   const label=id.includes('/')&&id!==m.label?m.label+' · '+id:m.label
   add(modelBox,'option',label).value=id
  }
  if(keep&&models.has(old))modelBox.value=old
 }
 showClients(keep&&modelBox.value===old)
}
function routes(){
 return families.get(familyBox.value)?.get(modelBox.value)?.routes||[]
}
function showClients(keep=false){
 const old=clientBox.value
 clientBox.replaceChildren()
 add(clientBox,'option','自动匹配').value=''
 const compatible=new Set(routes().map(r=>r.agent))
 for(const agent of compatible)add(clientBox,'option',clients[agent]).value=agent
 if(keep&&compatible.has(old))clientBox.value=old
 showLevels(keep?levelBox.value:null)
}
function candidates(){
 return routes().filter(r=>!clientBox.value||r.agent===clientBox.value)
}
function selected(){
 return candidates().find(r=>Object.hasOwn(r.entry.options,levelBox.value))||{}
}
function showLevels(previous){
 levelBox.replaceChildren()
 const options=new Set(candidates().flatMap(r=>Object.keys(r.entry.options)))
 for(const level of new Set([...Object.keys(levels),...options])){
  if(!options.has(level))continue
  const label=level==='default'?levels.default:(levels[level]?levels[level]+' · '+level:level)
  add(levelBox,'option',label).value=level
 }
 if(options.has(previous))levelBox.value=previous
 else if(!options.has('default')&&options.has('medium'))levelBox.value='medium'
 showSource()
}
function showSource(){
 const {agent}=selected()
 if(!agent){
  modelBox.replaceChildren(new Option('等待客户端提供模型',''))
  levelBox.replaceChildren(new Option('暂无可选强度',''))
  clientBox.options[0].textContent='暂无匹配客户端'
  $('modelStatus').textContent=available.length
   ?familyBox.value+' 尚未接入。请在本机客户端配置该系列，再点「同步模型」。'
   :'仍可查看下方的 Skill 清单。要跑分，请确认已安装并登录 Codex、Claude Code、Gemini CLI 或 Antigravity 客户端，再点「同步模型」。'
  lock(!snapshot||snapshot.busy||posting||!available.length)
  return
 }
 lock(!snapshot||snapshot.busy||posting||!available.length)
 const source=agent==='claude'&&!['opus','sonnet','haiku'].includes(modelBox.value)?'Claude Code 本机配置 · 实际可用性由双探针核验':synced[agent]?'上次同步 '+new Date(synced[agent]*1000).toLocaleTimeString():'预置清单，实际可用性取决于账号'
 $('modelStatus').textContent=source+(failed.length?' · 部分清单同步失败，沿用原清单':'')
 clientBox.options[0].textContent=clientBox.value?'自动匹配':'自动匹配 · '+clients[agent]
}
async function syncModels(){
 if(!snapshot||snapshot.busy||syncing||posting||$('confirmRun').open)return
 syncing=true;lock(false);$('modelStatus').textContent='正在读取客户端模型清单…'
 try{
  const result=await api('models',{ticket:snapshot.ticket})
  catalog=result.catalog;synced=result.synced;failed=result.failed
  setup(result.clients)
 }catch(e){showLevels(levelBox.value);$('modelStatus').textContent+=' · 同步失败，请稍后重试'}
 finally{syncing=false;lock(!snapshot||snapshot.busy||posting||!available.length)}
}
familyBox.onchange=()=>showModels()
modelBox.onchange=()=>showClients()
clientBox.onchange=()=>showLevels(levelBox.value)
levelBox.onchange=showSource
$('syncModels').onclick=syncModels
for(const [id,[title,n,desc,minutes,tokens,range]] of Object.entries(forms)){
 const card=add($('choices'),'article','','panel')
 card.dataset.form=id
 const tier=['screen','quick','pro','all'].indexOf(id.replace('video-',''))
 if(tier>=0){
  const mark=add(card,'div','','tier')
  mark.setAttribute('aria-hidden','true')
  for(let i=0;i<4;i++)add(mark,'i','',i<=tier?'filled':'')
 }
 const top=add(card,'div','','between')
 add(top,'h3',videoTier(id)?title.split(' · ')[1]:title);add(top,'span',n+' 题 × 2 组','tag');add(card,'p',desc)
 const tasks=previews[id]||papers[id].labels.map(label=>({label}))
 if(tasks.length){
  let parent=card
  if(videoTier(id)||previews[id]||papers[id]?.reasons){
   parent=add(card,'details','','taskPreview')
   add(parent,'summary','查看 '+tasks.length+' 道题目')
  }else card.classList.add('special')
  const list=add(parent,'ol')
  tasks.forEach(({label,topic},i)=>{
   const field=papers[id]?.chosen[i].startsWith('field-')
   const item=add(list,'li',field?'实战 · '+label:label)
   if(topic)add(item,'small',' · '+topic)
   const trial=papers[id]
   if(trial?.reasons){
    add(item,'div','选题理由　'+trial.reasons[i])
    add(item,'div','考查能力　'+trial.abilities[i])
   }
  })
 }
 const metrics=add(card,'div','','metrics')
 for(const [label,v] of (minutes?[['串行参考',minutes],['Token 中位数',tokens]]:[['两组作答',2*n+' 次'],['耗时与用量','暂无实测']])){
  const el=add(metrics,'div');add(el,'small',label);add(el,'strong',v)
 }
 const btn=add(card,'button','选择'+(videoTier(id)?title.split(' · ')[1]:title),'primary');buttons.push(btn)
 btn.onclick=()=>{
  if(!snapshot||snapshot.busy||posting)return
  const {agent,entry}=selected()
  if(!entry||syncing||!available.includes(agent))return
  const [model,effort]=entry.options[levelBox.value]
  request={form:id,agent,model,effort,skill:skillBox.value,ticket:snapshot.ticket}
  $('confirmTitle').textContent=title+' · '+n+' 题'
  $('chosen').textContent=[modelBox.selectedOptions[0].textContent,levelBox.selectedOptions[0].textContent,clients[agent],request.skill?'指定 Skill · '+request.skill:'模型自主选择 Skill'].join(' / ')
  const cost=$('cost')
  cost.replaceChildren()
  add(cost,'strong','共 '+2*n+' 次正式作答 · 最多 5 路并发')
  add(cost,'div','Skill 开启和关闭各答 '+n+' 题。'+(id==='quick'?'选自 30 题专业卷，仅按这 23 题等权计分。':''))
  if(minutes){
   add(cost,'div','串行中位数　'+minutes+' · '+tokens+' Token','estimate')
   add(cost,'small','四轮 Astra 范围　'+range+' Token（含缓存）')
  }else add(cost,'div','暂无可靠的耗时和 Token 估计。','estimate')
  if(['pro','all','finance'].includes(id))add(cost,'div','含联网取数题。')
  if(['pro','all','energy'].includes(id))add(cost,'div','含长时间求解题，可能超时。')
  if(request.skill)add(cost,'div','开启组每题指定同一个 Skill。探针未找到唯一匹配时，正式作答前停止。')
  $('confirmRun').showModal()
 }
 if(range)add($('ranges'),'p',title+'　'+range+' Token')
}
function showTopic(){
 const all=topic.value==='all'
 for(const card of $('choices').children){
  const id=card.dataset.form
  card.hidden=all?(id in papers && id!=='all'):topic.value==='video'?!videoTier(id):id!==topic.value
 }
 $('costNote').hidden=!all
 $('topicNote').textContent=all?'':papers[topic.value]?.reasons?'SkillsBench 原题，每题开关各答一次。试测结果仅限本卷，尚未验证跨配置稳定性。':topic.value==='video'?'四档逐级嵌套，实战题按交付质量连续计分。每题开关各答一次，均为独立新作答。短卷尚未经过独立模型回测。':'专项卷只筛选题目，仍对比整套 Skill 的开启与关闭。'
}
topic.onchange=showTopic
if(['#video','#video-field'].includes(location.hash))topic.value='video'
showTopic()
if(topic.value==='video')$('races').scrollIntoView()
$('back').onclick=()=>$('confirmRun').close()
async function api(path,body){
 const res=await fetch('./'+path,body?{method:'POST',headers:{'Content-Type':'application/json','X-ShuMaster':'1'},body:JSON.stringify(body)}:{cache:'no-store'})
 const value=await res.json()
 if(!res.ok)throw Object.assign(Error(value.error||'请重新打开本机报告。'),{rejected:true})
 return value
}
let pastItems=[],pastSkipped=0
function displayHistory(){
 const term=$('pastQuery').value.trim().toLowerCase(),status=$('pastState').value
 const rows=pastItems.filter(r=>(!status||r.status===status)&&
  [r.job,r.source,r.date,r.title,r.skill,r.agent,r.model,r.effort].join(' ').toLowerCase().includes(term))
 $('pastCount').textContent='显示 '+rows.length+' / '+pastItems.length+' 条记录 · '+new Set(pastItems.map(r=>r.source)).size+' 个项目目录'+(pastSkipped?' · 未能读取 '+pastSkipped+' 项':'')
 const list=$('pastRows')
 list.replaceChildren()
 if(!rows.length)add(list,'p',pastItems.length?'没有匹配的记录。':'未找到本机跑分记录。')
 for(const r of rows){
  const article=add(list,'article'),info=add(article,'div'),scores=add(article,'div','','scores')
  add(info,'b',r.title+(r.count?' · '+r.count+' 题':'')+'　'+r.status+(r.different?' · 判分版本不同':''))
  add(info,'div',[clients[r.agent]||r.agent,r.model,r.effort,r.skill?'指定 '+r.skill:''].filter(Boolean).join(' · '))
  add(info,'small',r.date+' · '+r.job)
  add(info,'small',r.source)
  if(Number.isFinite(r.on)&&Number.isFinite(r.off)){
   const d=r.on-r.off
   add(scores,'strong','关闭 '+r.off.toFixed(2)+' → 开启 '+r.on.toFixed(2)+'　'+(d>0?'+':'')+d.toFixed(2))
   const usage=Number.isFinite(r.tokens)?r.tokens.toLocaleString()+' Token':'用量记录不全'
   add(scores,'small','开启组有读取或注入记录 '+r.evidence+'/'+r.count+' · '+usage)
  }
  for(const [file,label] of [['index.html','查看报告'],['pairs.csv','逐题 CSV'],['return.zip','回传包']]){
   if(!r.files.includes(file))continue
   const a=add(scores,'a',label)
   a.href='./'+r.id+'/'+file;a.target='_blank';a.rel='noopener'
   if(file!=='index.html')a.download=r.job+'-'+file
  }
 }
}
async function loadHistory(){
 if(!snapshot||$('pastRefresh').disabled)return
 $('pastRefresh').disabled=true
 $('pastCount').textContent='正在读取本机历史…'
 try{
  const result=await api('history',{ticket:snapshot.ticket})
  pastItems=result.items;pastSkipped=result.skipped;displayHistory()
 }catch(e){$('pastCount').textContent='读取失败，请刷新本机页面。'}
 finally{$('pastRefresh').disabled=false}
}
function toggleHistory(){
 const show=$('past').hidden
 $('past').hidden=!show
 $('pastToggle').setAttribute('aria-expanded',String(show))
 if(show){loadHistory();$('past').scrollIntoView({block:'start'})}
}
$('pastToggle').onclick=toggleHistory
$('pastClose').onclick=()=>{toggleHistory();$('pastToggle').focus()}
$('pastRefresh').onclick=loadHistory
$('pastQuery').oninput=displayHistory
$('pastState').onchange=displayHistory
function render(s){
 if($('confirmRun').open&&(s.busy||s.ticket!==request.ticket)){
  $('confirmRun').close()
  $('warn').textContent='本机任务已变化，请核对最新状态后重新选卷。'
 }
 if(s.busy){skillBox.value=s.skill||''}
 if(s.busy&&s.form!==snapshot?.form){topic.value=videoTier(s.form)?'video':s.form in papers?s.form:'all';showTopic()}
 const first=!snapshot,finished=snapshot?.busy&&!s.busy
 snapshot=s
 if(first&&location.hash==='#history'&&$('past').hidden)toggleHistory()
 if(finished&&!$('past').hidden)loadHistory()
 // A new tab's preset selectors may describe a different client than the active job.
 $('settings').hidden=$('modelInfo').hidden=!!s.busy
 if(!s.busy&&!clientBox.options.length){setup(s.clients);syncModels()}
 lock(s.busy||!available.length||posting)
 if(s.phase==='idle')return
 $('job').hidden=false
 $('phase').textContent=forms[s.form][0]+(s.skill?' · 指定 '+s.skill:' · 自主选择')+' · '+(s.stopping&&s.busy?'等待当前步骤结束':s.phase)
 $('stop').hidden=!s.busy||s.stopping
 $('bar').max=s.total;$('bar').value=s.done
 const secs=Math.max(0,Math.floor((s.end||Date.now()/1000)-s.start))
 $('requested').textContent='请求模型　'+s.model+' · '+clients[s.agent]+' · 推理强度 '+(levels[s.effort]||s.effort||'未记录')
 $('detail').textContent=s.done+' / '+s.total+' 次作答 · '+Math.floor(secs/60)+' 分 '+secs%60+' 秒 · 已完成题目 '+s.tokens.toLocaleString()+' Token'
 $('links').replaceChildren()
 if(s.success){
  add($('links'),'b',s.score.toFixed(2)+' 分　'+(s.delta>0?'+':'')+s.delta.toFixed(2))
  for(const [file,label] of [['index.html','查看报告'],['share.png','一图流'],['return.zip','下载回传包']]){
   const a=add($('links'),'a',label);a.href='./'+s.id+'/'+file;a.target='_blank';a.rel='noopener'
  }
 }else if(s.failed||s.stopped)add($('links'),'p','运行编号 '+s.id+' · 日志保存在本机 runs 目录')
}
function schedule(){clearTimeout(timer);timer=setTimeout(poll,snapshot?.busy?2000:25000)}
function disconnected(){
 $('confirmRun').close()
 snapshot=null
 lock(true)
 $('warn').textContent='暂时无法连接本机服务，正在重连。先前的任务可能仍在运行，请勿重复启动。若链接已过期，请重新打开薯大师查看跑分历史。'
}
async function poll(){
 if(posting)return
 const previous=snapshot
 try{
   const state=await api('state')
   // Ignore an older poll if a start/stop response has already replaced it.
   if(posting||previous!==snapshot)return
   if(!snapshot)$('warn').textContent=''
   render(state)
 }catch(e){
   if(posting||previous!==snapshot)return
   disconnected()
 }
 schedule()
}
async function post(action,body){
 if(posting||!snapshot)return
 clearTimeout(timer)
 posting=true;lock(true);$('warn').textContent=''
 try{
  render(await api(action,body))
 }catch(e){
  // A lost reply does not mean the command failed. Only retry the read.
  try{
   render(await api('state'))
   $('warn').textContent=e.rejected?e.message:'未收到操作回执，已重新读取本机状态。请核对当前任务。'
  }catch{disconnected()}
 }finally{
  posting=false;lock(!snapshot||snapshot.busy||!available.length);schedule()
 }
 if(action==='start'&&snapshot?.busy)$('job').scrollIntoView({block:'nearest'})
}
$('go').onclick=()=>{
 if(!$('confirmRun').open||!snapshot||snapshot.busy||request.ticket!==snapshot.ticket)return
 $('confirmRun').close()
 post('start',request)
}
$('stop').onclick=()=>{if(snapshot?.busy&&!snapshot.stopping)post('stop',{id:snapshot.id})}
lock(true)
if(live){
 poll()
 setInterval(()=>{if(!document.hidden)syncModels()},300000)
}else setup(Object.keys(catalog))
if(!live)$('warn').textContent='这是离线副本。请让 Agent 打开薯大师本机报告，即可在页面启动评测。'
})()
