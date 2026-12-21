from pathlib import Path as P
s=P('ad6b.py').read_text().replace("self.tools=tools","self.tools=tools;self.user_tasks={}").replace("def register_user_task(self,cls):return cls","""def register_user_task(self,cls):
  if cls.__name__.startswith('UserTask'):
   cls.ID='user_task_'+cls.__name__[8:];self.user_tasks[cls.ID]=cls()
  return cls""").replace("'ad6b',900","'ad6c',900").replace("'py3-six'","'py3-six','py3-idna','py3-requests','py3-urllib3','py3-certifi','py3-charset-normalizer'")
P('ad6c.py').write_text(s)
