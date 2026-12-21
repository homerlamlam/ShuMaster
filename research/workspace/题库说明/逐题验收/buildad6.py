from pathlib import Path as P
s=P('ad6.py').read_text(encoding='utf-8-sig').replace("'base_tasks.py',","'base_tasks.py','strenum.py','task_suite/task_combinators.py',").replace("'ad6',900","'ad6b',900")
P('ad6b.py').write_text(s)
