from pathlib import Path as P
s=P('batchH.py').read_text().replace('from plus5 import','from deps6 import').replace("if not s.startswith(('usr/','lib/','bin/','etc/'))","if n in ('py3-pandas','py3-scipy','icu-data-full')or not s.startswith(('usr/','lib/','bin/','etc/'))")
s=s[:s.index(' tr=')]+""" tr=['TB:sqlite-db-truncate','TB:sparql-university','TB:polyglot-c-py','SB:court-form-filling','SB:enterprise-information-search','SB:threejs-to-obj','SB:threejs-structure-parser','SB:civ6-adjacency-optimizer']
 retry=[]
"""+s[s.index(' a=Archive()'):]
s=s.replace(" fs=E.get(k,[])[:]",""" fs=E.get(k,[])[:]
  if 'threejs' in k:
   version='0.175.0' if 'to-obj' in k else '0.170.0'
   with tarfile.open(root/('three'+version+'.tgz'))as z:
    for e in z:
     if not e.isfile():continue
     rel=e.name.partition('/')[2]
     if rel.startswith(('build/three.module','build/three.core','examples/jsm/exporters/OBJExporter','examples/jsm/utils/BufferGeometryUtils','package.json')):
      a.add('work/'+name+'/app/node_modules/three/'+rel,z.extractfile(e).read())
   if 'to-obj' in k:a.add('work/'+name+'/app/package.json',b'{"type":"module"}')""")
s=s.replace("b=b.replace(b'/root',b'/app')","b=b.replace(b'/root',b'/app')").replace("if tail=='test.py':","if tail=='gen_ground_truth.mjs':a.add('work/'+name+'/app/'+tail,b.replace(b'/root',b'/app'))\n    if tail=='test.py':")
s=s.replace("a.add('work/keys'","a.add('data',b'/app/data',0o120777);a.add('output',b'/app/output',0o120777)\n a.add('work/keys'").replace("P('realguest5.py').read_bytes()","P('projectguest6.py').read_bytes()").replace("'realH',1800,1400","'project6',3000,1600")
g=P('realguest5.py').read_text().replace("  check(n,k,'untouched')","""  P('/app/output').mkdir(exist_ok=True)
  if 'threejs' in k:command(k,['node','/app/gen_ground_truth.mjs'])
  check(n,k,'untouched')""")
P('projectguest6.py').write_text(g)
P('project6.py').write_text(s)
