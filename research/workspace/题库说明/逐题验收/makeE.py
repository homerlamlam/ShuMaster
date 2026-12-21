from pathlib import Path as P
s=P('batchC.py').read_text()
s=s[:s.index(' tr=')]+""" tr=['TB:log-summary-date-ranges']
 retry=[]
"""+s[s.index(' a=Archive()'):]
s=s.replace('addlibs(a);','addlibs(a);').replace("'realC'","'realE'").replace("P('realguest5.py').read_bytes()","P('realguest5.py').read_bytes().replace(b'timeout=110',b'timeout=450')")
P('batchE.py').write_text(s)
