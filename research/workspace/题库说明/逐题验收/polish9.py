from pathlib import Path as P
import subprocess
base=P('../../ShuMaster')
for name in ['run30.py','scripts/grade30.py','scripts/report30.py']:
 p=base/name
 b=subprocess.check_output(['git','show','HEAD:'+name],cwd=base)
 if b.count(b'\r\n')>b.count(b'\n')*.8:p.write_bytes(p.read_text(encoding='utf-8').replace('\n','\r\n').encode())
p=base/'scripts/local_trials.py'
s=p.read_text(encoding='utf-8-sig').replace('import os\n','')
s=s.replace('    for rel, sha in expected.items():','''    if not Path(INDEX["python"]).is_file():
        raise RuntimeError("Local grading Python is unavailable")
    for rel, sha in expected.items():''')
s=s.replace('        expected.update(item["files"])','''        expected.update(INDEX["dependencies"][item["group"]])
        expected.update(item["files"])''')
s=s.replace('    if deliverables(work, key):','''    submitted = deliverables(work, key)
    if key == "court-form-filling" and submitted and digest(submitted[0]) == digest(
            PACK / key / "input/sc100-blank.pdf"):
        submitted = []
        result[3] = "未填写的原始表单"
    if key == "enterprise-information-search" and submitted:
        try:
            answers = json.loads(submitted[0].read_bytes())
        except (ValueError, UnicodeError):
            answers = None
        if not isinstance(answers, dict) or not any(answers.get(q) for q in ("q1", "q2", "q3")):
            submitted = []
            result[3] = "未提交有效答案"
    if submitted:''')
p.write_bytes((s.rstrip()+'\n').encode())
p=P('create9.py');s=p.read_text(encoding='utf-8-sig').replace("text=(d/'prompt.txt').read_text(encoding='utf8')","text='\\n'.join(line.rstrip()for line in (d/'prompt.txt').read_text(encoding='utf8').splitlines())")
s=s.replace("save(base/'method/local_trials.json',index)", """index['dependencies']={}
for g in ['sheet','media','linux']:
 rows=[r for r in index['tasks'].values()if r['group']==g]
 shared=set.intersection(*(set(r['files']) for r in rows))
 index['dependencies'][g]={k:rows[0]['files'][k] for k in sorted(shared) if k.startswith('../')}
 for r in rows:
  for k,v in index['dependencies'][g].items():assert r['files'].pop(k)==v
save(base/'method/local_trials.json',index)""")
p.write_text(s,encoding='utf8')
