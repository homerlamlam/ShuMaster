---
agent:
  timeout_sec: 600
---

Show that for any natural number $n$, 12 divides $4^{n+1} + 20$.
读取 input.json，交付 answer.json（UTF-8 JSON）。提交精确证明证书。以 4^(n+1)+20=12k 归纳，给出 n=0 的整数见证 base，以及递推 k′=factor*k+offset 的两个整数，提交三字段对象。每个整数也可用整数数组之和表示。

<!-- Upstream: https://github.com/facebookresearch/miniF2F/blob/e4f113090ad82d64f8ce064d2f55b613a9b6bded/informal/test/induction_12dvd4expnp1p20.json -->
