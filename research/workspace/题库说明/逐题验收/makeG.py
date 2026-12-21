from pathlib import Path as P
s=P('batchC.py').read_text()
s=s[:s.index(' tr=')]+""" tr=['TB:cancel-async-tasks']
 retry=[]
"""+s[s.index(' a=Archive()'):]
s=s.replace("from linux5 import Archive,boot","from virtual5 import Archive,boot").replace("addlibs(a);","").replace("dot -c","true").replace("'realC',1800,1400","'realG',750,700")
P('virtual5.py').write_text(P('linux5.py').read_text(encoding='utf-8-sig').replace("'-cpu','max'","'-icount','shift=1,sleep=off','-cpu','max'"))
P('batchG.py').write_text(s)
