---
agent:
  timeout_sec: 600
---

points.ds 首行点数，其余每行 XYZ。按 NIST 正交距离平方和最小拟合球，保持原坐标和长度单位，交 [中心x,y,z,直径]，各项绝对误差≤1e-5。
Save output to answer.json.

<!-- Upstream: NIST L2 Public Domain | https://www.nist.gov/document/nist-l2-reference-pairszip -->
