from extra import *
jobs=hfj('KRA','^workload/(archeology|astronomy|environment|legal|wildfire).json')+hfj('SK','jsonl|README.md')+gitjobs('SO','^README.md|src/socbench/(index|sampling).py')+gitjobs('GIF','dataset_configurations.csv')+gitjobs('GR','^grid2op/data/l2rpn.*config.py')+gitjobs('BO','^testcases/[^/]+/models/config.json')
jobs+=hfj('CAD','parquet$')+hfj('CM','preview.*parquet$')
with cf.ThreadPoolExecutor(5) as ex:list(ex.map(get,jobs))
print('done')
