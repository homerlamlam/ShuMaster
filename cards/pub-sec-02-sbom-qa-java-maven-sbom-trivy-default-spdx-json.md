---
agent:
  timeout_sec: 600
---

核对两份 SPDX 的 packages，以 [name,versionInfo] 原样去重，忽略无名称项，缺版本用空字符串。提交对象，missing 数组列仅 reference 有的二元组，extra 数组列仅 tool 有的二元组。版本变化分列两侧，顺序不限，完全匹配计分。差异本身不能证明存在漏洞。
输入文件 reference.json, tool.json。仅交 UTF-8 JSON 文件 answer.json，不执行任何外部操作。

<!-- Upstream: SPDX CC0-1.0 | https://github.com/nokia-steward/SBOM-QA/blob/7ddce3515d6456927056f84bf7972e0b14677bec/Java_Maven/SBOM/trivy-default.spdx.json -->
