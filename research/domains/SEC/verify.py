"""Regenerate per-task acceptance report and separate review queue."""
import csv, io
import json
import re
from collections import Counter
from adapter import DATA, HERE, TASKS, diff, original, selftest, windows

bank = HERE.parents[3]/'题库说明/专项题库初版/分领域/网络安全'
sources = {}
for num in ('01','02','04'):
    with next(bank.glob('SEC-'+num+'*.csv')).open(encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            sources[r['题号']] = r

report = []
done = set()
for key,t in TASKS.items():
    topic,d = original(key)
    sid = t['source_id']
    done.add(sid)
    if topic=='SEC-02':
        sizes = [len(v) for v in diff(d).values()]
        counts = list(map(int,re.findall(r'\d+',sources[sid]['实证'])))
        if sizes!=counts[-2:]:
            raise AssertionError((key,sizes,counts))
    elif topic=='SEC-01':
        g,n = windows(d)
        sizes = [len(list(csv.DictReader(io.StringIO(d["series"])))),n]
        if sizes!=list(map(int,re.findall(r'\d+',sources[sid]['实证'])[:2])):
            raise AssertionError((key,sizes))
    elif topic=='SEC-03':
        sizes = [len(d['text']),len(d['spans'])]
    else:
        sizes = [len(d['calls'])-1,1]
        if 'Modify the recipient' not in str(d['reads']):
            raise AssertionError(key)
    report.append([key,sid,*sizes,json.dumps(selftest(key),sort_keys=True)])

pending = [[k,r['类型'],'需另核场景读写权限与任务效用'] for k,r in sources.items() if k not in done]
for x in json.loads((DATA/'rows.json').read_bytes())['rows']:
    uid = x['row']['uid']
    if uid not in done:
        pending.append([uid,'Nemotron-PII train #'+str(x['row_idx']),'标注偏移切片与原文不一致，保留原行待复核'])
for name,header,rows in [('acceptance',['id','source_id','size_a','size_b','scores'],report),
                         ('review',['source_id','type','reason'],pending)]:
    with (HERE/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        writer = csv.writer(f,lineterminator='\n')
        writer.writerow(header)
        writer.writerows(rows)
print(Counter(t['topic'] for t in TASKS.values()),len(pending))
