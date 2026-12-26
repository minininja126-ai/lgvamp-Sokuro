"""Deterministic manifest / independent jobs / same-seed retries / resume.
Run from project root: python -m lab.runner --help
"""
import argparse, concurrent.futures, datetime, hashlib, json, os, time, traceback
from pathlib import Path
from .core import Seat, Rules, ROOT
from .telemetry import atomic_json, disk_ok
from .qsim_adapter import run_match, BACKEND
from dataclasses import asdict
def digest(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def jobs(suite,seconds,seed):
    out=[]
    def add(style,opstyle,aim,level,seed_,side,variant,band,phase=0,cohort='development'):
        v='v6' if variant=='candidate' else 'v5'
        # Compare the same first and second RNG streams, positions and fire phase
        # for the V5/V6 candidate, not the same random stream across actors.
        j=dict(style=style,opstyle=opstyle,opp_aim=aim,opp_level=level,seed=seed_,side=side,
            variant=variant,band=band,seconds=seconds,cohort=cohort,
            seats=[asdict(Seat(v,style,4,'native',seed_*101+11)),
                   asdict(Seat('v5',opstyle,level,aim,seed_*101+33))],
            rules=asdict(Rules(fire_phase=(phase,1-phase))))
        j['id']=hashlib.sha256(json.dumps(j,sort_keys=True).encode()).hexdigest()[:16]
        out.append(j)
    if suite=='smoke':
        for v in ('reference','candidate'):
            for side in (0,1):
                add('reactive','wide','native',4,seed,side,v,'mid',side)
    elif suite in ('pilot','expanded'):
        archetypes=[('wide','reactive',4),('tight','predictive',5),('patient','center',4),('reactive','rhythm',5),('variable','reactive',2)]
        for sty in (('tight','reactive','patient') if suite=='pilot' else ('tight','reactive','patient','wide','close','variable')):
            for ix,(opp,aim,lvl) in enumerate(archetypes):
                for k in range(2 if suite=='pilot' else 4):
                    sd=seed+k+100*ix
                    band=('close','mid','far')[(k+ix)%3]
                    for side in (0,1):
                        for variant in ('reference','candidate'):
                            add(sty,opp,aim,lvl,sd,side,variant,band,side)
    elif suite=='aa':
        for k in range(4):
            for side in (0,1):
                add('wide','wide','native',4,seed+k,side,'reference',('close','mid','far')[k%3],side,'A/A')
    else:raise ValueError(suite)
    return out
def run_job(data):
    job,paths,out,min_free=data
    d=Path(out)/job['id'];d.mkdir(parents=True,exist_ok=True)
    final=d/'result.json'
    if final.exists():
        prev=json.loads(final.read_text())
        if prev.get('job')!=job:raise RuntimeError('job resume conflict')
        return prev
    for attempt in (1,2):
        attempt_dir=d/f'attempt-{attempt}'
        # Resume only complete results; retain an interrupted directory and
        # restart same seed/from scratch into a separate attempt.
        if (attempt_dir/'summary.json').exists():
            result=json.loads((attempt_dir/'summary.json').read_text())
            if result.get('job')!=job:raise RuntimeError('attempt resume conflict')
            atomic_json(final,result);return result
        if (attempt_dir/'failure.json').exists():continue
        if not disk_ok(d,min_free):
            result=dict(job=job,backend=BACKEND,status='disk_guard',error='reserve reached; no new bout')
            atomic_json(final,result);return result
        attempt_dir.mkdir(parents=True,exist_ok=True)
        if any(attempt_dir.iterdir()):
            partial=d/f'interrupted-{attempt}-{time.time_ns()}';attempt_dir.rename(partial);attempt_dir.mkdir()
        try:
            result=run_match(job,paths,attempt_dir)
            result['attempt']=attempt;atomic_json(final,result);return result
        except Exception as exc:
            atomic_json(attempt_dir/'failure.json',dict(job=job,attempt=attempt,error=repr(exc),traceback=traceback.format_exc()))
    result=dict(job=job,backend=BACKEND,status='reproducible_technical_failure',error='same seed failed twice; inspect attempts')
    atomic_json(final,result);return result
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('bsp','upstream','lib','out'):p.add_argument('--'+k,required=True)
    p.add_argument('--suite',choices=('smoke','pilot','expanded','aa'),default='smoke')
    p.add_argument('--seconds',type=float,default=20)
    p.add_argument('--seed',type=int,default=42)
    p.add_argument('--workers',type=int,default=2)
    p.add_argument('--min-free-mb',type=int,default=1024)
    a=p.parse_args()
    if not (0<a.seconds<=120 and round(a.seconds/.025)>0 and 1<=a.workers<=12):p.error('unsupported duration/worker count')
    out=Path(a.out).resolve();out.mkdir(parents=True,exist_ok=True)
    paths=tuple(str(Path(k).resolve()) for k in (a.bsp,a.upstream,a.lib))
    tasks=jobs(a.suite,a.seconds,a.seed)
    # Normalize tuple/list representations before writing and comparing.
    tasks=json.loads(json.dumps(tasks))
    manifest=dict(schema=1,backend=BACKEND,promotion_allowed=False,scope='Duel development only; no engine equivalence',
        suite=a.suite,seed=a.seed,seconds=a.seconds,files=dict(bsp_sha256=digest(paths[0]),qsim_sha256=digest(paths[2]),
        v5_sha256=digest(ROOT/'lab/baseline/kinesis_brain_v5.py'),v6_sha256=digest(ROOT/'kinesis_brain.py'),
        adapter_sha256=digest(ROOT/'lab/qsim_adapter.py'),core_sha256=digest(ROOT/'lab/core.py'),runner_sha256=digest(ROOT/'lab/runner.py')),
        tasks=tasks,holdout=dict(aim='holdout',seed_start=a.seed+10000,status='reserved/not accessed; requires native engine and frozen integrated candidate'))
    mp=out/'manifest.json'
    if mp.exists() and json.loads(mp.read_text())!=manifest:raise SystemExit('manifest differs; choose new output directory')
    atomic_json(mp,manifest)
    if not disk_ok(out,a.min_free_mb):raise SystemExit('insufficient disk reserve')
    start=time.monotonic();results=[]
    payload=[(j,paths,out,a.min_free_mb) for j in tasks]
    if a.workers==1:
        results=[run_job(x) for x in payload]
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=a.workers) as ex:
            for r in ex.map(run_job,payload):
                results.append(r)
                if len(results)%12==0 or len(results)==len(tasks):
                    print(f'{len(results)}/{len(tasks)} jobs',flush=True)
    elapsed=time.monotonic()-start
    counts={}
    for r in results:counts[r['status']]=counts.get(r['status'],0)+1
    atomic_json(out/'batch.json',dict(manifest='manifest.json',status_counts=counts,wall_seconds=elapsed,
                workers=a.workers,jobs=len(results),game_seconds=sum(r.get('seconds',0) for r in results),
                trace_bytes=sum(r.get('trace_bytes',0) for r in results),results=results))
    print(json.dumps(dict(status_counts=counts,wall_seconds=round(elapsed,3),jobs=len(results)),indent=2))
if __name__=='__main__':main()
