---
agent:
  timeout_sec: 1200
metadata:
  benchmark: Aider Refactor Benchmark
  instance_id: graph_MigrationGraph_iterative_dfs
  upstream: https://github.com/Aider-AI/refactor-benchmark/tree/c90dfb67d829f4da2759955a69111fc5f3b0e0fd/refactor-benchmark/graph_MigrationGraph_iterative_dfs
  license: Apache-2.0 / BSD-3-Clause
---
# Refactor MigrationGraph.iterative_dfs

Refactor the `iterative_dfs` method in the `MigrationGraph` class to be a stand alone, top level function.
Name the new function `iterative_dfs`, exactly the same name as the existing method.
Update any existing `self.iterative_dfs` calls to work with the new `iterative_dfs` function.

<!-- ShuMaster local port -->
请直接修改当前目录的 graph.py。交付该文件，无须安装或运行完整项目。
