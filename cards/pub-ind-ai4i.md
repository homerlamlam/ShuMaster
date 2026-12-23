---
agent:
  timeout_sec: 600
---

根据 train.csv 末列目标训练，按 test.csv 行序提交一维预测数组。预测机器故障0/1，Type L/M/H 编为0/1/2，得分100×正类F1/基准F1。基准为64树随机森林 seed=42，满分100。
Save output to answer.json.

<!-- Upstream: UCI CC BY 4.0 | https://archive.ics.uci.edu/static/public/601/ai4i+2020+predictive+maintenance+dataset.zip -->
