"""Read recorded traces and independently check three-axis hull separation.
Does not infer engine equivalence, use outcome-based filtering or tune behavior."""
import argparse, collections, gzip, json
from pathlib import Path

def audit(path):
    runs=json.loads((path/'batch.json').read_text())['results']
    counts=collections.Counter(); by=collections.defaultdict(collections.Counter)
    for r in runs:
        if 'ticks' not in r:continue
        contact=False; overlap=False
        job=r['job']; group=(job['variant'],job['band'])
        with gzip.open(path/job['id']/f"attempt-{r.get('attempt',1)}"/'ticks.jsonl.gz','rt') as f:
            for line in f:
                row=json.loads(line);a,b=row['state']
                p,q=a['pos'],b['pos']
                # Each player's native standing/crouch bounding-box extents.
                heights=[16 if x['ducked'] else 32 for x in (a,b)]
                sep=[abs(p[0]-q[0])-30,abs(p[1]-q[1])-30,
                     max(p[2]-24-(q[2]+heights[1]),q[2]-24-(p[2]+heights[0]))]
                # Positive separation in any coordinate means no overlap.
                gap=max(sep)
                counts['ticks']+=1
                if gap<-.001:
                    counts['overlap_ticks']+=1;overlap=True
                    assert row['model_invalid'],f"unflagged overlap {job['id']} tick {row['tick']}"
                if -.001<=gap<=.5:
                    contact=True;counts['near_contact_ticks']+=1
        counts['bouts']+=1;counts['bouts_near_contact']+=int(contact);counts['bouts_overlap']+=int(overlap)
        by[group]['bouts']+=1;by[group]['near_contact']+=int(contact);by[group]['overlap']+=int(overlap)
    return dict(counts=dict(counts),groups=[dict(variant=k[0],band=k[1],**v) for k,v in sorted(by.items())],
        definition="Near-contact: separation of AABB surfaces <=0.5 u at sampled end-tick, not a direct event count. Check overlap using actual duck state. Substep overlap is independently rejected in adapter.")
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('run');a=p.parse_args()
    path=Path(a.run);out=audit(path)
    (path/'collision_audit.json').write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps(out,indent=2))
