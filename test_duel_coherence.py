"""Deterministic code-level tests, not physics-engine or human-performance tests.
Run with --baseline PATH to measure frozen baseline and candidate side by side.
"""
from pathlib import Path
import importlib.util, math, sys, statistics, json, time
def load(path, name):
    spec=importlib.util.spec_from_file_location(name, Path(path)/'kinesis_brain.py')
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

class Flat:
    def see(self,*a): return True
    def safe(self,*a): return True

def seat(pos=(0,0,24),vel=(0,0,0),view=(0,0),buttons=1,damage=0):
    return dict(pos=pos,vel=vel,view=view,buttons=buttons,dmg_dealt=damage,health=200,armor=0,alive=True,ducked=False,weapon=6,kills=0)

def world_dir(cmd,yaw):
    f,r=cmd[:2]; a=math.radians(yaw)
    return (f*math.cos(a)+r*math.sin(a),f*math.sin(a)-r*math.cos(a))

class FloorWorld:
    """Simple idealized floor profiles; not a replacement for qsim/real map."""
    def __init__(self, kind): self.kind=kind
    def floor(self,x,y):
        if self.kind=='gap' and 36<x<72: return None
        if self.kind=='ramp': return max(0,min(16,x*.16))
        if self.kind=='step': return 12 if x>=48 else 0
        if self.kind=='high': return 68 if x>=48 else 0
        return 0
    def contents_n(self, points): return [0]*len(points)
    def trace(self,a,b,mins=None,maxs=None,**kw):
        def solid(p):
            h=self.floor(p[0],p[1]);return h is not None and p[2]+(mins[2] if mins else 0)<h-1e-6
        steps=300 if not mins else 120
        start=solid(a)
        for i in range(1,steps+1):
            t=i/steps; p=tuple(a[k]+(b[k]-a[k])*t for k in range(3))
            if solid(p):
                q=tuple(a[k]+(b[k]-a[k])*(i-1)/steps for k in range(3))
                return dict(startsolid=start,allsolid=start,fraction=(i-1)/steps,endpos=q,normal=(0,0,1))
        return dict(startsolid=start,allsolid=False,fraction=1.,endpos=b,normal=(0,0,1))

def arena(mod,kind):
    a=object.__new__(mod.Arena);a.world=FloorWorld(kind);a.hazard=0;return a

def probes(mod):
    far_fail=far_total=0
    for style in mod.STYLE_NAMES:
        for spacing in mod.SPACING:
            for side in (-1,1):
                for dist in (480,520,600):
                    for yaw in (-10,0,10):
                        for intent in ('short','burst','feint','break'):
                            b=mod.Kinesis(Flat(),4,'duel',13,style);b.spacing=spacing;b.strafe=side
                            b.yaw=yaw;b.intent=intent;b.intent_until=101;b.last_visible=100
                            cmd=b._move(100,seat(),(99.85,seat(),seat((dist,0,24))),dist,True)
                            dx,dy=world_dir(cmd,yaw)
                            far_total+=1
                            far_fail+=(-dy*side<=0.1*math.hypot(dx,dy))
    b=mod.Kinesis(Flat(),4,'duel',13,'wide');b.yaw=0;b.strafe=1;b.intent='long';b.last_visible=100
    m=seat();c1=b._move(100,m,(99.85,m,seat((250,0,24))),250,True)
    c2=b._move(100.025,m,(99.875,m,seat((0,250,24))),250,True)
    # Direction rotated 90deg while safety cache has not expired.
    def jump(k,x,z):
        a=arena(mod,k);p=(0,0,24);target=(x,0,z)
        fn=getattr(a,'duel_safe_jump',a.safe_jump)
        return fn(p,target)
    # V5 direction lead mixes sampled state and currently chosen sign.
    b=mod.Kinesis(Flat(),4,'duel',13,'wide');b.strafe=1
    own=seat(vel=(0,-300,0)); enemy=seat((200,0,24),view=(0.,170.))
    b.duel_move_state="combat";b.duel_applied_side=1
    b._pattern(100,.025,(99.85,own,enemy),True,0)
    lead_before=b._duel_lead() if hasattr(b,'_duel_lead') else b.aim_lead*b.strafe;b.strafe=-1;b.last_reversal=100;b.direction_since=100
    lead_after=b._duel_lead() if hasattr(b,'_duel_lead') else b.aim_lead*b.strafe
    # Count reversals based on the same delayed observation after a recent
    # reversal. This is constructed state, not a claim about frequency in QL.
    stale_flips=0
    for seed in range(80):
        q=mod.Kinesis(Flat(),4,'duel',seed,'tight')
        q.strafe=1;q.direction_since=100;q.last_reversal=100;q.last_cue=99.95
        q.duel_feedback_epoch=100;q.duel_move_state="combat";q.duel_applied_side=1
        q.intent="short";q.intent_until=100.15;q.commit=100.14;q.next_decision=100.15
        q.cooldown=100.9;q.threat=.8;q.lock_s=.24;q.cue_contact=.8
        q._intent(100.16,200,True,1,True)
        stale_flips+=q.strafe!=1
    return dict(stale_cue_flips=stale_flips,stale_cue_cases=80,far_lateral_missing=far_fail,far_lateral_cases=far_total,cache_first=c1,cache_after_90deg=c2,
                ramp_jump=jump('ramp',100,40),step_jump=jump('step',100,36),gap_jump=jump('gap',100,24),high_jump=jump('high',100,92),
                cue_before=lead_before,cue_after_reversal=lead_after)

def replay(mod,mode,style,level,seed,N=1000):
    b=mod.Kinesis(Flat(),level,mode,seed,style); results=[];times=[]
    for i in range(N):
        t=100+i*.025
        ang=.025*i; x=250+90*math.sin(ang*.63); y=80*math.sin(ang*2.1)
        e=seat((x,y,24),(56.7*math.cos(ang*.63),168*math.cos(ang*2.1),0),
               (0,180+math.degrees(math.atan2(y,x))),buttons=(i%70<46),damage=(i//4)*6)
        s=seat(damage=(i//5)*6)
        out=b.step(dict(t=t,seats=[s,e],new_session=i==0))
        results.append((out['cmd'],out.get('intent'),out.get('pattern'),out.get('visible')))
        times.append(out['ms'])
    return results,statistics.median(times),b

def verify(mod,results):
    assert results['far_lateral_missing']==0,results
    assert results['cache_first']!=results['cache_after_90deg'],results
    assert not results['ramp_jump'] and not results['step_jump'] and results['gap_jump'] and not results['high_jump'],results
    assert results['cue_before'] is not None and results['cue_before']<-.42 and results['cue_after_reversal'] is None,results
    assert results['stale_cue_flips']==0,results
    # Check quadrant symmetry, no-shot and off-pitch cue exclusion.
    for angle in (0,90,180,270):
        a=math.radians(angle);c,d=math.cos(a),math.sin(a)
        rot=lambda x,y:(x*c-y*d,x*d+y*c)
        for side in (-1,1):
            b=mod.Kinesis(Flat(),4,'duel',4,'wide');b.strafe=side
            b.duel_move_state="combat";b.duel_applied_side=side
            own=seat(vel=(*rot(0,-300*side),0))
            op=seat((*rot(200,0),24),view=(6,180+angle-10*side))
            b._pattern(100,.025,(99.85,own,op),True,0)
            assert b._duel_lead() is not None and b._duel_lead()<-.42
            op['buttons']=0
            b._pattern(100.025,.025,(99.875,own,op),True,0)
            assert b._duel_lead() is None and b.duel_trailing_s==0
            op['buttons']=1;op['view']=(80,180+angle-10*side)
            b._pattern(100.05,.025,(99.9,own,op),True,0)
            assert b._duel_lead() is None
    # Walkable terrain versus candidate jump classifications.
    for kind in ('ramp','step'):
        a=arena(mod,kind)
        assert a.duel_safe((0,0,24),(1,0),100)
    # Feint returns once under no urgent pressure; navigation cannot consume
    # a planned combat burst in the background.
    b=mod.Kinesis(Flat(),4,'duel',42,'wide');b.strafe=1;b.direction_since=99.7
    b.intent="feint";b.intent_until=100.;b.commit=100.;b.last_cue=100.
    b._intent(100.01,250,False,0,True)
    assert b.strafe==-1 and b.intent=="hold"
    b.pursuing=True;b.burst_left=4;b.intent="burst"
    b._intent(100.1,600,False,0,True)
    assert b.burst_left==0 and b.intent=="hold"
    class Blocked(Flat):
        def safe(self,*a):return False
    b=mod.Kinesis(Blocked(),4,'duel',42,'wide');b.yaw=0;b.strafe=1;b.intent="burst"
    b.burst_left=3;b.last_visible=100
    m=seat();op=seat((240,0,24))
    assert b._move(100,m,(99.85,m,op),240,True)==(0,0,0)
    assert b.burst_left==0 and b.duel_move_state=="safety_redirect"
    # Stable level, command protocol and future-independent initial firing;
    # various seeds, styles and levels. No live engine is used.
    frames=0
    for style in (*mod.STYLE_NAMES,'mix'):
        for level in (1,4,5):
            for seed in (11,29):
                trace,_,b=replay(mod,'duel',style,level,seed,650)
                assert b.level==level and b.mode=='duel'
                assert all(len(c)==7 and c[4]==mod.LG and all(x in (-127,0,127) for x in c[:3]) for c,*_ in trace)
                assert all(not c[3] for c,*_ in trace[:math.floor(mod.PROFILES[level]['delay']/.025)])
                frames+=len(trace)
    return dict(invariants='PASS',synthetic_frames=frames,quadrant_cases=8,known_geometry_cases=4)

def main():
    mod=load(Path(__file__).resolve().parent,'candidate')
    out={'candidate':probes(mod)}
    if '--verify' in sys.argv:out['verification']=verify(mod,out['candidate'])
    if '--baseline' in sys.argv:
        old=load(sys.argv[sys.argv.index('--baseline')+1],'baseline')
        out['baseline']=probes(old)
        out['unchanged_modes']={}
        for mode in ('coach','fixed'):
            equal=0
            for seed in (1,4,17):
                a,_,_=replay(old,mode,'mix',4,seed); b,_,_=replay(mod,mode,'mix',4,seed)
                equal+=a==b
                if '--verify' in sys.argv:assert a==b,(mode,seed)
            out['unchanged_modes'][mode]=f'{equal}/3 identical synthetic sequences'
        # Performance is indicative only, same synthetic input and host.
        out['median_step_ms']={}
        for name,m in [('baseline',old),('candidate',mod)]:
            timings=[replay(m,'duel','mix',4,s,2400)[1] for s in (1,4,17)]
            out['median_step_ms'][name]=round(statistics.median(timings),5)
    print(json.dumps(out,indent=2))
if __name__=='__main__':main()
