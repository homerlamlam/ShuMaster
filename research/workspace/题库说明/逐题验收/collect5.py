from grab import *
from linux5 import Archive,boot
from sk4 import root as src
A=tab('1180题运行记录.csv')
if __name__=='__main__':
 utils=[src('SK')+s for s in tree['SK'][1]if s.endswith('_dependency_utils.py')]
 run(utils)
 a=Archive();tasks={}
 for r in A:
  k=r[4];source=k.split(':')[0]
  if source not in ('SB','TB','SK')or r[7]!='保留待适配':continue
  u=r[15];u=u.replace('test.sh','test_outputs.py')
  name='s'+str(len(tasks));tasks[name]=k
  a.add('work/'+name+'/test_'+name+'.py',path(u).read_bytes())
  if source=='SK':
   dep=u.rsplit('/',1)[0]+'/_dependency_utils.py'
   if dep in utils:a.add('work/'+name+'/_dependency_utils.py',path(dep).read_bytes())
 a.add('work/tasks.json',json.dumps(tasks).encode())
 a.add('work/start.py',P('guest5.py').read_bytes());boot(a,'collection',1100,900)
