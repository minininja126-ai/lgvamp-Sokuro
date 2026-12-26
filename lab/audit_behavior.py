"""Descriptive movement checks; no human demo equivalence or selection tuning."""
import argparse,collections,gzip,json,math,statistics
from pathlib import Path
DT=.025
def audit(run):
    g=collections.defaultdict(collections.Counter); intervals=collections.defaultdict(list)
    by=collections.defaultdict(lambda:collections.defaultdict(lambda:[0.,0.]))
    for r in json.loads((run/'batch.json').read_text())['results']:
        if r['status']!='valid_exploratory':continue
        j=r['job'];v=j['variant'];sty=j['style'];s=r['seats'][0];k=(v,sty)
        c=g[k];c['bouts']+=1;c['ticks']+=r['ticks'];c['reversals']+=s['actual_reversals'];c['shots']+=s['shots'];c['hits']+=s['hits']
        c['air']+=s['air_frames'];c['damage']+=s['damage'];c['received']+=s['received'];c['exp']+=s['exposure_s'];c['zero_exposure']+=s['exposure_s']==0
        by[j['seed']][v][0]+=s['damage']-s['received'];by[j['seed']][v][1]+=s['exposure_s']
        sign=0;seg=[];eligible_start=False
        def finish(eligible_end):
            if eligible_start and eligible_end and len(seg)>=4:
                for band in ('low','high'):
                    if sum(x==band for x in seg)/len(seg)>=.70:
                        intervals[(v,sty,band)].append(len(seg)*DT)
        with gzip.open(run/j['id']/f"attempt-{r.get('attempt',1)}"/'ticks.jsonl.gz','rt') as f:
            for line in f:
                row=json.loads(line);a,b=row['state'];d=(b['pos'][0]-a['pos'][0],b['pos'][1]-a['pos'][1]);dist=math.hypot(*d)
                x=row['intent_pre'][0];ok=bool(x.get('visible') and a['ground'] and b['ground'] and 70<dist<650)
                lat=(a['vel'][0]*d[1]-a['vel'][1]*d[0])/max(1e-6,dist);side=1 if lat>40 else -1 if lat<-40 else 0
                band='high' if x.get('pressure',0)>=.55 else 'low' if x.get('pressure',0)<.35 else 'mixed'
                if not ok:finish(False);seg=[];sign=0;eligible_start=False;continue
                # Bridge near-zero lateral velocity through an inversion, not arbitrary long pauses.
                if not side:
                    if sign and len(seg)>0 and seg[-1]!='zero':seg.append('zero')
                    elif sign:finish(False);seg=[];sign=0;eligible_start=False
                    continue
                if side!=sign:
                    finish(bool(sign));eligible_start=bool(sign);seg=[];sign=side
                seg.append(band)
        finish(False)
    rows=[]
    for (v,style),c in sorted(g.items()):
        low=intervals[v,style,'low'];high=intervals[v,style,'high']
        rows.append(dict(version=v,style=style,bouts=c['bouts'],zero_exposure=c['zero_exposure'],
                         accuracy=c['hits']/max(1,c['shots']),reversals_per_s=c['reversals']/(c['ticks']*DT),
                         air_share=c['air']/c['ticks'],exposure_share=c['exp']/(c['ticks']*DT),
                         low_n=len(low),high_n=len(high),low_median=statistics.median(low) if low else None,
                         high_median=statistics.median(high) if high else None,
                         high_low_ratio=statistics.median(high)/statistics.median(low) if min(len(high),len(low))>=10 else None))
    vs=sorted({k for pp in by.values() for k in pp if k!='v6f'})
    compare={}
    for v in vs:
        pairs=[]
        for seed,p in by.items():
            a,b=p['v6f'],p[v]
            if a[1] and b[1]:pairs.append(b[0]/b[1]-a[0]/a[1])
        compare[v]=dict(eligible_clusters=len(pairs),zero_denominator_clusters=len(by)-len(pairs),mean=statistics.mean(pairs) if pairs else None)
    return dict(styles=rows,exposure_net_cluster_effect=compare,description='Descriptive actual lateral intervals; same ground, visible, 70–650 u, >40 u/s lateral speed, closed intervals, >=70% time low/high pressure. Not the human demo pipeline; do not match its ratios numerically.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('run');a=p.parse_args();r=Path(a.run)
    out=audit(r);(r/'behavior_audit.json').write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps(out,indent=2))
