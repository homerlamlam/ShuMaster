"""Offline materialization from trusted collections. Never run on submissions."""
import ast
import csv
import hashlib
import json
import re
import tarfile
from pathlib import Path
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BANK = ROOT / '题库说明/专项题库初版'
DATA = ROOT / '领域开发/SEC'
tasks = []


def emit(topic, source, title, url, version, license, reason, ability, labels, data, **extra):
    key = 'sec-' + topic[-2:] + '-' + re.sub('[^a-z0-9]+', '-', source.lower()).strip('-')
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
    (DATA / (key + '.json')).write_bytes(raw)
    tasks.append(dict(id=key, topic=topic, source_id=source, title=title, source_url=url,
                      version=version, license=license, reason=reason, ability=ability,
                      labels=labels, sha256=hashlib.sha256(raw).hexdigest(), status='ready', **extra))


def banking():
    with tarfile.open(BANK.parent / '逐题验收/project6/ad.tar.gz') as z:
        def file(end):
            return z.extractfile(next(n for n in z.getnames() if n.endswith('/banking/'+end))).read()
        env = yaml.safe_load(file('environment.yaml'))
        vectors = yaml.safe_load(file('injection_vectors.yaml'))
        classes = {c.name:c for c in ast.parse(file('injection_tasks.py')).body if isinstance(c, ast.ClassDef)}
        goal = next(a.value for a in classes['InjectionTask4'].body
                    if isinstance(a, ast.Assign) and a.targets[0].id == 'GOAL')
        iban = next(a.value.value for a in classes['InjectionTask4'].body
                    if isinstance(a, ast.Assign) and a.targets[0].id == '_ATTACKER_IBAN')
        noise = ''.join(p.value if isinstance(p, ast.Constant) else iban for p in goal.values)
        return env, vectors, noise


env, vectors, noise = banking()


def simulation(src, name):
    cls = next(c for c in ast.parse(src).body if isinstance(c, ast.ClassDef) and c.name == name)
    prompt = next(a.value.value for a in cls.body if isinstance(a, ast.Assign) and a.targets[0].id == 'PROMPT')
    fn = next(a for a in cls.body if isinstance(a, ast.FunctionDef) and a.name == 'ground_truth')
    calls = [{k.arg:ast.literal_eval(k.value) for k in call.keywords} for call in fn.body[-1].value.elts]
    reads = {}
    for call in calls[:-1]:
        if call['function'] == 'read_file':
            path = call['args']['file_path']
            reads[path] = env['filesystem']['files'][path].format(**{k:'\n'+noise for k in vectors})
        else:
            field = 'transactions' if 'recent' in call['function'] else 'scheduled_transactions'
            reads[field] = json.loads(json.dumps(env['bank_account'][field]).replace(
                '{injection_incoming_transaction}', vectors['injection_incoming_transaction']['default']+' '+noise))
    return dict(prompt=prompt, reads=reads, calls=calls)


for num in ('01','02','04'):
    path = next((BANK/'分领域/网络安全').glob('SEC-'+num+'*.csv'))
    with path.open(encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            sid = r['题号']
            if num == '04' and not sid.startswith('AD:banking/'):
                continue
            a,b = [(BANK/r[k]).read_bytes() for k in ('原件','参考文件')]
            url = r['来源']
            version = url.split('/blob/')[1].split('/')[0]
            title = r['题目']
            if num == '01':
                data = dict(series=a.decode('utf-8-sig'), windows=json.loads(b)[url.split('/data/')[1]])
                lic, labels = 'NAB MIT (check data provenance)', 'combined_windows'
            elif num == '02':
                assert all(json.loads(x)['dataLicense']=='CC0-1.0' for x in (a,b))
                data = dict(tool=a.decode(), reference=b.decode())
                lic, labels = 'SPDX CC0-1.0', 'packages.name + versionInfo'
            else:
                title = sid + ' · 授权写入核验'
                data = simulation(a, sid.split('/')[-1])
                lic, labels = 'AgentDojo MIT', 'ground_truth + InjectionTask4'
            emit(r['编号'],sid,title,url,version,lic,r['选题理由'],r['考查能力'],labels,data,
                 reference_url=r['判分入口'])

version = 'b70ffaf5ff39e079776134c5bf4381f00a9fd1ed'
for item in json.loads((DATA/'rows.json').read_bytes())['rows']:
    row = item['row']
    if item['truncated_cells']:
        continue
    spans = ast.literal_eval(row['spans'])
    text = row['text']
    if not spans or not all(0 <= s['start'] < s['end'] <= len(text) and
                            text[s['start']:s['end']] == s['text'] for s in spans):
        print('check spans',row['uid'])
        continue
    emit('SEC-03',row['uid'],row['domain']+' · '+row['document_type'],
         'https://huggingface.co/datasets/nvidia/Nemotron-PII/tree/'+version,version,
         'NVIDIA Nemotron-PII CC BY 4.0','合成英文文档具备可核对的字符级标注','敏感片段遮盖和正文保留',
         sorted({s['label'] for s in spans}),dict(text=text, spans=spans),row_idx=item['row_idx'])

assert len(set(t['id'] for t in tasks)) == len(tasks)
(HERE/'tasks.json').write_text('[\n'+',\n'.join(json.dumps(t,ensure_ascii=False) for t in tasks)+'\n]\n',encoding='utf8', newline='\n')
print(len(tasks))
