"""Validate accounting and replay consistency, not simulator correctness."""
from pathlib import Path
import argparse,gzip,json,math,hashlib
def validate(path,summary):
    counts={'ticks':0,'raw':[0.,0.],'heal':[0.,0.],'shots':[0,0],'exposure':[0.,0.]}
    rules=summary['job']['rules'];previous_shot=[-100,-100]
    last_hp=None;invalid=0
    with gzip.open(path,'rt',encoding='utf-8') as f:
        for line in f:
            r=json.loads(line);k=counts['ticks'];assert r['tick']==k and abs(r['t']-k*.025)<.001
            assert all(len(c)==7 and c[4]==6 and all(x in (-127,0,127) for x in c[:3]) for c in r['commands'])
            assert all(math.isfinite(x) for s in r['state'] for x in (*s['pos'],*s['vel'],*s['view']))
            if last_hp is not None:assert r['hp_before']==last_hp
            last_hp=r['hp_after']
            for i in range(2):
                assert r['raw'][i] in (0.,rules['lg_damage'])
                assert not r['raw'][i] or r['shot'][i]
                if r['shot'][i]:
                    assert k-previous_shot[i]>=rules['lg_refire_ms']//rules['tick_ms']
                    previous_shot[i]=k
                if r['model_invalid']:assert not r['shot'][i] and r['raw'][i]==0 and r['heal'][i]==0
                else:
                    expected=max(0.,min(rules['max_hp'],r['hp_before'][i]-r['raw'][1-i]+r['heal'][i]))
                    assert abs(expected-r['hp_after'][i])<1e-7
                    assert 0<=r['heal'][i]<=r['raw'][i]*rules['vamp']+1e-8
                counts['raw'][i]+=r['raw'][i];counts['heal'][i]+=r['heal'][i];counts['shots'][i]+=r['shot'][i]
                counts['exposure'][i]+=.025*r['opportunity'][i]
            invalid+=r['model_invalid'];counts['ticks']+=1
    assert invalid<=1 and (invalid==1)==(summary['status']=='model_invalid')
    assert counts['ticks']==summary['ticks']
    for i,s in enumerate(summary['seats']):
        assert counts['raw'][i]==s['damage'] and counts['heal'][i]==s['healing'] and counts['shots'][i]==s['shots']
        assert abs(counts['exposure'][i]-s['exposure_s'])<1e-6
    return counts
def compare_runs(r1,r2):
    a=json.loads((r1/'batch.json').read_text());b=json.loads((r2/'batch.json').read_text())
    def by(batch):return {r['job']['id']:r for r in batch['results']}
    a,b=by(a),by(b);assert set(a)==set(b)
    good=0
    for ident,r in a.items():
        s=b[ident];assert r['status']==s['status']
        if 'ticks' in r:
            pa=r1/ident/f"attempt-{r.get('attempt',1)}"/'ticks.jsonl.gz'
            pb=r2/ident/f"attempt-{s.get('attempt',1)}"/'ticks.jsonl.gz'
            with gzip.open(pa,'rb') as f,gzip.open(pb,'rb') as g:
                assert hashlib.sha256(f.read()).digest()==hashlib.sha256(g.read()).digest(),ident
            good+=1
    return good
def main():
    p=argparse.ArgumentParser();p.add_argument('run');p.add_argument('--compare');a=p.parse_args()
    r=Path(a.run)
    if a.compare:print('identical logical traces:',compare_runs(r,Path(a.compare)));return
    data=json.loads((r/'batch.json').read_text());n=frames=0
    for s in data['results']:
        if 'ticks' not in s:continue
        path=r/s['job']['id']/f"attempt-{s.get('attempt',1)}"/'ticks.jsonl.gz'
        validate(path,s);n+=1;frames+=s['ticks']
    print('PASS accounting:',n,'traces,',frames,'ticks')
if __name__=='__main__':main()
