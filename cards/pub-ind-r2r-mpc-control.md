---
agent:
  timeout_sec: 600
---

按 system_config.json 与原模拟器设计六段卷材控制器，第三段0.5秒由20变44N。提交对象 horizon_N (3..30整数)、Q_diag(12)、R_diag(6)正权重数组、初始参考点 Euler 离散 A_matrix(12×12)、B_matrix(12×6)，绝对误差分别<0.01、0.001；连续 CARE 增益 K_lqr(6×12)，相对1e-4 绝对1e-5。采用原参考的无限时域反馈 u_ref-K(x滤波-x_ref)，速度 EMA 新值权0.05、张力不滤波，种子42复演5.1s，张力严格(5,50)N，末20% MAE<2N，第三段进入±1.2N稳定时间<4s。
Save output to answer.json.

<!-- Upstream: SkillsBench Apache-2.0 | https://github.com/benchflow-ai/skillsbench/blob/55bfe693f2a19f6b2f29aca3f54fe98b9d994668/tasks/r2r-mpc-control/task.md -->
