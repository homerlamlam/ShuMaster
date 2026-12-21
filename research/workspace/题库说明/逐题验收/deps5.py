from plus5 import *
from sk4 import root as src,run
u=src('MF')+'lean/src/minif2f_import.lean';run([u])
for n in ['py3-numpy-tests','py3-gitpython','py3-gitdb','py3-smmap']:
 if n not in index:continue
 if not (root/file(n)).exists():get(base+('main' if n in main else 'community')+'/x86_64/'+file(n))
 verify(n)
 print(n)
