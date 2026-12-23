---
agent:
  timeout_sec: 600
---

在给定 ACC 仿真器上调参。提交 pid_speed 和 pid_distance 两个对象，每个含 kp,ki,kd，绝对值≤10000。按原输入复演150秒，前30秒 3→27 m/s 用时<10s、峰值<31.5，25–30秒均速距30小于0.5。30–60秒 follow 间距≥0.9(10+1.5v)，50–60秒至少5个跟车采样且距离 MAE<2m。全程距离>5m、加速度[-8,3]、速度非负。
Save output to answer.json.

<!-- Upstream: SkillsBench Apache-2.0 | https://github.com/benchflow-ai/skillsbench/blob/55bfe693f2a19f6b2f29aca3f54fe98b9d994668/tasks/adaptive-cruise-control/task.md -->
