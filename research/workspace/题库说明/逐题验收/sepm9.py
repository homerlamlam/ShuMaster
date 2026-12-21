from grab import *
import zipfile,io
r=requests.get('https://codeload.github.com/schmiph2/pysepm/zip/refs/heads/master',timeout=25);r.raise_for_status()
z=zipfile.ZipFile(io.BytesIO(r.content))
for f in z.namelist():
 if f.endswith('.py') and '/pysepm/'in f:
  print(f,[x[:62]for x in z.read(f).decode().splitlines()if x.startswith(('import','from'))][:10]);p=P('audio9/pysepm')/P(f).name;p.parent.mkdir(exist_ok=True);p.write_bytes(z.read(f))
