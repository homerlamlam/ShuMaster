from test9 import *
import csv,hashlib
archive=P('第三方试卷清单.json')
pool=json.loads(archive.read_bytes())
lookup={r['id']:r for group in pool.values() for r in group}
neg={x[0]:x[1:]for file in ['neg9.log','fixneg9.log'] for l in P(file).read_text(encoding='utf8').splitlines()if l.startswith('NEG ') for x in [json.loads(l[4:])]}
keys=list(papers.LOCAL);rows={};pack={}
limits={'workspace-25':'模拟发送。核对收件人和截止日，不评价邮件文字质量。','workspace-18':'离线模拟终态，额外参会人会被拒绝。','workspace-12':'核验时间、描述、标题及参会人，不访问真实账户。','enron-1328':'按原 WTM 判分器并核验透视表对象，未在 Microsoft Excel 中打开。','court-form-filling':'空白原表直接计零，填写后按原 47 项检查。','dialogue-parser':'交付图需含节点。原判分器检查图和可视化，不对新脚本泛化能力作保证。','log-summary-date-ranges':'采用原测试中 15 行标准表作对照。参考脚本曾因时限只写出 9 行。','enterprise-information-search':'无有效答案计零，其他交付按原测试。'}
def label(s):
 return f"{s.get('check_hits',s['passed'])}/{s.get('check_count',s['tests'])} 项，得分 {s['score']}"
def save(name,items):
 with P(name+'.csv').open('w',encoding='utf-8-sig',newline='')as f:csv.writer(f).writerows(items)
for profile in keys:
 spec=papers.read(profile);title=spec['title'];pack[title]=[]
 for k,origin in zip(spec['chosen'],spec['origins'],strict=True):
  r=lookup[origin].copy()
  off,on=[app.a.read(P('check9')/k/arm/'score.json')for arm in ('off','on')]
  assert off['verifier']==on['verifier']==app.sha(base/'source'/k/'verifier/test_outputs.py'),k
  sample='历史交付复判'
  if k in kit.TASKS:
   sample='参考与反例'
   reason,val,hits,note=neg[k]
   reason=reason.replace('交错或损坏内容','文件内容无效')
   assert (off['score'],on['score'],val)==(0,1,0),k
   r['evidence']=f"空交付 0，参考交付 {label(on)}。异常对照「{reason}」整题得分 {val}。"
   if k.startswith('exp-'):
    r['evidence']='参考交付质量奖励 1，空交付 0。'+reason+'奖励为 0。'
    r['limit']='剪辑参考由原切点重建并核对画面与声音。'if 'cut-'in k or 'disfluency' in k else '以官方干净音频或原色视频作正例，原素材照交计零。'
   elif k.startswith(('sphinx','django')):
    r['limit']=on['note']+'。补丁仅针对应用源码，采用断网 Linux 和同提交补充测试。'
   else:r['limit']=limits.get(k,'断网 Linux 复判。路径和依赖按本机适配。')
  else:
   r['evidence']='复跑历史交付，关闭组 '+label(off)+'，开启组 '+label(on)+'。与存档结果一致。'
   r['limit']='核对了原有判分与输入准备，本轮没有产生新作答。'
  r.update(state='已接入',profile=profile,key=k)
  pack[title].append(r)
  if k not in rows:rows[k]=[[],origin,k,r['title'],r['code'],r['topic'],r['source'],r['why'],r['ability'],sample,r['evidence'],r['limit'],r['url'],on['verifier']]
  rows[k][0].append(title)
assert len(rows)==37 and len(neg)==19
save('四卷逐题验收',[['所在卷型','来源题号','运行编号','题目','专项','专项名称','来源','选题理由','能力','对照类型','复验结果','边界','原题','判分指纹']]+[['、'.join(r[0]),*r[1:]]for r in rows.values()])
P('四卷运行清单.json').write_text(json.dumps(pack,ensure_ascii=False,indent=2),encoding='utf8')
for title,q in pack.items():print(title,len(q),len(set(x['code']for x in q)),sum(x['key']in kit.TASKS for x in q))
s="""<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>薯大师 · 第三方试卷</title>
<style>*{box-sizing:border-box}body{margin:0;background:#f2f5f3;color:#173835;font:16px/1.65 system-ui,"Microsoft YaHei"}main{max-width:1060px;padding:24px;margin:auto}h1{font-size:clamp(26px,4vw,38px);margin:8px 0}header{color:#516c66}nav{display:flex;flex-wrap:wrap;gap:8px;margin:26px 0 14px}button{border:1px solid #c6d7ce;border-radius:8px;padding:9px 13px;background:white;color:#1a4640;cursor:pointer;font:inherit}button[aria-pressed=true]{background:#12604e;color:white}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(400px,100%),1fr));gap:15px}article{padding:20px;background:white;border-radius:14px;overflow-wrap:anywhere;border:1px solid #dce7e1}h2{font-size:20px;margin:10px 0}a,summary,b{color:#106652}summary{cursor:pointer}small{color:#55716a}em{float:right;background:#fff2d7;color:#82541b;border-radius:5px;padding:1px 7px;font-size:13px;font-style:normal}.ready{background:#e1f4eb;color:#146047}p{margin:10px 0}#status{padding:14px;background:#e1ece7;border-radius:8px;margin:0 0 18px}footer{margin:20px 0;color:#516c66}@media(max-width:520px){main{padding:14px}button{font-size:14px;padding:6px 10px}}</style>
<main><header>薯大师　 /　 第三方题库　 /　 四卷接入验收</header><h1>四套第三方试卷已接入</h1>
<header>37 道独立题目 · 18 道历史交付复判 · 19 道参考与异常对照。各卷重叠，本次没有模型作答。<a href="本地四卷复跑.md">查看复跑说明</a></header>
<nav></nav><div id=status></div><section></section><footer><a href="四卷逐题验收.csv">逐题表格</a>　<a href="四卷运行清单.json">试卷清单</a>　<a href="体检覆盖.html">组卷前的专项分布</a><p>查看本页不会调用模型。已接入的四套试卷可在新版本地体检页的「体检类型」中选择。旧页面需重新生成。正式计分前还需独立验证区分度、波动、耗时与成本。</p></footer></main>
<script>const papers=DATA;
function el(parent,tag,text){let x=document.createElement(tag);x.textContent=text||'';parent.append(x);return x}
const grid=document.querySelector('section'),nav=document.querySelector('nav')
function show(key){
 const rows=papers[key],n=rows.filter(r=>r.state==='已接入').length
 nav.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.key===key))
 document.querySelector('#status').textContent=key+' · '+rows.length+' 题 · '+new Set(rows.map(r=>r.code)).size+' 个专项。'+(n===rows.length?'已接入。开启和关闭各答一次，共 '+(2*n)+' 次正式作答，另有探针。':'其中 '+n+' 道已接入，其余仅供选题，整卷暂不可运行。')
 grid.replaceChildren()
 rows.forEach((r,i)=>{
 const a=el(grid,'article');let tag=el(a,'em',r.state);if(r.state==='已接入')tag.className='ready'
 el(a,'small',r.code+' · '+r.topic);el(a,'h2',String(i+1).padStart(2,'0')+'　'+r.title)
 for(const [label,value] of [['选题理由',r.why],['考查能力',r.ability]]){let p=el(a,'p');el(p,'b',label+'　');p.append(value)}
 const link=el(a,'a',r.source+' ↗');link.href=r.url;link.target='_blank';link.rel='noopener';el(a,'small','　'+r.id)
 const d=el(a,'details');el(d,'summary','查看复验结果与限制');el(d,'p','卷型 '+r.profile+'　运行编号 '+r.key);el(d,'p',r.evidence);el(d,'p',r.limit)
 })
}
for(const [key,rows]of Object.entries(papers)){let b=el(nav,'button',key+' '+rows.length);b.dataset.key=key;b.onclick=()=>show(key)}show('第三方专业试测')</script></html>"""
P('四卷验收.html').write_text(s.replace('DATA',json.dumps(pack,ensure_ascii=False).replace('<',r'\u003c')),encoding='utf8')
