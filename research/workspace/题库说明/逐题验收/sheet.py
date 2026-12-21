from grab import *
sys.path[:0]=['pkg','../../ShuMaster-DevNotes/qa']
import verify_sheet_reference as v
if __name__=='__main__':
 sel={r[5][3:]:r[5] for r in R if r[5].startswith('SS:')}
 ver={r[0][3:]:r[6] for r in tab('../选题实证/表格912题复核.csv')}
 with open('sheet.jsonl','w')as f,cf.ProcessPoolExecutor(3) as pool:
  for p in v.SNAPSHOT.glob('*.tar.gz'):
   for d in pool.map(v.check,(a for a in v.cases(p)if str(a[0]).removeprefix('SS:') in sel and a[2]['version']==ver[str(a[0]).removeprefix('SS:')])):
    print(json.dumps(d),file=f,flush=True)
