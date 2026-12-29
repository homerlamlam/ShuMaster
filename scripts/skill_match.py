"""Match local Skills to suitable public benchmark forms without spending quota."""

import re

DOMAIN_RULES = (
    ("sheets", "Excel 与数据处理", re.compile(
        r"(?i)\b(?:xlsx?|spreadsheets?|excel|csv|pivot|workbook|openpyxl|pandas)\b|表格|数据透视|工作簿|电子表格"
    )),
    ("office", "文档与演示", re.compile(
        r"(?i)\b(?:pptx?|docx?|slides?|powerpoint|presentation|offer[\s-]?letter|word[\s-]?doc)\b|演示文稿|幻灯片|文档排版|报告生成"
    )),
    ("video-screen", "视频剪辑 · 极速", re.compile(
        r"(?i)\b(?:ffmpeg|ffprobe|mp4|mov|mkv|captions?|subtitles?|video[\s-]?(?:edit|cut|trim|render|silence)|remotion|hyperframes|oil[\s-]?studio)\b|剪辑|录屏|字幕|去静音|短视频|成片"
    )),
    ("med", "媒体与内容制作", re.compile(
        r"(?i)\b(?:audio|whisper|transcrib\w*|media|podcast|broadcast|voiceover)\b|音频|转写|口播|配音|媒体"
    )),
    ("fin", "金融与经济", re.compile(
        r"(?i)\b(?:finance|financial|accounting|invoice|gdp|econom\w*|valuation|portfolio|dcf|stock|equity|revenue|audit[\s-]?ledger)\b|金融|财报|财务|经济|发票|估值|量化|回测"
    )),
    ("sec", "网络安全", re.compile(
        r"(?i)\b(?:security|sbom|cve|vulnerab\w*|pentest|exploit|owasp|threat|malware|forensic|spdx|trivy|syft)\b|网络安全|漏洞|安全审计|渗透|加密"
    )),
    ("sci", "自然科学", re.compile(
        r"(?i)\b(?:science|scientific|physics|biology|chemistry|astronomy|exoplanet|raman|spectrum|lab[\s-]?unit|climate|mars)\b|科学|实验数据|光谱|化学|物理|生物|天文"
    )),
    ("ind", "工业与物理系统", re.compile(
        r"(?i)\b(?:manufacturing|industrial|energy|power[\s-]?flow|grid|unit[\s-]?commitment|cad|robotics|plc|scada|circuit|pcb|hvac)\b|工业|制造|电网|电力|硬件|机器人|建筑平面"
    )),
    ("mat", "数学与运筹学", re.compile(
        r"(?i)\b(?:math\w*|algebra|calculus|theorem|proof|linear[\s-]?program\w*|optimiz\w*|scheduling|sequencing|operations[\s-]?research)\b|数学|运筹|排班|排程|最优化|证明"
    )),
    ("code", "编程与算法", re.compile(
        r"(?i)\b(?:algorithm|tfidf|cache[\s-]?replay|python|regex|rust|golang|benchmark[\s-]?code|performance[\s-]?optimiz)\b|算法|编程|正则|性能调优"
    )),
)

GENERAL_DEV_RE = re.compile(
    r"(?i)\b(?:coding|code[\s-]?review|refactor\w*|debug\w*|tdd|unit[\s-]?test\w*|typescript|javascript|react|nextjs|vue|git|pr|branch|software|karpathy|lint\w*)\b|重构|调试|代码|测试驱动|开发规范|分支"
)

LOW_FIT_EXTERNAL_RE = re.compile(
    r"(?i)\b(?:notion|figma|canva|slack|gmail|calendar|google[\s-]?(?:drive|docs|sheets|slides)|jira|linear|stripe|zapier|supabase|vercel|cloudflare|browser|playwright|puppeteer|chrome[\s-]?devtools|obsidian|wechat|feishu|lark|dingtalk)\b|小程序|微信公众号|云开发|浏览器|公众号"
)

LOW_FIT_META_RE = re.compile(
    r"(?i)\b(?:using[\s_-]?superpowers|brainstorm\w*|writing[\s-]?skills|"
    r"skill[\s-]?creator|skill[\s-]?installer|plugin|theme|swarm|orchestrat\w*|"
    r"conversation|automation|migrate[\s-]?(?:agent|workflow)|mcp[\s-]?app|"
    r"frontend[\s-]?design|ui[\s-]?design|ux|beautify)\b|"
    r"头脑风暴|写技能|插件管理|主题配色|UI 设计|视觉设计|口播稿|封面设计"
)

FORM_TO_PUBLIC = {
    "sheets": ["sheets", "off"],
    "office": ["office", "off"],
    "video-screen": ["video-screen", "med"],
    "med": ["med", "video-screen"],
    "fin": ["fin"],
    "sec": ["sec"],
    "sci": ["sci"],
    "ind": ["ind"],
    "mat": ["mat"],
    "code": ["code", "dev"],
}


def match_skill(row: dict) -> dict:
    """Return benchmark fitness and recommended public forms for a scanned Skill row."""
    haystack = " ".join(
        str(row.get(k) or "")
        for k in ("name", "declared_name", "plugin", "description")
    )
    name_text = " ".join(str(row.get(k) or "") for k in ("name", "declared_name"))

    if row.get("group") == "系统":
        return {
            "fit": "低",
            "forms": [],
            "note": "客户端内置系统 Skill，通常不建议单独跑分；"
                    "关注其是否占用目录预算即可。",
        }

    matched_forms = []
    matched_labels = []
    for key, label, pattern in DOMAIN_RULES:
        if pattern.search(name_text) or (
            key not in ("code",) and pattern.search(haystack)
        ):
            for candidate in FORM_TO_PUBLIC[key]:
                if candidate not in matched_forms:
                    matched_forms.append(candidate)
            matched_labels.append(label)

    # Process and external tools rarely map directly to offline verifiers.
    is_external = bool(LOW_FIT_EXTERNAL_RE.search(haystack))
    is_meta = bool(LOW_FIT_META_RE.search(name_text))

    if is_meta and not matched_forms:
        return {
            "fit": "低",
            "forms": [],
            "note": "流程或设计能力难以直接判分，请先明确要检验的具体交付物。",
        }

    if is_external and not matched_forms:
        return {
            "fit": "低",
            "forms": [],
            "note": "依赖外部服务/浏览器/MCP 环境，离线无网题库无法验证效果，"
                    "不建议盲目花额度跑分。",
        }

    if matched_forms:
        if is_external:
            return {
                "fit": "中",
                "forms": matched_forms[:2],
                "note": f"部分匹配「{'、'.join(matched_labels[:2])}」，"
                        "但依赖外部环境时离线得分可能偏低。",
            }
        return {
            "fit": "高",
            "forms": matched_forms[:2],
            "note": f"可直接用「{'、'.join(matched_labels[:2])}」"
                    "公开卷做客观配对验证。",
        }

    if GENERAL_DEV_RE.search(haystack):
        return {
            "fit": "中",
            "forms": ["code", "dev"],
            "note": "工程维护、重构和回归测试可用 dev 卷，算法与性能优化可用 code 卷。"
                    "留意开启组是否实际读取。",
        }

    return {
        "fit": "低",
        "forms": ["screen"],
        "note": "未命中明确离线题库领域，建议先看静态体检结果，"
                "或仅在确需验证通用增益时用 screen（3 题）小规模试测。",
    }
