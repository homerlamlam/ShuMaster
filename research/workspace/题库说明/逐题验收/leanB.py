from sk4 import *
from linux5 import Archive,boot
import tarfile
a=Archive()
for file in ['lean.tar.gz','math.olean.gz']:
 with tarfile.open('linux5/'+file,mode='r|*')as t:
  for e in t:
   if not e.isfile():continue
   n=e.name.partition('/')[2]
   if n=='bin/lean' or n.endswith('.olean'):a.add(('lean/'if file.startswith('lean')else'math/')+n,t.extractfile(e).read(),0o100755 if n=='bin/lean'else 0o100644)
print(len(a.entries),sum(len(x[0])for x in a.entries.values()),flush=True)
s=path(root('MF')+'lean/src/minif2f_import.lean').read_text()+'\nopen_locale big_operators\nopen_locale nat\nopen_locale real\nopen_locale rat\n'
for r in tab('1180题运行记录.csv'):
 if not r[4].startswith('MF:'):continue
 i=r[4][3:];b=next(x for x in path(r[15]).read_text().split('\ntheorem ')[1:]if x.split()[0]==i)
 b=b.split('\nend')[0]+'\nend'
 if i=='aime_1984_p1':s+='\nlemma sum_pairs'+path(r[15]).read_text().split('lemma sum_pairs')[1].split('theorem aime_1984_p1')[0]
 print(i,'sorry'in b,flush=True)
 s+='\ntheorem '+b+'\n#check '+i+'\n'
P('linux5/selectedB.lean').write_text(s)
a.add('work/check.lean',s.encode())
a.add('work/start.py',b"""import os,subprocess
os.environ['LEAN_PATH']='/lean/lib/lean/library:/math'
subprocess.run(['/lean/bin/lean','--version'])
print('CHECK',subprocess.run(['/lean/bin/lean','-j1','check.lean']).returncode)
""")
boot(a,'leanB',1600,3600)
