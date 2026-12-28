# 真实客户端统计修复 Implementation Plan

> 历史计划，保留当时的实现依据和未核实项。下方待办不会授权真实扫描或触发发布。当前流程见[执行协议](../../../AGENTS.md)和[开发指南](../../CONTRIBUTING.md)。

**目标**　按同一观察范围核对发现、清单、读取、预算四类事实。以 5cdd4e8 为基线。验收用脱敏的结构断言和局部汇总，不将个人资料入库。

**分工与实现**　各适配器只产出可核对的事实。Audit 负责归属和去重，按端区分共享来源与实际活动。保留 schema 2 和旧报告的读取能力，改变统计范围或解析版本时不生成误导性历史增减。使用 Python 3.11+、unittest、离线 Chrome 和三平台 CI。

## 研究依据与边界

- [Python Zstandard](https://docs.python.org/3.14/library/compression.zstd.html) 和 [backports.zstd](https://pypi.org/project/backports.zstd/) 提供流式接口。3.14 优先用标准库，较早版本可以使用已安装的可选回移包。没有解码器时保持可用，明确标明未读数量。
- [Antigravity 技能](https://antigravity.google/docs/skills/) 和 [CLI 更新记录](https://antigravity.google/docs/changelog/?tab=cli&version=1.1.11) 提供来源与存储线索。[SQLite URI](https://www.sqlite.org/uri.html) 说明只读与 immutable 的约束。
- [Claude Skills](https://support.claude.com/en/articles/12512180-use-skills-in-claude) 与 [VS Code Skills](https://code.visualstudio.com/docs/agents/reference/agent-skills-reference) 区分声明、启用和使用。[VS Code 配置文件](https://code.visualstudio.com/docs/configure/profiles) 有各自的配置范围。
- 日志布局来自本地只读核对。Codex 有明文、压缩、归档、跨线程副本和工具包装。Antigravity 两端会话库有 steps 与 gen_metadata，桌面 transcript 使用 created_at 和 GENERIC 终态，部分没有调用 ID。以上均为版本相关观察，未知结构保留覆盖缺口。保留已有 Claude Code、Gemini CLI、Cursor 和其他标准目录支持。

## 约束与复审重点

静态体检不自动安装依赖、不启动模型、不执行日志命令、不修改客户端存储。公开测试只用合成样本。日志声明的任意路径不能触发文件读取。压缩文件损坏、数据库正在写入、条件扩展、同名副本、跨端共享均要有反例。不要把无简介、缺历史或未知上限解释为超限、闲置或可节省额度。

## 逐项实施与验收

1. **Codex 调用与回执**　`health_codex.py`、`codex_receipts.py`、`audit_metrics.py`。
   - [x] 在 `test_codex_receipts.py` 复现外层 JS、多文件 PowerShell、路径空格、换行、转义 JSON、输出前缀和条件短路。
   - [x] 将候选请求和回执关联，通过已发现文档的内容特征确认包装器里的成功读取。打印、显式错误、仅有路径、无对应正文不升级。禁止缓存输出正文。
   - [x] 运行新套件和 test_parsers、test_metrics，保留直接命令及旧日志兼容。
2. **压缩历史**　`health_sessions.py`、`health_clients.py`、`health_codex.py`、`scan_cache.py`。
   - [x] 用 `test_rollout_compression.py` 验证明文与压缩重复、归档和活动优先级、排除跑分、未知头、空文件、损坏和无解码器。
   - [x] 仅支持已识别的 Codex 压缩格式，流式解压，单文件隔离失败，避免持久化解压内容。记录扫描、不可读、排除数量，解析能力变化时不能借用不适用的缓存。
   - [ ] 在有、无解码器的 Python 环境分别跑纯标准库测试，比较冷、热及无缓存。
3. **Antigravity**　`agy_storage.py`、`health_agy.py`、`health_clients.py` 的 other。
   - [x] 用 `test_agy_history.py` 复现缺调用 ID、同一步重放、不同步同路径、错误终态、裸时间、仅工具输出含跑分标记、活动 WAL 和旧版结构。
   - [x] 按端和会话配对数据库及 transcript。按步骤验证读取工具、路径、成功和本地日期，按端选择最近清单，合并归一后的实际路径和已知镜像。清单正文字符数独立于配额。
   - [x] 用 test_agy_history、test_discovery、test_parsers 核对会话计数和失败降级。
4. **桌面发现**　`health_desktop.py`、`platform_utils.py` 和 discover。
   - [x] 用 `test_desktop.py` 构造 Windows 应用包、常规安装、macOS、Linux 数据根与扩展声明，核对重复、越界、坏配置和只有空目录的客户端。
   - [x] Claude Desktop 与 Claude Code 分开。VS Code 记录 chatSkills、条件与明确的禁用证据。Cursor 痕迹与已检测客户端分开。缺少会话证据的条目保持未知，禁止自动清理与错误定向跑分。
   - [x] 核对单条配置、聚合计数和脱敏结果。
5. **汇总与展示**　`health.py`、`web_report.py`、`dashboard.py`、离线页面与 `test_agent_metrics.py`。
   - [x] 核对各端候选、清单、读取事件与会话、近期不同条目、禁用状态和上下文单位。共享条目仅在全局计一次，允许跨端显式路径的读取。
   - [x] 修正配置来源标签。缺解码器、覆盖不完整和无适配器须可识别。旧报告继续可读，范围与解析能力不同暂停增减判断。
6. **集成验收**。
   - [ ] 重建 manifest，执行 doctor.verify、run30.verify_files、完整 unittest、浏览器回归和 Windows/macOS/Linux CI。
   - [ ] 本机无缓存重扫，对照原快照的文件集合、已匹配事件和新发现项，按调用逐项解释差额。实测数据与脚本留在独立报告目录，仓库内不含用户历史。
