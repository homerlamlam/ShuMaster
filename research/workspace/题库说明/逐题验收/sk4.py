from grab import *
def root(k):return next(r[14]for r in R if r[5].startswith(k+':')).split('/blob/')[0]+'/blob/'+tree[k][0]+'/'
def skfiles():return [root('SK')+s for s in tree['SK'][1] if s.endswith('.csv')and s.startswith('results/final_results/')or s=='config/benchmark_config.yaml']
if __name__=='__main__':run(skfiles()+[root('WB')+'src/tools/toolkits.py'])
