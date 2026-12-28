---
agent:
  timeout_sec: 1200
metadata:
  benchmark: SWE-bench-Live
  instance_id: delgan__loguru-1236
  upstream: https://huggingface.co/datasets/SWE-bench-Live/SWE-bench-Live/blob/dab87cb04e8200db52ed385e6cb91af853a29595/data/verified-00000-of-00001.parquet
  license: MIT
---
How to escape `\` before tag
In my server application, i'm using loguru logger to log messages from client. But in some case, the log failed with the error: https://github.com/nonebot/adapter-onebot/issues/74 `ValueError: Closing tag "</le>" has no corresponding opening tag`

Here is the example of the case:

```python
message = r"\\<le>test</le>"
logger.opt(colors=True).info(message)
```

It seems double `\` cannot escape the escape before tag according to the ansi parser. how can i escape this message currectly?

https://github.com/Delgan/loguru/blob/e1f48c91cf2646b6429020f784881cd200663114/loguru/_colorizer.py#L223-L232

<!-- ShuMaster local port -->
请在当前目录的 loguru/_colorizer.py 中实现上述行为，其他项目文件不在本次交付范围内。
