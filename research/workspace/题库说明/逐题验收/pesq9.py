from grab import *
import tarfile,io
u=requests.get('https://pypi.org/pypi/pesq/0.0.4/json',timeout=20).json()['urls'][0]
b=requests.get(u['url'],timeout=30).content
assert hashlib.sha256(b).hexdigest()==u['digests']['sha256']
for f in [tarfile.open(fileobj=io.BytesIO(b))]:
 for e in f:
  if e.isfile()and '/pesq/'in e.name:
   p=P('audio9/pesq')/P(e.name).name;p.parent.mkdir(exist_ok=True);p.write_bytes(f.extractfile(e).read())
 print(f.extractfile('pesq-0.0.4/setup.py').read().decode()[:1150])
print(list(P('audio9/pesq').glob('*')))
