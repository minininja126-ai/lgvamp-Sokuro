"""Shared two-controller orchestration; game adapters supply authoritative state.
Nothing invokes an LLM. No controller sees the other controller's new command.
"""
from dataclasses import dataclass, asdict
from pathlib import Path
import copy, importlib.util, math, random, types
from collections import deque
ROOT=Path(__file__).resolve().parents[1]
DT=.025
@dataclass(frozen=True)
class Seat:
    version:str='v6'
    style:str='mix'
    level:int=4
    aim:str='native'
    seed:int=1
@dataclass(frozen=True)
class Rules:
    # Explicit unverified simulator assumptions; native adapter must measure.
    tick_ms:int=25
    lg_refire_ms:int=50
    lg_range:float=768.
    lg_damage:float=6.
    max_hp:float=200.
    vamp:float=1.
    substeps:int=3
    # A/B with opposite phase uses a different first legal fire tick.
    fire_phase:tuple=(0,1)
    def __post_init__(self):
        if self.tick_ms!=25 or self.lg_refire_ms%self.tick_ms or self.substeps<1 or self.substeps>self.tick_ms:
            raise ValueError('unsupported tick/refire/substep configuration')
        if not (self.lg_range>0 and self.lg_damage>0 and self.max_hp>0 and 0<=self.vamp<=1):
            raise ValueError('invalid rules')
        if len(self.fire_phase)!=2 or any(x not in (0,1) for x in self.fire_phase):
            raise ValueError('invalid fire phase')
def load_brain(version):
    path=ROOT/'kinesis_brain.py' if version in ('v6','v9') else ROOT/'lab/baseline/kinesis_brain_v5.py' if version=='v5' else None
    if version=='v6f':path=ROOT/'lab/baseline/kinesis_brain_v6.py'
    elif version=='v7':path=ROOT/'lab/baseline/kinesis_brain_v7.py'
    elif version=='v8':path=ROOT/'lab/baseline/kinesis_brain_v8.py'
    elif version in ('gated','release','combined'):path=ROOT/'lab/variants'/f'kinesis_brain_{version}.py'
    if path is None:raise ValueError(f'unknown version {version}')
    spec=importlib.util.spec_from_file_location('kinesis_lab_'+version,path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod
class AimOverride:
    """Independent, delayed aim mechanisms for development controls only.
    Parameters are hypotheses, not a model of a particular human player.
    """
    def __init__(self,kind,mod,seed):
        if kind not in ('reactive','predictive','center','rhythm','holdout'):
            raise ValueError(kind)
        self.kind=kind;self.mod=mod;self.seed=seed;self.reset()
    def reset(self):
        self.rng=random.Random(self.seed);self.center=None;self.prev=None;self.turns=deque(maxlen=6)
        self.last_turn=None;self.sample=-1e20;self.ny=self.np=0.
    def aim(self,brain,now,dt,me,mem,seen,original):
        m=self.mod;p=brain.profile()
        if not mem or not seen:
            self.center=None;self.prev=None;self.last_turn=None;self.turns.clear()
            return original(now,dt,me,mem,seen)
        ts,_,enemy=mem
        pos=tuple(enemy['pos']);vel=tuple(enemy['vel'])
        if self.prev is not None and ts<self.sample:self.reset()
        if ts>self.sample:
            if self.prev is not None:
                vv=self.prev
                if vel[0]*vv[0]+vel[1]*vv[1]<0 and math.hypot(*vel[:2])>40 and math.hypot(*vv[:2])>40:
                    if self.last_turn is not None:self.turns.append(ts-self.last_turn)
                    self.last_turn=ts
            elapsed=max(.005,min(.12,ts-self.sample))
            if self.center is None:self.center=pos
            else:
                f=1-math.exp(-elapsed/.17)
                self.center=tuple(a+(b-a)*f for a,b in zip(self.center,pos))
            self.prev=vel;self.sample=ts
        age=max(0,now-ts);lead=0.
        if self.kind=='predictive':lead=min(.23,age+.055)
        elif self.kind=='center':
            pos=self.center
            lead=0.
        elif self.kind=='rhythm':
            lead=min(.22,age+.035)
            # Extrapolation can anticipate a recurring reversal using only past
            # intervals. No future sample or opponent intention is supplied.
            if len(self.turns)>=3 and self.last_turn is not None:
                span=sorted(self.turns)[len(self.turns)//2]
                if .09<span<.9 and max(self.turns)-min(self.turns)<.18:
                    left=max(0,span-(ts-self.last_turn))
                    if left<lead:lead=2*left-lead
        elif self.kind=='holdout':lead=min(.20,age*.55+.02)
        if lead:pos=tuple(a+b*lead for a,b in zip(pos,vel))
        y,pitch=m.yaw_pitch(me['pos'],pos,12 if me.get('ducked') else 26,0 if enemy.get('ducked') else 5)
        if brain.yaw is None:brain.yaw=me['view'][1]%360;brain.pitch=me['view'][0]
        decay=math.exp(-dt/.18);sigma=p['noise']*math.sqrt(max(0.,1-decay*decay))
        self.ny=self.ny*decay+self.rng.gauss(0,sigma);self.np=self.np*decay+self.rng.gauss(0,sigma*.55)
        tau=p['aim_tau']*(1.2 if self.kind=='center' else 1.)
        dy=m.clamp(m.angle_diff(y+self.ny,brain.yaw)/tau,-p['turn'],p['turn'])
        dp=m.clamp((m.clamp(pitch+self.np,-85,85)-brain.pitch)/tau,-p['turn']*.6,p['turn']*.6)
        brain.yv+=m.clamp(dy-brain.yv,-p['accel']*dt,p['accel']*dt)
        brain.pv+=m.clamp(dp-brain.pv,-p['accel']*dt,p['accel']*dt)
        brain.yaw=(brain.yaw+brain.yv*dt)%360;brain.pitch=m.clamp(brain.pitch+brain.pv*dt,-85,85)
        err=m.angular_error(brain.yaw,brain.pitch,y,pitch)
        dist=math.hypot(enemy['pos'][0]-me['pos'][0],enemy['pos'][1]-me['pos'][1])
        cone=m.clamp(math.degrees(math.atan2(18,max(60,dist)))+1.5,2.1,9.)
        good=seen and dist<760 and err<cone+1.5
        brain.fire_timer=max(0,brain.fire_timer-dt);brain.acquire=brain.acquire+dt if seen else 0.
        brain.bad_aim=0. if good else brain.bad_aim+dt
        if not brain.fire and good and brain.acquire>=.075 and brain.fire_timer<=0:
            brain.fire=True;brain.fire_timer=self.rng.uniform(.12,.25)
        elif brain.fire and (not seen or dist>=780 or (brain.bad_aim>=.12 and brain.fire_timer<=0)):
            brain.fire=False;brain.fire_timer=self.rng.uniform(.065,.13)
        return err,dist
class DuelPair:
    def __init__(self,arena,seats):
        if len(seats)!=2 or seats[0].seed==seats[1].seed:raise ValueError('two independent seeds required')
        self.specs=tuple(seats);self.brains=[];self.aims=[];self.last_time=None;self.intent_records=[{},{}]
        for index,spec in enumerate(seats):
            mod=load_brain(spec.version)
            brain=mod.Kinesis(arena,spec.level,'duel',spec.seed,spec.style)
            override=None
            if spec.aim!='native':
                override=AimOverride(spec.aim,mod,spec.seed^0xDA7A)
                original=brain._aim
                def bind(ov,orig):
                    return lambda this,now,dt,me,mem,seen:ov.aim(this,now,dt,me,mem,seen,orig)
                brain._aim=types.MethodType(bind(override,original),brain)
            original_intent=brain._intent
            def capture(original,index):
                def wrapped(this,now,dist,contact,*args,**kwargs):
                    seen=kwargs.get("seen",args[1] if len(args)>1 else True)
                    old=int(this.burst_left); before=this.intent
                    rec=dict(visible=bool(seen),pressure=max(this.cue_contact,this.threat*.85),
                             cue_contact=this.cue_contact,distance=dist,old_burst=old,old_intent=before,
                             trailing_s=getattr(this,'duel_trailing_s',None),miss_s=this.miss_s)
                    result=original(now,dist,contact,*args,**kwargs)
                    rec.update(new_burst=int(this.burst_left),new_intent=this.intent,
                               flip_count=this.burst_flip_count)
                    self.intent_records[index]=rec
                    return result
                return wrapped
            brain._intent=types.MethodType(capture(original_intent,index),brain)
            self.brains.append(brain);self.aims.append(override)
    def commands(self,t,seats,new_session=False):
        if len(seats)!=2:raise ValueError('two seats required')
        if not math.isfinite(t) or (self.last_time is not None and t<=self.last_time):raise ValueError('game clock reversed/duplicated')
        self.last_time=t
        # Both copies are made before any controller runs. Preserve seat order.
        frame=copy.deepcopy(tuple(seats))
        snapshots=[dict(t=t,seats=(copy.deepcopy(frame[i]),copy.deepcopy(frame[1-i])),new_session=new_session) for i in range(2)]
        if new_session or not all(s['alive'] for s in frame):
            for aim in self.aims:
                if aim:aim.reset()
        out=[brain.step(snap) for brain,snap in zip(self.brains,snapshots)]
        for i,row in enumerate(out):
            row['lab_intent']=dict(self.intent_records[i])
            cmd=row['cmd']
            if len(cmd)!=7 or cmd[4]!=6 or any(v not in (-127,0,127) for v in cmd[:3]) or cmd[3] not in (0,1):
                raise RuntimeError(f'invalid command {cmd}')
            if not all(math.isfinite(float(v)) for v in cmd):raise RuntimeError('nonfinite command')
        return out
def spec_dict(s):return asdict(s)
