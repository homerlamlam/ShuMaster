# 本机运行说明

首选方式是将 [项目链接](https://github.com/homerlamlam/ShuMaster) 与 [README](README.md) 中的提示词交给本机 Agent。固定入口为 `python -B doctor.py`，支持 `--no-open`。不需要安装全局 Skill 或启动命令文件。脚本返回 LOCAL_REPORT 链接并保留一个本机临时进程。若子进程被平台自动关闭，需要允许 Agent 在本机保留这个进程。

## 静态体检

查看 health/时间编号/ 下的 index.html 和 audit.json。离线文件只能查看。可操作报告使用本机临时网址。服务仅在本机监听，关闭页面且没有任务约 15 分钟后退出。服务地址存于同目录的 session.url.txt，仅限本机使用。不会上传个人报告。

按真实路径合并别名，读取常见个人和共享目录、Codex 与 Antigravity 内置技能、最近 Codex 桌面会话插件清单或本地启用配置、Claude 已登记插件。这个总数和客户端实际可见数量可能不同。自定义目录和部分项目私有技能可能遗漏。

Codex 会话和归档、Claude 项目日志与 Gemini 标准会话仅识别部分结构化读取、注入及调用记录。合并同一主会话与子任务。Antigravity 数据库只读识别部分线索。按目录排除已知测试，手动操作仍可能混入。没有记录不表示没有使用。使用次数也不能证明成绩改善。

## 选择试卷

网页只列出已发现的客户端。存在多个时请明确核对。使用 Antigravity 时务必指定该账号支持的模型 ID，示例值 gemini-4-neon-medium 可以修改。其他客户端可使用其默认模型。缺少 uv、ffmpeg、ffprobe 或 Git 时网页提示所缺项。使用原生登录，不要求单独提供 API Key。

三种卷型 screen、quick、pro 分别有 3、23、30 题。每题开关各答一次，另有两次探针。网页默认单并发。点击确认才开始执行，运行时可刷新。停止后续作答会让当前步骤先结束，已发出的模型调用仍会计入用量。浏览器关闭不会取消运行。重新启动体检会创建另一份报告和链接，旧链接仍在服务期时可以恢复查看。错误日志在 runs/运行编号.log，原始追踪留在 runs/运行编号/trace，请勿公开。失败不会自动重试或自动扣费续跑。

成功后页面提供一图流、逐题报告与回传包，保存在 runs/编号/report 与 runs/编号/编号-return.zip。分享前检查 Skill 名称和模型字段。不同卷型的分数不能直接混排。

开发者可运行 `python -B run30.py audit` 仅生成离线文件，或加 `--view` 打开交互报告。自动测试请使用 `python -B -m unittest discover`。三卷命令行接口仍支持 check、probe、run 与 resume，运行和恢复必须指定 --form。残缺会话不自动续跑。
