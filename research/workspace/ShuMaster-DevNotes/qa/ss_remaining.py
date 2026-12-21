"""Continue only the three never-started pairs under the original frozen protocol."""
from ss_pilot import *
from skill_evidence import inspect_session, PluginFallback

def events(f):
    return [json.loads(s) for s in f.read_bytes().splitlines() if s.startswith(b"{")]

def count(ev):
    if ev[-1].get("type")!="turn.completed":raise RuntimeError("missing usage")
    return sum(t["usage"]["input_tokens"]+t["usage"]["output_tokens"] for t in ev if t.get("usage"))

def resume():
    if sys.argv[1:] != ["--remaining-only"]:raise SystemExit("Explicit model permission required")
    root=BASE/"ShuMaster-DevNotes/output/ss-probe-v1"
    cfg=a.read(root/"config.json")
    plan=a.read(root/"protocol.json")
    flags=a.read(root/"flags.json")
    a.MODEL=cfg["model"]
    a.EFFORT=cfg["effort"]
    assert a.MODEL==plan["model"] and a.EFFORT==plan["effort"]
    assert plan["plan"]==sha((OUT/"配对预案.md").read_bytes())
    assert plan["order"]==[list(t) for t in FIXED]
    inputs=plan["inputs"]
    selected=frozen()
    os.environ["PATH"]=str(Path(sys.executable).parent)+os.pathsep+os.environ["PATH"]
    probes=[run30.codex_context(a.read(root/"evidence"/("probe"+arm+".json"))) for arm in ["on","off"]]
    threads={t["thread"] for t in probes}
    assert len(threads)==2 and [t["count"] for t in probes]==[cfg["counts"]["on"],0]
    spent=0
    k="ss-178-22"
    for arm in ("off","on"):
        ev=events(root/"trace"/arm/(k+".jsonl"))
        spent+=count(ev)
        sid=ev[0]["thread_id"]
        assert sid not in threads
        threads.add(sid)
        if arm=="on":
            try:inspect_session(root,arm,ev)
            except PluginFallback:pass
            else:raise ValueError("Unexpected first-pair state")
        else:
            assert run30.trial(root,None,cfg,arm,k)==sid
    for i,first in FIXED[1:]:
        for arm in ("on","off"):
            k="ss-"+i
            for sub,ext in [("runs",".json"),("preflight",".json"),("trace",".jsonl"),("trace",".stderr"),("evidence",".json")]:
                assert not (root/sub/arm/(k+ext)).exists()
            validate(root/arm/k,*selected[i],inputs[i])
    for i,first in FIXED[1:]:
        if spent>=plan["cutoff"]: break
        k="ss-"+i
        q,b=selected[i]
        for arm in [first,"on" if first=="off" else "off"]:
            if arm=="on":
                a.confirm_plugins(root,flags["on"])
            wd=root/arm/k
            validate(wd,q,b,inputs[i])
            a.save(root/"preflight"/arm/(k+".json"),dict(limit=plan["limit"],prompt=q,prompt_hash=sha(q.encode()),count=cfg["counts"][arm]))
            try:
                a._attempt(root,k,arm,None)
                thread=run30.trial(root,None,cfg,arm,k)
            except PluginFallback:
                if arm!='on':raise
                thread=events(root/"trace"/arm/(k+".jsonl"))[0]["thread_id"]
                print("invalid on inventory",k,flush=True)
            ev=events(root/"trace"/arm/(k+".jsonl"))
            assert thread not in threads and thread==ev[0]["thread_id"]
            threads.add(thread)
            spent+=count(ev)
            if (wd/"input.xlsx").read_bytes()!=b:raise RuntimeError("Input touched")
            print("accounted",i,arm,spent,flush=True)
    print("finished",len(threads)-2,spent)

if __name__=="__main__":resume()
