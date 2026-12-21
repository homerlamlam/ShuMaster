"""Combine local verification summaries. Does not touch common registries."""
import json
import re
from collections import Counter
import build
import adapter as a


# Each upstream ID is used once, even for cross-topic selections.
DETAILS = {
"DS:299": ("二维类别特征的独热编码", "验证机器学习输入的行主序展开、类别偏移和向量化", "改为列主序", "2 组原始数据和原 token 检查，NumPy 2.2.4"),
"EV:HumanEval/146": ("数值首尾筛选", "组合阈值和十进制首尾条件", "重复检查首位，遗漏末位", "实现 specialFilter"),
"EV:HumanEval/95": ("字典键的大小写", "核验混合键类型、空字典和统一大小写", "空字典误判为真", "实现 check_dict_case"),
"EV:HumanEval/149": ("字符串筛选与排序", "核验长度筛选和同长度二级排序", "同长度时逆序", "实现 sorted_list_sum"),
"EV:HumanEval/154": ("循环移位子串", "核验旋转边界与子串匹配", "仅检查原串", "实现 cycpattern_check"),
"TB:build-pmars": ("无图形环境构建 pMARS", "从 Debian 源码构建，核验调试器步进、对战与动态链接", "开启 SERVER 禁用调试器", "0.9.5-1，GCC 14.2、make 4.4.1，make -j1 -C pmars-0.9.5/src。预置安装链接，使用 Alpine 替代 Debian 构建环境"),
"SW:sphinx-doc__sphinx-11445": ("修复 Sphinx 文档标题丢失", "定位 rst_prolog 与角色标题边界，核验失败转通过与回归", "关闭文档元数据匹配", "原 test_patch，2 条 FAIL_TO_PASS 和 8 条 PASS_TO_PASS。docutils 0.20.1，Jinja2 3.1.6"),
"SB:data-to-d3": ("股票气泡图与表格联动", "检查 50 个气泡、碰撞、扇区、格式、悬停和双向联动", "将单击改成双击", "D3 6.7.0 和数据预置。参考在上游实现上预迭代 180 步并增加碰撞迭代，原测试门槛不变"),
"SB:fix-visual-stability": ("修复商城视觉跳动", "检查主题、CLS、图片尺寸、字体和商品可用性", "还原主题组件", "Next 14.0.4。原字体地址 404，使用同字体 Inter 5.0.16 的拉丁常规字重。图片外网不可用"),
"SB:react-performance-debugging": ("商城交互与服务性能", "核验购物车、商品比较、服务耗时、重渲染和包大小", "还原结算路由", "Next 14.2.0。参考解在水合完成后启用页签，用轻量统计函数替换 mathjs，保留原组件、标识和测试阈值。单机独立复判，虚拟时钟不可当成真实设备性能"),
"SP:battle_death/493": ("按舰名降序查询吨位", "区分排序与无序集合", "改成升序", "逐行有序比较"),
"SP:car_1/98": ("轻于平均车重的车型", "跨表连接、子查询和重复行处理", "改取高于均值的车型", "多重集比较"),
"SP:concert_singer/33": ("指定年份未办演出的场馆", "区分集合差和逐行过滤", "差集改交集", "多重集比较"),
"SP:pets_1/72": ("分宠物类别聚合年龄", "核验分组及多列聚合", "最大值改最小值", "多重集比较"),
"TB:llm-inference-batching-scheduler": ("推理请求的批调度", "核对请求覆盖、静态形状和两桶成本、填充率、P95 与串行时长", "删去一个请求", "上游确定性成本模型，提交两份计划。固定原输入并在客体内验证摘要"),
"TB:cobol-modernization": ("COBOL 交易处理移植到 Python", "按连续三次交易比对余额、所有权和交易流水", "将扣款改成加款", "原 COBOL 和定长记录为输入，核对 Python 实际写盘结果"),
"TB:polyglot-rust-c": ("Rust 与 C++ 共用源码", "同文件双编译并核对五组斐波那契输出", "改变 Rust 递推初值", "rustc 1.87.0 和 g++ 14.2.0，原测分别编译 main.rs 与 g++ -x c++"),
"SB:jax-computing-basics": ("JAX 数值计算复现", "核对归约、向量化、梯度、递推和 MLP 五份数组", "破坏一项数组数值", "上游 .npy 金标和 NumPy 2.2.4 原测，rtol 1e-5、atol 1e-6。只验产物，不证明实际调用 JAX"),
"TB:regex-log": ("日志中的 IPv4 与日期", "核对同一行的地址边界、日期和最后一次匹配", "改为全匹配", "正则仅在客体编译和匹配"),
"TB:cancel-async-tasks": ("并发限制与取消清理", "以子进程信号核验并发上限、取消与清理", "信号量固定为 100", "test.py 置于客体 /app。标准库就绪后、提交导入前启动原 500 ms 信号窗口，虚拟时钟 shift=0"),
"SK:batch8/beautifulsoup-parsing": ("HTML 标题大纲", "解析嵌套文本、锚点、跳级和无效标记", "忽略原 id", "固定旧仓库在 Python 3.12 下适配 HTMLParseError、strict 与 collections.Callable。运行提交的测试套件"),
"SK:batch9/github-actions-templates": ("前后端 CI 构建模板", "核验版本矩阵、构建命令、产物和部署配置", "Python 步骤改用 Node", "原 11 项和 4 项题面约束。兼容上游文件名和属性位置，给两处已有 groupId 占位符加引号。只做配置验收，不触发 CI 或部署"),
"SK:batch5/llm-evaluation": ("HELM 问答评测模块", "核对场景、四项度量、配置和测试结构，实际运行匹配与重叠度", "移除预测值的小写归一化", "仅上游功能和结构验收，不执行真实模型或完整 HELM 实验"),
"SK:batch1/networkx-graph-algorithms": ("路由中继影响分析", "核验有向、加权最短路和断连行为", "断连影响置零", "仓库源码及独立驱动、提交测试"),
"SK:batch6/python-packaging": ("打包版本解析命令行工具", "核验现代包结构、安装与入口点", "指向缺失入口", "pip 25.1.1 install -e .，setuptools 80.9.0，Click 8.1.8，packaging 25.0。原测执行 CLI 帮助，未覆盖所有业务分支"),
"SK:batch5/tdd-workflow": ("字符串计算器与测试", "核验定界符、负数、阈值及自带测试", "允许大于 1000 的数", "仅评交付与运行结果，不推断实际开发顺序"),
}


def assemble():
    old = {t["id"]:t for t in json.loads((a.HERE / "tasks.json").read_bytes())}
    tasks = []
    for t in build.rows():
        key = t["source_id"]
        verified = a.vm.SCRATCH / (t["id"] + ".json")
        previous = json.loads(verified.read_bytes()) if verified.exists() else old.get(t["id"], {})
        if previous.get("status") == "ready":
            n, counts = previous["tests"], previous["passed"]
            if n <= 0 or counts["reference"] != n or not all(
                    0 <= counts[label] < n for label in ("base", "empty", "wrong")):
                raise RuntimeError((key, "incomplete verification"))
            for field in ("source_id","source_url","topic","files","base_commit"):
                if t.get(field) != previous.get(field):
                    raise RuntimeError((key,field))
            t.update({field:previous[field] for field in ("status","tests","passed")})
        title, reason, wrong, limit = DETAILS[key]
        t.update(title=title, rationale=reason, mutation=wrong, notes=limit,
                 source_version=re.search(r"/blob/([0-9a-f]{40})/",t["source_url"])[1])
        t["prompt"] = "prepare()"
        t["reference"] = {"DS":"reference_code","EV":"canonical_solution","SK":"references.py",
                          "SW":"patch","SP":"query","SB":"上游参考交付或 oracle/solve.sh",
                          "TB":"按 solution/solve.sh 还原"}[key[:2]]
        t["runtime"] = "Alpine 3.22 / SQLite 3.49.2" if key.startswith("SP:") else "Alpine 3.22 / Python 3.12.16 / pytest 8.3.5"
        if key == "SB:react-performance-debugging":
            t["reference"] = "oracle/solve.sh + adapter.samples"
        if t["topic"] == "DEV-04":
            t["runtime"] += " / Chromium 142 / Playwright 1.56 / Node 22.24"
        tasks.append(t)
    tasks.sort(key=lambda row:(row["topic"],row["id"]))
    build.save(tasks)
    baseline = Counter(v["编号"] for v in a.catalog().values() if v["运行编号"])
    added = Counter(t["topic"] for t in tasks if t["status"]=="ready")
    lines = ["topic,existing,ready,total,gap_to_3,gap_to_5"]
    for i in range(1,11):
        k = f"DEV-{i:02}"
        n = baseline[k]+added[k]
        lines.append(f"{k},{baseline[k]},{added[k]},{n},{max(0,3-n)},{max(0,5-n)}")
    (a.HERE/"coverage.csv").write_text("\n".join(lines)+"\n",encoding="utf8",newline="\n")
    print("\n".join(lines))


if __name__ == "__main__":
    assemble()
