"""Generate public metadata only after the separate acceptance run."""
from adapter import *

GROUPS = [
    (1, "WT:Backward_EnronFuse.", "700 1292 2574", "公式、单元格、结构和条件格式"),
    (2, "WE:case-atomic-", "833f1cf91549 12a0afb408d2 769d506530d2 7a28778f0ed3 cdee5ac344a2", "正文、表格、样式和嵌入部件"),
    (3, "PP:Create_new_slides/session_", "18 33", "页面、标题、文字格式、背景和表格"),
    (4, "WS:cn/", "26 29 388", "演示文稿结构预检与原量表盲评"),
    (5, "SB:", "edit-pdf", "表单文字、位置、日期与页面渲染"),
    (5, "SB:", "pdf-excel-diff", "删除项及每个字段的前后值"),
    (6, "SB:", "jpg-ocr-stat", "收据文件名、日期、金额与工作表"),
    (6, "SB:", "latex-formula-extraction", "原公式、修正公式、顺序与符号"),
    (6, "DocVQA:", "9951 10212 36060 26902", "扫描件字段转录"),
    (7, "KRA:legal-", "easy-26 easy-19 easy-11 hard-22 hard-16 hard-14", "答案与来源文件列表"),
    (8, "SB:", "citation-check", "全部虚假引用标题"),
    (8, "SB:", "paper-anonymizer", "作者泄漏、元数据、页数和正文保留"),
    (8, "WE:case-atomic-", "7c183bdcd584", "MLA 引用样式及更新后的书目"),
    (9, "WS:", "cn/154 en/154 en/372", "移动路径、内容完整性与记录映射"),
    (10, "WB:", "calendar/2 calendar/14 calendar/58 calendar/37 email/10", "离线操作集合与最终状态"),
    (11, "WB:analytics/", "1 46 34 101 21", "离线绘图参数及日期序列"),
    (12, "WS:cn/", "252 271 276", "报告结构预检与原量表盲评")
]


TITLES = """燃气可用量与差额  奖金合计与扣减  周报不合规标色
标题样式  逐词首字母  下划线颜色  删除线清理  表格按姓名排序
学科介绍页  节日介绍与对照表
简历模板培训  单品团经营复盘  季度战略汇报
保险申诉表更新与脱敏  员工档案跨文件对账  票据汇总  论文独立公式提取与修正
合同生效日期  扫描件邮编  页脚价格  术语缩写
州级首要举报类别  损失区间占比  历年类别比较  账户子类占比  都会区集中度  区域前五
虚假引用排查  三篇论文双盲脱敏  引用体例与书目联动
运营模板归类（中）  运营模板归类（英）  临时文档按状态归档
取消指定日首场会议  修改末场会议  取消与指定人下次会面  取消下次主题会议  清理最近来信
访问量柱图  双指标对照  时长阈值判断  首要流量来源  参与度与访问量分布
费用审计整改  门店业务分析  差旅费用与成果""".split()


def records():
    titles = iter(TITLES)
    for i, prefix, ids, check in GROUPS:
        for suffix in ids.split():
            k = prefix + suffix
            r = catalog().get(k, {})
            q, f, o, g = bundle(k)
            tid = "off-" + re.sub("[^a-z0-9]+", "-", k.lower())
            url = r.get("来源", "https://huggingface.co/datasets/pixparse/docvqa-single-page-questions")
            version = re.search("/blob/([a-f0-9]{40})/", url)
            title = next(titles)
            yield dict(id=tid, topic=f"OFF-{i:02}", source_id=k, title=title, source_url=url,
                       version=version[1] if version else "train rows 0-9 / pinned by digest",
                       status="review" if i in (4, 12) else "pending",
                       ability=r.get("专项", check) if r.get("编号")==f"OFF-{i:02}" else check,
                       reason="原题提供可独立核验的" + check if i not in (4,12) else "有完整素材和原始逐项量表",
                       prompt="sources.bundle(source_id)[0] + adapter.prepare delivery contract",
                       inputs=len(f), inputs_sha256=digest(f), delivery=o,
                       oracle_sha256=digest({"prompt":q.encode(), "reference":encode(g)}),
                       reference=("领域开发/OFF/examples/ + delivery" if i in (4,12) else "adapter.reference using sources.bundle(source_id)"),
                       grader="blind.inspect_delivery + blind.record" if i in (4,12) else "adapter.grade", check=check,
                       limits="仅本地研究，原始素材使用和再分发须核对上游许可。见 HANDOFF.md",
                       upstream=r.get("判分入口",url))


def write(items):
    (HERE/"tasks.json").write_text("[\n"+",\n".join(json.dumps(t,ensure_ascii=False) for t in items)+"\n]\n",encoding="utf8",newline="\n")


if __name__=="__main__":
    items=list(records())
    write(items)
    for t in items:
        try:
            if t["status"]=="review":
                from blind import test_review
                t["validation"]=test_review(t["id"])
            else:
                t["validation"]=selftest(t["id"])
                t["status"]="ready"
            print(t["id"],t["status"],flush=True)
        except Exception:
            import traceback
            traceback.print_exc()
        write(items)
    if any("validation" not in t for t in items):
        raise SystemExit(1)
