"""Inspect WordEval packages and joins only, without invoking a document application."""
from selection_evidence import *
import zipfile, io
from xml.etree import ElementTree as ET
from functools import lru_cache

SHA='97fbcdad451e1d263810aa671640f7fa682a83e9'
prefix='WordEval-'+SHA+'/'
def digest(b):return hashlib.sha256(b).hexdigest()
def summarize(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as inner:
        names=inner.namelist()
        if len(names)!=len(set(names)) or inner.testzip():raise ValueError("invalid DOCX archive")
        assert {'[Content_Types].xml','word/document.xml','_rels/.rels'}.issubset(names)
        parts={};nlinks=0
        for name in names:
            if name.endswith('/'):continue
            b=inner.read(name)
            if name.endswith(('.xml','.rels')):
                root=ET.fromstring(b)
                if name.endswith('.rels'):
                    nlinks+=sum(obj.get("TargetMode")=="External" for obj in root)
            if name.startswith('word/') or name=='[Content_Types].xml':
                parts[name]=digest(b)
        return parts,nlinks,digest(raw)

def main():
    raw=(S/('WordEval-'+SHA+'.zip')).read_bytes()
    assert digest(raw)=='55e5d9d709db8fd7317519cd199e2884bb490d1c18d6548d5d71f2b360ca54b3'
    with zipfile.ZipFile(io.BytesIO(raw))as z:
        items=[];byid={};files=set();aliases=collections.defaultdict(set)
        def readsource(p):return z.read(prefix+p)
        @lru_cache(None)
        def extract(name):
            files.add(name)
            return summarize(readsource(name))
        for tr in ['atomic','compositional']:
            root='wordeval/'+tr+'/'
            def table(p):return [json.loads(x) for x in readsource(root+p).splitlines() if x]
            tasks=table('cases.jsonl')
            truth=table('oracle.jsonl')
            rules={t['case_id']:t for t in truth}
            assert len(tasks)==len(rules)==len(truth)
            for task in tasks:
                ident=task['case_id'];u='WE:'+ident
                r=ALL[u];ref=rules[ident]
                assert u not in byid and all(ref[k]==task[k]for k in ('input_document','instruction','case_id'))
                byid[u]=True
                spec=ref['evaluation_spec']['verification']
                main_method=spec.get('primary',{}).get('method','')
                ops=ref.get('composition',{}).get('atomic_intents',[])
                if tr=='compositional':
                    assert len(ops)==ref['composition']['operation_count'] and len(ops)>=2
                x,linkx,sx=extract(root+task['input_document'])
                y,linky,sy=extract(root+ref['reference_document'])
                diffs=[k for k in x.keys()|y.keys()if x.get(k)!=y.get(k)]
                aliases[sx,sy].add(ident)
                tag='组合待原生验证' if ops else '单项待原生验证'
                if not diffs or not main_method:tag='复核验收定义'
                if linkx or linky:tag='先查外部关系'
                facts=f'输入与参考件可读，有 {len(diffs)} 个 Word 部件或类型声明的原始内容不同'
                if ops:facts+=f'，上游记录 {len(ops)} 个编辑动作'
                if not main_method:facts+='，未确认主判分方法'
                if linkx or linky:facts+='，存在对外关系，未访问'
                facts+='。还要用原生 Word 复判，不能按文件差异推断通过'
                items.append([u,r[2],tag,r[14]+'。'+facts,short(task['instruction']),tr,ref['behavior'],len(ops) or 1,
                              main_method,len(diffs),int('word/document.xml' in diffs),linkx,linky,sx,sy,r[40],r[25],r[28]])
        assert len(items)==642 and len(files)==792
        counts=C(x[13]for x in items)
        for r in items:r.extend([counts[r[13]],len(aliases[r[13],r[14]])])
        save('WordEval642题复核','编号|首轮|复核去向|原因|任务摘记|类型|操作类别|动作数|上游主方法|部件差异数|正文XML变化|输入对外关系数|参考对外关系数|输入指纹|参考指纹|原题|许可|判分|同输入题数|同输入且同参考题数',items)
        print('word',len(items),len(files),'distinct inputs',len(counts),'same pairs',sum(r[-1]>1 for r in items))
        print(C(r[2]for r in items),C(r[2]for r in items if r[1]=='优先复核'),'no method',sum(not r[8]for r in items),'unchanged',sum(not r[9]for r in items))
if __name__=='__main__':main()
