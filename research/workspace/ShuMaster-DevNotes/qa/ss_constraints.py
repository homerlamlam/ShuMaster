"""Second development set, with separate inputs and new paired sessions."""
from ss_pilot import *
from ss_remaining import events,count
from skill_evidence import PluginFallback
RULES=[("433-47","verified",1,"off"),("453-49","full",3,"on")]
PILOT=BASE/"ShuMaster-DevNotes/output/ss-constraints-v2"
PLAN=OUT/"多约束预案.md"
def tasks():
    inputs={};manifest={}
    for f in sorted((OUT/"上游快照").glob("*.tar.gz")):
        for i,n,t,b,_ in cases(f):
            match=next((x for x in RULES if x[0]==i and x[1]==t["version"]),None)
            if not match:continue
            total=match[2]
            prompt=PREFIX
            if total>1:
                prompt=prompt.replace("input.xlsx as data","the three input workbooks input1.xlsx, input2.xlsx and input3.xlsx as separate data sets").replace("keep input.xlsx unchanged and save the completed workbook as result.xlsx here.","keep each input unchanged. Apply the same original request to each workbook separately, and save the three completed workbooks here as result1.xlsx, result2.xlsx and result3.xlsx in the corresponding order.")
            q=prompt+t["instruction"]
            suf=str(n)if total>1 else ""
            file="input"+suf+".xlsx"
            text,data=inputs.setdefault(i,(q,{}))
            assert q==text and file not in data
            data[file]=b
            info=manifest.setdefault(i,dict(prompt=sha(q.encode()),files={}))
            info["files"][file]=sha(b)
    assert all(len(inputs[i][1])==n for i,v,n,a in RULES)
    return inputs,manifest

def verify(wd,meta,q):
    assert sha(q.encode())==meta['prompt']
    assert {f.name:sha(f.read_bytes())for f in wd.iterdir()if f.is_file() and not f.is_symlink()}==meta['files']
    assert len(list(wd.iterdir()))==len(meta['files'])

def main():
    if sys.argv[1:]!=["--run-authorized-pilot"]:raise SystemExit("requires model permission")
    inp,meta=tasks()
    root=PILOT
    root.mkdir(exist_ok=False)
    os.environ["PATH"]=str(Path(sys.executable).parent)+os.pathsep+os.environ["PATH"]
    a.MODEL="gpt-6.3-astra";a.EFFORT="low"
    cfg=dict(provider="codex",requested_model=a.MODEL,effort=a.EFFORT,skill="")
    a.save(root/"protocol.json",dict(inputs=meta,order=RULES,plan=sha(PLAN.read_bytes()),model=a.MODEL,effort=a.EFFORT,limit=240,cutoff=220000))
    for i,(q,d)in inp.items():
        for arm in ['on','off']:
            wd=root/arm/('ss-'+i)
            wd.mkdir(parents=True)
            for name,b in d.items():(wd/name).write_bytes(b)
            verify(wd,meta[i],q)
    run30.probes(root,None,cfg,False)
    a.save(root/"config.json",cfg)
    threads={a.read(root/"evidence"/("probe"+arm+".json"))["thread"] for arm in ["on","off"]}
    flags=a.read(root/"flags.json")
    spent=0
    for i,v,n,first in RULES:
        if spent>=220000:break
        k="ss-"+i;q,d=inp[i]
        for arm in [first,"on" if first=="off" else "off"]:
            if arm=="on":a.confirm_plugins(root,flags["on"])
            wd=root/arm/k
            verify(wd,meta[i],q)
            a.save(root/"preflight"/arm/(k+".json"),dict(limit=240,prompt=q,prompt_hash=sha(q.encode()),count=cfg["counts"][arm]))
            try:
                a._attempt(root,k,arm,None)
                thread=run30.trial(root,None,cfg,arm,k)
            except PluginFallback:
                if arm!="on":raise
                thread=events(root/"trace"/arm/(k+".jsonl"))[0]["thread_id"]
                print("inventory drift, ineligible",k,flush=True)
            ev=events(root/"trace"/arm/(k+".jsonl"))
            assert thread not in threads and thread==ev[0]['thread_id']
            threads.add(thread)
            spent+=count(ev)
            assert all((wd/name).read_bytes()==b for name,b in d.items())
            print("accounted",i,arm,spent,flush=True)
    print("finished",len(threads)-2,"answers",spent,"tokens")
if __name__=="__main__":main()
