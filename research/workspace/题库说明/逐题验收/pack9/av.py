from pathlib import Path as P
import subprocess,sys,json,os,tempfile,shutil,math
root=P(__file__).resolve().parent
def score(k,work):
 d=root/k;g=d/'golden';src=d/'input'/'source.mp4';out=work/'output'
 if (g/'clean.wav').exists():
  args=['--enhanced',out/'enhanced.wav','--clean',g/'clean.wav','--window-json',g/'window.json']
  if (g/'clip_mask.npy').exists():args+=['--clip-mask',g/'clip_mask.npy']
 else:
  args=['--source-mp4',src,'--output-mp4',out/'output.mp4']
  if (g/'cuts.json').exists():args+=['--output-cuts',out/'cuts.json','--gt-cuts',g/'cuts.json']
  else:args+=['--original-mp4',g/'original.mp4','--gt-window-json',g/'gt_window.json']
 files=[p for p in args if isinstance(p,P) and p.is_relative_to(out)]
 if not all(p.is_file()and p.stat().st_size for p in files):return 0,'缺少交付'
 if all((d/'input'/('noisy.wav'if p.suffix=='.wav'else'source.mp4')).stat().st_size==p.stat().st_size and p.read_bytes()==(d/'input'/('noisy.wav'if p.suffix=='.wav'else'source.mp4')).read_bytes() for p in files if p.suffix!='.json'):return 0,'原样交付'
 with tempfile.TemporaryDirectory(dir=root)as tmp:
  res=P(tmp)/'reward.json'
  args+=['--reward-json',res,'--reward-txt',res.with_suffix('.txt')]
  cmd=[sys.executable,'-I','-B','-X','utf8','-c',"import sys,runpy;sys.path[:0]=['../audio9','../vision4'];sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')",d/'score.py',*args]
  r=subprocess.run(cmd,cwd=root,capture_output=True,timeout=440,creationflags=subprocess.CREATE_NO_WINDOW)
  if r.returncode or not res.is_file():raise RuntimeError((r.stdout+r.stderr).decode('utf8','replace')[-720:])
  detail=json.loads((P(tmp)/'details.json').read_bytes())
  v=json.loads(res.read_bytes())['reward']
  if not 0<=v<=1:raise ValueError(v)
  return v,str(detail)[:650]

