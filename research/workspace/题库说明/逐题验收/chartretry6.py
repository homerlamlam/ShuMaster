from pathlib import Path as P
s=P('chartvm6.py').read_text(encoding='utf-8-sig')
s=s.replace("if not k.startswith('CM:'):continue","if k not in ['CM:direct_600/tree_4','CM:customized_1800/tree_49']:continue").replace("boot(a,'chart6'","boot(a,'chart6b'")
P('chart6b.py').write_text(s)
