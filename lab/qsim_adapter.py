"""Exploratory adapter: compiled upstream map movement; explicit LG Vamp
approximation, NOT equivalent to qzeroded. Experimental ioquake3 body traces;
no lag compensation or authoritative vampire event ordering. Preserve that
distinction in every output.
"""
from pathlib import Path
from dataclasses import asdict
import math, os, time, random, statistics, hashlib, ctypes
import numpy as np
from .core import load_brain, DuelPair, DT, Rules, Seat
from .telemetry import Trace, atomic_json
BACKEND='qsim_body_collision_counterbalanced_unvalidated'
def runtime(bsp,upstream,lib):
    import sys
    upstream=Path(upstream).resolve();bsp=Path(bsp).resolve();lib=Path(lib).resolve()
    if not (bsp.is_file() and lib.is_file() and (upstream/'game/qsim.py').is_file()):
        raise FileNotFoundError('BSP, compiled libqsim and upstream checkout required; see lab README')
    os.environ['QLBOT2_QSIM']=str(lib)
    sys.path[:0]=[str(upstream/'game'),str(upstream)]
    from qsim import World, QL_PARAMS, QL_WADE, QL_STEP, SOLID, LAVA, SLIME
    base=load_brain('v6')
    class SharedArena(base.Arena):
        def __init__(self):
            self.world=World(str(bsp),n=2,params=dict(QL_PARAMS,auto_hop=0))
            self.world.set_params2(QL_WADE,QL_STEP);self.world.add_solids()
            lib=self.world.lib
            if not hasattr(lib,'qsim_body_collision') or not hasattr(lib,'qsim_body_ducked') or not hasattr(lib,'qsim_body_step_reverse'):
                raise RuntimeError('Recompile upstream with lab/qsim_body_collision.patch; old unpatched backend rejected')
            lib.qsim_body_collision.argtypes=[ctypes.c_int];lib.qsim_body_collision.restype=None
            lib.qsim_body_ducked.argtypes=[ctypes.c_int];lib.qsim_body_ducked.restype=ctypes.c_int
            lib.qsim_body_collision(1)
            lib.qsim_body_step_reverse.argtypes=[ctypes.c_int];lib.qsim_body_step_reverse.restype=None
            self.world.set_snap(False);self.world.set_params3(False,True);self.world.set_params4(True)
            self.mask,self.hazard=SOLID,LAVA|SLIME
            self.lo,self.hi=self.world.bounds()
            self.pads=[(tuple(float(x) for x in a),tuple(float(x) for x in b)) for kind,a,b in self.world.trigger_spots() if kind==0]
            self.anchor=(0.,0.,-62.);self.grid=64;self.nodes,self.edges,self.buckets=[],[],{ }
            self._build_routes()
    return SharedArena(),base
def eye(seat):
    return (seat['pos'][0],seat['pos'][1],seat['pos'][2]+(12 if seat['ducked'] else 26))
def box(seat):
    x,y,z=seat['pos'];top=16 if seat['ducked'] else 32
    return ((x-15,y-15,z-24),(x+15,y+15,z+top))
def bodies_overlap(s1,s2,tol=.001):
    lo1,hi1=box(s1);lo2,hi2=box(s2)
    return all(min(b,d)-max(a,c)>tol for a,b,c,d in zip(lo1,hi1,lo2,hi2))
def viewdir(pitch,yaw):
    p,y=map(math.radians,(pitch,yaw));c=math.cos(p)
    return (c*math.cos(y),c*math.sin(y),-math.sin(p))
def ray_box(origin,direction,lo,hi,limit):
    t0,t1=0.,limit
    for x,d,a,b in zip(origin,direction,lo,hi):
        if abs(d)<1e-9:
            if x<a or x>b:return None
        else:
            l,h=sorted(((a-x)/d,(b-x)/d));t0=max(t0,l);t1=min(t1,h)
            if t0>t1:return None
    return t0
def hit(arena,s1,s2,view,range_units):
    o=eye(s1);d=viewdir(*view);lo,hi=box(s2);t=ray_box(o,d,lo,hi,range_units)
    if t is None:return False
    end=tuple(a+b*min(range_units,t+.01) for a,b in zip(o,d))
    tr=arena.world.trace(o,end,mask=arena.mask)
    return not tr['startsolid'] and tr['fraction']>=.999
def exposure(arena,s1,s2,range_units):
    """Aim-independent directional opportunity via three body samples.
    A conservative geometry proxy; not authoritative engine opportunity."""
    o=eye(s1);lo,hi=box(s2)
    nearest=tuple(max(a,min(b,x)) for x,a,b in zip(o,lo,hi))
    if math.dist(o,nearest)>range_units:return False
    x,y,z=s2['pos'];top=hi[2]-z
    for offset in (5.,max(5.,top-3),-14.):
        dest=(x,y,z+offset);delta=tuple(a-b for a,b in zip(dest,o));dist=math.sqrt(sum(v*v for v in delta))
        if dist<1e-8:continue
        d=tuple(v/dist for v in delta);t=ray_box(o,d,lo,hi,range_units)
        if t is None:continue
        end=tuple(a+b*min(range_units,t+.01) for a,b in zip(o,d))
        tr=arena.world.trace(o,end,mask=arena.mask)
        if not tr['startsolid'] and tr['fraction']>=.999:return True
    return False
def vamp_hp(hp,raw,cap=200.,vamp=1.):
    # Simultaneous netting assumption; no over-heal. Record gross and
    # effective heal separately, never infer gross from HP deltas.
    after=[];healed=[]
    for i in range(2):
        damaged=hp[i]-raw[1-i];heal=min(max(0.,cap-damaged),raw[i]*vamp)
        after.append(max(0.,min(cap,damaged+heal)));healed.append(heal)
    return after,healed
def select_positions(arena,seed,band):
    rng=random.Random(seed^0x8E33);nodes=list(arena.nodes)
    bounds={'close':(145,205),'mid':(205,315),'far':(340,510)}[band]
    choices=[];indices=list(range(len(nodes)));rng.shuffle(indices)
    for i in indices:
        p=nodes[i];candidates=[q for q in nodes if abs(q[2]-p[2])<=20 and bounds[0]<=math.dist(p,q)<=bounds[1]]
        rng.shuffle(candidates)
        for q in candidates[:20]:
            if arena.see(p,q) and arena.see(q,p):
                # nodes previously tested for real map hull; verify floor support
                if all(arena.world.trace(v,(v[0],v[1],v[2]-55))['fraction']<.99 for v in (p,q)):
                    return p,q
    raise RuntimeError('no valid initial pair for '+band)
def run_match(job,paths,attempt_dir):
    start=time.monotonic();rules=Rules(**job.get('rules',{}))
    arena,mod=runtime(*paths);w=arena.world
    w.lib.qsim_body_step_reverse(int(job['side']))
    specs=[Seat(**s) for s in job['seats']];pair=DuelPair(arena,specs)
    p,q=select_positions(arena,job['seed'],job['band'])
    positions=(p,q) if job['side']==0 else (q,p)
    yaw=[mod.yaw_pitch(positions[i],positions[1-i])[0] for i in range(2)]
    pitch=[mod.yaw_pitch(positions[i],positions[1-i])[1] for i in range(2)]
    for i in range(2):w.reset(i,positions[i],yaw=yaw[i])
    hp=[rules.max_hp]*2;gross=[0.,0.];heal=[0.,0.];fire=[0,0];shots=[0,0];hits=[0,0]
    previous_buttons=[0,0];previous_up=[0,0];next_shot=list(rules.fire_phase)
    total_exp=[0.,0.];jump=[0,0];air=[0,0];commands_side=[0,0];lastsign=[0,0];actual_rev=[0,0]
    redirect=[0,0];timing=[[],[]];intents=[{},{}];tick_count=0;end='timeout';overlap=False
    rec_path=Path(attempt_dir)/'ticks.jsonl.gz'
    with Trace(rec_path) as trace:
        for k in range(round(job['seconds']/DT)):
            state=w.state()
            if not np.isfinite(state).all():raise RuntimeError('nonfinite world state')
            def seats(st):
                return [dict(pos=tuple(map(float,st[i,:3])),vel=tuple(map(float,st[i,3:6])),
                  view=(pitch[i],yaw[i]),health=hp[i],armor=0,alive=hp[i]>0,ducked=bool(w.lib.qsim_body_ducked(i)),
                  buttons=previous_buttons[i],dmg_dealt=gross[i],weapon=6,kills=0,ground=bool(st[i,6])) for i in range(2)]
            before=seats(state)
            # Pair decisions use the same pre-action snapshot and logical clock.
            out=pair.commands(100.+k*DT,before,k==0)
            cmds=[r['cmd'] for r in out]
            moves=np.array([c[:3] for c in cmds],np.int8)
            angles=np.array([[c[5],c[6]] for c in cmds],np.float32)
            msec=[rules.tick_ms//rules.substeps]*rules.substeps
            for j in range(rules.tick_ms%rules.substeps):msec[j]+=1
            overlap=False
            for ms in msec:
                w.step(moves,angles,ms)
                intermediate=seats(w.state())
                if bodies_overlap(*intermediate):overlap=True
            state=w.state()
            if not np.isfinite(state).all():raise RuntimeError('nonfinite world state after move')
            pitch=[float(c[5]) for c in cmds];yaw=[float(c[6]) for c in cmds]
            previous_buttons=[int(c[3]) for c in cmds];previous_up=[int(c[2]) for c in cmds]
            current=seats(state);raw=[0.,0.];opportunities=[False,False];shot=[False,False]
            # Continue to reject residual overlaps; never conceal model defects.
            a,b=current[0]['pos'],current[1]['pos']
            overlap=overlap or bodies_overlap(*current)
            invalid_hazard=any(x<arena.lo[2]-20 for x in [a[2],b[2]]) or any(int(c)&arena.hazard for c in w.contents_n([a,b]))
            if not overlap and not invalid_hazard:
                for i,c in enumerate(cmds):
                    opportunities[i]=exposure(arena,current[i],current[1-i],rules.lg_range)
                    total_exp[i]+=DT*opportunities[i]
                    if c[3]:fire[i]+=1
                    if c[3] and k>=next_shot[i]:
                        shot[i]=True;shots[i]+=1;next_shot[i]=k+rules.lg_refire_ms//rules.tick_ms
                        if hit(arena,current[i],current[1-i],(pitch[i],yaw[i]),rules.lg_range):
                            hits[i]+=1;raw[i]=rules.lg_damage
                old_hp=hp[:]
                hp,inc_heal=vamp_hp(hp,raw,rules.max_hp,rules.vamp)
                for i in range(2):gross[i]+=raw[i];heal[i]+=inc_heal[i]
            else:
                old_hp=hp[:];inc_heal=[0.,0.]
                end='body_overlap_unmodeled' if overlap else 'hazard_unmodeled'
            for i,r in enumerate(out):
                c=cmds[i];jump[i]+=int(c[2]>0);air[i]+=int(not current[i]['ground'])
                # Relative lateral velocity; this is observed, not keypress.
                dx=current[1-i]['pos'][0]-current[i]['pos'][0];dy=current[1-i]['pos'][1]-current[i]['pos'][1];d=math.hypot(dx,dy)
                v=current[i]['vel'];lat=(v[0]*dy-v[1]*dx)/max(d,1e-6)
                side=1 if lat>40 else -1 if lat<-40 else 0
                if side and lastsign[i] and side!=lastsign[i]:actual_rev[i]+=1
                if side:lastsign[i]=side
                commands_side[i]+=int(c[1]!=0)
                redirect[i]+=int(r.get('duel_execution')=='safety_redirect')
                timing[i].append(float(r['ms']))
                name=r.get('duel_planned_intent') or r.get('intent','none');intents[i][name]=intents[i].get(name,0)+1
            tick_count+=1
            trace.write(dict(tick=k,t=round(k*DT,3),state=[dict(pos=s['pos'],vel=s['vel'],view=s['view'],ground=s['ground'],ducked=s['ducked']) for s in current],
                commands=cmds,planned=[r.get('duel_planned_intent') or r.get('intent') for r in out],
                execution=[r.get('duel_execution') for r in out],pressure=[r.get('pressure') for r in out],
                cue_contact=[r.get('contact') for r in out],aimerr=[r.get('aimerr') for r in out],
                visible=[r.get('visible') for r in out],opportunity=opportunities,shot=shot,raw=raw,heal=inc_heal,hp_before=old_hp,hp_after=hp,
                intent_pre=[r.get('lab_intent',{}) for r in out],model_invalid=bool(overlap or invalid_hazard)))
            if overlap or invalid_hazard:break
            if min(hp)<=0:end='elimination';break
    seconds=tick_count*DT
    seat_results=[]
    for i in range(2):
        t=timing[i];q=sorted(t);p99=q[max(0,math.ceil(len(q)*.99)-1)]
        seat_results.append(dict(spec=asdict(specs[i]),damage=gross[i],received=gross[1-i],healing=heal[i],hp=hp[i],
            shots=shots[i],hits=hits[i],accuracy=hits[i]/shots[i] if shots[i] else None,exposure_s=total_exp[i],
            exposure_share=total_exp[i]/seconds,dps=gross[i]/seconds,net_dps=(gross[i]-gross[1-i])/seconds,
            dps_exposed=gross[i]/total_exp[i] if total_exp[i]>0 else None,
            fire_frames=fire[i],jump_command_frames=jump[i],air_frames=air[i],actual_reversals=actual_rev[i],
            right_key_frames=commands_side[i],safety_redirect_frames=redirect[i],intents=intents[i],step_median_ms=statistics.median(t),step_p99_ms=p99))
    result=dict(backend=BACKEND,job=job,status='model_invalid' if end.endswith('_unmodeled') else 'valid_exploratory',
        termination=end,seconds=seconds,ticks=tick_count,starts=positions,wall_seconds=time.monotonic()-start,seats=seat_results,
        body_step_order='reversed' if job['side'] else 'forward',trace_bytes=rec_path.stat().st_size,limitations=['not qzeroded','experimental sequential Pmove body traces; native Quake Live collision not validated','approximate hitscan, refire, simultaneous vampirism and hitbox timing','no network interpolation or lag compensation','single bout; no respawn'])
    atomic_json(Path(attempt_dir)/'summary.json',result);return result
