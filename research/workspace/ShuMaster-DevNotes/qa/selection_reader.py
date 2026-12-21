from selection_evidence import *
from collections import defaultdict
import base64

titles={
'SS:178-22':'按三个条件筛出商品，写入新工作表',
'SS:341-14':'拆开多行记录，同时保留缺失项',
'SS:146-49':'词典配对、去重与排序',
'SS:560-12':'汇总采购数量，按指定顺序排列并左对齐',
'SS:23-24':'按排除名单清洗词条，同步移动关联列',
'SS:28-7':'按料号标记删除区段，保留下一个起点',
'SS:280-17':'删除重复记录，仅保留每组最后一条',
'SS:433-47':'在五个单元的容量限制内分配正负余量',
'SS:453-49':'按先进先出规则，从多个库存批次分配数量',
'SS:260-16':'表间移动整行并删除源记录',
'SS:302-1':'根据物料主表同步两张表的内容',
'SS:73-45':'目标区域的结束列缺失',
'SB:llm-prefix-cache-replay':'回放请求，模拟前缀缓存',
'SB:lab-unit-harmonization':'统一实验室测量单位并核对数值',
'SB:invoice-fraud-detection':'交叉核验发票、供应商和采购单',
'SB:3d-scan-calc':'从三维扫描结果计算几何量',
'SB:grid-dispatch-operator':'在电网约束下制定调度方案',
'SB:bike-rebalance':'安排共享单车调拨与路线',
'SB:pptx-reference-formatting':'参照样稿统一幻灯片版式',
}
def first_page():
    f=OLD/'复核'
    ui=(f/'reader.html').read_text('utf-8-sig')
    ui=ui.replace('META_DATA',(f/'证据/检索配置.json').read_text('utf8')).replace('GZIP_DATA',base64.b64encode((f/'证据/检索数据.gz').read_bytes()).decode('ascii'))
    (OLD/'首轮筛选逐题检索.html').write_text(ui,'utf8')

def prepare():
    pairs=defaultdict(list)
    for r in data(OUT/'两批实测.csv'):pairs[r['记录']].append(r)
    hot={r['编号']:r for r in data(OUT/'优先复测明细.csv')}
    e={}
    for file in ('表格912题复核','WordEval642题复核','SkillsBench81题复核','工程576题历史难度'):
        for row in itertools.islice(rows(OUT/(file+'.csv')),1,None):
            i=row[0];k=i.split(':')[0]
            a=ALL[i];tag=kind=why=extra=nextstep=''
            if k=='SS':
                tag,why=row[2:4]
                kind='工作簿核验'
                extra=('复核版' if row[6]=='verified' else '完整包')+' · '+row[7]+' 组用例。'+row[4]+'。单格破坏被拒 '+row[13]+'/'+row[7]+'，含公式的用例 '+row[14]+' 组。'
                nextstep=row[-1]
            if k=='WE':
                tag,why=row[2],row[3]
                kind='文档结构'
                extra='涉及 '+row[7]+' 项操作，同一输入另有 '+str(int(row[18])-1)+' 道题。'
                nextstep='用原生 Word 检查对象、格式和不可变条件。'
            if k=='SB':
                tag,why=row[4:6]
                kind='技能配对'
                extra='公开配对覆盖 '+row[6]+' 个配置，正差 '+row[7]+'、相等 '+row[8]+'、负差 '+row[9]+'。'
                if row[17]:extra+='本机旧轮两组合计 '+format(int(row[17]),',')+' Token，串行 '+row[18]+' 秒。'
                nextstep=row[23]
            if k in ('SW','TB'):
                kind='工程题难度';tag='待配对'
                why=row[9];nextstep=a[39];extra='前组 '+row[5]+' 个配置平均通过 '+row[7]+'%，后组 '+row[6]+' 个配置平均通过 '+row[8]+'%。'
            if i in hot:
                nextstep=hot[i]['下一步']
                why=hot[i]['具体理由']
            if i in pairs:
                assert len(pairs[i])==2 and {p["组别"]for p in pairs[i]}=={"on","off"}
                extra+=' 两组交付在限定区外均未发现值或公式变化。'
            if i in hot and k=='SS':
                extra+=' 上游拒绝了核心操作错误，但没有查出区外破坏。'
            title=titles.get(i,a[13])
            proof=[]
            for p in pairs.get(i,[]):
                proof.append([p[x]for x in ('配对状态','组别','实际可见技能','读取路径数','目标值判定','目标格','不匹配格','秒','Token含缓存','独立复核')])
            assert i not in e and why and tag
            e[i]=dict(i=i,name=a[9],c=a[6],topic=a[7],prior=a[2],hot=i in hot,kind=kind,tag=tag,
                      title=title,desc=why,extra=extra,next=nextstep,use=a[15],address=row[19] if k=="SS" else a[40],lic=a[25],judge=a[28],proof=proof,followup=k=='SB' and tag in ('只作交付诊断','只作调度复测','需补验','暂缓'))
    priority=set(hot)
    static={r[0]for r in itertools.islice(rows(OLD/'优先复核.csv'),1,None)}
    assert len(e)==2211 and static=={k for k,v in e.items() if v['prior']=='优先复核'}
    assert priority<=static and len(priority)==13 and len(pairs)==6
    outside=list(data(OUT/'实测区外检查.csv'))
    assert len(outside)==16 and all(r['变化格']=='0' and not r['额外增减表']for r in outside)
    assert {r['题号']for r in outside}==set(pairs)
    print('enriched',len(e),'priority',len(static),'trials',len(pairs))
    save('首轮771题跟踪','编号|题库|专项|专项名称|复核去向|建议复测|本轮依据|核查内容|下一步|原题|评分',[
        [k,r['name'],r['c'],r['topic'],r['tag'],'是'if r['hot']else '否',r['desc'],r['extra'],r['next'],r['address'],r['judge']]for k,r in sorted(e.items(),key=lambda x:(not x[1]['hot'],x[1]['c'],x[0]))if k in static])
    return sorted(e.values(),key=lambda x:(not x['hot'],not bool(x['proof']),x['prior']!='优先复核',x['c'],x['i']))
if __name__=='__main__':
    records=prepare()
    html=Path(__file__).with_name('selection_reader.html').read_text('utf8')
    raw=json.dumps(records,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    (OUT/'选题复核.html').write_text(html.replace('DATASET_HERE',raw),'utf8')
    first_page()
