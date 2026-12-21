from grab import *
import tarfile,io,base64
a=requests.get('https://registry.npmjs.org/@antonz%2fpython-wasi/latest',timeout=30).json()
print(a['version']);d=a['dist'];assert d['tarball'].startswith('https://registry.npmjs.org/')
b=requests.get(d['tarball'],timeout=100).content
assert 'sha512-'+base64.b64encode(hashlib.sha512(b).digest()).decode()==d['integrity']
z=tarfile.open(fileobj=io.BytesIO(b))
print(z.getnames()[:10])
P('python.wasm').write_bytes(z.extractfile('package/dist/python.wasm').read());P('wasmpin.json').write_text(json.dumps(d))
