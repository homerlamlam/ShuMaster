---
agent:
  timeout_sec: 600
---

根据 train.csv 末列目标训练，按 test.csv 行序提交一维预测数组。预测非负建筑仿真负荷，X1..8依次是紧凑度、表面积、墙面积、屋顶面积、高度、朝向、玻璃面积占比、玻璃分布，得分100×基准MAE/MAE。基准为64树随机森林 seed=42，满分100。
Save output to answer.json.

<!-- Upstream: UCI CC BY 4.0 | https://archive.ics.uci.edu/static/public/242/energy+efficiency.zip -->
