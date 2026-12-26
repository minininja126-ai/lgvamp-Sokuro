"""Frozen candidate screening and independent validation; no LLM per bout.
Do not promote to production on qsim evidence alone."""
import argparse,collections,concurrent.futures,hashlib,json,time,statistics as st,random,math,gzip
from pathlib import Path
from dataclasses import asdict
from .core import Seat,Rules,ROOT
from .runner import run_job,digest
from .telemetry import atomic_json
from .qsim_adapter import BACKEND
VARIANTS=('v6f','gated','release','combined')
# structurally independent aims plus original V6 native opponent at lvl 4
OPP=(('wide','predictive',5,'v5'),('patient','center',4,'v5'),('reactive','rhythm',5,'v5'),('variable','reactive',2,'v5'),('tight','native',4,'v6f'))
def jobs(stage,versions):
    styles=('tight','reactive','wide','patient') if stage=='screen' else ('tight','reactive','wide','patient','close','variable')
    seeds=3 if stage=='screen' else 6
    start=41000 if stage=='screen' else 57000
    out=[]
    for sty in styles:
      for i,(op,aim,lvl,vers) in enumerate(OPP):
        for k in range(seeds):
          seed=start+i*100+k;band=('close','mid','far')[(k+i)%3]
          for side in (0,1):
            for v in versions:
              j=dict(style=sty,opstyle=op,opp_aim=aim,opp_level=lvl,seed=seed,side=side,variant=v,band=band,seconds=20,cohort=stage,
                     seats=[asdict(Seat(v,sty,4,'native',seed*101+11)),asdict(Seat(vers,op,lvl,aim,seed*101+33))],
                     rules=asdict(Rules(fire_phase=(side,1-side))))
              j['id']=hashlib.sha256(json.dumps(j,sort_keys=True).encode()).hexdigest()[:16];out.append(j)
    return json.loads(json.dumps(out))
def ci(values):
    if not values:return [None,None]
    rng=random.Random(72725)
    arr=sorted(st.mean(rng.choices(values,k=len(values))) for _ in range(3000))
    return [arr[int(.025*(len(arr)-1))],arr[int(.975*(len(arr)-1))]]
def metrics(run,r):
    d=collections.Counter()
    with gzip.open(run/r['job']['id']/f"attempt-{r.get('attempt',1)}"/'ticks.jsonl.gz','rt') as f:
        for line in f:
            row=json.loads(line);x=row['intent_pre'][0]
            if not x.get('visible'):continue
            band='low' if x['pressure']<.35 else 'high' if x['pressure']>=.55 else 'mid'
            d[band+'_ticks']+=1
            d[band+'_starts']+=int(x['old_burst']==0 and x['new_burst']>0)
            d[band+'_burst_ticks']+=int(x['new_intent']=='burst')
            d['air']+=int(not row['state'][0]['ground'])
    return d
def rate(d,k):return d[k+'_starts']/(d[k+'_ticks']*.025) if d[k+'_ticks'] else None
def analyze(run,rows):
    grouped=collections.defaultdict(dict);sums=collections.defaultdict(collections.Counter)
    groups=collections.defaultdict(list)
    for r in rows:
        j=r['job'];k=(j['style'],j['opp_aim'],j['opp_level'],j['seed'],j['side'],j['band'])
        grouped[k][j['variant']]=r;groups[j['variant']].append(r)
        if r['status']=='valid_exploratory':
            m=metrics(run,r);sums[j['variant']].update(m);sums[(j['variant'],j['style'])].update(m)
    ref=sums['v6f'];res={}
    for v,rr in groups.items():
      if v=='v6f':continue
      cls=collections.defaultdict(list);opp=collections.defaultdict(list);styles=collections.defaultdict(list);exp=[]
      for k,p in grouped.items():
        if not all(x in p and p[x]['status']=='valid_exploratory' for x in ('v6f',v)):continue
        a,b=(p[x]['seats'][0] for x in ('v6f',v))
        diff=b['net_dps']-a['net_dps'];cls[k[3]].append(diff);opp[f"{k[1]}:{k[2]}"].append(diff);styles[k[0]].append(diff)
        exp.append(b['exposure_share']-a['exposure_share'])
      effects=[st.mean(x) for x in cls.values()]
      m=sums[v];low=rate(m,'low');high=rate(m,'high');rlo=rate(ref,'low');rhi=rate(ref,'high')
      res[v]=dict(valid=sum(x['status']=='valid_exploratory' for x in rr),total=len(rr),matched=sum(map(len,cls.values())),clusters=len(cls),
                  net_delta=st.mean(effects) if effects else None,bootstrap=ci(effects),exposure_delta=st.mean(exp) if exp else None,
                  opponent_delta={k:st.mean(vv) for k,vv in opp.items()},style_delta={k:st.mean(vv) for k,vv in styles.items()},
                  low_rate=low,baseline_low_rate=rlo,low_reduction=1-low/rlo if rlo and low is not None else None,
                  high_rate=high,baseline_high_rate=rhi,high_ratio=high/rhi if rhi and high is not None else None,
                  low_burst_share=m['low_burst_ticks']/max(1,m['low_ticks']),
                  baseline_low_burst_share=ref['low_burst_ticks']/max(1,ref['low_ticks']),
                  style_low_rates={sty:[rate(sums[('v6f',sty)],'low'),rate(sums[(v,sty)],'low')] for sty in sorted({r['job']['style'] for r in rr})},
                  style_high_rates={sty:[rate(sums[('v6f',sty)],'high'),rate(sums[(v,sty)],'high')] for sty in sorted({r['job']['style'] for r in rr})})
    return res
def gate(row,stage):
    # Screening is exploratory; validation requires non-inferiority plus a
    # contextual action improvement, preserved response and meaningful engagement.
    if not row['valid']==row['total']==row['matched']: return False
    if row['high_ratio'] is None or row['low_reduction'] is None:return False
    reduction=row['low_reduction'];burst_share=(row['baseline_low_burst_share']-row['low_burst_share'])/max(.00001,row['baseline_low_burst_share'])
    if max(reduction,burst_share)<.15 or row['high_ratio']<.70:return False
    if row['exposure_delta']<-.02 or min(row['opponent_delta'].values())<-4:return False
    # No collapse of high-pressure tight vs patient style distinction.
    rates=row['style_high_rates']
    if rates.get('tight',[0,0])[1] <= rates.get('patient',[0,0])[1]:return False
    return row['net_delta']>=-1.5 if stage=='screen' else row['bootstrap'][0]>-2.4
def main():
    p=argparse.ArgumentParser()
    for n in ('bsp','upstream','lib','out'):p.add_argument('--'+n,required=True)
    p.add_argument('--stage',choices=('screen','validate'),required=True);p.add_argument('--candidate',choices=VARIANTS[1:]);p.add_argument('--workers',type=int,default=6)
    a=p.parse_args();vs=VARIANTS if a.stage=='screen' else ('v6f',a.candidate)
    if a.stage=='validate' and not a.candidate:p.error('validation must freeze exactly one candidate')
    out=Path(a.out).resolve();out.mkdir(parents=True,exist_ok=True)
    paths=tuple(str(Path(x).resolve()) for x in (a.bsp,a.upstream,a.lib));tasks=jobs(a.stage,vs)
    files=[ROOT/'lab/baseline/kinesis_brain_v6.py',ROOT/'lab/baseline/kinesis_brain_v5.py',ROOT/'lab/core.py',ROOT/'lab/qsim_adapter.py',Path(__file__)]+[ROOT/'lab/variants'/f'kinesis_brain_{v}.py' for v in vs if v!='v6f']
    manifest=dict(stage=a.stage,backend=BACKEND,versions=vs,files={str(f.relative_to(ROOT)):digest(f) for f in files},
                  bsp_sha256=digest(paths[0]),engine_sha256=digest(paths[2]),tasks=tasks,
                  gate=dict(low_start_or_share_reduction=.15,high_start_retention=.70,max_exposure_loss=.02,worst_opp_delta=-4,validation_lower_bound=-2.4),
                  holdout='Native/human holdout not accessed; new synthetic seeds only; no production promotion')
    mp=out/'manifest.json';manifest=json.loads(json.dumps(manifest))
    if mp.exists() and json.loads(mp.read_text())!=manifest:raise SystemExit('manifest differs')
    atomic_json(mp,manifest)
    # Before the expensive batch, run one complete bout per opponent
    # version and candidate. Technical failures stop the batch, not a
    # resampling of favorable seeds. Keep these smoke traces separate.
    smoke_dir=out/'preflight';smoke_dir.mkdir(exist_ok=True)
    for v in vs:
        for aim in ('predictive','native'):
            job=next(j for j in tasks if j['variant']==v and j['opp_aim']==aim)
            trial=run_job((job,paths,smoke_dir,1024))
            if trial['status']!='valid_exploratory':raise SystemExit('preflight failure: '+str(trial['job']['id']))
    start=time.monotonic();rows=[]
    with concurrent.futures.ProcessPoolExecutor(max_workers=a.workers) as pool:
        for r in pool.map(run_job,[(j,paths,out,1024) for j in tasks]):
            rows.append(r)
            if r['status']=='reproducible_technical_failure':
                pool.shutdown(wait=False,cancel_futures=True);raise RuntimeError('batch technical failure; investigate same seed')
            if len(rows)%24==0:print(f'{len(rows)}/{len(tasks)}',flush=True)
    atomic_json(out/'batch.json',dict(results=rows,wall_seconds=time.monotonic()-start,status_counts=dict(collections.Counter(r['status'] for r in rows))))
    report=analyze(out,rows)
    for row in report.values():row['gate']=gate(row,a.stage)
    atomic_json(out/'decision_analysis.json',report)
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
