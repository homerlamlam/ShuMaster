---
agent:
  timeout_sec: 1200
metadata:
  benchmark: SWT-Bench Verified
  instance_id: django__django-14089
  upstream: https://huggingface.co/datasets/eth-sri/SWT-bench_Verified_bm25_27k_zsp/blob/70675e4c5e43093a3e5e60cf6128f9757471ab40/data/test-00000-of-00001.parquet
  license: MIT / BSD-3-Clause
---
<issue>
Allow calling reversed() on an OrderedSet
Description

Currently, ​OrderedSet isn't reversible (i.e. allowed to be passed as an argument to Python's ​reversed()). This would be natural to support given that OrderedSet is ordered. This should be straightforward to add by adding a __reversed__() method to OrderedSet.
</issue>

<!-- ShuMaster local port -->
Please generate test cases that check whether an implemented solution
resolves the issue of the user (at the top, within <issue/> brackets).
Make sure to implement only test cases and don't try to fix the issue itself.

本地交付方式使用单个 pytest 文件 test_regression.py 代替补丁。可从 django.utils.datastructures 导入被测对象。只提交测试，不修改 Django。相同测试必须在旧版复现失败，并在修复版全部通过。
