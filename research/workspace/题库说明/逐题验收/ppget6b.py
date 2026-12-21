from pathlib import Path as P
s=P('ppget6.py').read_text(encoding='utf-8-sig')
s=s[:s.index(' for l in path')]+s[s.index("if __name__"):]
exec(s)
