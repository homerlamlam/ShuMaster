"""Acquire only public, pinned benchmark files. Never launch the upstream projects."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1
import subprocess
import requests

BASE=Path(__file__).resolve().parents[2]
ROOT=BASE/'题库说明/首轮筛选/复核/SB'
OUT=BASE/'题库说明/选题实证/上游快照/SkillsBench'
REV='55bfe693f2a19f6b2f29aca3f54fe98b9d994668'
def fetch(item):
    file,oid=item
    dest=OUT/file
    url='https://raw.githubusercontent.com/benchflow-ai/skillsbench/'+REV+'/tasks/'+file
    if dest.exists():raw=dest.read_bytes()
    else:
        res=requests.get(url,timeout=(10,90))
        res.raise_for_status()
        raw=res.content
    if sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=oid:
        raise ValueError(file+' unverified')
    if not dest.exists():
        dest.parent.mkdir(exist_ok=True,parents=True)
        dest.write_bytes(raw)
    print('verified',file,len(raw),flush=True)

if __name__=='__main__':
    paths=['sec-financial-report/environment/13f-2025-q2.zip','sec-financial-report/environment/13f-2025-q3.zip',
           'sec-financial-report/verifier/expected_output.json','seismic-phase-picking/verifier/labels.csv',
           'seismic-phase-picking/verifier/evaluate_picks.py','earthquake-plate-calculation/oracle/solution.py',
           'sec-financial-report/oracle/solve.sh','sec-financial-report/environment/skills/13f-analyzer/scripts/holding_analysis.py',
           'sec-financial-report/environment/skills/13f-analyzer/scripts/one_fund_analysis.py']
    pins={}
    for entry in subprocess.check_output(['git','--no-lazy-fetch','-C',str(ROOT),'ls-tree','-r',REV,'--',*['tasks/'+k for k in paths]]).decode().splitlines():
        meta,key=entry.split('\t');pins[key[6:]]=meta.split()[2]
    assert set(pins)==set(paths)
    with ThreadPoolExecutor(max_workers=3)as pool:list(pool.map(fetch,pins.items()))
