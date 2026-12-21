from pathlib import Path as P
s=P('ad6d.py').read_text().replace("class Loader(yaml.SafeLoader):pass","""class Loader(yaml.SafeLoader):
 yaml_implicit_resolvers={k:[r for r in v if not r[0].endswith(':timestamp')]for k,v in yaml.SafeLoader.yaml_implicit_resolvers.items()}""").replace("'ad6d',900","'ad6e',900").replace(" for call in calls:"," for call in calls:\n  shorter=copy.deepcopy(env)").replace("env!=pre]","env!=pre,judge(shorter),shorter==env]")
P('ad6e.py').write_text(s)
