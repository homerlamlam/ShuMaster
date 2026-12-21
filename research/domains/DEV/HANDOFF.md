# 软件工程专项接入说明

以同目录的 [tasks.json](tasks.json) 为唯一新增清单及逐题明细，[coverage.csv](coverage.csv) 将 58304e3 的 8 道旧题单列。总控只取 status 等于 ready 的行。其余用于工程排查，不能进入试卷或算作覆盖。所有修改限定在 research/domains/DEV 内。无公共注册表变更，不需要主程序补丁。

## 本批范围与复盘

新增 26 道，加上原有 8 道共 34 道。DEV-01、05 各 5 道，其余各 3 道。原有 8 道按基线计数，本次未重复注册或复测。若统一扩至 5 道，还差 16 道。后续可先补写入和事务题，本批 Spider 只测实际查询结果。

- Sphinx 原项目通过 8/10，失败项与上游标出的两条一致。参考补丁通过 10/10，关键错误补丁通过 8/10。
- 视觉稳定性题原项目与空交通过 2/6，参考交付通过 6/6，恢复旧主题组件后通过 5/6。
- React 性能题上游参考在本机通过 10/11，切换高级页签后 500 ms 未检出内容。adapter.samples 在 React 水合后启用按钮，并用轻量统计函数替换 mathjs。保留真实面板、测试标识和原判断窗口。修订参考通过 11/11，恢复旧结算路由后仅结算耗时失败。原项目和空交均通过 8/11，三项失败涉及结算耗时、重渲染和首包。四组串行开机本次共约 50 分钟，宿主负载会影响复验耗时。
- 先用 environment.py 核对本机文件，再导入题目。清单内的 reference 用于定位参考来源，实际参考与反例由 adapter.samples 生成。请勿将参考代码所在目录提供给作答者。

## 离线接入

Windows 64 位，作者环境 Python 3.13.8。默认从当前仓库的父目录寻找 题库说明 和 领域开发。非并列安装时将 SHU_DEV_ROOT 设为含这两个目录的绝对路径。整个调用在受信任的独立判分进程完成，作答者只获得 prepare 返回的题面和作答目录。不要向作答者暴露代码仓、原件库、临时层或判分输出流。

从已整合仓库根目录执行以下 PowerShell 命令。首次使用先检查离线环境。工作目录必须有 DEV 缓存写权限。使用 -B 避免在共享目录产生字节码。

~~~powershell
Push-Location research/domains/DEV
python -B -X utf8 environment.py
python -B -X utf8 -m unittest -v test_adapter
python -B -X utf8 -c "import adapter; print(adapter.selftest('dev-tb-regex-log'))"
Pop-Location
~~~

可在任意当前目录以 importlib.util.spec_from_file_location 加载 adapter.py。接口无需包安装，也不依赖 Git 工作树名称。

- prepare(task_id, workdir) 要求一个已存在的空 pathlib.Path。按题号还原项目或输入，返回完整原题及交付路径。容器路径均映射为作答根目录。部分题只需写一个新文件。上游题面中明确提供的示例属于输入。
- grade(task_id, workdir) 只取 files 内的结果文件，每个最多 2 MB。重建独立的基础项目、数据与上游判分器。模型无权替换外部判分器。原题明确要求提交自测时，其自测可随交付一起运行。返回 score 和 detail。只给全通过的交付 100 分，失败或跳过任一项为 0 分。缺失依赖、虚拟机异常、收集数变化和不可信的结果报告抛异常。总控应保留异常并复核，不得换算为模型零分。
- selftest(task_id) 依次新建临时目录复跑原始、参考、错误和空交，逐一走公开接口。成功返回四组结果，失败抛异常。VM 测试可能持续数分钟，浏览器任务更久。配置充分的进程超时。

## 复验与资源

[environment.json](environment.json) 保存依赖、原始索引、仓库快照、工具和原测的 SHA-256。[browser.json](browser.json) 记录浏览器层。原始软件工程 CSV、逐题验收/raw、rows.json、extras.json、project6、linux5 与 linux5/sw 沿用已有只读资料。外部补包只写入 领域开发/DEV/deps 和 frontend。首次准备缺失的新依赖可联网执行 python -B -X utf8 environment.py --fetch，运行后必须重新验证摘要。不下载原有公共资料。无锁的上游 Express 服务首次解析得到的 package-lock.json 也需保留，重新解析可能改变依赖。切勿为了让不一致的环境通过检查而重新记录摘要。

- 基础镜像为 QEMU TCG 单 vCPU、无网卡、无宿主共享盘、临时 initramfs、guest 用户、OpenBLAS 和 OMP 各单线程。普通题 1024 MiB，Rust 与 D3 2048 MiB，Next.js 3072 MiB。只开放客体自身的浏览器回环。模型提交的 Python、SQL、编译结果及前端脚本均在客体运行。宿主仅负责复制、打包和解析报告。客体是一次性判分环境，未针对主动篡改同一客体内的测试进程进行对抗加固。
- pytest 使用逐题固定入口并核对 JUnit 运行数。默认 python3 -m pytest -q --tb=short -p no:cacheprovider -o addopts= --junitxml=/tmp/result.xml /tests/test_outputs.py。Sphinx 先执行 git apply --no-index /test.patch，随后逐个指定官方测试 ID。SQLite 只在内存反序列化数据库，限制 SQL 操作、行数、字段长度及指令步数。Spider 仅核对一个实库，不保证所有等价语义，也不证明能处理事务。
- EvalPlus 使用原始 check 的完整输入和增强断言，计为一个测试组。此类函数题适合专项诊断。DS:299 来自 [DS-1000 快照](https://huggingface.co/datasets/xlangai/DS-1000/blob/5971d92ccc491efd513c72e5f80e1e97a07a269b/test.jsonl)，执行原 test_execution 和 test_string。SWE-Skills-Bench 没有随本地索引提供标准实现，使用 references.py 独立编写参考交付，题目和验收来自上游。Python 打包、CI 模板归构建，HELM 归机器学习，原题号不变，不重复计入 DEV-10。
- 实际测试数和各组通过数记录在 tests 和 passed。base 是 prepare 后未改动，empty 是完全空目录，reference 为参考交付，wrong 为关键变异。两类未答在许多题里会通过文件存在或输入完整性测试。只要没有全过就不给分。
- 原题编号、来源 URL、来源版本、基础提交、考查理由、环境、交付路径、参考入口、反例与限制见每条对象。非仓库题以 source_version 固定上游版本。仓库输入只还原普通文件，每个至多 4 MB，不展开符号链接与 Git 历史。原始题面及答案留在本机外部，遵守各来源使用条件。本批没有调用模型，也没有按 Skill 日志、历史成绩、难度或重复度筛除旧题。

## 独立串行入口

~~~powershell
python -B -X utf8 serial.py dev-tb-llm-inference-batching-scheduler
python -B -X utf8 serial.py dev-tb-cancel-async-tasks
python -B -X utf8 serial.py dev-sb-data-to-d3 --case reference
python -B -X utf8 serial.py dev-sb-fix-visual-stability --wait-memory 4
python -B -X utf8 serial.py dev-sb-react-performance-debugging --wait-memory 4
~~~

每次只跑一道。--wait-memory 单位为 GiB，需要宿主 psutil。浏览器和计时题采用固定虚拟时钟。成本模型与真实耗时分开，React 性能不作跨硬件外推。Next.js 使用私有 npm 归档，逐包核验完整性，客体执行 node node_modules/next/dist/bin/next build 和 start。独立流程不在宿主启动服务。公开 selftest 每次都启动全新的虚拟机。verify.py 的批量模式仅供维护者验证受信任的参考和反例，在同一次开机内用独立目录和子进程，严禁混入模型提交。使用 python -B -X utf8 verify.py '^SP:' 复验指定来源。assemble.py 从已验收的本机摘要和原清单重建本目录元数据，不启动测评。更改环境或验收逻辑后须先重验相关题目。
