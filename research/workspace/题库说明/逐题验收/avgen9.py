from grab import *
import zipfile,subprocess,shutil,traceback
J=json.loads(P('第三方试卷清单.json').read_bytes());A={r[4]:r for r in tab('1342题项目状态.csv')};K=[r['id'] for r in J['专业预选'][18:]+J['媒体制作预选'][-1:]];D=json.loads(P('rows.json').read_bytes())

f=P('pack9');sys.path.insert(0,str(f));import av
q=P('audio9/pysepm/__init__.py');q.write_text(q.read_text().split('from .intelligibility')[0])
q=P('audio9/pysepm/qualityMeasures.py');q.write_text(q.read_text().replace('from numba import jit','').replace('@jit\n',''))
for k,filename,sha,names in map(json.loads,P('assets5.log').read_text().splitlines()):
 if k not in K or (len(sys.argv)>1 and not any(t in k for t in sys.argv[1:])):continue
 key=k[3:];d=f/key;out=d/'reference/output';out.mkdir(exist_ok=True,parents=True)
 assert hashlib.sha256(P(filename).read_bytes()).hexdigest()==sha
 z=zipfile.ZipFile(filename)
 for n in names:
  assert n.startswith(('input/','golden/')) and '..'not in n
  (d/n).parent.mkdir(exist_ok=True);(d/n).write_bytes(z.read(n))
 (d/'score.py').write_bytes(path(A[k][15]).read_bytes())
 g=d/'golden'
 try:
  if (g/'clean.wav').exists():shutil.copyfile(g/'clean.wav',out/'enhanced.wav')
  elif (g/'original.mp4').exists():shutil.copyfile(g/'original.mp4',out/'output.mp4')
  else:
   cuts=json.loads((g/'cuts.json').read_bytes())['cuts']
   (out/'cuts.json').write_text(json.dumps({'cuts':cuts}))
   sel='+'.join("between(t,%s,%s)"%(x['start_ms']/1000,x['end_ms']/1000)for x in cuts)
   subprocess.run(['ffmpeg','-loglevel','error','-nostdin','-y','-i',d/'input/source.mp4','-vf',f"select='not({sel})',setpts=N/FRAME_RATE/TB",'-af',f"aselect='not({sel})',asetpts=N/SR/TB",'-threads','3','-c:v','libx264','-preset','veryfast','-crf','17','-pix_fmt','yuv420p','-c:a','aac',out/'output.mp4'],check=True,timeout=260)
  print(key,av.score(key,out.parent.resolve()),flush=True)
 except Exception:traceback.print_exc()
