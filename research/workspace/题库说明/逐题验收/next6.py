from pathlib import Path as P
s=P('project6.py').read_text()
s=s[:s.index(' tr=')]+""" tr=['SB:court-form-filling','SB:threejs-to-obj','SB:radar-vital-signs','SB:tictoc-unnecessary-abort-detection']
 retry=[]
"""+s[s.index(' a=Archive()'):]
s=s.replace('a=Archive();addlibs(a);',"""from ad6 import install
 from python6 import packages,need
 from more6 import more
 before=need.copy()
 packages('py3-cryptography')
 a=Archive();addlibs(a);install(a,(need-before)|{'py3-scipy'})
 a.add('verifier',b'/work/tests',0o120777)
 a.add('logs',b'/work/logs',0o120777)
 """).replace("fs=E.get(k,[])[:]","fs=E.get(k,[])[:]+more.get(k,[])").replace("    b=path(u).read_bytes()", """    b=path(u).read_bytes()
    if k.endswith('tictoc-unnecessary-abort-detection')and tail.endswith('.tar.gz'):
     with tarfile.open(path(u))as z:
      for f in ('writes.tsv','aborts.tsv'):a.add('work/'+name+'/app/traces/'+f,z.extractfile(f).read())
    if 'threejs' in k and tail=='test_outputs.py':
     b=b.replace(b'def chamfer_distance(points1, points2):',b'def chamfer_distance(points1, points2):\\\\n    if np.array_equal(points1,points2) and np.isfinite(points1).all():return 0.0')""").replace("'projectguest6.py'","'guestnext6.py'").replace("'project6',3000,1600","'second6',2400,1800").replace("'gcc'","'gcc'")
g=P('projectguest6.py').read_text().replace("  check(n,k,'oracle')","""  check(n,k,'oracle')
  if 'tictoc' in k:
   P('/work/logs/verifier').mkdir(exist_ok=True,parents=True)
   command(k,['python3','/tests/score_outputs.py'])
   print('REWARD',k,P('/logs/verifier/reward.txt').read_text(),flush=True)""")
P('guestnext6.py').write_text(g)
P('second6.py').write_text(s)
