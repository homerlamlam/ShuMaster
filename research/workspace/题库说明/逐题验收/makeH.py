from pathlib import Path as P
s=P('batchF.py').read_text()
s=s[:s.index(' tr=')]+""" tr=['SB:r2r-mpc-control','SB:drone-planning-control']
 retry=[]
"""+s[s.index(' a=Archive()'):]
s=s.replace("d in ('oracle','tests')","d in ('oracle','tests','app')").replace("'realF',3000","'realH',1800")
P('batchH.py').write_text(s)
