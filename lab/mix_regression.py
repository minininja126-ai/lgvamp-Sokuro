"""Regression for default mix and all five selectable Duel levels."""
import argparse,collections,concurrent.futures,hashlib,json,statistics,time
from pathlib import Path
from dataclasses import asdict
from .core import Seat,Rules,ROOT
from .runner import run_job,digest
from .telemetry import atomic_json
from .qsim_adapter import BACKEND
from .decision_experiment import ci
def main():
    p=argparse.ArgumentParser()
    for n in ('bsp','upstream','lib','out'):p.add_argument('--'+n,required=True)
    p.add_argument('--workers',type=int,default=6);p.add_argument('--seed-start',type=int,default=68000);p.add_argument('--seeds',type=int,default=2);p.add_argument('--candidate',choices=('combined','release','gated'),default='combined');a=p.parse_args()
    paths=tuple(str(Path(x).resolve()) for x in (a.bsp,a.upstream,a.lib));out=Path(a.out).resolve();out.mkdir(parents=True,exist_ok=True)
    jobs=[]
    for lvl in range(1,6):
      for i,(aim,opp,op_level) in enumerate([('reactive','variable',2),('center','patient',4),('predictive','wide',5)]):
        for k in range(a.seeds):
          sd=a.seed_start+i*100+k
          for side in (0,1):
            for v in ('v6f',a.candidate):
              j=dict(style='mix',opstyle=opp,opp_level=op_level,opp_aim=aim,seed=sd,side=side,variant=v,band=('close','mid','far')[(i+k)%3],
                     seconds=20,cohort='mix-level-regression',level=lvl,seats=[asdict(Seat(v,'mix',lvl,'native',sd*101+11)),asdict(Seat('v5',opp,op_level,aim,sd*101+33))],rules=asdict(Rules(fire_phase=(side,1-side))))
              j['id']=hashlib.sha256(json.dumps(j,sort_keys=True).encode()).hexdigest()[:16];jobs.append(j)
    jobs=json.loads(json.dumps(jobs))
    manifest={'backend':BACKEND,'tasks':jobs,'engine':digest(paths[2]),'bsp':digest(paths[0]),'versions':{v:digest(ROOT/('lab/baseline/kinesis_brain_v6.py' if v=='v6f' else f'lab/variants/kinesis_brain_{a.candidate}.py')) for v in ('v6f',a.candidate)},'scope':'regression, no tuning'}
    if (out/'manifest.json').exists() and json.loads((out/'manifest.json').read_text())!=manifest:raise SystemExit('manifest mismatch')
    atomic_json(out/'manifest.json',manifest)
    start=time.monotonic()
    with concurrent.futures.ProcessPoolExecutor(max_workers=a.workers) as pool:rows=list(pool.map(run_job,[(j,paths,out,1024) for j in jobs]))
    batch=dict(results=rows,wall_seconds=time.monotonic()-start,status_counts=dict(collections.Counter(r['status'] for r in rows)))
    atomic_json(out/'batch.json',batch)
    pairs=collections.defaultdict(dict)
    for row in rows:
        j=row['job'];pairs[(j['level'],j['seed'],j['side'])][j['variant']]=row
    results={}
    for level in range(1,6):
        differences=[];exposure=[];clusters=collections.defaultdict(list)
        for k,p in pairs.items():
            if k[0]!=level or set(p)!= {'v6f',a.candidate} or any(r['status']!='valid_exploratory' for r in p.values()):continue
            x,y=(p[v]['seats'][0] for v in ('v6f',a.candidate))
            differences.append(y['net_dps']-x['net_dps']);clusters[k[1]].append(y['net_dps']-x['net_dps']);exposure.append(y['exposure_share']-x['exposure_share'])
        results[level]=dict(pairs=len(differences),mean=statistics.mean(differences) if differences else None,exposure_difference=statistics.mean(exposure) if exposure else None,seed_clusters=len(clusters),bootstrap=ci([statistics.mean(v) for v in clusters.values()]))
    atomic_json(out/'report.json',results);print(json.dumps(dict(status=batch['status_counts'],levels=results),indent=2))
if __name__=='__main__':main()
