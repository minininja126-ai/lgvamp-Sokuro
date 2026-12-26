"""Kinesis LG V9 Duel: coupled 2D Semi-Markov + Hierarchical GLM human-grounded sparring brain.
Duel mode uses V9 architecture (duel_v9.py); Coach, Fixed, _aim, _sample, PROFILES,
LG_STYLES, Metrics and _diagnostic remain strictly preserved from V5/V7/V8.
The engine owns movement, damage and collision; this process issues key commands.
"""
import argparse, collections, hashlib, heapq, importlib.util, json, math, os, pickle, random, struct, sys, time, traceback
from pathlib import Path


def _load_duel_v9():
    p = Path(__file__).resolve().parent / "duel_v9.py"
    spec = importlib.util.spec_from_file_location("_kinesis_duel_v9_" + str(abs(hash(str(p)))), p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


duel_v9 = _load_duel_v9()

TAU = 2 * math.pi
# Calibration from demo0000.dm_91 (Thunderstruck, 2026-12-24), conditional on observed LG duels.
# Wide: xantz 47 directional intervals, median 175ms; tight: aiming with my paws 44, median 125ms.
# Durations here are *keyboard hold* hypotheses, not copies of observed velocity intervals.
# Health disadvantage was under-sampled; style uses recent delayed damage exchange, not hidden HP.
# Six observational archetypes, not six individual player clones. Values are bounded hypotheses
# seeded by both demos, excluding prolonged immobility in the second. Each has a different
# movement policy; attack precision and the opponent's actual private health are not style inputs.
LG_STYLES = {
    "wide": dict(range=273, engage=390, near=175, micro=(.125,.20), short=(.17,.30), long=(.44,.85), burst=(3,6), weight=.32, trailing=.75, hp_fast=.10, pressure=.20, far_fast=.05),
    "tight": dict(range=181, engage=300, near=115, micro=(.075,.15), short=(.10,.23), long=(.34,.70), burst=(3,7), weight=.52, trailing=.72, hp_fast=.0, pressure=.22, far_fast=.02),
    "reactive": dict(range=241, engage=355, near=145, micro=(.075,.145), short=(.115,.24), long=(.34,.70), burst=(3,7), weight=.47, trailing=.82, hp_fast=.02, pressure=.27, far_fast=.20),
    "variable": dict(range=197, engage=315, near=115, micro=(.090,.17), short=(.16,.32), long=(.52,.98), burst=(3,5), weight=.22, trailing=.92, hp_fast=.24, pressure=.23, far_fast=-.05),
    "patient": dict(range=208, engage=335, near=128, micro=(.16,.23), short=(.25,.46), long=(.60,1.13), burst=(2,4), weight=.035, trailing=.68, hp_fast=-.05, pressure=.02, far_fast=0.),
    "close": dict(range=157, engage=275, near=95, micro=(.095,.17), short=(.15,.29), long=(.40,.78), burst=(3,6), weight=.30, trailing=.92, hp_fast=.11, pressure=.12, far_fast=0.),
}
STYLE_NAMES=tuple(LG_STYLES)
# Orthogonal spacing archetypes observed in all four demos; not one profile per player.
# ah ah ah / Kreuzritter / 3style3 / Dertah: net approach; whoami / Giuseppe: net retreat.
SPACING = {"press": (1.0,.55), "balanced": (.75,.75), "guard": (.55,1.0)}
SPACING_WEIGHTS = {
    "wide": (4,4,2),"tight": (4,4,2),"reactive": (3,5,2),
    "variable": (2,5,3),"patient": (2,5,3),"close": (6,3,1)
}


LG = 6
DT = .025
WEAPONS = ("rl", "rg", "lg", "mg", "sg", "gl", "pg", "hmg", "g")
PROFILES = {
    1: dict(delay=.240, aim_tau=.135, noise=2.5, turn=300, accel=1450, entropy=.23, response=.32),
    2: dict(delay=.205, aim_tau=.105, noise=1.9, turn=380, accel=1850, entropy=.34, response=.42),
    3: dict(delay=.175, aim_tau=.082, noise=1.35, turn=460, accel=2350, entropy=.47, response=.54),
    4: dict(delay=.150, aim_tau=.062, noise=.95, turn=550, accel=2900, entropy=.60, response=.65),
    5: dict(delay=.125, aim_tau=.050, noise=.68, turn=620, accel=3400, entropy=.72, response=.75),
}
def clamp(x, a, b): return min(b,max(a,x))
def sign(x): return (x>0)-(x<0)
def angle_diff(a,b): return (a-b+180)%360-180
def normxy(x,y): return math.hypot(x,y)
def unitxy(x,y):
    n=normxy(x,y)
    return (x/n,y/n) if n>1e-6 else (1.,0.)
def yaw_pitch(a,b, eye=26, chest=5):
    dx,dy,dz = b[0]-a[0],b[1]-a[1],b[2]+chest-a[2]-eye
    return math.degrees(math.atan2(dy,dx))%360, -math.degrees(math.atan2(dz,max(1e-6,normxy(dx,dy))))
def angular_error(yaw,pitch,desired_yaw,desired_pitch):
    y1,y2,p1,p2=map(math.radians,(yaw,desired_yaw,pitch,desired_pitch))
    dot=math.cos(p1)*math.cos(p2)*math.cos(y1-y2)+math.sin(p1)*math.sin(p2)
    return math.degrees(math.acos(clamp(dot,-1,1)))
def weighted(rng, items):
    total=sum(max(0.,v) for _,v in items); x=rng.random()*total
    for name,weight in items:
        x-=max(0.,weight)
        if x<=0:return name
    return items[-1][0]
def copy_seat(s):
    return {k:(tuple(v) if isinstance(v,list) else v) for k,v in s.items()}
def keys_for_world(dx,dy,yaw):
    # QL signs: positive right is (sin(yaw), -cos(yaw)).
    a=math.radians(yaw)
    f=dx*math.cos(a)+dy*math.sin(a); right=dx*math.sin(a)-dy*math.cos(a)
    # keyboard-like commands; no arbitrary movement speed scaling
    return (127*sign(f) if abs(f)>=.38 else 0,127*sign(right) if abs(right)>=.38 else 0)

def duel_native_directions(yaw):
    """World vectors corresponding to the eight legal keyboard combinations."""
    a=math.radians(yaw); fx,fy=math.cos(a),math.sin(a);rx,ry=fy,-fx
    for f,r in ((1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1)):
        x,y=unitxy(f*fx+r*rx,f*fy+r*ry)
        yield (x,y,127*f,127*r)

def duel_direction_choices(dx,dy,yaw,lateral=None,side=0):
    """Rank feasible native directions in world space.
    In combat (lateral & side):
    1) Preserve +side aligned to desired vector;
    2) If +side is blocked by wall/ledge, prioritize -side (clean lateral reversal)
       BEFORE falling back to pure forward/back (+-127, 0) down the opponent's beam;
    3) Use pure radial only if both lateral directions are blocked."""
    choices=list(duel_native_directions(yaw))
    def alignment(q):return dx*q[0]+dy*q[1]
    def lat_proj(q):return q[0]*lateral[0]+q[1]*lateral[1]
    ordered=sorted(choices,key=alignment,reverse=True)
    if not lateral or not side:return ordered
    primary=[q for q in ordered if side*lat_proj(q)>=.10 and alignment(q)>=.4]
    opp_lat=[q for q in ordered if (-side)*lat_proj(q)>=.10 and q not in primary]
    opp_lat.sort(key=lambda q:(abs(lat_proj(q))>=.65,alignment(q)),reverse=True)
    rest=[q for q in ordered if q not in primary and q not in opp_lat]
    return primary+opp_lat+rest

class Arena:
    def __init__(self,bsp):
        sys.path.insert(0,"/qlbot2/game"); sys.path.insert(0,"/qlbot2")
        from qsim import World, SOLID, LAVA, SLIME
        self.world=World(str(bsp),n=1); self.world.add_solids()
        self.mask,self.hazard=SOLID,LAVA|SLIME
        self.lo,self.hi=self.world.bounds()
        self.pads=[(tuple(float(x) for x in a),tuple(float(x) for x in b)) for kind,a,b in self.world.trigger_spots() if kind==0]
        self.anchor=(0.,0.,-62.)
        self.grid=64
        self.nodes,self.edges,self.buckets=[],[],{}
        self._build_routes()
    def _build_routes(self):
        # Coarse walkable graph generated from the real BSP hull, not from a foreign map.
        # Native engine still performs the actual walk, step and launch-pad movement.
        g=self.grid
        heights=sorted({round(float(e["origin"][2])) for e in self.world.spawns()} | set(range(-430,-20,32)))
        for ix in range(math.ceil(float(self.lo[0])/g),math.floor(float(self.hi[0])/g)+1):
            for iy in range(math.ceil(float(self.lo[1])/g),math.floor(float(self.hi[1])/g)+1):
                x,y=ix*g,iy*g; zs=[]
                for h in heights:
                    tr=self.world.trace((x,y,h+18),(x,y,h-105))
                    if tr["startsolid"] or tr["fraction"]>=.99 or tr["normal"][2]<.60:continue
                    z=float(tr["endpos"][2])+26
                    if any(abs(z-z2)<16 for z2 in zs):continue
                    if int(self.world.contents_n([(x,y,z-15)])[0])&self.hazard:continue
                    box=self.world.trace((x,y,z),(x,y,z),mins=(-15,-15,-23),maxs=(15,15,30))
                    if box["startsolid"] or box["allsolid"]:continue
                    k=len(self.nodes);self.nodes.append((x,y,z));self.edges.append([])
                    self.buckets.setdefault((ix,iy),[]).append(k);zs.append(z)
        for (ix,iy),inds in self.buckets.items():
            for i in inds:
                a=self.nodes[i]
                for dx,dy in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)):
                    for j in self.buckets.get((ix+dx,iy+dy),()):
                        b=self.nodes[j];dz=b[2]-a[2]
                        if dz>70 or dz< -345:continue
                        if dz<-70:
                            head=a[2]+6
                            across=self.world.trace((a[0],a[1],head),(b[0],b[1],head),mins=(-15,-15,-23),maxs=(15,15,30))
                            land=self.world.trace((b[0],b[1],head),(b[0],b[1],b[2]+3),mins=(-15,-15,-23),maxs=(15,15,30))
                            if min(across["fraction"],land["fraction"])>=.90 and not across["startsolid"]:
                                self.edges[i].append((j,math.dist(a,b)+150))
                        elif dz>24:
                            # Candidate jump/step route: bounded by native jump rise + step;
                            # a jump command is used, never a forced position.
                            height=b[2]+8
                            lift=self.world.trace((a[0],a[1],a[2]+5),(a[0],a[1],height),mins=(-15,-15,-23),maxs=(15,15,30))
                            across=self.world.trace((a[0],a[1],height),(b[0],b[1],height),mins=(-15,-15,-23),maxs=(15,15,30))
                            if lift["fraction"]>=.90 and across["fraction"]>=.90 and not lift["startsolid"]:
                                self.edges[i].append((j,math.dist(a,b)+75))
                        else:
                            tr=self.world.trace((a[0],a[1],max(a[2],b[2])+5),(b[0],b[1],max(a[2],b[2])+5),mins=(-15,-15,-23),maxs=(15,15,30))
                            if tr["fraction"]>=.90 and not tr["startsolid"]:
                                self.edges[i].append((j,math.dist(a,b)))
        # Short native jumps over gaps between adjacent ledges (Thunderstruck has split platforms).
        # Bound horizontal span below the normal jump range; never force a position.
        for (ix,iy),inds in self.buckets.items():
            for i in inds:
                a=self.nodes[i]
                for dx in range(-2,3):
                    for dy in range(-2,3):
                        if not(dx or dy):continue
                        for j in self.buckets.get((ix+dx,iy+dy),()):
                            if any(q==j for q,_ in self.edges[i]):continue
                            b=self.nodes[j]
                            span=normxy(b[0]-a[0],b[1]-a[1])
                            if not 65<=span<=145 or abs(b[2]-a[2])>16:continue
                            z=max(a[2],b[2])+32
                            lift=self.world.trace((a[0],a[1],a[2]+4),(a[0],a[1],z),mins=(-15,-15,-23),maxs=(15,15,30))
                            across=self.world.trace((a[0],a[1],z),(b[0],b[1],z),mins=(-15,-15,-23),maxs=(15,15,30))
                            land=self.world.trace((b[0],b[1],z),(b[0],b[1],b[2]+3),mins=(-15,-15,-23),maxs=(15,15,30))
                            if min(lift["fraction"],across["fraction"],land["fraction"])>=.95 and not lift["startsolid"]:
                                self.edges[i].append((j,span+110.))
        for pad,dest in self.pads:
            src=self.nearest((pad[0],pad[1],pad[2]+20));dst=self.nearest(dest)
            if src is not None and dst is not None and src!=dst:
                self.edges[src].append((dst,120.))
        print("map routes: {} nodes, {} links, {} pads".format(len(self.nodes),sum(map(len,self.edges)),len(self.pads)),file=sys.stderr)
    def nearest(self,pos):
        if not self.nodes:return None
        return min(range(len(self.nodes)),key=lambda i:(self.nodes[i][0]-pos[0])**2+(self.nodes[i][1]-pos[1])**2+4*(self.nodes[i][2]-pos[2])**2)
    def way(self, start, goal):
        src,dst=self.nearest(start),self.nearest(goal)
        if src is None or dst is None:return [goal]
        if src==dst:return [goal]
        q=[(0.,src)];cost={src:0.};prev={}
        while q:
            c,i=heapq.heappop(q)
            if c>cost[i]:continue
            if i==dst:break
            for j,w in self.edges[i]:
                if c+w<cost.get(j,1e99):cost[j]=c+w;prev[j]=i;heapq.heappush(q,(c+w,j))
        if dst not in prev:return [goal]
        path=[dst]
        while path[-1]!=src:path.append(prev[path[-1]])
        out=[self.nodes[i] for i in reversed(path[:-1])]
        return out+[goal]
    def search_target(self, pos, last=None):
        # Lower level: head to the real launch pad if seeking an opponent on the upper arena.
        if pos[2]<-240 and (last is None or last[2]>-220) and self.pads:
            a,b=self.pads[0];return (a[0],a[1],a[2]+20)
        return last if last is not None else self.anchor
    def see(self, a,b, duck=False):
        eye=(a[0],a[1],a[2]+(12 if duck else 26))
        # visible torso or head; map-only traces, no knowledge through walls
        return any(self.world.trace(eye,(b[0],b[1],b[2]+z),mask=self.mask)["fraction"]>=.985 for z in (6,22))
    def safe_drop(self,p,target):
        delta=target[2]-p[2];span=normxy(target[0]-p[0],target[1]-p[1])
        if not -345<=delta< -50 or span>170:return False
        z=p[2]+6
        a=self.world.trace((p[0],p[1],z),(target[0],target[1],z),mins=(-15,-15,-23),maxs=(15,15,30))
        b=self.world.trace((target[0],target[1],z),(target[0],target[1],target[2]+3),mins=(-15,-15,-23),maxs=(15,15,30))
        return not a["startsolid"] and a["fraction"]>.90 and b["fraction"]>.90 and not int(self.world.contents_n([(target[0],target[1],target[2]-14)])[0])&self.hazard
    def safe_jump(self,p,target):
        delta=target[2]-p[2];span=normxy(target[0]-p[0],target[1]-p[1])
        stepped=20<delta<=73 and span<=175
        gap=abs(delta)<=18 and 60<=span<=155 and not self.safe(p,unitxy(target[0]-p[0],target[1]-p[1]),min(span,105))
        if not (stepped or gap):return False
        z=max(target[2]+8,p[2]+32)
        a=self.world.trace((p[0],p[1],p[2]+3),(p[0],p[1],z),mins=(-15,-15,-23),maxs=(15,15,30))
        b=self.world.trace((p[0],p[1],z),(target[0],target[1],z),mins=(-15,-15,-23),maxs=(15,15,30))
        return not a["startsolid"] and a["fraction"]>.85 and b["fraction"]>.85
    def _duel_floor(self,x,y,reference,above=44,below=90):
        """Probe support, not just horizontal collision. Distances are
        conservative geometric hypotheses pending native Thunderstruck tests."""
        tr=self.world.trace((x,y,reference+above),(x,y,reference-below))
        if tr["startsolid"] or tr["allsolid"] or tr["fraction"]>=.99 or tr["normal"][2]<.60:return None
        z=float(tr["endpos"][2])
        if self.hazard and int(self.world.contents_n([(x,y,z+5)])[0])&self.hazard:return None
        return z

    def _duel_walk_profile(self,p,target):
        start=self._duel_floor(p[0],p[1],p[2],16,90)
        if start is None or not 0<=p[2]-start<=42:return None
        span=normxy(target[0]-p[0],target[1]-p[1])
        n=max(2,math.ceil(span/20))
        offset=p[2]-start
        points=[(p[0],p[1],start)]
        missing=False; walk=True
        for i in range(1,n+1):
            x=p[0]+(target[0]-p[0])*i/n;y=p[1]+(target[1]-p[1])*i/n
            z=self._duel_floor(x,y,p[2],48,90)
            prev=points[-1]
            if z is None:
                missing=True;walk=False
            elif prev[2] is None or abs(z-prev[2])>18:
                walk=False
            elif walk:
                h=max(z,prev[2])+offset+3
                lift=self.world.trace((prev[0],prev[1],prev[2]+offset+3),(prev[0],prev[1],h),mins=(-15,-15,-23),maxs=(15,15,30))
                across=self.world.trace((prev[0],prev[1],h),(x,y,h),mins=(-15,-15,-23),maxs=(15,15,30))
                if lift["startsolid"] or across["startsolid"] or min(lift["fraction"],across["fraction"])<.98:walk=False
            points.append((x,y,z))
        return start,points[-1][2],offset,walk,missing

    def duel_safe(self,p,direction,distance=100):
        # Retain the inexpensive V5 path; when a low obstacle is rejected,
        # test continuous step/ramp support rather than assuming a gap.
        if self.safe(p,direction,distance):return True
        target=(p[0]+direction[0]*distance,p[1]+direction[1]*distance,p[2])
        profile=self._duel_walk_profile(p,target)
        return bool(profile and profile[3])

    def duel_safe_jump(self,p,target):
        span=normxy(target[0]-p[0],target[1]-p[1])
        if not 35<=span<=155:return False
        profile=self._duel_walk_profile(p,target)
        if not profile:return False
        start,landing,offset,walk,missing=profile
        if landing is None or walk:return False
        rise=landing-start
        # 42 is a conservative candidate rise, not a verified server limit.
        # Flat/ramped surfaces and generic horizontal trace failure are NOT gaps.
        stepped=18<rise<=42 and not missing
        gap=abs(rise)<=18 and missing and 60<=span<=145
        if not (stepped or gap):return False
        land_z=landing+offset+3
        z=max(p[2]+24,land_z)
        a=self.world.trace((p[0],p[1],p[2]+3),(p[0],p[1],z),mins=(-15,-15,-23),maxs=(15,15,30))
        b=self.world.trace((p[0],p[1],z),(target[0],target[1],z),mins=(-15,-15,-23),maxs=(15,15,30))
        c=self.world.trace((target[0],target[1],z),(target[0],target[1],land_z),mins=(-15,-15,-23),maxs=(15,15,30))
        return not any(q["startsolid"] for q in (a,b,c)) and min(q["fraction"] for q in (a,b,c))>=.98

    def safe(self, p, direction, distance=105):
        dx,dy=direction
        ahead=(p[0]+dx*distance,p[1]+dy*distance,p[2]+3)
        tr=self.world.trace((p[0],p[1],p[2]+3),ahead,mins=(-15,-15,-23),maxs=(15,15,30))
        if tr["allsolid"] or tr["fraction"]<.70:return False
        ground=self.world.trace(ahead,(ahead[0],ahead[1],ahead[2]-90))
        if ground["fraction"]>=.99:return False
        z=float(ground["endpos"][2])
        if self.hazard and int(self.world.contents_n([(ahead[0],ahead[1],z+5)])[0])&self.hazard:return False
        return True

class Metrics:
    def __init__(self):
        self.t=self.firing=self.hit_ticks=self.received=self.dealt=0.
        self.pat=collections.defaultdict(lambda:[0.,0.])
        self.reversals=self.contacts=self.responses=self.recovery_count=0
        self.recovery_sum=0.;self.phase=None;self.recovery_start=None;self.last_phase=None
        self.last_hit=-100.;self.recovery_gap=False;self.recovery_censored=0;self.maintained=0
    def update(self, dt, pattern, firing, dealt_to_bot, dealt_by_bot, bot_reversed, now):
        self.t+=dt; self.received+=dealt_to_bot; self.dealt+=dealt_by_bot
        if firing:
            self.firing+=dt; ticks=max(0.,dealt_to_bot/6.0)
            self.hit_ticks+=ticks
            self.pat[pattern][0]+=dt; self.pat[pattern][1]+=ticks
        if bot_reversed:
            self.reversals+=1
            if self.recovery_start is None and firing and now-self.last_hit<=.12:
                self.recovery_start=now;self.recovery_gap=False
        if not firing:self.recovery_start=None
        if self.recovery_start is not None:
            age=now-self.recovery_start
            if now-self.last_hit>=.085 and age>=.05:self.recovery_gap=True
            if age>.35:
                if self.recovery_gap:self.recovery_censored+=1
                else:self.maintained+=1
                self.recovery_start=None
            elif dealt_to_bot>0 and self.recovery_gap:
                self.recovery_count+=1;self.recovery_sum+=age;self.recovery_start=None
        if dealt_to_bot>0:self.last_hit=now
    def summary(self):
        return dict(seconds=round(self.t,2),shooting_s=round(self.firing,2),
                    received_damage=round(self.received,1),bot_damage=round(self.dealt,1),
                    lg_contact_proxy=round(clamp(self.hit_ticks*.05/max(self.firing,.001),0,1),3),
                    contexts={k:{"shooting_s":round(v[0],2),"contact_proxy":round(clamp(v[1]*.05/max(v[0],.001),0,1),3)}
                              for k,v in self.pat.items()},
                    reversals=self.reversals,responses=self.responses,recovery_samples=self.recovery_count,recovery_censored=self.recovery_censored,maintained_contact=self.maintained,
                    mean_successful_recovery_ms=round(self.recovery_sum*1000/max(1,self.recovery_count),1))

class Kinesis:
    def __init__(self, arena, level=3, mode="duel", seed=1901, style="mix"):
        self.arena=arena; self.rng=random.Random(seed)
        self.level=int(clamp(level,1,5));self.mode=mode
        style=duel_v9.STYLE_ALIASES.get(style,style)
        self.move_rng=random.Random(seed ^ 0x51ACEE);self.style_choice=style if style in STYLE_NAMES else "mix";self.style=self._pick_style();self.spacing=self._pick_spacing()
        self.metrics=Metrics();self.level_bias=0.;self.last_metrics=0.;self.was_alive=False
        self.belief=duel_v9.DuelBeliefState();self.geom=duel_v9.LocalGeometrySensor(arena);self.opp_model=duel_v9.OpponentOnlineModel();self.rad_ctrl=duel_v9.RadialPhaseController(self.move_rng)
        self.reset_life()
    def _pick_style(self):
        if self.style_choice!="mix":return self.style_choice
        # Mixed style selection is independent of opponent observation and persists for an encounter.
        choices=[q for q in STYLE_NAMES if q!=getattr(self,"style",None)]
        if self.mode=="duel":
            return weighted(self.move_rng,[(q,duel_v9.DUEL_ARCHETYPES[q]["mix_w"]) for q in choices])
        return self.move_rng.choice(choices)
    def _pick_spacing(self):
        return weighted(self.move_rng,list(zip(("press","balanced","guard"),SPACING_WEIGHTS[self.style])))
    def reset_life(self):
        self.history=collections.deque(maxlen=80);self.memory=None;self.last_time=None
        self.yaw=self.pitch=None;self.yv=self.pv=0.;self.ny=self.np=0.
        self.fire=False;self.fire_timer=0.;self.bad_aim=0.;self.acquire=0.
        self.last_aim_sample=-100.; self.last_aim_velocity=None; self.motion_changed=-100.
        self.strafe=self.rng.choice((-1,1));self.last_strafe=self.strafe
        self.intent="long";self.intent_until=0.;self.commit=0.;self.cooldown=0.
        self.pattern="none";self.pattern_s=self.contact_s=0.;self.last_opp_side=0
        self.opp_reversals=collections.deque(maxlen=6);self.last_opp_turn=None
        self.relative_changes=collections.deque(maxlen=4);self.relative_side=None;self.last_relative_t=None;self.crouch_until=0.;self.last_crouch=-100.
        self.recovery=None;self.effect={"mirror":0.,"opposite":0.,"alternate":0.,"adad":0.}
        self.last_me_damage=self.last_opp_damage=None
        self.last_safe=(0.,0.);self.next_safety=0.;self.last_position=None
        self.last_seen_t=-100.;self.search_sign=1;self.last_resp=0.;self.last_reversal=0.
        self.route=[];self.route_goal=None;self.route_due=0.;self.search_goal=None
        self.actual_side=0;self.actual_reversal=-100.
        self.cue_contact=0.;self.lock_s=0.;self.miss_s=0.;self.aim_lead=0.;self.threat=0.;self.beam=0.
        self.cue_damage=None;self.cue_own_damage=None;self.trade_balance=0.;self.last_cue=-100.;self.last_visible=-100.;self.next_decision=0.
        self.style_until=0.
        self.burst_left=0;self.burst_due=0.;self.burst_started=0.;self.burst_cooldown=0.
        self.burst_flip_count=0;self.health=200.;self.last_jump=-100.;self.last_hit_cue=-100.
        self.direction_since=None;self.intent_started=0.;self.recent=collections.deque(maxlen=6)
        self.response=None;self.pursuing=False;self.fixed_index=0;self.search_epoch=0;self.search_next=0.;self.search_patrol=None
        # Duel-only state; other modes retain V5 decision/command paths.
        self.duel_lead_side=0;self.duel_lead_valid=False;self.duel_trailing_s=0.
        self.duel_feedback_epoch=-100.;self.duel_applied_side=0
        self.duel_move_state="initial";self.duel_last_request=(0.,0.)
        self.duel_last_command=(0,0);self.duel_burst_scale=1.
        self.duel_jump_origin=None;self.duel_jump_target=None;self.duel_jump_block_until=-100.
        self.duel_jump_block_target=None
        self.duel_jump_probe=None;self.duel_jump_probe_until=0.
        self.urgent_cooldown=0.;self.feint_cooldown=0.;self.stutter_phase=None;self.stutter_brake_until=0.
        self.crouch_delay_until=0.;self.last_wall_flip=-100.;self.duel_rad_cmd=0
        self.duel_band="mid";self.duel_economy="neutral";self.duel_lag_active=False
        self.duel_open_loop=False;self.duel_phrase_class="M";self.duel_dt=DT
        if hasattr(self,"belief"):self.belief.reset_life()
        if hasattr(self,"rad_ctrl"):self.rad_ctrl.reset()
        if hasattr(self,"geom"):self.geom.reset();self.duel_clear=self.geom.neutral()
        else:self.duel_clear=dict(curr=200.,opp=200.,fwd=200.,back=200.,diag_fwd=200.,diag_back=200.)
        if not hasattr(self,"coach_prev"):self._reset_coach()
        if not hasattr(self,"action_memory"):self.action_memory=collections.defaultdict(lambda:[0.,0.])
        if not hasattr(self,"pattern_evidence"):self.pattern_evidence=collections.defaultdict(lambda:[0.,0.])
    def _reset_coach(self):
        self.coach_prev=None;self.coach_votes=0;self.coach_context_prev={};self.coach_candidate=None
        self.coach_rating=float(self.level);self.coach_win_votes=0;self.coach_kills=None;self.coach_wins=0;self.coach_losses=0
        self.coach_last_share=None;self.coach_phase="observe";self.coach_phase_since=0.;self.coach_reason=None
        self.coach_cells=collections.defaultdict(lambda:[0.,0.]);self.coach_reference=None
        self.coach_result=None;self.coach_cycle=0
        self.coach_focus=None;self.coach_focus_until=0.;self.coach_epoch=0
        self.intent_times=collections.defaultdict(float)
    def configure(self, level=None,mode=None,style=None):
        if level is not None:self.level=int(clamp(int(level),1,5))
        if mode in ("duel","coach","fixed"):self.mode=mode
        if style is not None:style=duel_v9.STYLE_ALIASES.get(style,style)
        if style=="mix" or style in STYLE_NAMES:
            self.style_choice=style;self.style=self._pick_style();self.spacing=self._pick_spacing()
        self.level_bias=0.; self.metrics=Metrics(); self.last_metrics=0.; self.action_memory.clear();self.pattern_evidence.clear();self._reset_coach()
        if hasattr(self,"opp_model"):self.opp_model.reset()
        if hasattr(self,"belief"):self.belief.reset_session_cap()
        self.reset_life()
        return {"level":self.level,"mode":self.mode,"style":self.style_choice,"active_style":self.style}
    def _commit_reversal(self,now,prev_dur,new_side,delay,dist=200.):
        if new_side==self.strafe:return
        self.strafe=new_side;self.direction_since=now;self.last_reversal=now
        self.lock_s=0.;self.duel_trailing_s=0.
        self.belief.on_reversal(now,prev_dur,dist)
        self.opp_model.on_bot_reversal(now,new_side,delay)
    def profile(self):
        # Fixed and duel remain unaffected. Coach uses a bounded continuous interpolation
        # of existing human-limited difficulty profiles; never alters health or damage.
        x=clamp(self.coach_rating if self.mode=="coach" else self.level,1,5)
        lo=int(x);hi=min(5,lo+1);f=x-lo
        return PROFILES[lo] if not f else {k:PROFILES[lo][k]*(1-f)+PROFILES[hi][k]*f for k in PROFILES[lo]}
    def _coach_score(self,me,opp):
        if self.mode!="coach":return
        if not ("kills" in me and "kills" in opp):return
        kills=(int(opp["kills"]),int(me["kills"]))
        if self.coach_kills is None or any(x<y for x,y in zip(kills,self.coach_kills)):
            self.coach_kills=kills;return
        dw,dl=(max(0,kills[i]-self.coach_kills[i]) for i in (0,1));self.coach_kills=kills
        if self.coach_phase!="observe":return
        self.coach_wins+=min(dw,1);self.coach_losses+=min(dl,1)
        n=self.coach_wins+self.coach_losses
        if n<20:return
        share=self.coach_wins/n;self.coach_last_share=round(share,3)
        vote=1 if share>.55 else -1 if share<.50 else 0
        self.coach_win_votes=(self.coach_win_votes+vote if vote and sign(self.coach_win_votes)==vote else vote)
        # Two qualifying batches avoid chasing the noise of a narrow band.
        if abs(self.coach_win_votes)>=2:
            self.coach_rating=clamp(self.coach_rating+.35*sign(self.coach_win_votes),1.,5.)
            self.coach_win_votes=0
        self.coach_wins=self.coach_losses=0
    def _coach_context(self,dt,diag,dist,recv,fire):
        if self.mode!="coach" or not fire or diag not in ("mirror","opposite") or not 70<dist<650:return
        band="close" if dist<180 else "mid" if dist<280 else "far"
        q=self.coach_cells[(band,diag)];q[0]+=dt;q[1]+=recv
    def _coach_compare(self):
        # Equal-weight matched distance bins, require at least three seconds per condition.
        vals=[]
        for band in ("close","mid","far"):
            m=self.coach_cells[(band,"mirror")];o=self.coach_cells[(band,"opposite")]
            if min(m[0],o[0])<3.0:continue
            vals.append((band,clamp(m[1]/120./m[0],0,1),clamp(o[1]/120./o[0],0,1)))
        if not vals:return None
        m=sum(a[1] for a in vals)/len(vals);o=sum(a[2] for a in vals)/len(vals)
        return {"mirror":m,"opposite":o,"bins":[a[0] for a in vals]}
    def _coach_tick(self):
        # Observe in representative free duel, focus only after repeated matched contrast,
        # then return to a free retest. No focus/retest difficulty adjustments.
        if self.mode!="coach":return
        age=self.metrics.t-self.coach_phase_since
        if self.coach_phase=="focus":
            if age>=30:
                self.coach_phase="retest";self.coach_focus=None;self.coach_phase_since=self.metrics.t;self.coach_cells.clear()
            return
        if age<40:return
        current=self._coach_compare()
        if self.coach_phase=="retest":
            if current and self.coach_reference and set(current["bins"])==set(self.coach_reference["bins"]):
                k=self.coach_reason
                self.coach_result={"context":k,"before":round(self.coach_reference[k],3),"after":round(current[k],3),"difference":round(current[k]-self.coach_reference[k],3),"label":"observed transfer; not causal"}
            else:self.coach_result={"label":"insufficient comparable retest sample"}
            self.coach_phase="observe";self.coach_reason=None;self.coach_reference=None;self.coach_candidate=None
            if self.style_choice=="mix":self.style=self._pick_style();self.spacing=self._pick_spacing()
        elif current:
            gap=abs(current["mirror"]-current["opposite"])
            candidate=min(("mirror","opposite"),key=current.get) if gap>=.15 else None
            if candidate and candidate==self.coach_candidate:
                self.coach_phase="focus";self.coach_focus=candidate;self.coach_reason=candidate
                self.coach_reference=current;self.coach_focus_until=self.metrics.t+30.;self.coach_cycle+=1
            self.coach_candidate=candidate
        else:self.coach_candidate=None
        self.coach_phase_since=self.metrics.t;self.coach_cells.clear()

    def _sample(self, now, me, opp):
        y,p=yaw_pitch(me["pos"],opp["pos"],12 if me.get("ducked") else 26)
        vy,vp=me["view"][1],me["view"][0]
        # Human FOV and map occlusion; a lost target leaves only the previous visible sample.
        visible=(opp["alive"] and abs(angle_diff(y,vy))<=55 and abs(angle_diff(p,vp))<=48
                 and self.arena.see(me["pos"],opp["pos"],me.get("ducked",False)))
        self.history.append((now,copy_seat(me),copy_seat(opp) if visible else None))
        limit=now-self.profile()["delay"] # delayed perception; choices cannot read a future direction change
        sample=None
        while len(self.history)>1 and self.history[1][0]<=limit:self.history.popleft()
        if self.history and self.history[0][0]<=limit:sample=self.history[0]
        if sample and sample[2] is not None:
            self.memory=sample;self.last_seen_t=sample[0]
        return self.memory if self.memory and now-self.memory[0]<=.85 else None, bool(sample and sample[2] is not None)
    def _aim(self, now, dt, me, mem, seen):
        prof=self.profile()
        if self.yaw is None:self.yaw,self.pitch=me["view"][1]%360,clamp(me["view"][0],-85,85)
        if not mem:
            # Face the planned search destination, with a slow bounded visual sweep.
            goal=(self.route[0] if self.route else self.search_goal) or getattr(self.arena,"anchor",me["pos"])
            x,y=goal[0]-me["pos"][0],goal[1]-me["pos"][1]
            base=math.degrees(math.atan2(y,x)) if normxy(x,y)>40 else self.yaw
            target_y=(base+38*math.sin(now*1.7))%360;target_p=0.
        else:
            ts,_,enemy=mem
            # Human pursuit: extrapolate the last *perceived* velocity, not the actual current position.
            # A change cannot be recognized before the perception delay. Stable motion is predictable;
            # after a perceived reversal the prediction is damped until the new direction stabilizes.
            if ts!=self.last_aim_sample:
                v=enemy["vel"]
                if self.last_aim_velocity is not None:
                    pv=self.last_aim_velocity
                    if v[0]*pv[0]+v[1]*pv[1]<0 and normxy(v[0],v[1])>40 and normxy(pv[0],pv[1])>40:
                        self.motion_changed=now
                self.last_aim_velocity=v;self.last_aim_sample=ts
            age=max(0.,now-ts)
            comp=.68+.07*self.level
            stable=.60 if now-self.motion_changed<.11 else 1.
            lead=clamp((age*comp+prof["aim_tau"]*.75)*stable,0,.25)
            pos=(enemy["pos"][0]+enemy["vel"][0]*lead,enemy["pos"][1]+enemy["vel"][1]*lead,
                 enemy["pos"][2]+enemy["vel"][2]*min(lead,.10))
            target_y,target_p=yaw_pitch(me["pos"],pos,12 if me.get("ducked") else 26,0 if enemy.get("ducked") else 5)
        # Slowly correlated motor noise; not arbitrary per-frame jitter.
        decay=math.exp(-dt/.18); scale=prof["noise"]*math.sqrt(max(0.,1-decay*decay))
        self.ny=self.ny*decay+self.rng.gauss(0,scale); self.np=self.np*decay+self.rng.gauss(0,scale*.55)
        ey=angle_diff(target_y+self.ny,self.yaw); ep=clamp(target_p+self.np,-85,85)-self.pitch
        des_y=clamp(ey/prof["aim_tau"],-prof["turn"],prof["turn"])
        des_p=clamp(ep/prof["aim_tau"],-prof["turn"]*.6,prof["turn"]*.6)
        self.yv+=clamp(des_y-self.yv,-prof["accel"]*dt,prof["accel"]*dt)
        self.pv+=clamp(des_p-self.pv,-prof["accel"]*dt,prof["accel"]*dt)
        self.yaw=(self.yaw+self.yv*dt)%360;self.pitch=clamp(self.pitch+self.pv*dt,-85,85)
        err=angular_error(self.yaw,self.pitch,target_y,target_p)
        self.fire_timer=max(0.,self.fire_timer-dt)
        self.acquire=self.acquire+dt if seen else 0.
        if mem:
            dist=normxy(mem[2]["pos"][0]-me["pos"][0],mem[2]["pos"][1]-me["pos"][1])
            hitcone=clamp(math.degrees(math.atan2(18,max(60,dist)))+1.5,2.1,9.)
        else:dist=1e9;hitcone=0.
        acceptable=seen and dist<760 and err<hitcone+1.5
        self.bad_aim=0. if acceptable else self.bad_aim+dt
        if not self.fire and acceptable and self.acquire>=.075 and self.fire_timer<=0:
            self.fire=True;self.fire_timer=self.rng.uniform(.12,.25)
        elif self.fire and (not seen or dist>=780 or (self.bad_aim>=.12 and self.fire_timer<=0)):
            self.fire=False;self.fire_timer=self.rng.uniform(.065,.13)
        return err,dist
    def _pattern(self,now,dt,mem,seen,damage):
        pattern="none"; contact=False
        if not (mem and seen):
            self.cue_contact*=math.exp(-dt/.15);self.threat=max(0.,self.threat-dt*1.15)
            self.miss_s+=dt;self.trade_balance*=math.exp(-dt/1.5)
            if self.mode=="duel":
                self.duel_lead_valid=False;self.duel_trailing_s=0.
                self.belief.decay_occluded(now,dt,self.cue_contact)
                self.belief.update_lead_rate(dt,0.,False)
                if now-self.last_visible>duel_v9.V9_DUEL_PRIORS["occlusion_reset_s"]:
                    self.lock_s=0.;self.cue_damage=None;self.cue_own_damage=None
                    self.last_opp_side=0;self.relative_side=None;self.relative_changes.clear()
                    self.opp_reversals.clear();self.last_opp_turn=None
                else:
                    self.lock_s=max(0.,self.lock_s-dt*2.6)
            else:
                self.lock_s=0.;self.cue_damage=None;self.cue_own_damage=None
                self.last_opp_side=0;self.relative_side=None;self.relative_changes.clear()
                self.opp_reversals.clear();self.last_opp_turn=None
        if mem and seen:
            ts,b,o=mem
            if ts<=self.last_cue:
                eff=self.belief.effective_contact if self.mode=="duel" else self.cue_contact
                return self.pattern,eff>=.55
            dt=clamp(ts-self.last_cue,.005,.08);self.last_cue=ts;self.last_visible=now
            ux,uy=unitxy(o["pos"][0]-b["pos"][0],o["pos"][1]-b["pos"][1])
            rx,ry=uy,-ux
            ov=o["vel"][0]*rx+o["vel"][1]*ry; bv=b["vel"][0]*rx+b["vel"][1]*ry
            oside=sign(ov) if abs(ov)>=40 else 0
            bside=sign(bv) if abs(bv)>=40 else 0
            changed=bool(oside and self.last_opp_side and oside!=self.last_opp_side)
            if changed:
                if self.last_opp_turn is not None:self.opp_reversals.append(now-self.last_opp_turn)
                self.last_opp_turn=now
            if oside:self.last_opp_side=oside
            if oside and bside:pattern="mirror" if oside==bside else "opposite"
            elif abs(ov)<24:pattern="stationary"
            if pattern in ("mirror","opposite"):
                if changed and self.relative_side is not None and pattern!=self.relative_side and self.last_relative_t is not None:
                    self.relative_changes.append(now-self.last_relative_t);self.last_relative_t=now
                elif self.relative_side is None:self.last_relative_t=now
                self.relative_side=pattern
                if len(self.relative_changes)>=2 and self.last_relative_t and now-self.last_relative_t<=.65:
                    if all(.16<=x<=.75 for x in list(self.relative_changes)[-2:]):pattern="alternate"

            if len(self.opp_reversals)>=3 and self.last_opp_turn and now-self.last_opp_turn<.65:
                a=list(self.opp_reversals)[-3:]
                if all(.12<=x<=.7 for x in a) and max(a)-min(a)<.21:pattern="adad"
            vy,vp=yaw_pitch(o["pos"],b["pos"],12 if o.get("ducked") else 26,5)
            # Crosshair cue is delayed and noisy, and not read outside FOV.
            err=angular_error(o["view"][1]+self.rng.gauss(0,.55),o["view"][0]+self.rng.gauss(0,.35),vy,vp)
            dist=normxy(o["pos"][0]-b["pos"][0],o["pos"][1]-b["pos"][1])
            contact=bool(o["buttons"]&1) and err<=clamp(math.degrees(math.atan2(19,max(60,dist)))+1,2.2,9) and dist<765
            # Delayed crosshair lead measured in approximate hitbox widths, not current aim.
            a=math.radians(o["view"][1]+self.rng.gauss(0,.45))
            self.aim_lead=clamp(((o["pos"][0]+math.cos(a)*dist-b["pos"][0])*rx+
                (o["pos"][1]+math.sin(a)*dist-b["pos"][1])*ry)/48.,-2,2)
            self.cue_contact+=(float(contact)-self.cue_contact)*(1-math.exp(-dt/.12))
            dmg=float(o.get("dmg_dealt",0))
            dd=clamp(dmg-self.cue_damage,0,60) if self.cue_damage is not None else 0.
            self.cue_damage=dmg;self.beam=max(0.,self.beam-dt*45)+dd
            if dd>0:self.last_hit_cue=now
            own=float(b.get("dmg_dealt",0));own_delta=clamp(own-self.cue_own_damage,0,60) if self.cue_own_damage is not None else 0.
            self.cue_own_damage=own
            # Rolling net exchange, not the other player's private health; delayed same as visual cues.
            self.trade_balance=clamp(self.trade_balance*math.exp(-dt/1.5)+own_delta-dd,-120,120)
            if self.mode=="duel":
                P=duel_v9.V9_DUEL_PRIORS
                post_settled=(ts>=max(self.duel_feedback_epoch,self.last_reversal,self.belief.t_vel_reversed)-1e-6 and bside==self.strafe)
                if post_settled and not self.belief.post_rev_visual_seen:
                    # Drop stale pre-reversal lock EMA on the very first post-reversal visual sample
                    self.cue_contact=0.25*self.cue_contact+0.75*float(contact)
                    self.belief.post_rev_visual_seen=True
                self.belief.update_delayed_damage(now,dt,ts,b,dd,own_delta,self.cue_contact)
                self.opp_model.update(now,dt,dist,b,o,ov,oside,changed,dd,own_delta)
                cone=clamp(math.degrees(math.atan2(19,max(60,dist)))+1,2.2,9)
                self.duel_lead_side=bside
                self.duel_lead_valid=bool(bside and o["buttons"]&1 and dist<765
                    and abs(angle_diff(o["view"][1],vy))<=55
                    and abs(angle_diff(o["view"][0],vp))<=max(8.,2*cone))
                self.belief.update_lead_rate(dt,self.aim_lead*bside,self.duel_lead_valid and bside==self.strafe)
                self.belief.update_aim_start(self.aim_lead*bside,self.duel_lead_valid and bside==self.strafe,contact,post_settled)
                no_recent_hit=(self.belief.post_dmg_rate_in<P["trailing_max_dps"] and now-self.belief.post_last_hit_t>P["trailing_hit_quiet_s"])
                trailing=self.duel_lead_valid and self.aim_lead*bside<-.42 and not contact and no_recent_hit
                self.duel_trailing_s=self.duel_trailing_s+dt if trailing and post_settled else 0.
                post_dd=dd if ts>=self.belief.t_vel_reversed-1e-6 else 0.
                eff_hit=contact or self.belief.post_dmg_rate_in>=P["somatic_urgent_rate"] or post_dd>0
                self.lock_s=min(1.2,self.lock_s+dt) if eff_hit else max(0.,self.lock_s-dt*2.6)
                self.miss_s=0. if eff_hit else self.miss_s+dt
                self.threat=max(0.,self.threat-dt*1.15)
                if self.lock_s>=.18 or self.belief.recent_dmg_in>=P["somatic_urgent_in"] or (post_settled and self.belief.effective_contact>=.46):
                    self.threat=max(self.threat,.80)
                if pattern in ("mirror","opposite","adad","alternate"):
                    e=self.pattern_evidence[pattern];decay=math.exp(-dt/25.)
                    e[0]=e[0]*decay+dt;e[1]=e[1]*decay+(dt if eff_hit else 0.)
            else:
                self.lock_s=self.lock_s+dt if contact else max(0.,self.lock_s-dt*2.6)
                self.miss_s=0. if contact else self.miss_s+dt
                self.threat=max(0.,self.threat-dt*1.15)
                if self.lock_s>=.22 or self.beam>=24:self.threat=max(self.threat,.80)
                if pattern in ("mirror","opposite","adad","alternate"):
                    e=self.pattern_evidence[pattern];decay=math.exp(-dt/25.)
                    e[0]=e[0]*decay+dt;e[1]=e[1]*decay+(dt if contact else 0.)
        if pattern!=self.pattern:
            self.pattern=pattern;self.pattern_s=self.contact_s=0.
        self.pattern_s+=dt
        # Damage is an additional delayed cue, not instant precise knowledge of the player's reticle.
        if self.mode=="duel":
            self.contact_s+=dt*self.belief.effective_contact if seen else 0.
        else:
            self.contact_s+=dt if contact else 0
        return pattern,contact
    def _duel_lead(self):
        if (not self.duel_lead_valid or self.duel_lead_side!=self.strafe
            or self.last_cue<max(self.duel_feedback_epoch,self.last_reversal,self.belief.t_vel_reversed)-1e-6
            or self.duel_move_state!="combat" or self.duel_applied_side!=self.strafe):
            return None
        return self.aim_lead*self.duel_lead_side

    def _intent(self,now,dist,contact,aimerr=0.,seen=True,dt=DT):
        """Unity utility/intention hysteresis; Workshop contextual action and bounded memory.
        Fixed mode uses an open-loop schedule, never enemy contact or pattern."""
        if self.mode=="duel":
            return duel_v9.intent_duel_v9(self,now,dist,contact,aimerr,seen,dt,self.duel_clear)
        r=self.move_rng;p=self.profile();style=LG_STYLES[self.style]
        if self.direction_since is None:self.direction_since=now
        age=now-self.direction_since
        if self.mode=="fixed":
            if now>=self.intent_until:
                seq=(.85,.175,.125,.15,.20,.61,1.12,.1,.15,.125,.48,.76,.32,1.05,.54)
                self.intent="fixed";self.strafe*=-1;self.direction_since=now
                self.intent_until=now+seq[self.fixed_index%len(seq)]*(1.10-.06*self.level)
                self.fixed_index+=1;self.commit=self.intent_until
            return
        if self.response is not None:
            ctx,act,start,pre,n,post=self.response
            if .192<=now-start<=.56 and seen:
                interval=dt if self.mode=="duel" else DT
                self.response=(ctx,act,start,pre,n+interval,post+interval*self.cue_contact)
            elif now-start>.56:
                if n>=.17:
                    e=self.action_memory[(ctx,act)];e[0]=min(12.,e[0]*.88+1)
                    e[1]=clamp(e[1]*.88+clamp(pre-post/n,-.6,.6),-4,4)
                self.response=None
        # A planned ADAD burst expresses rapid human key alternation without pretending
        # every key change is a conscious response to a new stimulus. Only delayed evidence aborts it.
        if self.style_until<=0.:self.style_until=now+r.uniform(30,50)
        # Never change personality in a running exchange. Rotate when a new encounter starts.
        if self.mode=="duel" and self.style_choice=="mix" and now>=self.style_until and not self.burst_left and not seen and self.pursuing and now-self.last_visible>.38:
            self.style=self._pick_style();self.spacing=self._pick_spacing();self.style_until=now+r.uniform(30,50);style=LG_STYLES[self.style]
        if self.mode=="duel" and self.pursuing:
            if self.burst_left:self.burst_cooldown=now+.5
            self.burst_left=0;self.response=None;self.intent="hold"
            self.intent_until=now+.10;self.commit=now+.10
            return
        if self.burst_left:
            if not seen or dist>style["engage"]+140 or (self.mode=="duel" and not style["near"]<=dist<=style["engage"]):
                self.burst_left=0;self.burst_cooldown=now+.5
            elif self.burst_flip_count>=2 and ((self.mode=="duel" and self.duel_trailing_s>.22 and (self._duel_lead() or 0)<-.45) or (self.mode!="duel" and self.miss_s>.22 and self.aim_lead*self.strafe<-.45)):
                self.burst_left=0;self.intent="hold";self.intent_until=now+r.uniform(.24,.38);self.commit=now+.15;self.burst_cooldown=now+.5
            elif (self.mode=="duel" and self.burst_flip_count>=2 and
                  now>=self.burst_started+p["delay"]+.10 and
                  self.last_cue>=self.burst_started and self.duel_lead_valid and
                  self.miss_s>=.22 and self.cue_contact<.30 and self.beam<12 and
                  self.threat<.55):
                # A measured loss of contact while the rival is firing can end
                # a planned series. The earlier same-direction trailing gate
                # is rarely reachable during rapid open-loop flips.
                self.burst_left=0;self.intent="hold";self.intent_started=now
                self.intent_until=now+r.uniform(.24,.38);self.commit=now+.15
                self.burst_cooldown=now+.5
                return
            elif now>=self.burst_due:
                self.strafe*=-1;self.direction_since=now;self.last_reversal=now;self.burst_left-=1;self.burst_flip_count+=1
                lo,hi=style["micro"];scale=1.0+.07*(5-self.level)
                # Timings quantized to the native 25ms tick; no teleport or custom velocity.
                hold=max(.075,round(r.uniform(lo,hi)*scale*(self.duel_burst_scale if self.mode=="duel" else 1.)/DT)*DT)
                self.burst_due=now+hold;self.intent_until=self.burst_due;self.commit=self.burst_due
                if not self.burst_left:self.burst_cooldown=now+r.uniform(.40,.80)
                return
            else:return
        if not seen or dist>=650 or now<self.next_decision:return
        self.next_decision=now+.075
        minhold=.125+.018*(5-self.level)
        if now<self.commit or age<minhold:return
        pressure=max(self.cue_contact,self.threat*.85)
        lead=self.aim_lead*self.strafe
        lag=self.miss_s>=.12 and lead<-.28
        ahead=lead>.42 and self.cue_contact<.55
        if self.mode=="duel":
            cue=self._duel_lead()
            lag=cue is not None and self.duel_trailing_s>=.12 and cue<-.42
            ahead=cue is not None and cue>.42 and self.cue_contact<.55
            # Do not initiate a new reactive choice before a post-action sample
            # exists. Scheduled ADAD flips above are intentionally open-loop.
            if self.last_cue<max(self.last_reversal,self.duel_feedback_epoch) and age<p["delay"]+.075:
                return
        own_lock=aimerr<clamp(math.degrees(math.atan2(18,max(60,dist)))+1.5,2,9)
        ctx=self.pattern;ev=self.pattern_evidence.get(ctx,[0.,0.])
        confirmed=(ctx in ("mirror","opposite","adad","alternate") and self.pattern_s>=.4
            and self.contact_s>=.6*self.pattern_s and ev[0]>=.35 and now>=self.cooldown)
        # Do not react to stale pressure if the rival has already lost tracking.
        urgent=(self.threat>=.72 and (self.lock_s>=.22 or self.beam>=24)
            and (self.cue_contact>=.43 or now-self.last_hit_cue<=.12)
            and now>=self.cooldown and age>=.28)
        # An opponent missing behind the current strafe should not be helped by an automatic reversal.
        # Repeated across almost all selected players: when the rival's reticle trails,
        # maintain the strafe instead of gifting an immediate reversal. A bounded exception
        # protects a bot under real recent beam contact; the patient archetype remains distinct.
        if self.mode=="duel":
            fresh=self.last_cue>=max(self.last_reversal,self.duel_feedback_epoch)
            confirmed=confirmed and fresh;urgent=urgent and fresh
            if not fresh:pressure=min(pressure,.54)
            # A feint is a cut followed by a deliberate return, not an
            # accidental straight-line interval or an indefinitely extended cut.
            if self.intent=="feint" and now>=self.intent_until and not urgent:
                self.strafe*=-1;self.direction_since=now;self.last_reversal=now
                self.intent="hold";self.intent_started=now;self.intent_until=now+r.uniform(.18,.30)
                self.commit=now+min(.18,minhold);self.response=None
                return
        hold_limit=style["trailing"]+(.08 if self.style=="patient" else .14)
        if lag and self.cue_contact<.38 and age<hold_limit and not urgent and dist>style["near"] and not (self.mode=="duel" and self.intent=="feint"):
            self.intent_until=max(self.intent_until,now+.10);return
        if now<self.intent_until and not (confirmed or urgent or (ahead and age>=.38)):return
        c=clamp(p["entropy"]+self.level_bias,.15,.85)
        ready=clamp((age-.18)/.45,0.,1.)
        scores={
            "hold": .64+.28*float(lag)+.20*float(own_lock)-.58*pressure-.30*clamp((age-.65)/.7,0,1),
            "long": .42+.24*(1-c)+.13*float(lag)-.15*pressure+(.24 if self.style=="patient" else .07 if self.style=="variable" else 0.),
            "short": .20+.27*c+.24*ready+(.19+style["pressure"])*pressure,
            "burst": .08+style["weight"]+(.10+style["pressure"])*pressure+.17*float(ahead)+.12*float(own_lock)-.48*float(lag),
            "break": .10+.72*pressure+.18*float(confirmed),
            "feint": .06+.34*pressure+.30*float(ahead)+.16*c,
            "pause": .02+.36*float(ahead)+.09*pressure-.18*float(own_lock),
            "diagonal": .16+.22*float(dist>490)+.12*float(dist<220)-.13*pressure,
            "sync": .06+.31*float(not own_lock and pressure<.35 and ctx=="opposite")
        }
        if now<self.burst_cooldown or dist>style["engage"]+115 or age<.16:scores["burst"]=-2.
        # Both observed players shortened under relative aim pressure and prolonged if opponent lagged.
        # Style-specific interactions: Hector's observed reversals shorten at long range;
        # JustGiveUp and close archetype show shorter strafes under confirmed health disadvantage.
        # Use recent trade and own HP, not omniscient access to the rival's HP.
        far=dist>=280; disadvantage=(self.trade_balance<-25 or (self.health<85 and self.trade_balance<0))
        if far:
            scores["short"]+=style["far_fast"];scores["burst"]+=style["far_fast"]
        elif self.style=="reactive" and dist<180:
            scores["long"]+=.18;scores["burst"]-=.13
        if disadvantage:
            scores["short"]+=style["hp_fast"];scores["burst"]+=style["hp_fast"]*.7
        if self.trade_balance>25 and lag:scores["hold"]+=.19;scores["long"]+=.16
        if self.style=="patient":
            scores["burst"]-=.22;scores["short"]-=.13
            if urgent:scores["break"]+=.13
        if not (urgent or confirmed):scores["break"]=-2.
        if age<.32 or now<self.cooldown:scores["feint"]=-2.;scores["pause"]=-2.
        if ctx=="mirror" and confirmed:scores["break"]+=.34;scores["sync"]=-2.
        if ctx=="opposite" and confirmed:scores["feint"]+=.19;scores["short"]+=.15
        if ctx=="adad" and confirmed:scores["hold"]+=.35;scores["long"]+=.24;scores["short"]-=.18;scores["burst"]-=.24
        if ctx=="alternate" and confirmed:scores["feint"]+=.17;scores["break"]+=.12
        if self.mode=="coach" and self.coach_focus and self.metrics.t<self.coach_focus_until:
            # A bounded training emphasis, not a claim of diagnosis. Do not disable reactive play.
            if self.coach_focus=="opposite":
                if self.last_opp_side and self.strafe==self.last_opp_side:scores["short"]+=.22
                elif self.last_opp_side:scores["hold"]+=.18
            elif self.coach_focus=="mirror":
                if self.last_opp_side and self.strafe!=self.last_opp_side:scores["sync"]+=.21
                else:scores["hold"]+=.12
        if dist>style["engage"]:scores["diagonal"]+=.30;scores["hold"]-=.22;scores["burst"]-=.24
        if self.spacing=="press" and dist>style["range"]-10 and (not urgent or own_lock):scores["diagonal"]+=.15
        if self.spacing=="guard" and dist<style["range"]+25 and pressure>.45:scores["diagonal"]+=.14
        if lag and self.style!="patient":scores["hold"]+=.15;scores["short"]-=.08;scores["burst"]-=.18
        if self.intent=="pause":scores["pause"]=-2.
        if self.mode=="duel":
            if not style["near"]<=dist<=style["range"]+45:scores["pause"]=-2.
            if not style["near"]<=dist<=style["engage"]:scores["burst"]=-2.
            # Prefer purposeful bursts: under weak measured pressure, reduce
            # the utility of a rapid sequence, not the ability to choose it.
            # Leave strong pressure, confirmed/urgent responses and all styles intact.
            if not (urgent or confirmed):
                scores["burst"]-=.30*clamp((.55-pressure)/.55,0.,1.)
            # Do not overturn the ADAD anti-rhythm hold preference on pattern
            # alone. Truly urgent beam pressure can still justify a break.
            if ctx=="adad" and not urgent:scores["break"]=-2.
        if age>=1.55:scores["hold"]=-2.
        for act in scores:
            m=self.action_memory.get((ctx,act),[0.,0.])
            scores[act]+=clamp(m[1]/(m[0]+2),-.20,.20)-.09*sum(x==act for x in self.recent)
        mx=max(scores.values());temp=.13+.045*(1-c)
        choices=[(act,math.exp((score-mx)/temp)) for act,score in scores.items() if score>0]
        act=weighted(r,choices) if choices else "long"
        old=self.strafe
        # Feint is a short cut with a purposeful return if no urgent break supersedes it.
        if self.intent=="feint" and now>=self.intent_until and act in ("hold","diagonal","sync"):
            self.strafe*=-1
        if self.mode=="duel" and self.response and act!=self.intent:
            self.response=None # do not credit an earlier action for a new one
        self.intent=act;self.intent_started=now;self.recent.append(act)
        duration_scale=1.0
        if self.style=="reactive":duration_scale=.87 if dist>=280 else 1.18 if dist<180 else 1.0
        if disadvantage:duration_scale*=1.-style["hp_fast"]*.36
        if pressure>.55:duration_scale*=.94 if self.style=="patient" else .84
        elif lag and self.style!="patient":duration_scale*=1.10
        if act=="hold":dur=r.uniform(.18,.38)
        elif act=="long":self.strafe*=-1;dur=r.uniform(*style["long"])*duration_scale
        elif act=="short":self.strafe*=-1;dur=r.uniform(*style["short"])*duration_scale
        elif act=="burst":
            self.strafe*=-1;self.burst_left=r.randint(*style["burst"])-1;self.burst_flip_count=1;self.burst_started=now
            dur=max(.075,round(r.uniform(*style["micro"])*(1.0+.07*(5-self.level))*duration_scale/DT)*DT)
            self.burst_due=now+dur
            if self.mode=="duel":self.duel_burst_scale=duration_scale
        elif act=="break":
            self.strafe*=-1
            dur=r.uniform(*{"mirror":(.27,.54),"opposite":(.20,.36),"adad":(.45,.72),"alternate":(.22,.47)}.get(ctx,(.29,.58)))
        elif act=="feint":self.strafe*=-1;dur=r.uniform(.18,.26)
        elif act=="pause":dur=r.uniform(.14,.21)
        elif act=="sync":self.strafe=self.last_opp_side or self.strafe;dur=r.uniform(.23,.45)
        else:
            if r.random()<.45:self.strafe*=-1
            dur=r.uniform(.4,.75)
        if self.strafe!=old:self.direction_since=now;self.last_reversal=now
        self.intent_until=now+dur;self.commit=now+min(dur,minhold if act!="pause" else .11)
        if act=="feint":self.commit=self.intent_until
        if (confirmed or urgent) and act in ("break","short","feint","pause","burst"):
            self.cooldown=now+.90;self.metrics.responses+=1
            self.response=(ctx,act,now,self.cue_contact,0.,0.);self.threat*=.25;self.beam=0.
        if act=="break" and self.level>=3 and now-self.last_crouch>3.5 and r.random()<.12:
            self.crouch_until=now+r.uniform(.13,.20);self.last_crouch=now

    def _update_pursuit(self,now,mem,dist,seen):
        if seen and (dist<535 or (self.mode=="duel" and dist<620 and self.belief.dmg_rate_in>10.0)):self.pursuing=False
        elif dist>650 or not mem or now-self.last_visible>.38:self.pursuing=True

    def _duel_record_move(self,now,state,cmd,axis=None):
        applied=0
        if axis is not None:
            f,r=cmd[:2];a=math.radians(self.yaw)
            x=f*math.cos(a)+r*math.sin(a);y=f*math.sin(a)-r*math.cos(a)
            proj=x*axis[0]+y*axis[1]
            applied=sign(proj) if abs(proj)>=.10*normxy(x,y) and normxy(x,y)>0 else 0
        if state!=self.duel_move_state or applied!=self.duel_applied_side:
            self.duel_feedback_epoch=now;self.duel_trailing_s=0.
            if state not in ("combat","stutter_brake"):self.response=None
            if state=="safety_redirect" and applied==-self.strafe and (now-self.last_wall_flip>=duel_v9.V9_DUEL_PRIORS["wall_flip_cooldown_s"]):
                # Synchronize decision strafe immediately with lateral-first wall escape!
                age=max(0.,now-(self.direction_since if self.direction_since is not None else now))
                self._commit_reversal(now,age,-self.strafe,self.profile()["delay"])
                self.last_wall_flip=now
                if self.burst_left:self.burst_cooldown=now+.5
                self.burst_left=0;self.stutter_phase=None;self.duel_open_loop=False
                self.intent="hold";self.intent_started=now
                esc=self.move_rng.uniform(.22,.32)
                self.intent_until=now+esc;self.commit=now+min(.16,esc)
                self.next_safety=now
            elif state not in ("combat","stutter_brake") and (state!="safety_redirect" or applied!=self.strafe):
                if self.burst_left:self.burst_cooldown=now+.5
                self.burst_left=0;self.stutter_phase=None;self.duel_open_loop=False
                if self.intent in ("burst","feint","stutter","anti_pulse"):
                    self.intent="hold";self.intent_until=now+.15;self.commit=now+.15
        self.duel_move_state=state;self.duel_applied_side=applied
        return cmd

    def _duel_command(self,now,me,dx,dy,axis=None,side=0):
        q=duel_direction_choices(dx,dy,self.yaw,axis,side)
        best=q[0];req=(best[0],best[1]);safe=getattr(self.arena,"duel_safe",self.arena.safe)
        changed=(self.duel_last_command!=(best[2],best[3])
                 or req[0]*self.duel_last_request[0]+req[1]*self.duel_last_request[1]<.98)
        if now>=self.next_safety or changed:
            self.next_safety=now+.08
            self.duel_last_request=req;self.duel_last_command=(best[2],best[3])
            # Check the trajectory that legal inputs actually request, rather
            # than checking a continuous vector and then quantizing it.
            self.last_safe=(0.,0.)
            for x,y,f,r in q:
                if safe(me["pos"],(x,y),100):
                    self.last_safe=(x,y)
                    return (f,r,0), (axis is not None and (f,r)!=(best[2],best[3]))
            return (0,0,0),True
        if self.last_safe==(0.,0.):return (0,0,0),True
        # Yaw may have moved inside the short cache interval; choose the
        # nearest current legal vector and only reuse if its direction is close.
        old=duel_direction_choices(*self.last_safe,self.yaw)[0]
        x,y,f,r=old
        if x*self.last_safe[0]+y*self.last_safe[1]<.98:
            self.next_safety=now
            return self._duel_command(now,me,dx,dy,axis,side)
        return (f,r,0),(axis is not None and (f,r)!=(best[2],best[3]))

    def _move(self,now,me,mem,dist,seen):
        jump=False;drop=False;axis=None;side=0;wp=None
        self._update_pursuit(now,mem,dist,seen)
        if self.pursuing or not mem:
            last=self.memory[2]["pos"] if self.memory and now-self.memory[0]<=9.0 else None
            if hasattr(self.arena,"search_target"):
                goal=self.arena.search_target(me["pos"],last)
                # Remember a plausible last position long enough to reach another floor.
                # After that, inspect known map nodes; never read the hidden opponent.
                if last is None and me["pos"][2]>=-240 and hasattr(self.arena,"nodes"):
                    if self.search_patrol is None or now>=self.search_next or math.dist(me["pos"],self.search_patrol)<90:
                        anchor=self.arena.anchor
                        opts=[q for q in self.arena.nodes if 200<math.dist(q,me["pos"])<630 and abs(q[2]-me["pos"][2])<95]
                        if opts:
                            opts.sort(key=lambda q:(math.dist(q,anchor),q[0],q[1]))
                            self.search_patrol=opts[(self.search_epoch*13)%min(40,len(opts))];self.search_epoch+=1
                        else:self.search_patrol=anchor
                        self.search_next=now+3.0
                    goal=self.search_patrol
                else:self.search_patrol=None
            elif last is not None:goal=last
            else:
                angle=math.radians(self.yaw);goal=(me["pos"][0]+300*math.cos(angle),me["pos"][1]+300*math.sin(angle),me["pos"][2])
            self.search_goal=goal
            if now>=self.route_due or self.route_goal is None or math.dist(goal,self.route_goal)>140:
                self.route_goal=goal;self.route_due=now+.95
                self.route=self.arena.way(me["pos"],goal) if hasattr(self.arena,"way") else [goal]
            while len(self.route)>1 and normxy(self.route[0][0]-me["pos"][0],self.route[0][1]-me["pos"][1])<55 and abs(self.route[0][2]-me["pos"][2])<80:
                self.route.pop(0)
            wp=self.route[0] if self.route else goal
            dx,dy=wp[0]-me["pos"][0],wp[1]-me["pos"][1]
            jump_fn=getattr(self.arena,"duel_safe_jump",None) if self.mode=="duel" else getattr(self.arena,"safe_jump",None)
            if self.mode=="duel" and self.duel_jump_origin is not None and now-self.last_jump>=.65:
                old=self.duel_jump_origin
                # Repeated no-progress attempts invalidate the edge temporarily;
                # jump pads remain under native physics.
                if math.dist(old,me["pos"])<32:
                    self.duel_jump_block_target=self.duel_jump_target;self.duel_jump_block_until=now+1.3
                    self.route_due=0.
                self.duel_jump_origin=None;self.duel_jump_target=None
            blocked=(self.mode=="duel" and self.duel_jump_block_target is not None and now<self.duel_jump_block_until
                     and math.dist(wp,self.duel_jump_block_target)<32)
            if self.mode=="duel":
                # Throttle repeated geometry queries during navigation; a
                # moving origin or new waypoint invalidates the short cache.
                cached=self.duel_jump_probe
                if blocked or not jump_fn or abs(me["vel"][2])>20 or now-self.last_jump<.65:
                    jump=False;self.duel_jump_probe=None
                elif (cached is not None and now<self.duel_jump_probe_until
                        and math.dist(cached[0],me["pos"])<12 and math.dist(cached[1],wp)<12):
                    jump=cached[2]
                else:
                    jump=bool(jump_fn(me["pos"],wp))
                    self.duel_jump_probe=(tuple(me["pos"]),tuple(wp),jump)
                    self.duel_jump_probe_until=now+.08
            else:jump=bool(jump_fn and jump_fn(me["pos"],wp))
            drop=hasattr(self.arena,"safe_drop") and self.arena.safe_drop(me["pos"],wp)
            if normxy(dx,dy)<35 and not (jump or drop):
                # At the meeting point, search rather than walking off an edge.
                angle=math.radians(self.yaw);dx,dy=.25*math.cos(angle),.25*math.sin(angle)
        else:
            target=mem[2]["pos"]
            ux,uy=unitxy(target[0]-me["pos"][0],target[1]-me["pos"][1])
            rx,ry=uy,-ux; radial=0.
            if self.mode=="duel":
                axis=(rx,ry)
                clear=self.geom.query(now,me["pos"],ux,uy,rx,ry,self.strafe)
                self.duel_clear=clear
                if self.intent=="stutter" and self.stutter_phase=="brake":
                    self.duel_rad_cmd=0
                    lat_sign=-self.strafe
                    dx,dy=rx*lat_sign,ry*lat_sign
                    dx,dy=unitxy(dx,dy)
                    result,redirect=self._duel_command(now,me,dx,dy,axis,lat_sign)
                    state="safety_redirect" if redirect else "stutter_brake"
                    return self._duel_record_move(now,state,result,axis)
                arch=duel_v9.DUEL_ARCHETYPES[self.style]
                economy=self.belief.economy_regime(self.trade_balance)
                rad_cmd=self.rad_ctrl.command(
                    now,self.duel_dt,arch,dist,economy,self.intent,self.stutter_phase,self.strafe,
                    self.belief,clear,self.duel_lag_active,self.belief.effective_contact,
                    self.trade_balance,self.opp_model,self.last_reversal)
                self.duel_rad_cmd=rad_cmd
                side=self.strafe
                dx,dy=rx*side+ux*rad_cmd,ry*side+uy*rad_cmd
            else:
                style=LG_STYLES[self.style]
                if self.mode=="fixed":
                    radial=.95 if dist>510 else -.58 if dist<130 else 0.
                else:
                    if dist>style["engage"]+70:radial=1.5
                    elif dist>style["engage"]:radial=.95
                    elif dist>style["range"]+45:radial=.54
                    elif dist<style["near"]:radial=-.58
                    elif self.intent=="diagonal":
                        # Approaching is normal in the recorded duels, even during an anti-mirror exchange.
                        if dist>style["range"]+15:radial=.60
                        elif dist<style["range"]-30:radial=-.42
                        elif self.pattern=="mirror" and self.trade_balance>=0:radial=.50
                        elif self.pattern=="opposite" and (self.trade_balance<0 or self.style=="patient"):radial=-.38
                        elif self.spacing=="press" and dist>style["near"]+20 and self.trade_balance>-30:radial=.50
                        elif self.spacing=="guard" and dist<style["range"]+25:radial=-.40
                        elif self.trade_balance>20 or self.style=="close":radial=.42
                        else:radial=0.
                    if self.intent=="burst" and style["near"]<=dist<=style["engage"]:radial=0.
                side=0. if self.intent=="pause" else self.strafe
                if radial>=1.4:side*=.45
                if self.mode!="fixed" and abs(radial)<1.4:
                    forward_weight,back_weight=SPACING[self.spacing]
                    radial*=forward_weight if radial>0 else back_weight
                if self.intent=="feint" and self.intent_until-now<.07:side=0.
                dx,dy=rx*side+ux*radial,ry*side+uy*radial
        if abs(dx)+abs(dy)<.01:
            if self.mode=="duel":return self._duel_record_move(now,"pause",(0,0,0),axis)
            return (0,0,0)
        dx,dy=unitxy(dx,dy)
        # Native jump only for navigation obstacles, never as a random LG evasion.
        # Same-floor visible opponents don't warrant a jump; don't repeat while airborne.
        if jump and (abs(me["vel"][2])>20 or now-self.last_jump<.65 or
            (seen and mem and abs(mem[2]["pos"][2]-me["pos"][2])<55 and dist<650)):
            jump=False
        if self.mode=="duel" and jump and mem and now-mem[0]<self.profile()["delay"]+.25 and abs(mem[2]["pos"][2]-me["pos"][2])<55:
            jump=False
        if jump or drop:
            f,r=keys_for_world(dx,dy,self.yaw)
            if jump:
                self.last_jump=now
                if self.mode=="duel":self.duel_jump_origin=tuple(me["pos"]);self.duel_jump_target=wp
            result=(f,r,127 if jump else 0)
            if self.mode=="duel":return self._duel_record_move(now,"navigation_jump" if jump else "navigation_drop",result)
            return result
        if self.mode=="duel":
            result,redirect=self._duel_command(now,me,dx,dy,axis,sign(side))
            state="navigation" if axis is None else "safety_redirect" if redirect else "combat"
            return self._duel_record_move(now,state,result,axis)
        # Evaluate conservative hull-and-floor feasibility at 80 ms, not per client frame.
        if now>=self.next_safety or self.last_safe==(0.,0.):
            self.next_safety=now+.08
            options=[]
            for k in (0,1,-1,2,-2,3,-3,4):
                a=k*math.pi/4; cx=dx*math.cos(a)-dy*math.sin(a); cy=dx*math.sin(a)+dy*math.cos(a)
                if self.arena.safe(me["pos"],(cx,cy),100):
                    options.append((cx,cy));break
            self.last_safe=options[0] if options else (0.,0.)
        elif dx*self.last_safe[0]+dy*self.last_safe[1]<0:
            if self.arena.safe(me["pos"],(dx,dy),90):self.last_safe=(dx,dy)
        if self.last_safe==(0.,0.):return (0,0,0)
        f,r=keys_for_world(*self.last_safe,self.yaw)
        return f,r,0
    def tactical_summary(self):
        ev={":".join(str(x) for x in k):[round(x,3) for x in a] for k,a in self.action_memory.items()}
        out=dict(brain_version=9 if self.mode=="duel" else 6, style=self.style,style_choice=self.style_choice,spacing=self.spacing,coach_phase=self.coach_phase if self.mode=="coach" else None,coach_rating=round(self.coach_rating,2) if self.mode=="coach" else None,coach_last_win_share=self.coach_last_share,coach_result=self.coach_result,trade_balance=round(self.trade_balance,1), movement_bias=round(self.level_bias,3),
            coaching_emphasis=self.coach_focus if self.metrics.t<self.coach_focus_until else None,
            intents_s={k:round(x,2) for k,x in self.intent_times.items()},
            response_evidence=ev)
        if self.mode=="duel":
            out["archetype"]=duel_v9.DUEL_ARCHETYPES[self.style]["anchor"]
            out["v_max_est"]=round(self.belief.v_max_est,1)
            out["hp_hard_cap"]=round(self.belief.hp_hard_cap,0)
            out["hp_cap_confirmed"]=bool(self.belief.hp_cap_confirmed)
            out["opp_model"]=self.opp_model.summary()
        return out
    def _diagnostic(self,now,me,opp):
        # Diagnostic samples use measured motion; the opponent logic above only sees delayed cues.
        ux,uy=unitxy(opp["pos"][0]-me["pos"][0],opp["pos"][1]-me["pos"][1])
        rx,ry=uy,-ux
        bv=me["vel"][0]*rx+me["vel"][1]*ry;ov=opp["vel"][0]*rx+opp["vel"][1]*ry
        bside=sign(bv) if abs(bv)>=40 else 0
        oside=sign(ov) if abs(ov)>=40 else 0
        reversal=bool(bside and self.actual_side and bside!=self.actual_side and now-self.actual_reversal>=.12)
        if reversal:self.actual_reversal=now
        if bside:self.actual_side=bside
        diag="mirror" if bside and bside==oside else "opposite" if bside and oside else "stationary" if abs(ov)<24 else "none"
        return diag,reversal
    def step(self,snap):
        start=time.perf_counter(); now=float(snap["t"]);me,opp=snap["seats"]
        if snap.get("new_session"):
            self.metrics=Metrics();self.last_metrics=0.;self.action_memory.clear();self.pattern_evidence.clear();self._reset_coach();self.opp_model.reset();self.belief.reset_session_cap();self.reset_life()
        self._coach_score(me,opp)
        if not me["alive"] or not opp["alive"]:
            if self.was_alive:
                self.was_alive=False
                if self.mode=="duel" and self.style_choice=="mix":self.style=self._pick_style();self.spacing=self._pick_spacing()
                self.reset_life()
            return dict(cmd=(0,0,0,0,LG,me["view"][0],me["view"][1]),visible=0,pickups=[],ms_inputs=0.,ms_network=0.,ms=0.)
        self.was_alive=True
        dt=clamp(now-self.last_time if self.last_time is not None else DT,.005,.05)
        self.last_time=now;self.health=float(me.get("health",200))
        oppd=float(opp.get("dmg_dealt",0)); med=float(me.get("dmg_dealt",0))
        recv=clamp(oppd-self.last_opp_damage,0,60) if self.last_opp_damage is not None else 0.
        dealt=clamp(med-self.last_me_damage,0,60) if self.last_me_damage is not None else 0.
        self.last_opp_damage=oppd;self.last_me_damage=med
        mem,seen=self._sample(now,me,opp)
        if self.mode=="duel":
            self.belief.update_proprioception(now,dt,me,mem,self.strafe,self.duel_last_command)
        pattern,contact=self._pattern(now,dt,mem,seen,recv)
        aimerr,dist=self._aim(now,dt,me,mem,seen); prev=self.strafe
        if self.mode=="duel":
            self._update_pursuit(now,mem,dist,seen)
            if not self.pursuing and mem:
                target=mem[2]["pos"]
                ux,uy=unitxy(target[0]-me["pos"][0],target[1]-me["pos"][1])
                rx,ry=uy,-ux
                self.duel_clear=self.geom.query(now,me["pos"],ux,uy,rx,ry,self.strafe)
            else:
                self.duel_clear=self.geom.neutral()
        self._intent(now,dist,contact,aimerr,seen,dt);planned_intent=self.intent
        f,r,u=self._move(now,me,mem,dist,seen)
        if self.mode=="duel":
            if u==0 and self.crouch_delay_until<=now<self.crouch_until:u=-127
        else:
            if u==0 and now<self.crouch_until:u=-127
        diag,actual_rev=self._diagnostic(now,me,opp)
        self.metrics.update(dt,diag,bool(opp["buttons"]&1),recv,dealt,actual_rev,now)
        if seen:self.intent_times[self.intent]+=dt
        self._coach_context(dt,diag,normxy(opp["pos"][0]-me["pos"][0],opp["pos"][1]-me["pos"][1]),recv,bool(opp["buttons"]&1))
        self._coach_tick()
        ms=(time.perf_counter()-start)*1000
        return dict(cmd=(f,r,u,int(self.fire),LG,self.pitch,self.yaw),visible=int(seen),pickups=[],
                    ms_inputs=0.,ms_network=ms,ms=ms,pattern=pattern,intent=self.intent,aimerr=round(aimerr,2),pressure=round(self.threat,3),contact=round(self.cue_contact,3),lead=round(self.aim_lead,3),
                    duel_execution=self.duel_move_state if self.mode=="duel" else None,
                    duel_applied_side=self.duel_applied_side if self.mode=="duel" else None,
                    duel_planned_intent=planned_intent if self.mode=="duel" else None,
                    duel_rad_cmd=self.duel_rad_cmd if self.mode=="duel" else None,
                    duel_band=self.duel_band if self.mode=="duel" else None,
                    duel_economy=self.duel_economy if self.mode=="duel" else None,
                    duel_eff_contact=round(self.belief.effective_contact,3) if self.mode=="duel" else None,
                    duel_clear_curr=round(self.duel_clear["curr"],1) if self.mode=="duel" else None,
                    duel_disp=round(self.belief.displacement,1) if self.mode=="duel" else None)

def read_msg(f):
    raw=f.read(4)
    if len(raw)!=4:return None
    n=struct.unpack(">I",raw)[0]
    if not 0<n<=4*1024*1024:raise ValueError("invalid local message length")
    b=f.read(n)
    return pickle.loads(b) if len(b)==n else None
def write_msg(f,x):
    b=pickle.dumps(x,protocol=4);f.write(struct.pack(">I",len(b))+b);f.flush()
def main():
    ap=argparse.ArgumentParser()
    for name in ("save","run","map","data"):ap.add_argument("--"+name,required=name in ("map","data"))
    ap.add_argument("--record",action="store_true");ap.add_argument("--mind",action="store_true");ap.add_argument("--seed",type=int,default=None)
    args=ap.parse_args()
    f_in,f_out=sys.stdin.buffer,sys.stdout.buffer;sys.stdout=sys.stderr
    if args.map!="thunderstruck":raise ValueError("map not supported")
    bsp=Path(os.environ.get("QLBOT2_DATA","/qlbot2data"))/"repo/data/maps/thunderstruck.bsp"
    arena=Arena(bsp); seed=args.seed if args.seed is not None else int(time.time())%100000
    runtime_cfg=Path(args.data)/"kinesis_config.json"
    initial_cfg=runtime_cfg if runtime_cfg.is_file() else Path(args.save) if args.save else None
    config=json.loads(initial_cfg.read_text()) if initial_cfg and initial_cfg.is_file() else {}
    game=Kinesis(arena,config.get("level",3),config.get("mode","duel"),seed,config.get("style","mix"))
    desc=dict(run="kinesis_lg_v9_duel",map=args.map,inputs="human-grounded-coupled-2d-v9-duel-coach",list="coupled-2d-v9-duel",react_ms=round(game.profile()["delay"]*1000),acquire_ms=75,auto_hop=False,weapons=["lg"],loadout=dict(owned=["lg"],ammo={"lg":-1},hold="lg"),bsp_sha256=hashlib.sha256(bsp.read_bytes()).hexdigest(),device="CPU rule-based",ways=[],level=game.level,mode=game.mode,style=game.style,style_choice=game.style_choice,seed=seed)
    write_msg(f_out,("ready",desc))
    last_save=0;errs=0
    while True:
        msg=read_msg(f_in)
        if msg is None or msg[0]=="close":break
        try:
            kind,body=msg
            if kind=="frame":
                out=game.step(body);write_msg(f_out,("cmd",out))
                if game.metrics.t-last_save>=10 or game.metrics.t<last_save:
                    last_save=game.metrics.t
                    with open(Path(args.data)/"kinesis_metrics.jsonl","a",encoding="utf8") as h:h.write(json.dumps(dict(t=time.time(),mode=game.mode,level=game.level,**game.metrics.summary(),**game.tactical_summary()))+"\n")
            elif kind=="config":
                result=game.configure(**body)
                if args.save:
                    # Atomic save in our isolated project, no external service.
                    q=runtime_cfg;tmp=q.with_suffix(".tmp");tmp.write_text(json.dumps({k:result[k] for k in ("level","mode","style")}, indent=2),encoding="utf8");os.replace(tmp,q)
                write_msg(f_out,("ok",result))
            elif kind=="stats":write_msg(f_out,("ok",dict(mode=game.mode,level=game.level,**game.metrics.summary(),**game.tactical_summary())))
            elif kind=="mind":write_msg(f_out,("ok",False))
            else:write_msg(f_out,("error","unknown local request"))
        except Exception:
            errs+=1; err=traceback.format_exc()
            if errs<5 or errs%200==0:print(err,file=sys.stderr)
            write_msg(f_out,("error",err[-1500:]))
if __name__=="__main__":main()
