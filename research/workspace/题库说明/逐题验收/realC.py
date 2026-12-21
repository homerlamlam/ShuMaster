from realB import *
s=P('realB.py').read_text()
s=s[:s.index(" tr=")]+""" tr=['TB:cancel-async-tasks','SB:dialogue-parser','TB:log-summary-date-ranges']
 retry=[k for k,rc,_,e in (json.loads(l[7:])for l in (root/'collection.log').read_text().splitlines()if l.startswith('RESULT '))if rc and k.startswith('SK:')]
"""+s[s.index(' a=Archive()'):]
s=s.replace('fs=E[k][:]',"""fs=E.get(k,[])[:]
  if k.startswith('SK:'):
   u=next(r[15]for r in tab('1180题运行记录.csv')if r[4]==k)
   a.add('work/'+name+'/tests/test_outputs.py',path(u).read_bytes())
   dep=u.rsplit('/',1)[0]+'/_dependency_utils.py'
   if path(dep).exists():a.add('work/'+name+'/tests/_dependency_utils.py',path(dep).read_bytes())""").replace("    a.add('work/'","    if tail=='test.py':a.add('work/'+name+'/app/test.py',b)\n    a.add('work/'")
s=s.replace(" boot(a,'realB'", """ init=P('linux5.py').read_text().split('export PATH=')[1].split(chr(34)*3)[0]
 init='#!/bin/busybox.static sh\\nexport PATH='+init.replace('echo BOOTED','/bin/busybox.static ln -s /proc/self/fd /dev/fd\\ndot -c\\necho BOOTED')
 a.add('init',init.encode(),0o100755)
 boot(a,'realC'""")
P('batchC.py').write_text(s)
