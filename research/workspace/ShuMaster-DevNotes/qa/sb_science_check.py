"""Check original inputs and simulate grading mistakes. No changes to production tests."""
import ast
from contextlib import redirect_stdout
from io import StringIO
from hashlib import sha1, sha256
import subprocess
import pandas as pd
import geopandas as geo
import shapely
from sb_filing_check import pin, BASE, OUT, SB, REV, Path, json, csv
from collections import Counter

FIRST=OUT.parent/'首轮筛选/复核'

def freeze():
    with (OUT/'SkillsBench81题复核.csv').open(encoding='utf-8-sig') as f:
        subset=[r for r in csv.DictReader(f) if r['实证去向'] in ('先解决条件','优先复测','只作交付诊断','只作调度复测','需补验','暂缓')]
    assert len(subset)==18
    paths=['tasks/'+r['编号'][3:]for r in subset]
    tree=subprocess.check_output(['git','--no-lazy-fetch','-C',str(FIRST/'SB'),'ls-tree','-r',REV,'--',*paths]).decode().splitlines()
    blobs={line.split('\t')[1][6:]:line.split()[2]for line in tree}
    for task in paths:
        for name in ('task.md','verifier/test_outputs.py','environment/Dockerfile'):
            rel=task[6:]+'/'+name
            dest=SB/rel
            if not dest.exists():
                raw=pin(FIRST/'temp/SB'/rel,blobs[rel])
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(raw)
            pin(dest,blobs[rel])
    return blobs

def seismic(blobs):
    key='seismic-phase-picking/verifier/'
    root=SB/key
    pin(root/'labels.csv',blobs[key+'labels.csv'])
    labels=pd.read_csv(root/'labels.csv')
    ids={k.split('/')[-1]for k in blobs if k.startswith('seismic-phase-picking/environment/data/') and k.endswith('.npz')}
    assert len(labels)==len(ids)==100 and ids==set(labels.file_name)
    raw=pin(root/'evaluate_picks.py','e476e47b9157f0bbc436ee44d12ebee953641a8c')
    func=ast.parse(raw)
    func.body=[f for f in func.body if isinstance(f,ast.FunctionDef) and f.name=='evaluate_predictions']
    assert len(func.body)==1
    scope=dict(pd=pd)
    exec(compile(func,'upstream_evaluate_picks.py','exec'),scope)
    vals=[]
    for name,idx,repeat in [('固定 P 到时且不报 S',6000,1),('固定 P 到时重复提交',6000,2),('偏移超出容差',6040,1)]:
        predictions=pd.DataFrame([dict(file_name=n,phase='P',pick_idx=idx)for n in sorted(ids)]*repeat)
        with redirect_stdout(StringIO()):
            scores=scope['evaluate_predictions'](predictions,labels,tolerance_samples=10)
        v=scores['p_wave']
        vals.append([name,len(ids),len(predictions),str(idx),v['correct_picks'],float(v['recall']),float(v['f1']),float(scores['s_wave']['f1'])])
    assert vals[0][6]==1 and vals[1][6]>1 and vals[2][6]==0
    return dict(counts=Counter(map(int,labels.p_idx)),results=vals)

def original_inputs(id,blobs):
    files={}
    root=BASE/'official13/work'/id
    for path in sorted(root.rglob('*')):
        if not path.is_file():continue
        name=path.relative_to(root).as_posix()
        key=id+'/environment/'+name
        if key not in blobs:continue
        b=path.read_bytes().replace(b'\r\n',b'\n')
        assert sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==blobs[key]
        files[name]=path
    return files

def plate(blobs):
    id='earthquake-plate-calculation'
    files=original_inputs(id,blobs)
    assert len(files)==3
    polygons=geo.read_file(files['PB2002_plates.json'])
    edges=geo.read_file(files['PB2002_boundaries.json'])
    quakes=json.loads(files['earthquakes_2024.json'].read_text('utf8'))['features']
    points=geo.GeoSeries([shapely.Point(r['geometry']['coordinates'][:2]) for r in quakes],
                          crs='EPSG:4326',index=[r['id'] for r in quakes])
    pacific=shapely.union_all(polygons.loc[polygons.PlateName=='Pacific','geometry'].values)
    bounds=edges.loc[edges.Name.str.contains('PA'),'geometry']
    subset=points[points.within(pacific)]
    assert '4087' not in (SB/id/'task.md').read_text('utf8')
    solution=pin(SB/id/'oracle/solution.py',blobs[id+'/oracle/solution.py'])
    assert b'EPSG:4087' in solution
    metrics={}
    for projection in (4087,3857):
        distances=subset.to_crs(epsg=projection).distance(shapely.union_all(bounds.to_crs(epsg=projection).values))
        metrics[projection]=[distances.idxmax(),round(distances.max()/1000,2)]
    # The pinned solution names 4087. Record its failed distance check explicitly.
    # Independent input loading and per-boundary distances cross-check the union calculation.
    import pyproj
    features=geo.read_file(files['earthquakes_2024.json'])
    inside=features[features.within(pacific)].to_crs(epsg=4087)
    peak=inside.geometry.distance(shapely.union_all(bounds.to_crs(epsg=4087).values)).idxmax()
    d=bounds.to_crs(epsg=4087).distance(inside.loc[peak].geometry).min()/1000
    assert str(inside.loc[peak]['id'])==metrics[4087][0] and round(d,2)==metrics[4087][1]
    code=(SB/id/'verifier/test_outputs.py').read_text('utf8')
    test=next(n for n in ast.parse(code).body if isinstance(n,ast.ClassDef) and n.name=='TestEarthquakeTask')
    vals={n.targets[0].id:ast.literal_eval(n.value) for n in test.body if isinstance(n,ast.Assign) and n.targets[0].id in ('EXPECTED_RESULT','DISTANCE_TOLERANCE')}
    expect=vals['EXPECTED_RESULT']
    assert metrics[4087][0]==expect['id'] and metrics[4087]!=metrics[3857]
    distance_pass=abs(d-expect['distance_km'])<=vals['DISTANCE_TOLERANCE']
    return dict(events=len(points),inside=len(subset),metrics=metrics,upstream_km=expect['distance_km'],
        tolerance=vals['DISTANCE_TOLERANCE'],distance_pass=bool(distance_pass),version=[geo.__version__,shapely.__version__,pyproj.__version__])

def flood(blobs):
    id='flood-risk-analysis'
    files=original_inputs(id,blobs)
    assert len(files)==1
    rows=files['data/michigan_stations.txt'].read_text('utf-8').splitlines()
    assert all(len(s)==8 and s.isdigit() for s in rows)
    return dict(stations=len(rows),unique=len(set(rows)))

def main():
    blobs=freeze()
    results=dict(seismic=seismic(blobs),earthquake=plate(blobs),flood=flood(blobs))
    print(results)
    (OUT/'科学题独立核对.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),'utf8')

if __name__=='__main__':main()
