---
agent:
  timeout_sec: 600
---

Find the value of $a_2+a_4+a_6+a_8+\ldots+a_{98}$ if $a_1$, $a_2$, $a_3\ldots$ is an [[arithmetic progression]] with common difference 1, and $a_1+a_2+a_3+\ldots+a_{98}=137$. Show that it is 093.
读取 input.json，交付 answer.json（UTF-8 JSON）。提交精确证明证书。rows 每行表示各变量系数和末尾常数，线性式等于0。证明 goal 等于若干行的线性组合，交付 [行号从0起,分子,正分母] 三元组数组。

<!-- Upstream: https://github.com/facebookresearch/miniF2F/blob/e4f113090ad82d64f8ce064d2f55b613a9b6bded/informal/test/aime_1984_p1.json -->
