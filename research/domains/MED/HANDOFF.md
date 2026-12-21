# MED 交接 · 2026-12-21

基线 58304e3，分支 feature/bank-med。只接入 [integration.csv](integration.csv) 中的 ready。新题 28 道均待总控整合，已有 MED-01 七题与 MED-07 一题不重复注册。整合后可自动评分 36 道，7 个专项至少 3 道。MED-04 与 MED-08 仍各缺 3 道自动题。

[coverage.csv](coverage.csv) 按专项计数。[inventory.csv](inventory.csv) 和 [tasks.json](tasks.json) 覆盖原 151 条扣除已接入 8 条，再加 13 条外部原例，共 156 条。28 ready、20 review、108 pending 互斥。review 中 7 道已准备输入和原量表，另 13 道只保留索引。无模型调用或真实成绩。请勿把盲评和自动分合并。所有媒体只作本机研究，不随代码分发。

## 离线运行

在总仓或本工作树的 research/domains/MED 中运行，Windows、Python 3.13.8、FFmpeg/ffprobe 9.0.2，NumPy 2.2.3、SciPy 1.17.1。OpenCV 5.1.0 和 DuckDB 2.0.1 从本领域 deps 加载。使用已有环境，不需全局安装。若当前进程无领域目录写权限，需在可写的离线测试进程运行。

```powershell
python -X utf8 check.py MED-06
python -X utf8 check.py
python -X utf8 build.py
```

check.py 串行跑指定专项或全部自动自测及已备齐的盲评输入、量表极值检查。build.py 只从已验收元数据刷新三个 CSV。不要使用 python -O。接入端用绝对路径加载 adapter.py，每次单独子进程，勿以作答目录作 Python 模块搜索路径。先读 tasks.json 并过滤 status。prepare(id, Path) 要求空目录，返回完整题面。只对作答者开放该目录，原件、量表、验收目录和源码均不挂载。grade(id, Path) 只对 ready 返回 score 和 detail，环境异常应另记。selftest(id) 用独立临时目录测空目录、只准备无交付、参考、关键错误。seconds 为本机单次离线秒数。所有 ready 的空交和原样交均为 0。明确禁止在宿主执行提交脚本。

目录从本仓父目录定位。题面索引 prompt 的 ../逐题验收 相对 题库说明/专项题库初版。A 为 题库说明/逐题验收，读取 extras.json、rows.json、raw、project6/cm、linux5。CACHE 为 领域开发/MED，asset 通常相对 CACHE，图表相对 A，FV 按材料哈希寻址。原题链接固定提交或数据快照，下载器和外部缓存不进 Git。需保留这两处离线原件，单独克隆分支不足以运行。

## 判分与复核

- MED-02、03 使用公开的 agentic_vbench_video_assembly 和 agentic_vbench_video_sequencing，而旧下载路径缺少 video_。压缩包核对 LFS SHA-256，再按 clips 校验每个 MP4。只发数字命名的原片。按上游答案用 concat stream copy 生成参考，原 judge.py 逐段在 25%、50%、75% 附近比对 SSIM。另核片段唯一、起点、完整来源长度、连续性和输出时长，容差分别 40、80、3、150 毫秒。边界多 2 秒、交换首尾来源均失分。原判分抽帧，不保证逐帧或音轨一致。帧率及音频探测见 media。不要统一转成 30 fps。
- MED-05 是 LibriSpeech dev-clean 真实语音和原转写，使用 HF 小样本镜像的 5 个独立录音，均来自同一说话人。标准 ASR 任务只适配文本交付，词级编辑距离。不能外推多语配音。原 SkillsBench 配音题仍待适配。
- MED-06 优先恢复 BYU–WSU 全场无声原片，约 793 MB，按上游 Dockerfile 校验哈希，使用原事件判分器和 solve.sh 中的 18 条记录。另从 MVBench perception.zip 范围读取 5 条原视频，核 CRC 和哈希，原问题和数字选项来自 action_count.json。计数错选及排球错误比分均为 0。原复判题其余 18 条仍缺验收，部分单片 2.7 至 10.8 GB，本轮未缓存。长片仅检查流信息、开头解码及哈希，未做全程观看。
- MED-07 使用 Three 0.175.0、Node 20 执行上游可信 oracle 与独立 gen_ground_truth.mjs 生成本地 OBJ，按上游双向最近点平均距离门槛验收，错轴为 0。顶点指标不保证拓扑正确。另用 Pointcept S3DIS 的 Area_1 三间原始房间做标准语义分割，仅交付坐标与颜色，按 [Pointcept 类序](https://github.com/Pointcept/Pointcept/blob/main/configs/s3dis/semseg-pt-v3m1-0-base.py) 计算单室非空并集类别 mIoU。标签循环移位为 0。不同于全数据集汇总分。
- MED-09 选 customized_1800，输入图与目标图不同。Python 只在无网单核 QEMU 中以 guest 执行，过滤共享 chart6.gz 中的 work 内容。使用 Agg 和 DejaVu Sans。参考特征由 python chart.py pie_66 bar_248 scatter_82 从第三方原脚本生成到 CACHE，重建仅在缓存遗失时需要。每次自测启动两次虚拟机，建议为单题预留 360 秒。按柱宽高、扇区角度或散点坐标及颜色数组顺序比较数据，另比较轴标题、标签和对象数，画面用 64×64 RGB 平均绝对差线性扣分，差值 30 封顶。此为本地确定性代理分，等价但对象顺序不同可能失分，图像细节可能遗漏，非官方模型评审分。仅适合正常作答，未防御伪造来宾输出。

## 盲评流程

仅对 review 且有 asset 的任务 prepare。MED-04 三道为 Einaudi、Late Night 和 TED，原片 AV1/AAC，核对实际时长、音轨与开头解码。MED-08 四道使用原始 brief、锁文件、音轨与所需字体，按 materials.json 验哈希。已用 npm ci --ignore-scripts 在 CACHE/remotion 备好 Remotion 4.0.535 与 React 19.1，复制到作答目录。使用隔离渲染器提供 Chromium、FFmpeg 与项目所列字体，按 output-spec.json 的 frames/fps 决定交付时间，不能按四舍五入的宣称时长截断声音。未复建平台 task-render、未运行参评工程或完成实际成片盲评。

```powershell
python -X utf8 review.py med-av-ted
python -X utf8 review.py med-av-ted --votes decisions.json
```

首条只给评审员查看量表及 votes 模板。将 votes 内层对象另存于作答目录外，按每条陈述是否成立填 true 或 false。负权违规条目成立即扣分。FV 按必评镜头属性内所有问题通过计一项。第二条是人工判断后的本地汇总，独立于 grade。已用全满足、全不满足的布尔记录测试汇总器，未把测试记录当人工评价。创意题没有可替代人工判断的参考交付，故无自动正例分数。
