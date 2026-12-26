"""Report paired exploratory outcomes, quality failures and sample planning.
No promotion/ranking from simulator results. All invalid attempts retained.
"""
import argparse,collections,json,math,random,statistics as st
from pathlib import Path
from .telemetry import atomic_json
def cohort_key(r):
    j=r['job'];return (j['style'],j['opstyle'],j['opp_aim'],j['opp_level'],j['seed'],j['side'],j['band'])
def pct(xs,p):
    a=sorted(xs)
    if not a:return None
    x=(len(a)-1)*p;i=math.floor(x);return a[i] if i==len(a)-1 else a[i]+(a[i+1]-a[i])*(x-i)
def avg(xs):return st.mean(xs) if xs else None
def analyze(batch):
    rows=batch['results'];groups=collections.defaultdict(dict)
    by=collections.defaultdict(list)
    for r in rows:
        j=r['job'];groups[cohort_key(r)][j['variant']]=r;by[j['variant']].append(r)
    quality={}
    for v,rr in by.items():
        valid=[r for r in rr if r['status']=='valid_exploratory']
        total=sum(r.get('seconds',0) for r in valid);raw=sum(r['seats'][0]['damage'] for r in valid)
        exp=sum(r['seats'][0]['exposure_s'] for r in valid);recv=sum(r['seats'][0]['received'] for r in valid)
        quality[v]=dict(total=len(rr),valid=len(valid),invalid=len(rr)-len(valid),
            termination=dict(collections.Counter(r.get('termination',r['status']) for r in rr)),
            valid_time=round(total,2),damage_per_total=raw/total if total else None,
            net_per_total=(raw-recv)/total if total else None,
            damage_per_exposure=raw/exp if exp else None,exposure_share=exp/total if total else None)
    complete=[];excluded=[];per=collections.defaultdict(list);cluster=collections.defaultdict(list)
    for key,g in groups.items():
        if set(g)!={'reference','candidate'} or any(r['status']!='valid_exploratory' for r in g.values()):
            excluded.append(dict(key=key,status={k:v['status'] for k,v in g.items()}));continue
        a,b=g['reference']['seats'][0],g['candidate']['seats'][0]
        d=b['net_dps']-a['net_dps']
        complete.append(dict(key=key,net_dps_difference=d,ref=a['net_dps'],candidate=b['net_dps'],
            exposure_difference=b['exposure_share']-a['exposure_share']))
        per[(key[2],key[3])].append(d)
        cluster[key[4]].append(d) # coarse, conservative grouping by shared scenario seed
    vals=[avg(x) for x in cluster.values()]
    rng=random.Random(20261225)
    bs=[avg([rng.choice(vals) for _ in vals]) for _ in range(2000)] if len(vals)>1 else []
    sd=st.stdev(vals) if len(vals)>1 else None
    # Planning only: standard two-sided normal approximation, 5% alpha and
    # 80% power; target difference is an illustration, not a preregistered
    # criterion. Need native pilot and appropriate replication before use.
    mde=(1.96+.84)*sd/math.sqrt(len(vals)) if sd is not None else None
    required=math.ceil(((1.96+.84)*sd/2.)**2) if sd is not None else None
    return dict(backend=rows[0]['backend'] if rows else 'unknown',promotion_allowed=False,quality=quality,matched_valid=len(complete),
        unmatched_or_invalid=len(excluded),excluded=excluded,matched=complete,
        paired_cluster_mean=avg(vals),bootstrap_percentiles=[pct(bs,.025),pct(bs,.975)],
        cluster_count=len(vals),cluster_sd=sd,illustrative_mde_80pct_power=mde,illustrative_required_clusters_for_2hp_s=required,
        by_opp=[dict(aim=k[0],level=k[1],n=len(v),mean=avg(v)) for k,v in sorted(per.items())],
        gate=('STOP: model-invalid bouts and no native equivalence' if excluded else 'STOP: no native equivalence or human validation')+'; no promotion',
        caution='valid-pair summary is exploratory and conditioned on joint model validity; invalid bouts can be informative and cannot be cured by dropping them. Do not use effect or bootstrap as causal evidence.')
def main():
    p=argparse.ArgumentParser();p.add_argument('run');a=p.parse_args()
    path=Path(a.run);result=analyze(json.loads((path/'batch.json').read_text()))
    atomic_json(path/'analysis.json',result)
    print(json.dumps({k:v for k,v in result.items() if k not in ('matched','excluded')},indent=2))
if __name__=='__main__':main()
