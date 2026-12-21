from pathlib import Path as P
s=P('batchC.py').read_text()
s=s[:s.index(' tr=')]+""" tr=['TB:raman-fitting','SB:adaptive-cruise-control','SB:r2r-mpc-control','SB:reserves-at-risk-calc','TB:distribution-search']
 retry=['SB:drone-planning-control','SB:dynamic-object-aware-egomotion']
"""+s[s.index(' a=Archive()'):]
s=s.replace("or '/tests/'in s","or ('/tests/'in s and 'numpy/_core/'not in s)").replace("    b=path(u).read_bytes()", """    b=path(u).read_bytes()
    if d=='app' and k=='TB:raman-fitting':tail=P(tail).name
    if d=='app' and k=='SB:reserves-at-risk-calc':tail='data/'+P(tail).name
    if d in ('oracle','tests')and k.startswith('SB:')and tail.endswith(('.py','.sh')):b=b.replace(b'/root',b'/app')""").replace("'realC'","'realD'")
P('batchD.py').write_text(s)
