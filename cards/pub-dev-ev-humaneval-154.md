---
agent:
  timeout_sec: 600
---

def cycpattern_check(a , b):
    """You are given 2 words. You need to return True if the second word or any of its rotations is a substring in the first word
    cycpattern_check("abcd","abd") => False
    cycpattern_check("hello","ell") => True
    cycpattern_check("whassup","psus") => False
    cycpattern_check("abab","baa") => True
    cycpattern_check("efef","eeff") => False
    cycpattern_check("himenss","simen") => True

    """


当前目录对应项目根目录或 /app。仅收取以下相对路径，其他输入由判分器复原。
solution.py

<!-- Upstream: DEV EV:HumanEval/154 | https://huggingface.co/datasets/evalplus/humanevalplus/blob/d32357cf319e50e9c8d8dab5ea876c72b0fd321b/test.jsonl -->
