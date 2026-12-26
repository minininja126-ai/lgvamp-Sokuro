"""Isolated synthetic tracking controls, no map/engine match claimed."""
import json, math, statistics
from pathlib import Path
from .core import AimOverride,load_brain,DT
from .qsim_adapter import eye,box,viewdir,ray_box
from .telemetry import atomic_json
class Flat:
    def see(self,*args):return True
    def safe(self,*args):return True
def seat(y,vy,view=(0.,0.)):
    return dict(pos=(240.,y,24.),vel=(0.,vy,0.),view=view,buttons=1,dmg_dealt=0,alive=True,
        ducked=False,health=200,armor=0,weapon=6)
def trajectory(kind,t):
    if kind=='small_adad':
        # +/- 8 unit oscillation; not asserted to match human input.
        a=8.;period=.30;phase=(t%period)/period
        return (-a+4*a*phase,4*a/period) if phase<.5 else (3*a-4*a*phase,-4*a/period)
    if kind=='periodic':
        a=50.;period=.9;phase=(t%period)/period
        return (-a+4*a*phase,4*a/period) if phase<.5 else (3*a-4*a*phase,-4*a/period)
    return (-150+240*t,240.)
def run(out):
    m=load_brain('v5');results={}
    for kind in ('native','reactive','predictive','center','rhythm'):
        results[kind]={}
        for pattern in ('small_adad','periodic','linear'):
            vals=[];hit_frames=[]
            for seed in (10,13,23):
                brain=m.Kinesis(Flat(),4,'duel',seed,'wide')
                override=AimOverride(kind,m,seed^0xDA7A) if kind!='native' else None
                seconds=1.25 if pattern=='linear' else 6.
                for k in range(round(seconds/DT)):
                    tt=k*DT;now=100+tt
                    y,vy=trajectory(pattern,tt);enemy=seat(y,vy,view=(0.,180.))
                    me=seat(0,0,view=(brain.pitch or 0.,brain.yaw or 0.));me['pos']=(0.,0.,24.)
                    mem,seen=brain._sample(now,me,enemy)
                    if override:override.aim(brain,now,DT,me,mem,seen,brain._aim)
                    else:brain._aim(now,DT,me,mem,seen)
                    if tt<.3:continue
                    target_y,target_p=m.yaw_pitch(me['pos'],enemy['pos'])
                    vals.append(m.angular_error(brain.yaw,brain.pitch,target_y,target_p))
                    lo,hi=box(enemy)
                    hit_frames.append(ray_box(eye(me),viewdir(brain.pitch,brain.yaw),lo,hi,768.) is not None)
            results[kind][pattern]=dict(mean_angular_error=statistics.mean(vals),geometric_hit_share=statistics.mean(hit_frames),frames=len(vals))
    atomic_json(out,dict(kind='isolated synthetic controls',results=results,
        caution='Not a real shootout; no human validation. Controls should discriminate mechanisms, not force all small strafes to fail.'))
    return results
if __name__=='__main__':
    import sys
    print(json.dumps(run(Path(sys.argv[1])),indent=2))
