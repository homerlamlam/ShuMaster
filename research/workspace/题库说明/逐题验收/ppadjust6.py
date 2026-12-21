from pathlib import Path as P
s=P('pp6.py').read_text(encoding='utf-8-sig')
s=s.replace('exec(s)',"""s=s.replace('if op not in allow:', '''if op in ('set_left','set_right','set_top','set_bottom'):continue
    if kind=='long'and op=='choose_title':env['choose_textbox'](0);continue
    if op not in allow:''')
exec(s)""").replace("replay6-","adjust6-")
P('pp6b.py').write_text(s)
