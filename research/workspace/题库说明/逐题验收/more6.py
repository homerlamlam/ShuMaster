from sk4 import *
E=json.loads(P('extras.json').read_bytes())
more={}
for r in tab('748题逐题复验.csv'):
 k=r[4];s,i=k.split(':',1)
 if s not in ('SB','TB')or k=='TB:db-wal-recovery':continue
 pre=('tasks/'if s=='SB'else '')+i+'/environment/'
 gone=[root(s)+q for q in tree[s][1]if q.startswith(pre)and '/skills/'not in q and q not in {u.split('/',7)[-1]for u in E[k]}and not q.endswith('.pt')]
 if gone:more[k]=gone
if __name__=='__main__':
 run([u for urls in more.values()for u in urls])
 for k,urls in more.items():print(k,len(urls),[path(u).stat().st_size for u in urls if path(u).exists()][:3])
