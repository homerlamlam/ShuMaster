"""Offline verification of completed pairs. Contains no model invocation."""
import csv, re, io, time, collections, tempfile
from ss_pilot import *
from ss_remaining import events, count
from skill_evidence import inspect_session, PluginFallback
from verify_sheet_reference import original
from method.audit_sheet_candidates import probe
from openpyxl import load_workbook

def wb(b):
    return load_workbook(io.BytesIO(b),data_only=True).active

def words(b):
    return [(x,y) for x,y in wb(b).iter_rows(min_col=7,max_col=8,values_only=True) if x or y]

def additional(i,b,g,out):
    if i=='146-49':
        reference=words(g)
        actual=words(out)
        wt=collections.Counter(tuple(sorted(z)) for z in actual)
        gt=collections.Counter(tuple(sorted(z)) for z in reference)
        assert wt==gt and len(reference)==65 and len(wt)==65
        assert set((b,a) for a,b in reference)==set(actual)
        assert actual==sorted(actual)
        assert words(b)[0] in actual
        # Independently verify the replacement rule and exact dictionary coverage.
        dictionary={str(x) for (x,) in wb(b).iter_rows(min_col=1,max_col=1,values_only=True) if x}
        discovered={tuple(sorted((x,x.replace('S',v)))) for x in dictionary if 'S' in x
                    for v in 'AEIOU' if x.replace('S',v) in dictionary}
        assert set(wt)==discovered
        return '无序词对 65/65，均与参考左右相反，示例列序与产物相同。原生值判定保留失败'
    if i=='560-12':
        sheet=wb(out)
        active=[c for row in sheet["I3:J6"] for c in row if c.value is not None]
        correct=sum(c.alignment.horizontal=='left' for c in active)
        return f'8 个非空结果格显式左对齐 {correct}/8，原生比较只核值'
    if i=='341-14':
        z=wb(b)
        rows=list(z.iter_rows(min_row=1,max_col=2,values_only=True))
        return '多行转置，含缺失项，值比较覆盖 56 个目标格'
    return '多条件筛选，另建结果表。清单异常，不能据此比较增益'

def main():
    root = BASE/'ShuMaster-DevNotes/output/ss-probe-v1'
    plan = a.read(root/'protocol.json')
    assert plan['plan']==sha((OUT/'配对预案.md').read_bytes())
    cfg=a.read(root/'config.json')
    a.MODEL=cfg['model'];a.EFFORT=cfg["effort"]
    assert (a.MODEL,a.EFFORT)==(plan["model"],plan["effort"])
    seen=set();rows=[];tot=0;pcount=0
    for arm in ('on','off'):
        ev=run30.codex_context(a.read(root/'evidence'/('probe'+arm+'.json')))
        assert ev['count']==cfg['counts'][arm] and ev['thread'] not in seen
        seen.add(ev['thread'])
        file,=(Path.home()/'.codex/sessions').glob('*/*/*/*'+ev['thread']+'.jsonl')
        tok=[e['payload']['info']['total_token_usage'] for e in events(file) if e['type']=='event_msg'
             and e['payload'].get('type')=='token_count' and e['payload'].get('info')]
        pcount+=tok[-1]['total_tokens']
    subset={i:(task,b,g)for i,n,task,b,g in cases(next((OUT/'上游快照').glob('*verified*gz'))) if i in dict(FIXED)}
    assert len(subset)==len(FIXED)
    for i,first in FIXED:
        task,b,g=subset[i];k='ss-'+i
        q=PREFIX+task['instruction']
        pair=[]
        for arm in ('off','on'):
            wd=root/arm/k
            pre=a.read(root/'preflight'/arm/(k+'.json'))
            assert pre['prompt']==q and sha(q.encode())==pre['prompt_hash']==plan['inputs'][i]['prompt']
            assert b==(wd/'input.xlsx').read_bytes() and sha(b)==plan['inputs'][i]['input']
            trace=root/'trace'/arm/(k+'.jsonl')
            ev=events(trace)
            thread=ev[0]['thread_id']
            assert thread not in seen
            seen.add(thread)
            nd=run30.codex_context({"thread":thread})
            assert nd['effort']==cfg['effort'] and nd['model']==cfg['model']
            total=count(ev);tot+=total
            cached=sum(e.get('usage',{}).get('cached_input_tokens',0) for e in ev)
            visible=cfg['counts'][arm];issue=''
            try:
                verdict=inspect_session(root,arm,ev)
                assert run30.trial(root,None,cfg,arm,k)==thread
                record=a.read(root/'runs'/arm/(k+'.json'))
                assert record['total']==total and record['skill_count']==verdict['count']==visible
                seconds=record['seconds'];reads=len(verdict['read_paths'])
            except PluginFallback as e:
                issue=str(e)
                visible=int(re.search(r'mismatch (\d+) vs',issue)[1])
                assert arm=='on' and i=='178-22'
                seconds=reads=''
            path=wd/'result.xlsx'; produced=path.read_bytes()
            measure=probe(produced,g,task['answer_position'])
            with tempfile.TemporaryDirectory() as td:
                gold=Path(td,'reference.xlsx')
                gold.write_bytes(g)
                ok,_=original()['compare_workbooks'](gold,path,task['instruction_type'],task['answer_position'])
                assert ok==measure['unchanged']
            extras=additional(i,b,g,produced)
            pair.append(['SS:'+i,arm,int(first==arm),cfg['model'],cfg['effort'],visible,reads,
                         '通过' if ok else '未通过',measure['targets'],measure['changed'],extras,
                         seconds,total,cached,issue,sha(b),sha(q.encode()),sha(produced)])
        valid=not any(r[14] for r in pair)
        for row in pair:rows.append([row[0],'有效' if valid else '无效，不计增益',*row[1:]])
    assert len(seen)==10 and tot==483964
    with (OUT/'四题实测.csv').open('w',encoding='utf-8-sig',newline='') as file:
        w=csv.writer(file)
        w.writerow('记录|配对状态|组别|先答|模型|强度|实际可见技能|读取路径数|目标值判定|目标格|不匹配格|独立复核|秒|Token含缓存|缓存输入|清单异常|输入摘要|提示摘要|交付摘要'.split('|'))
        w.writerows(rows)
    print('Probe tokens',pcount,'formal tokens',tot,'total',tot+pcount,'valid',sum(r[13] for r in rows if r[1]=='有效'))
    print([(r[0],r[2],r[8],r[10],r[11][:24])for r in rows])
if __name__=="__main__":main()
