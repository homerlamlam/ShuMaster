"""Offline semantic counterexamples derived from existing source books only. No model calls."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
import csv
from openpyxl import load_workbook
from verify_sheet_reference import DATA, SNAPSHOT, cases, original
from ss_reference_rules import check, table

TRIAL = Path(__file__).resolve().parent.parent/'output'/'ss-constraints-v2'
SIX = {'178-22','23-24','28-7','280-17','341-14','453-49'}

def validate_capacity(books, label):
    inp, gold, *attempts = [table(w,'Sheet1',9) for w in books]
    lo, hi = inp[-2:]
    rows=[]
    for j in range(1,18):
        src = inp[j]
        def review(line):
            q = line[1:6]
            bounds = all(lo[k]<=line[k]<=hi[k] if src[k] else line[k]==0 for k in range(1,6))
            preserved = (sum(q)==sum(src[1:6])+src[8] and line[8]==0)
            return [int(bounds),int(preserved)]
        rows.append([label,j+1,src[4],hi[4],src[8],gold[j][4],*review(gold[j])])
        for trial in attempts:
            rows[-1].extend([trial[j][4],*review(trial[j]),sum(x!=y for x,y in zip(trial[j],gold[j]))])
        rows[-1].extend(['']*(16-len(rows[-1])))
    if attempts:
        assert attempts[0]==attempts[1]
        assert len(rows)==17 and sum(x[6] for x in rows)==6
        assert all(x[7]==x[9]==x[10]==x[13]==x[14]==1 for x in rows)
        assert sum(x[11]for x in rows)==sum(x[15] for x in rows)==25
        assert all((r[11]>0)==(r[6]==0) for r in rows)
    return rows

def score(gold,w,t):
    target=t['answer_position']
    label,area=target.split('!') if '!'in target else (gold.sheetnames[0],target)
    with redirect_stdout(StringIO()):
        return original()['cell_level_compare'](gold,w,label.strip("'"),area)[0]

def negative(i,inp,gold,raw,t):
    def book():return load_workbook(BytesIO(raw),data_only=True)
    test=book()
    assert score(gold,test,t)
    if i=='178-22':
        # Delete the B-only match, keep all C matches.
        ws=test['Sheet2']
        row=next(c.row for c in ws['B'] if c.value=='TELIVISION' and ws.cell(c.row,3).value not in ('CLASS III','CLASS IV'))
        ws.delete_rows(row)
        defect='只按分类提取，漏掉一条只满足商品名的记录'
    elif i=='23-24':
        test.active['D1']=inp.active['D1'].value
        defect='第一条保留词的关联数值未随记录上移'
    elif i=='28-7':
        ws=test.active
        row=next(c.row for c in ws['A'] if c.row>1 and str(c.value).startswith('400-'))
        ws.delete_rows(row)
        defect='误删终止区段的下一料号'
    elif i=='280-17':
        initial={}
        for name,num in table(inp,'Sheet1',2):initial.setdefault(num,name)
        for c in test.active['B']:
            if c.value is not None:test.active.cell(c.row,1).value=initial[c.value]
        defect='每组误留第一条'
    elif i=='341-14':
        ws=test['result']
        row=next(c.row for c in ws['A'] if c.value and ws.cell(c.row,2).value is None)
        ws.delete_rows(row)
        defect='丢失没有号码的记录'
    else:
        ws=test['Result']
        ws['B2'].value,ws['B3'].value=ws['B3'].value,ws['B2'].value
        defect='两批数量合计相同但交换批号'
    rejected=not score(gold,test,t)
    assert rejected
    # Independent check for unscored side effects, without changing the scoring rule.
    collateral=book()
    if i in ('178-22','453-49','341-14'):
        item=collateral['Sheet1' if i!='341-14' else 'problem']['A2']
        side='删除来源表 A2 的值'
    elif i=='23-24':
        item=collateral.active['I1']
        side='误删排除名单首项'
    else:
        item=collateral.active['A'+('27' if i=='28-7'else '13')]
        item.value=inp.active['A1'].value
        side='将已处理的旧记录放在验收区下一行'
    assert item.value is not None
    if i not in ('28-7','280-17'):item.value=None
    return [defect,int(rejected),side,int(score(gold,collateral,t))]

def save(name,head,records):
    with (DATA/name).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(head.split('|'))
        for r in records:
            assert len(r)==len(head.split('|'))
            writer.writerow(r)

def outside_changes():
    """Compare values and literal formulas by address. Formatting is not assessed here."""
    from hashlib import sha256
    from openpyxl.utils import range_boundaries
    regions={'433-47':('Sheet1','B2:F18 I2:I18'),'453-49':('Result','A2:C7'),
             '178-22':('Sheet2','A1:C18'),'341-14':('result','A1:B28'),
             '146-49':('Sheet1','G1:H65'),'560-12':('工作表1','I2:J7')}
    def load_sheet(b):
        book=load_workbook(BytesIO(b),data_only=False)
        return book.sheetnames,{(w.title,c.coordinate):(c.data_type,c.value)
                               for w in book for row in w for c in row if c.value is not None}
    rows=[]
    with (DATA/'两批实测.csv').open(encoding='utf-8-sig') as f:
        attempts=list(csv.DictReader(f))
    for attempt in attempts:
        i=attempt['记录'][3:]
        arm=attempt['组别']
        root=TRIAL if i in ('433-47','453-49') else TRIAL.parent/'ss-probe-v1'
        wd=root/arm/('ss-'+i)
        tab,areas=regions[i]
        allowed=set()
        for area in areas.split():
            c1,r1,c2,r2=range_boundaries(area)
            for r in range(r1,r2+1):
                for c in range(c1,c2+1):
                    allowed.add((tab,chr(64+c)+str(r)))
        for n in (['1','2','3'] if i=='453-49' else ['']):
            b=(wd/('input'+n+'.xlsx')).read_bytes()
            g=(wd/('result'+n+'.xlsx')).read_bytes()
            assert sha256(b).hexdigest() in attempt['输入摘要'].split(' / ')
            assert sha256(g).hexdigest() in attempt['交付摘要'].split(' / ')
            inp,x=load_sheet(b)
            out,y=load_sheet(g)
            changed=sorted(k for k in (x.keys()|y.keys())-allowed if x.get(k)!=y.get(k))
            tabs=(set(inp)-set(out))|(set(out)-set(inp)-{tab})
            rows.append(['SS:'+i,n or '1',arm,attempt['配对状态'],tab+'!'+areas,
                         len(x.keys()-allowed),len(changed),' '.join(t+'!'+c for t,c in changed[:8]),' '.join(sorted(tabs))])
    assert len(rows)==16
    save('实测区外检查.csv','题号|例号|组别|配对状态|放行范围|区外原有非空格|变化格|变化坐标示例|额外增减表',rows)
    print('outputs',len(rows),'with differences',[(r[0],r[1],r[2],r[6:]) for r in rows if r[6] or r[8]])

def main():
    outside_changes()
    cap=[];results=[]
    for f in sorted(SNAPSHOT.glob('*.tar.gz')):
        for i,n,t,b,g in cases(f):
            if i not in SIX|{'433-47'}:continue
            source,ref=[load_workbook(BytesIO(q),data_only=True) for q in (b,g)]
            v=t['version']
            if i=='433-47':
                answers=[]
                if v=='verified':
                    answers=[load_workbook(TRIAL/arm/'ss-433-47/result.xlsx',data_only=True) for arm in ('off','on')]
                cap.extend(validate_capacity([source,ref]+answers,v+'-'+str(n)))
                continue
            x,y=check(i,source,ref)
            typed=sum(k!=j for k,j in zip(x,y))+abs(len(x)-len(y))
            if i=='453-49':
                x,y=[[(p,str(j),amount) for p,j,amount in z] for z in (x,y)]
            assert x==y
            tail=['']*4
            if v=='verified' or i=='453-49':tail=negative(i,source,ref,g,t)
            result=[i,v,n,t['answer_position'],len(y),typed,int(x==y),*tail]
            if i=='341-14' and len(y)>28:
                bad=load_workbook(BytesIO(g),data_only=True)
                bad['result'].delete_rows(29,len(y)-28)
                result[7:9]=['遗漏第 28 行之后的全部记录',int(not score(ref,bad,t))]
                assert result[8]==0
            results.append(result)
    assert len(cap)==68 and len(results)==23
    official=[r for r in results if r[1]=='verified' or r[0]=='453-49']
    assert len(official)==8 and all(r[8]==1 and r[10]==1 for r in official)
    save('分配题逐行检查.csv','版本和例号|行号|单元四原值|上限|原始余量|参考单元四|参考在界内|参考守恒且余量清零|关单元四|关在界内|关守恒且余量清零|关与参考不同格数|开单元四|开在界内|开守恒且余量清零|开与参考不同格数',cap)
    save('复测题反例.csv','原编号|版本|例号|验收区|独立重算行数含表头占位|原类型不同的行|内容相符|核心错误测试|拒绝核心错误|额外破坏|额外破坏仍通过',results)
    print('capacity rows',len(cap),'reference checks',len(results),'selected',len(official),'rejected',sum(r[8]for r in official),'collateral passed',sum(r[10]for r in official))

if __name__=='__main__':main()
