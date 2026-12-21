from grab import *
rev='cb2b02fff213ed6f65bebd64446baac64137dcda'
def get(args):
 n,u=args
 try:
  p=P('linux5')/n
  if not p.exists():
   with requests.get(u,stream=True,timeout=80)as r:
    print(n,r.status_code,flush=True);r.raise_for_status()
    with p.with_suffix('.part').open('wb')as f:
     for chunk in r.iter_content(524288):f.write(chunk)
   p.with_suffix('.part').replace(p)
  print(n,p.stat().st_size,hashlib.sha256(p.read_bytes()).hexdigest(),flush=True)
 except Exception as e:print(n,type(e).__name__)
with cf.ThreadPoolExecutor(3)as pool:list(pool.map(get,[('lean.tar.gz','https://github.com/leanprover-community/lean/releases/download/v3.42.1/lean-3.42.1-linux.tar.gz'),('math.olean.gz','https://oleanstorage.azureedge.net/mathlib/'+rev+'.tar.xz'),('mathlib.tar.gz','https://codeload.github.com/leanprover-community/mathlib/tar.gz/'+rev)]))
