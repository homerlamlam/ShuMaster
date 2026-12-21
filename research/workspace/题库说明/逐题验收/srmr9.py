from grab import *
import io,zipfile
r=requests.get('https://codeload.github.com/jfsantos/SRMRpy/zip/refs/heads/master',timeout=22);r.raise_for_status()
z=zipfile.ZipFile(io.BytesIO(r.content))
for n in z.namelist():
 if n.endswith('.py') and '/srmrpy/'in n:
  b=z.read(n);print(n,[l[:90]for l in b.decode().splitlines()if l.startswith(('import','from','@'))])
  p=P('srmr9/srmrpy')/P(n).name;p.parent.mkdir(exist_ok=True,parents=True);p.write_bytes(b)
