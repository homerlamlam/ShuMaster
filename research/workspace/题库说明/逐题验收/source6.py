from grab import *
import shutil,tarfile
root=P("project6");root.mkdir(exist_ok=True)
rows=[json.loads(l)for l in P('sk5b.log').read_text().splitlines()]
def fetch6(t):
 h,url=t;f=root/(h+'.tar.gz');part=f.with_suffix('.part')
 try:
  assert re.fullmatch('[a-f0-9]{40}',h)and url.startswith('https://github.com/')
  if not f.exists():
   if shutil.disk_usage(root).free<10*1024**3:return [h,'space']
   with requests.get(url.replace('github.com','codeload.github.com')+'/tar.gz/'+h,stream=True,timeout=90)as r:
    r.raise_for_status()
    with part.open('wb')as w:
     for b in r.iter_content(524288):
      w.write(b)
      if w.tell()>480*1024**2:raise ValueError('size')
   with tarfile.open(part) as a:assert a.next().name.endswith(h)
   part.replace(f)
  with f.open('rb')as x:return [h,f.stat().st_size,hashlib.file_digest(x,'sha256').hexdigest()]
 except Exception as e:return [h,str(e)[:140]]
if __name__=='__main__':
 todo={r[2]:r[1]for r in sorted(rows,key=lambda r:r[3])if r[2]}
 with cf.ThreadPoolExecutor(6)as pool:
  for fut in cf.as_completed([pool.submit(fetch6,x)for x in todo.items()]):print(json.dumps(fut.result()),flush=True)
