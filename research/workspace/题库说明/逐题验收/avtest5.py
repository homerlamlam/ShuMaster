from grab import *
import tempfile,io,wave,zipfile
exec(P('misc4.py').read_text(encoding='utf-8-sig').split('def check(r):')[0])
def sample(z,n):
 b=z.read(n)
 if n.endswith('.wav'):
  with wave.open(io.BytesIO(b))as w:
   assert w.getsampwidth()==2
   return w.getframerate(),np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(float)/32768
 with tempfile.TemporaryDirectory(dir='.')as tmp:
  p=P(tmp)/'clip.mp4';p.write_bytes(b);v=cv2.VideoCapture(str(p),cv2.CAP_FFMPEG)
  try:
   count=0;x=None
   while True:
    ok,y=v.read()
    if not ok:break
    if x is None:x=y
    count+=1
   assert count
   return count,x
  finally:v.release()
def test(k,f,sha,names):
 z=zipfile.ZipFile(f)
 src=path(next(r[15]for r in tab('1180题运行记录.csv')if r[4]==k)).read_text()
 inp=next(n for n in names if n.startswith('input/')and n.endswith(('.wav','.mp4')))
 gold=next((n for n in names if n.startswith('golden/')and n.endswith(('.wav','.mp4'))),None)
 a,x=sample(z,inp)
 if gold:
  b,y=sample(z,gold)
  if inp.endswith('wav'):
   m=min(len(x),len(y));x=x[:m];y=y[:m]
   d=f'采样率 {a}/{b}，对齐样点 {m}'
   if 'def _si_sdr('in src:
    fn=compile_metric(src,'_si_sdr');d+=f'，SI-SDR 参考自比 {fn(y,y):.3f}，输入对照 {fn(x,y):.3f}'
  else:
   d=f'输入、参考解码 {a}/{b} 帧'
   if 'def _ssim_gray('in src and x.shape==y.shape:
    fn=compile_metric(src,'_ssim_gray');d+=f'，首帧 SSIM 自比 {fn(y,y):.4f}，输入对照 {fn(x,y):.4f}'
 else:
  cuts=json.loads(z.read('golden/cuts.json'));d=f'输入解码 {a} 帧，剪辑参考顶层 {len(cuts)} 项'
 return [k,d,sha]
for l in P('assets5.log').read_text().splitlines():
 v=json.loads(l)
 try:print(json.dumps(test(*v)),flush=True)
 except Exception as e:print(json.dumps([v[0],'ERR',str(e)[:60]]),flush=True)
