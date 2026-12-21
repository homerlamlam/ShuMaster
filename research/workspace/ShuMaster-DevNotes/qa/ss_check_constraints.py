"""Verify all generated outputs, including eligibility and usage. No new model session."""
from ss_constraints import *
from ss_reference_rules import check
from verify_sheet_reference import original
from skill_evidence import inspect_session
from method.audit_sheet_candidates import probe
from openpyxl import load_workbook
from io import BytesIO
from tempfile import TemporaryDirectory
import csv, re

def main():
    inp,meta=tasks()
    root=PILOT
    cfg=a.read(root/"config.json");plan=a.read(root/"protocol.json")
    assert meta==plan["inputs"] and sha(PLAN.read_bytes())==plan["plan"]
    a.MODEL=cfg["model"];a.EFFORT=cfg["effort"]
    assert (a.MODEL,a.EFFORT)==(plan['model'],plan['effort'])
    threads={p['thread'] for folder in ('evidence','evidence/on','evidence/off')
             for f in (root.parent/'ss-probe-v1'/folder).glob('*.json') for p in [a.read(f)]}
    for f in (root.parent/'ss-probe-v1/trace').glob('*/*.jsonl'):threads.add(events(f)[0]['thread_id'])
    assert len(threads)==10
    oldn=len(threads)
    cost=0;captured=0
    for arm in ('off','on'):
        pr=run30.codex_context(a.read(root/'evidence'/('probe'+arm+'.json')))
        assert pr["thread"] not in threads and pr["count"]==cfg['counts'][arm]
        threads.add(pr["thread"])
        file,=(Path.home()/'.codex/sessions').glob('*/*/*/*'+pr['thread']+'.jsonl')
        tok=[e['payload']['info']['total_token_usage'] for e in events(file) if e['type']=='event_msg'
             and e['payload'].get('type')=='token_count' and e['payload'].get('info')]
        cost+=tok[-1]['total_tokens'];captured+=tok[-1]['cached_input_tokens']
    refs={}
    for f in sorted((OUT/"上游快照").glob('*.tar.gz')):
        for i,n,t,b,g in cases(f):
            if any(row[0]==i and row[1]==t['version'] for row in RULES):refs[i,n]=t,b,g
    details=[];summary=[];spent=0
    for i,version,num,first in RULES:
        if spent>=plan['cutoff']:break
        k="ss-"+i
        pair=[]
        for arm in ('off','on'):
            wd=root/arm/k
            pre=a.read(root/'preflight'/arm/(k+'.json'))
            assert pre['prompt']==inp[i][0] and sha(pre['prompt'].encode())==pre['prompt_hash']==meta[i]['prompt']
            ev=events(root/'trace'/arm/(k+'.jsonl'));sid=ev[0]['thread_id']
            assert sid not in threads
            threads.add(sid)
            run30.codex_context(dict(thread=sid))
            total=count(ev);spent+=total
            cached=sum(e.get('usage',{}).get('cached_input_tokens',0) for e in ev)
            visible=cfg['counts'][arm];issue=''
            try:
                verdict=inspect_session(root,arm,ev)
                assert run30.trial(root,None,cfg,arm,k)==sid
                record=a.read(root/'runs'/arm/(k+'.json'))
                assert record['total']==total and record['skill_count']==verdict['count']==visible
                seconds=record['seconds'];reads=len(verdict['read_paths'])
            except PluginFallback as e:
                issue=str(e)
                visible=int(re.search(r'mismatch (\d+) vs',issue)[1])
                assert arm=='on'
                seconds=reads=''
            cells=diff=ok_n=equal_rows=all_rows=0
            hashes=[]
            for n in range(1,num+1):
                t,b,g=refs[i,str(n)]
                s=str(n)if num>1 else ""
                assert (wd/f"input{s}.xlsx").read_bytes()==b
                dest=wd/f"result{s}.xlsx"
                assert dest.is_file() and not dest.is_symlink()
                produced=dest.read_bytes()
                probe_row=probe(produced,g,t['answer_position'])
                with TemporaryDirectory() as td:
                    gold=Path(td,'ref.xlsx')
                    gold.write_bytes(g)
                    ok,_=original()['compare_workbooks'](gold,dest,t['instruction_type'],t['answer_position'])
                    assert ok==probe_row["unchanged"]
                cells+=probe_row['targets'];diff+=probe_row['changed'];ok_n+=ok
                x,y=check(i,*[load_workbook(BytesIO(z),data_only=True) for z in (b,produced)])
                if i=='453-49':
                    x=[(p,str(j),amount) for p,j,amount in x]
                    y=[(p,str(j),amount) for p,j,amount in y]
                hits=sum(a1==a2 for a1,a2 in zip(x,y));size=max(len(x),len(y))
                equal_rows+=hits;all_rows+=size
                details.append(['SS:'+i,version,n,arm,int(ok),probe_row['targets'],probe_row['changed'],hits,size,sha(b),sha(g),sha(produced)])
                hashes.append(sha(produced))
            extra=f'上游逐例通过 {ok_n}/{num}。独立复算匹配 {equal_rows}/{all_rows} 行'
            if i=='453-49':extra+='，批号按文本核内容'
            pair.append(['SS:'+i,arm,int(first==arm),cfg['model'],cfg['effort'],visible,reads,
                '通过'if ok_n==num else '未通过',cells,diff,extra,seconds,total,cached,issue,
                ' / '.join(meta[i]['files'].values()),sha(inp[i][0].encode()),' / '.join(hashes)])
        valid=not any(t[14]for t in pair)
        for t in pair:summary.append([t[0],'有效' if valid else '无效，不计增益',*t[1:]])
    first=list(csv.reader((OUT/'四题实测.csv').open(encoding='utf-8-sig')))
    with (OUT/'两批实测.csv').open('w',encoding='utf-8-sig',newline='')as f:
        w=csv.writer(f);w.writerows(first);w.writerows(summary)
    with (OUT/'多约束逐例.csv').open('w',encoding='utf-8-sig',newline='')as f:
        w=csv.writer(f);w.writerow('编号|版本|用例|组别|原生通过|目标格|不符格|独立匹配行|业务行数|原始输入摘要|参考摘要|交付摘要'.split('|'));w.writerows(details)
    assert len(threads)-oldn==2+len(summary)
    print('probes',cost,'cached',captured,'answers',spent,'total',cost+spent,'grand total',521595+cost+spent)
    print([(r[0],r[1],r[2],r[6:15])for r in summary])

if __name__=='__main__':main()
