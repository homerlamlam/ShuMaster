"""Recompute the four benchmark fields from the pinned tabular inputs. No network."""
from collections import Counter, defaultdict
from io import TextIOWrapper
import csv, json, hashlib, zipfile
from pathlib import Path

BASE=Path(__file__).resolve().parents[2]
OUT=BASE/'题库说明/选题实证'
SB=OUT/'上游快照/SkillsBench'
SEC=SB/'sec-financial-report'
REV='55bfe693f2a19f6b2f29aca3f54fe98b9d994668'

def pin(p,identifier):
    blob=p.read_bytes()
    assert hashlib.sha1(b'blob '+str(len(blob)).encode()+b'\0'+blob).hexdigest()==identifier,p.name
    return blob

def categories():
    import ast, re
    def parse(p,identifier):
        src=pin(p,identifier).decode()
        group=re.search(r'title_class_of_stocks\s*=\s*(\[.*?\])',src,re.S)[1]
        return set(ast.literal_eval(group)),set(re.findall(r'"([^"]+)"',group))
    out=parse(SEC/'oracle/solve.sh','a948cc1e36e799bcad272345daf03d04e97f552b')
    assert out==parse(SEC/'environment/skills/13f-analyzer/scripts/one_fund_analysis.py','bf22f0e9f6bddda8fe3bcebaa9d3d0ed60d3675c')
    return out

def compute(quarter):
    zpath=SEC/'environment'/f'13f-2025-q{quarter}.zip'
    pin(zpath,{2:'a9f18c9544f1fea70a1a41f2df7e56d10f5ae140',3:'7e6ec952eee0c606a301604735fdbd48df551933'}[quarter])
    with zipfile.ZipFile(zpath) as z:
        def opened(part):
            [name]=[p for p in z.namelist() if p.endswith(part+'.tsv')]
            return z.open(name)
        def small(part):
            with TextIOWrapper(opened(part),encoding='utf-8')as file:
                return {r['ACCESSION_NUMBER']:r for r in csv.DictReader(file,delimiter='\t',quoting=csv.QUOTE_NONE)}
        covers=small('COVERPAGE')
        date={2:'30-JUN-2025',3:'30-SEP-2025'}[quarter]
        managers={key:row['FILINGMANAGER_NAME']for key,row in covers.items() if row['REPORTCALENDARORQUARTER']==date}
        def find(name):
            [match]=[k for k,firm in managers.items() if firm.casefold()==name.casefold()]
            return match
        renaissance=find('renaissance technologies llc')
        berks=find('Berkshire Hathaway Inc')
        summ=small('SUMMARYPAGE')[renaissance]
        holdings=Counter()
        stocks=Counter()
        common=Counter()
        search=Counter()
        ren_count=0
        ren_value=0
        ren_ids=set()
        names={}
        actual,separated=categories()
        sensitivity=[Counter(),Counter()]
        eq_counts=[0,0]
        with opened('INFOTABLE') as stream:
            columns=stream.readline().decode().strip().split('\t')
            assert columns[0]=='ACCESSION_NUMBER' and columns[4]=='CUSIP' and columns[6]=='VALUE' and columns[9]=='PUTCALL'
            for count,line in enumerate(stream,1):
                if not(line.startswith(berks.encode())or line.startswith(renaissance.encode())or (quarter==3 and b'PALANTIR' in line.upper())):continue
                r=line.split(b'\t')
                who,cusip,amount=r[0].decode(),r[4].decode(),int(r[6])
                if who==berks:holdings[cusip]+=amount
                for pos,include in enumerate((actual,separated)):
                    if r[3].decode().lower() in include:
                        if who==berks:sensitivity[pos][cusip]+=amount
                        if who==renaissance:eq_counts[pos]+=1
                if who==renaissance:
                    ren_count+=1;ren_value+=amount;ren_ids.add(cusip)
                if b'PALANTIR' in r[2].upper() and who in managers:search[cusip]+=1
        assert int(summ['TABLEENTRYTOTAL'])==ren_count and int(summ['TABLEVALUETOTAL'])==ren_value
        if quarter==3:
            [cusip]=[q for q,n in search.most_common(1)]
            # Re-read all records by ID, including misspellings and alternate issuer names.
            with opened('INFOTABLE') as stream:
                stream.readline()
                required=b'\t'+cusip.encode()+b'\t'
                for line in stream:
                    if required not in line:continue
                    r=line.split(b'\t')
                    who=r[0].decode()
                    if who not in managers or r[4].decode()!=cusip:continue
                    name=managers[who]
                    stocks[name]+=int(r[6])
                    if not r[9]:common[name]+=int(r[6])
        return dict(quarter=quarter,records=count,manager=renaissance,comparison=berks,ren_total=ren_value,
                    entry_count=ren_count,distinct_ids=len(ren_ids),palantir=search.most_common(2),top=stocks.most_common(3),
                    common_top=common.most_common(3),stock_counts=eq_counts),holdings,sensitivity

def main():
    before,b,bb=compute(2)
    after,a,aa=compute(3)
    delta=a-b
    result=dict(q1_answer=after['ren_total'],q2_answer=after['entry_count'],
        q3_answer=[k for k,v in delta.most_common(5)],q4_answer=[k for k,v in after['top']])
    raw=pin(SEC/'verifier/expected_output.json','a80144aaf78ab980d95f081c5de0a87dc7114751')
    reference=json.loads(raw)
    checked={k:result[k]==reference[k] for k in reference}
    checked['q1_answer']=abs(result['q1_answer']/reference['q1_answer']-1)<.001
    checked['q4_answer']=[s.lower()for s in result['q4_answer']]==[s.lower()for s in reference['q4_answer']]
    audit=dict(snapshot=REV,before=before,after=after,top=delta.most_common(5),computed=result,matched=checked)
    audit["variants"]=[]
    for n,labels in enumerate(categories()):
        ranked=[key for key,v in (aa[n]-bb[n]).most_common(5)]
        audit['variants'].append(dict(label_count=len(labels),mode=['as_written','separate_literals'][n],
            q2=after['stock_counts'][n],q3=ranked,
            same_count=after['stock_counts'][n]==reference['q2_answer'],same_ranks=ranked==reference['q3_answer']))
    print(audit['variants'])
    (OUT/'财报题独立复算.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),'utf8')

if __name__=='__main__':main()
