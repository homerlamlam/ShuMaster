from grab import *
J=json.loads(P('第三方试卷清单.json').read_bytes());A={r[4]:r for r in tab('1342题项目状态.csv')};K=[r['id'] for r in J['专业预选'][18:]+J['媒体制作预选'][-1:]];D=json.loads(P('rows.json').read_bytes())

import gzip
def archive(n):
 b=gzip.open('linux5/'+n+'.gz').read()
 i=0
 while i<len(b) and b[i:i+6]==b'070701':
  h=[int(b[i+6+8*j:i+14+8*j],16) for j in range(13)]
  i+=110;key=b[i:i+h[11]-1].decode();i=(i+h[11]+3)&~3
  yield key,h[1],b[i:i+h[6]]
  i=(i+h[6]+3)&~3

for n in ['realB','realE','third6','project6','office7','pairB']:
 d={k:v for k,m,v in archive(n)if k.startswith('work/')and m>>12==8}
 if n in ['office7','pairB']:
  print(n,len(d),flush=True);continue
 for j,(k,_)in json.loads(d['work/keys']).items():
  if k not in K or ('court-'in k and n!='third6')or('log-summary'in k and n!='realE'):continue
  print(k,n,j,flush=True)
  for key,v in d.items():
   if not key.startswith('work/'+j+'/'):continue
   fn=key.split('/',2)[2]
   dest=P('pack9/src')/k.split(':')[1]/fn
   dest.parent.mkdir(exist_ok=True,parents=True);dest.write_bytes(v)
