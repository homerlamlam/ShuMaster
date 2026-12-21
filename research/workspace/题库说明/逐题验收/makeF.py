from pathlib import Path as P
import time
s=P('batchD.py').read_text()
s=s.replace(",'SB:reserves-at-risk-calc','TB:distribution-search'","").replace("for n in sorted(extras):","for n in sorted(extras|{'py3-numpy-tests'}):").replace("'realD',1800","'realF',3000").replace("P('realguest5.py').read_bytes()","P('realguest5.py').read_bytes().replace(b'timeout=110',b'timeout=400').replace(b'alarm(80)',b'alarm(350)').replace(b'660000000',b'950000000')")
P('batchF.py').write_text(s)
for i in range(70):
 if 'DONE-'in P('linux5/realE.log').read_text():break
 time.sleep(5)
