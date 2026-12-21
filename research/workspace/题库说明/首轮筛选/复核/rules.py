from collect import *
import collections,itertools,gzip,base64,shutil,importlib.util,platform,html
from functools import lru_cache
from contextlib import ExitStack
csv.field_size_limit(80000000)
C=collections.Counter
dirs=readtrees()
Z=json.load(gzip.open(T/'审计证据.json.gz','rt',encoding='utf-8'))
X=Z['X'];tested=set(Z['tested']);fam=C(x[1] for x in X.values() if x[1]);src={a[0]:a for a in list(csvrows(F/'来源覆盖.csv'))[1:]}
src['SB']=['SB','SkillsBench']+['']*6+['冻结版本中的 81 道候选，含原 30 道','输入和评分版本逐题复核',base['SB'],old]
topic={a[1]:a for a in list(csvrows(F/'专项覆盖.csv'))[1:]}
assert len(topic)==68
def h(s):return hashlib.sha256(s).hexdigest()
@lru_cache(None)
def hfref(k):
 d=hf(k);return 'https://huggingface.co/datasets/'+d['id']+'/blob/'+d['sha']+'/'
@lru_cache(None)
def link(k,f):
 if not f:return ''
 if f.startswith('hf-') and '/' not in f:return hfref(f[3:])+'README.md'
 if f=='hf':return hfref(k)+'README.md'
 if f=='lic':f=next(x for x in dirs[k][1] if '/' not in x and x.lower().startswith('license'))
 assert f in tree(k),(k,f)
 return base[k]+'/blob/'+dirs[k][0]+'/'+up.quote(f)
@lru_cache(None)
def tree(k):return set(dirs[k][1])
def safe(s):
 return "'"+s if isinstance(s,str) and s.lstrip().startswith(('=','+','-','@')) else s
def writer(stack,name,head):
 file=stack.enter_context((OUT/name).open('w',encoding='utf-8-sig',newline=''))
 w=csv.writer(file);w.writerow(head);return lambda a:w.writerow(map(safe,a))
# Dataset terms, source document, assessment method, default file, external prerequisites, local probes, demand class, assessment evidence, deliverable scope, diagnostic clarity.
rules="""SB|仓库 Apache-2.0，输入和附带技能另核|lic|逐题测试与产物断言||锁定原版输入、Python 与工作目录，隔离测试|pytest|1|12|9|5
SAB|数据主体 CC BY 4.0，解压附件不单独再发布，改编材料另核|hf|论文交付文件与分任务脚本|evaluation/harness/grading.py|独立脚本包、原数据及容器|docker|2|9|9|4
SCI|数据 Apache-2.0|hf|子函数测试、数值参考|eval/scripts/test_generated_code.py|隔离执行并核 HDF5 参考值|numpy scipy h5py|1|11|8|5
GIF|仓库 Apache-2.0，底层序列另核|lic|预测误差汇总|cli/analysis.py|原序列、窗口、切分和指标|gluonts|0|4|1|2
KRA|数据卡仅标 cc，版本及底层来源待核|hf|分步精确匹配与模型判断混合|benchmark/evaluator.py|拆分精确匹配与裁判部分，逐项核数据|pandas|2|7|9|4
AV|代码 Apache-2.0，原始媒体另核|lic|任务测试入口，部分另需裁判||需容器、编解码器和原素材|docker ffmpeg|1|10|9|4
FV|团队题面和媒体 CC BY 4.0，第三方素材另核|README.md|逐工程校验与复审||固定渲染、字体、素材和参考视频|node ffmpeg|1|10|9|4
FL|数据卡 CC BY 4.0|hf|转写参考，未定位统一单题判分器||要逐音频取件并固定分词规则|ffmpeg|0|4|2|3
CM|数据卡 Apache-2.0，原图和字体另核|hf|图形元素与代码指标，视觉裁判另列|chart2code/tasks/code4evaluation.py|隔离图表代码，固定字体与渲染栈|matplotlib numpy|2|9|7|4
TA|仓库 MIT，原文及隐私处理另核|lic|标注范围与隐私指标|evaluation.py|限定离线，不分发原文|spacy|2|6|3|3
SO|仓库 Apache-2.0，原数据条款另核|lic|离线标注汇总|src/socbench/scoring.py|须比对官方切分与分组，仅限离线|python|0|3|1|2
AD|仓库 MIT，模拟材料另核|lic|授权任务的 utility 与状态断言||隔离模拟器，禁用真实账户和外部写入|agentdojo|1|12|8|5
CAD|数据 CC BY 4.0，代码 MIT|hf|编辑前后几何重合度|CodeEdit/pipeline/runner.py|隔离几何引擎，固定容差与版本|cadquery|1|10|8|4
BO|仓库三条款许可，底层模型另核|lic|控制指标汇总|kpis/kpi_calculator.py|需仿真服务、边界和控制目标|docker|0|4|1|2
GR|仓库 MPL-2.0，电网数据另核|lic|电网仿真评分框架|grid2op/utils/l2rpn_2020_scores.py|需电网环境、随机种子和情景|grid2op|0|4|1|2
FB|数据 CC BY-NC 4.0，财报另核|hf|有参考与证据，未定位统一判分器||原报告、出处及数值容差|python|2|7|6|4
TAT|数据 CC BY 4.0，代码 MIT，财报另核|README.md|答案、数值尺度与文本重合|tatqa_eval.py|固定表文材料、数值归一和量纲|numpy pandas|2|11|5|4
CF|数据限非商业研究，代码 Apache-2.0|README.md|按数据分型，标准值或评审|CFBenchmark-OpenFinData/src/get_score.py|隔离评审，核原版口径|python|1|8|6|3
OQ|官方题表待授权，未取件|README.md|待取得题表||Full 与 Pro V2 题表返回 401，未替代||0|0|0|0
SS|数据卡 CC BY-SA 4.0，工作簿逐件另核|hf|目标区域缓存值对照，数值取两位小数，未核格式或公式本身|evaluation/evaluation.py|需重算引擎 Excel 与 COM 或相容的 LibreOffice，核输入寻址|openpyxl excel win32com soffice|3|12|9|5
WT|仓库 MIT，Enron 底稿另核|lic|公式结构和重算检查|grader/scorer_v2.py|核底稿许可、公式版本与重算链|openpyxl|2|12|9|5
WE|数据 CDLA-Permissive-2.0，代码 MIT|DATA_LICENSE|对照文档对象与原生属性|evaluation/evaluator.py|需 Windows 已激活 Word 及 COM|winword win32com|1|12|9|5
PP|仓库 MIT，演示材料另核|lic|逐轮 API 序列与对象|src/evaluate.py|先备底稿，核操作序列是否兼容等价编辑|pptx|1|9|8|4
PR|提示与量表 CC BY-NC 4.0，背景材料另核|hf|资料与演示量表评审|judge.py|需独立评审、底稿和渲染器|soffice|2|6|9|4
OD|原数据限制研究用途，代码 Apache-2.0|hf|版面、文本与结构指标|src/core/metrics.py|固定原页、版面标签与预处理|cv2|2|6|3|3
WB|仓库 MIT，模拟数据另核|lic|模拟工具调用与状态核对|src/evals/evaluation.py|沙箱复位、工具权限与状态接口|python|1|11|8|5
WS|数据卡 Apache-2.0，文件另核|hf|工作区结果与量表裁判|evaluation/src/agent_as_a_judge.py|需盲评、隐藏量表并隔离工作区|python|1|6|9|4
DA|项目说明 CC BY-NC 4.0，代码 Apache-2.0|README.md|封闭式参考值匹配|examples/DA-Agent/eval_closed_form.py|固定数据与数值规则|pandas|2|11|8|4
GD|公开卡未确认通用使用条款，原素材另核|hf|职业量表与专家评审，未定位统一判分器||先核授权与原交付，需职业盲评||2|6|10|4
SP|数据卡 CC BY-SA 4.0，数据库另核|hf|隔离执行 SQL 比较结果集|evaluation.py|需原库、语义测试库及只读执行器|sqlite3|1|10|4|4
TB|仓库 Apache-2.0，依赖及镜像另核|lic|逐题容器测试入口||需固定 Harbor 环境和容器镜像|docker harbor|1|11|9|5
SW|框架 MIT，修复仓库与补丁按原条款|lic|修复与回归测试|swebench/harness/grading.py|逐仓锁定镜像、基线与测试|docker|3|12|10|5
MS|数据卡 CC0 仅及发布方所持权利，原仓另核|hf|固定仓库测试记录|multi_swe_bench/harness/report.py|逐仓核容器、脚本与原许可|docker|3|11|10|5
EV|数据卡 Apache-2.0，原函数题另核|hf|基础与增强断言|evalplus/evaluate.py|隔离不可信代码|docker|0|11|4|5
DC|数据 ODC-By，代码 MIT，网页素材另核|DATA_LICENSE|截图与布局相似度|Design2Code/metrics/visual_score.py|固定视口、浏览器、字体与素材|playwright|2|6|3|3
SK|仓库 MIT，目标仓和技能另核|lic|逐批测试与技能对照||需隔离仓库并只切换指定技能|enroot docker|1|11|9|5
OR|数据卡 CC BY-NC 4.0|hf|参考解与可行性|eval/execute.py|隔离求解，核求解器许可与容差|gurobipy|1|10|8|4
NL|仓库 MIT，原始问题另核|lic|建模声明与原版评分程序|evaluate_submission.sh|需原版评分镜像与运行环境|docker conda|0|9|4|4
TP|数据 CC BY 4.0，旅行数据库另核|hf|行程常识与硬约束|evaluation/eval.py|离线冻结旅行数据库及价格|pandas|1|10|9|5
MF|仓库 MIT，Lean 目录按项目说明 Apache-2.0|README.md|原定理与 Lean 内核||固定数学库、编译器，禁止占位证明|lean|0|11|6|4"""
cfg={r[0]:r[1:7]+[int(x)for x in r[7:]] for r in (s.split('|') for s in rules.splitlines())}
assert set(cfg)==set(src)
