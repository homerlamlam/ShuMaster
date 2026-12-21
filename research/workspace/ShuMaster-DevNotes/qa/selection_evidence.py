"""Join static screening and offline evidence without modifying either source."""
from pathlib import Path
import csv, json, hashlib, re, tarfile, statistics as stats, collections, itertools, sys
BASE=Path(__file__).resolve().parents[2]
OUT=BASE/'题库说明/选题实证'
OLD=OUT.parent/'首轮筛选'
APP=BASE/'ShuMaster-Candidates'
S=OUT/'上游快照'
C=collections.Counter

def load(p):return json.loads(p.read_text('utf-8-sig'))
def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:yield from csv.reader(f)
def data(p):
    with p.open(encoding='utf-8-sig',newline='') as f:yield from csv.DictReader(f)
def save(name,header,records):
    hd=header.split('|')
    with (OUT/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(hd)
        for r in records:
            assert len(hd)==len(r),(len(hd),len(r),r[:3])
            w.writerow(["'"+s if isinstance(s,str) and s.lstrip().startswith(('=','+','-','@')) else s for s in r])
def short(s):
    s=' '.join(s.split())
    return s[:125]+('…' if len(s)>125 else '')
def source(i):return i[0].split(':')[0]
ALL={r[0]:r for r in itertools.islice(rows(OLD/'工作任务与评审结论.csv'),1,None)}
pooled=[]
def selections(r,tag,why,nextstep):
    pooled.append([r[0],r[6],r[7],r[9],r[2],tag,why,nextstep,r[40],r[25],r[28]])
def workbook():
    key=lambda r:(r['version'],r['id'],r['case'])
    local={key(r):r for r in load(OUT/'工作簿探测v2.json')}
    native={key(r):r for r in load(OUT/'独立判分复核.json')}
    assert len(local)==3129 and set(local)==set(native)
    groups=collections.defaultdict(list)
    meta={}
    for path in sorted(S.glob('*.gz')):
        with tarfile.open(path) as archive:
            tab=json.load(archive.extractfile(next(it for it in archive if it.name.endswith('/dataset.json'))))
            meta['verified' if 'verified' in path.name else 'full']={str(t['id']):t for t in tab}
    probes=[]
    stats_case=C()
    for k,m in local.items():
        version,i,num=k
        task=meta[version][i]
        assert hashlib.sha256(task["instruction"].encode()).hexdigest()==m["instruction_sha256"]
        assert task['answer_position']==m['position']
        n=native[k]
        if 'error' not in m:
            assert all(m[z]==n[z]for z in ('reference','unchanged','blank','wrong_cell'))
            stats_case['可比']+=1
        groups[version,i].append((m,n))
        vals=[n.get(z)for z in ('reference','unchanged','blank','wrong_cell')]
        probes.append(['SS:'+i,version,num,m['position'],m.get('error',''),n.get('error','')]+
            ['通过' if v else '未通过' if v==False else '无法判定' for v in vals]+
            [m.get(z,'') for z in ['targets','changed','formulas','uncached','errors','example_sheets','source_sha256','answer_sha256','instruction_sha256']])
    assert stats_case['可比']==3082
    save('表格逐用例','编号|版本|用例|目标位置|本机边界|上游异常|参考对副本|原样交卷|空白交卷|单格破坏|目标格|变化格|公式格|公式缺缓存|错误值格|有疑似示例的目标表数|输入指纹|答案指纹|题面指纹',probes)
    notes={i:(q,w)for i,q,w in (line.split('|') for line in (OUT/'68题复审.txt').read_text('utf8').splitlines() if line)}
    versions=[];audited=[];visited=set()
    for i in sorted(meta['full']):
        r=ALL['SS:'+i]
        v='verified' if ('verified',i)in groups else 'full'
        assert r[40].endswith("spreadsheetbench_verified_400.tar.gz" if v=="verified" else "spreadsheetbench_912_v0.1.tar.gz")
        t=meta[v][i]
        data=groups[v,i]
        count=len(data)
        raw=[m for m,n in data];off=[n for m,n in data]
        bad=sum('error'in m for m in raw)
        orig=sum('error' in n for n in off)
        untouched=sum(bool(n.get('unchanged')) for n in off)
        blank=sum(bool(n.get('blank')) for n in off)
        missing=sum(bool(m.get('uncached'))for m in raw)
        formula=sum(bool(m.get('formulas')) for m in raw)
        errors=sum(bool(m.get('errors'))for m in raw)
        example=sum(bool(m.get('example_sheets')) for m in raw)
        refs=sum(bool(n.get('reference')) for n in off)
        broken=sum(n.get('wrong_cell') is False for n in off)
        delta=', '.join(str(m['changed'])+'/'+str(m['targets']) if 'targets' in m else '待核' for m in raw)
        history=''
        if v=='verified':
            src=groups['full',i][0][0];cur=raw[0]
            dif=[label for label,k in [('原始指令文本','instruction_sha256'),('目标范围','position'),('初始文件','source_sha256'),('答案文件','answer_sha256')] if src[k]!=cur[k]]
            history='、'.join(dif) if dif else '与完整包第一例四项一致'
            versions.append(['SS:'+i,history]+[int(src[k]!=cur[k])for k in ('instruction_sha256','position','source_sha256','answer_sha256')]+[len(groups['full',i]),sum(bool(n.get('unchanged'))for m,n in groups['full',i]),untouched])
        facts=f'目标变化格/检查格为 {delta}。原样通过 {untouched}/{count}，空白通过 {blank}/{count}'
        if r[1]=='淘汰':tag,why='缺原题','上游指令字段为空，继续淘汰'
        elif bad or orig or broken!=count or refs!=count:
            tag='判分异常';why=f'{bad} 例范围或表名异常，上游抛错 {orig} 例，参考自比通过 {refs} 例，单格错误被拒 {broken} 例。暂缓'
        elif untouched or blank:tag,why='弱判分','原样或空白能在至少一例得分，先隔离误判风险'
        elif example:tag,why='示例待核',f'{example} 例有名称类似结果的其他页，至少有一个目标表的对应区域能整块照搬，需核示例与解题过程'
        elif errors:tag,why='参考含错误值',f'{errors} 例在验收区含 Excel 错误值，先核是否符合题意'
        elif missing:tag,why='缓存不足',f'{missing} 例有公式未读到缓存值，先固定重算引擎'
        elif formula:tag,why='需要重算',f'{formula} 例在目标区含公式，检验动态更新前需重算与二次输入'
        elif r[2]!='优先复核':tag,why='保留原条件',r[39]
        else:
            tag,why=notes[i]
            visited.add(i)
        follow={'优先复测':'限定版本复测。单独核区外数据、尾行与使用条件。','需另核':'检查题意与评分范围，补证前不计正式分','暂缓':'等待上游澄清或更正，不改原题与答案'}.get(tag,'核实上述阻碍再考虑入卷')
        if tag=='优先复测':
            follow+=' '+{'178-22':'先核开启组清单稳定性，切勿混用两版题面。','341-14':'只用复核版并保护 problem 页。','453-49':'核两张来源表与批号类型，三例合计一题。','23-24':'检查 I 列名单未变。','28-7':'检查区段边界及第 26 行之后的残留。','280-17':'核对各组最后一条及第 12 行之后的残留。'}[i]
        if tag=='优先复测':selections(r,'表格复测',why,follow)
        audited.append([r[0],r[2],tag,why,facts,short(t['instruction']),v,count,bad,orig,refs,untouched,blank,broken,formula,missing,errors,example,history,r[40],r[28],r[25],follow])
    assert visited==set(notes),(len(visited),set(notes)-visited)
    save('表格912题复核','编号|首轮|实证去向|本题判断|用例证据|当前版本题目摘记|采用版本|用例数|范围异常数|原判分报错|参考通过|原样通过|空白通过|单格破坏被拒|公式用例|缺缓存用例|含错误值用例|疑似示例重合用例|与完整版第一例的差异|原目录来源|上游判分器|原版声明|下一步',audited)
    save('复核版400题对比','编号|与完整包第一例对比|原始指令不同|目标区域不同|输入字节不同|答案字节不同|完整包用例|完整包原样通过|复核版原样通过',versions)
    print('表格全部',C(r[2]for r in audited),'首轮优先',C(r[2]for r in audited if r[1]=='优先复核'))
    print('版本变化', [sum(r[j]for r in versions) for j in range(2,6)])
    return audited
def prior():
    sys.path.insert(0,str(APP/'scripts'))
    import tri_forms
    db=load(BASE/'tri-replay/banks.json')
    sw,sb,_,tb=db
    assert sb['name']=='SkillsBench-paired' and sw['name']=='SWE-bench-Verified' and tb['name']=='Terminal-Bench-2'
    frozen=load(APP/'method/banks.json')[0]
    assert len(frozen['rows'])==34 and all(r in sb['rows']for r in frozen['rows'])
    report=BASE/'ShuMaster/runs/web-20261220-083741-534802/report'
    cfg=load(report/'config.json')
    loc={r['task']:r for r in data(report/'pairs.csv') if 'SB:'+r['task'] in ALL}
    assert len(loc)==30 and set(loc)==set(load(APP/'frozen.json')['chosen'])
    for t,c in loc.items():
        for arm in ('on','off'):
            assert c[arm+'_model']==cfg['model'] and c[arm+'_effort']==cfg['effort']
            assert int(c[arm+'_skill_count'])==cfg['counts'][arm]
            assert abs(float(c[arm+'_continuous'])-100*int(c[arm+'_passed'])/int(c[arm+'_tests']))<1e-6
        assert c['off_prompt_hash']==c['on_prompt_hash'] and c['off_verifier']==c['on_verifier']
        assert not c['off_reads'] and not c['off_injected']
    ext=collections.defaultdict(list)
    for x in data(BASE/'benchmark-research/skills-pairs.csv'):
        t=x['task']
        if 'SB:'+t in ALL:ext[t].append(x)
    assert len(ext)==67 and sum(map(len,ext.values()))==813
    complete=[r for r in sb['rows'] if 'SB:'+r['id'] in ALL]
    assert len(complete)==60
    def signal(section):
        return {r['id']:v for r,v in zip(complete,tri_forms.signal(complete,section))}
    train=signal('train');test=signal('test')
    idx={r['id']:r for r in complete}
    supplement={i:(tag,why,nxt)for i,tag,why,nxt in (z.split('|') for z in (OUT/'11题补核.txt').read_text('utf8').splitlines() if z)}
    extended=[]
    sums=[]
    for u,r in ALL.items():
        if not u.startswith('SB:'):continue
        i=r[11];stat=loc.get(i)
        observations=ext[i]
        obs=len(observations)
        diff=[float(d['with'])-float(d['without']) for d in observations]
        if i in idx:
            z=idx[i]
            def shift(k):return round(100*(stats.mean(z[k])-stats.mean(z[k+'_off'])),2)
            details=[shift('train'),shift('test'),round(train[i],5),round(test[i],5)]
            msg=f'按原项目公式扣除重复波动，两组信号为 {details[2]:g}、{details[3]:g}。上游平均奖励差为 {details[0]:+g}、{details[1]:+g} 个百分点'
            active=min(train[i],test[i])>1e-9
        else:
            details=['']*4;active=False
            msg='有部分配对记录，未覆盖同一组 4 加 6 配置的重复试验' if obs else '本地公开配对表无命中'
        if stat:
            l=[round(float(stat['off_continuous']),2),round(float(stat['on_continuous']),2),round(float(stat['delta']),2)]
            onread=bool(stat['on_reads'] or stat['on_injected'])
            cost=sum(int(stat[a+'_total'])for a in ('off','on'))
            duration=round(sum(float(stat[a+'_seconds'])for a in ('off','on')),2)
            msg+=f'。本机旧轮 {l[0]:g} 到 {l[1]:g}，差 {l[2]:+g} 分。'+('有读取或注入记录' if onread else '未见读取或注入记录')
            l.extend([cost,duration,'有' if onread else '未见'])
        else:l=['']*6
        if r[1]=='淘汰':tag='维持首轮淘汰';reason=r[4]
        elif r[2]=='优先复核' and active:
            tag='优先复测';reason=r[14]+'。'+msg
            selections(r,'技能辨别复测',reason,'使用未参与筛选的配置重复配对，同时核对读取证据、误差和成本')
        elif active:
            tag,reason,step=supplement[i]
            reason+='。'+msg
            extended.append([u,r[6],tag,supplement[i][1],step,r[39],r[40],r[28]])
        elif i in idx:tag='暂作覆盖或回归';reason=msg+'。两组没有同时出现高于重复波动的信号，保留原条件'
        else:tag='缺重复证据';reason=msg+'。'+r[39]
        step=supplement[i][2] if i in supplement else r[39]
        sums.append([u,r[6],r[7],r[2],tag,reason,obs,sum(x>0 for x in diff),sum(x==0 for x in diff),sum(x<0 for x in diff),*details,*l,r[39],r[40],r[28],step])
    save('SkillsBench81题复核','编号|专项|专项名称|首轮|实证去向|判断依据|有配对配置|上游正差|上游相等|上游负差|4配置奖励差百分点|6配置奖励差百分点|4配置信号|6配置信号|旧轮关分|旧轮开分|旧轮差|旧轮两组Token含缓存|旧轮两组串行秒|旧轮开组读取或注入|原条件|来源|判分|下一步',sums)
    assert len(extended)==11 and set(supplement)=={r[0][3:] for r in extended}
    save('SkillsBench11题补核','编号|专项|本轮去向|补核证据|下一步|原条件|原题|判分',extended)
    print('SB',C(r[4]for r in sums))
    tab=[]
    for k,part in [('SW',sw),('TB',tb)]:
        for t in part['rows']:
            u=k+':'+t['id']
            if u not in ALL:continue
            r=ALL[u]
            v=[round(stats.mean(t[group])*100,3)for group in ('train','test')]
            assert [len(t[g]) for g in ('train','test')]==([28,11] if k=='SW' else [5,5])
            assert all(0<=float(x)<=1 for g in ('train','test') for x in t[g])
            if v==[0,0]:why='两个历史分组全未通过，先核环境与难度'
            elif v==[100,100]:why='两个历史分组全通过，可做基础回归'
            elif all(0<x<100 for x in v):why='两个分组都出现部分通过，可做难度分层'
            else:why='分组表现差异大或信息有限，保留待核'
            tab.append([u,r[6],r[7],r[2],t['group'],len(part['train']),len(part['test']),*v,why+'。无开关配对证据。'+r[39],r[40],r[28]])
    assert len(tab)==576 and len(set(x[0]for x in tab))==576
    save('工程576题历史难度','编号|专项|专项名称|首轮|类别|前组配置数|后组配置数|前组平均通过百分比|后组平均通过百分比|使用边界|原始定位|评分入口',tab)
    print('工程题',C((x[0].split(':')[0],x[9].split('。')[0])for x in tab))
    return sums,tab

if __name__=='__main__':
    sheets=workbook()
    skill,engineering=prior()
    save('优先复测明细','编号|专项|专项名称|题源|首轮|推荐用途|具体理由|下一步|原始题卡或材料|声明|评分入口',sorted(pooled,key=lambda x:(x[5],x[1],x[0])))
    print('优先复测',len(pooled),[q[0]for q in pooled])
