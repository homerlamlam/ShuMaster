(()=>{
const forms={
 screen:['极速体检',3,'初步定位有差异的任务','9 分钟','106 万','9–30 分钟 · 88–426 万'],
 quick:['快速跑分',23,'估计全卷得分与变化','1 小时 8 分','822 万','53–185 分钟 · 598–2,799 万'],
 pro:['专业测评',30,'完整对照全部本地题目','1 小时 40 分','1,172 万','77–310 分钟 · 809–5,201 万']}
const clients={agy:'Antigravity',codex:'Codex',gemini:'Gemini CLI',claude:'Claude Code'}
const buttons=[],live=location.protocol==='http:'&&location.hostname==='127.0.0.1'
let snapshot=null,request=null,posting=false,timer
function lock(active){
 for(const e of [...buttons,$('client'),$('model'),$('effort')])e.disabled=active
}
function clientSettings(){
 const agent=$('client').value
 $('model').value=agent==='agy'?'gemini-4-neon-medium':''
 $('model').placeholder=agent==='agy'?'输入模型 ID':'客户端默认模型'
 $('effort').value='default'
 $('effort').hidden=agent==='agy'||agent==='gemini'
}
$('client').onchange=clientSettings
for(const [id,[title,n,desc,minutes,tokens,range]] of Object.entries(forms)){
 const card=add($('choices'),'article','','panel')
 const top=add(card,'div','','between')
 add(top,'h3',title);add(top,'span',n+' 题','tag');add(card,'p',desc)
 const metrics=add(card,'div','','metrics')
 for(const [label,v] of [['预计耗时',minutes],['预计 Token',tokens]]){
  const el=add(metrics,'div');add(el,'small',label);add(el,'strong',v)
 }
 const btn=add(card,'button','开始'+title,'primary');buttons.push(btn)
 btn.onclick=()=>{
  if(!snapshot||snapshot.busy||posting)return
  const agent=$('client').value,model=$('model').value.trim()||'default',effort=$('effort').value
  if(!/^[a-z0-9][a-z0-9_.-]{0,119}$/i.test(model)||(agent==='agy'&&model==='default')){
    $('warn').textContent='请输入客户端可用的模型 ID。';$('model').focus();return
  }
  request={form:id,agent,model,effort,ticket:snapshot.ticket}
  $('confirmTitle').textContent=title+' · '+n+' 题'
  $('chosen').textContent=[clients[agent],model==='default'?'默认模型':model,effort==='default'?'':effort].filter(Boolean).join(' / ')
  $('cost').textContent='双探针通过后自动开始 '+2*n+' 次作答。预计 '+minutes+'，约 '+tokens+' Token。'+(id==='pro'?'含联网取数与长时间求解任务，可能超时。':'')
  $('confirmRun').showModal()
 }
 add($('ranges'),'p',title+'　'+range+' Token')
}
$('back').onclick=()=>$('confirmRun').close()
async function api(path,body){
 const res=await fetch('./'+path,body?{method:'POST',headers:{'Content-Type':'application/json','X-ShuMaster':'1'},body:JSON.stringify(body)}:{cache:'no-store'})
 const value=await res.json()
 if(!res.ok)throw Error(value.error||'请重新打开本机报告。')
 return value
}
function render(s){
 snapshot=s
 if(!$('client').options.length){
  for(const k of s.clients)add($('client'),'option',clients[k]).value=k
  clientSettings()
 }
 lock(s.busy||!s.clients.length||posting)
 if(!s.clients.length)$('warn').textContent='未检测到可用的原生 CLI。请让当前 Agent 检查其终端客户端。'
 if(s.phase==='idle')return
 $('job').hidden=false
 $('phase').textContent=forms[s.form][0]+' · '+(s.stopping&&s.busy?'等待当前步骤结束':s.phase)
 $('stop').hidden=!s.busy||s.stopping
 $('bar').max=s.total;$('bar').value=s.done
 const secs=Math.max(0,Math.floor((s.end||Date.now()/1000)-s.start))
 $('detail').textContent=clients[s.agent]+' · '+s.done+' / '+s.total+' 次作答 · '+Math.floor(secs/60)+' 分 '+secs%60+' 秒 · 已完成题目 '+s.tokens.toLocaleString()+' Token'
 $('links').replaceChildren()
 if(s.success){
  add($('links'),'b',s.score.toFixed(2)+' 分　'+(s.delta>0?'+':'')+s.delta.toFixed(2))
  for(const [file,label] of [['index.html','查看报告'],['share.png','一图流'],['return.zip','下载回传包']]){
   const a=add($('links'),'a',label);a.href='./'+s.id+'/'+file;a.target='_blank';a.rel='noopener'
  }
 }else if(s.failed||s.stopped)add($('links'),'p','运行编号 '+s.id+' · 日志保存在本机 runs 目录')
}
function schedule(){clearTimeout(timer);timer=setTimeout(poll,snapshot?.busy?2000:25000)}
async function poll(){
 if(posting)return
 try{
   const state=await api('state')
   if(!posting){if(!snapshot)$('warn').textContent=''; render(state)}
 }catch(e){snapshot=null;lock(true);$('warn').textContent='本地服务已断开，请让 Agent 重新打开薯大师。'}
 schedule()
}
async function post(action,body){
 if(posting)return
 posting=true;lock(true);$('warn').textContent='';$('stop').disabled=true
 try{render(await api(action,body))}
 catch(e){$('warn').textContent=e.message}
 finally{posting=false;$('stop').disabled=false;lock(!snapshot||snapshot.busy||!snapshot.clients.length);schedule()}
}
$('go').onclick=()=>{$('confirmRun').close();post('start',request)}
$('stop').onclick=()=>post('stop',{id:snapshot.id})
lock(true)
if(live)poll()
else $('warn').textContent='这是离线副本。请让 Agent 打开薯大师本机报告，即可在页面启动评测。'
})()