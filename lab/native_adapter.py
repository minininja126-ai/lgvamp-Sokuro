"""Native game adapter (not yet run inside minqlx in this VM).
A single pair gets one coherent server snapshot. Both commands are calculated
before either is applied. Only explicitly named bots may be controlled.
"""
from pathlib import Path
from .core import DuelPair,Seat,load_brain
from .telemetry import Trace,atomic_json
import math,time
NAMES=('KinesisLabA','KinesisLabB')
def is_bot(player):return str(player.steam_id).startswith('9007199')
def native_seat(api,p):
    st=p.state;stats=p.stats
    if st is None:raise RuntimeError('missing native player state')
    va=api.view_angles(p.id);uc=api.ran_usercmd(p.id)
    pf=int(api.pm_flags(p.id)) if hasattr(api,'pm_flags') else -1
    return dict(id=int(p.id),alive=st.health>0,pos=tuple(map(float,st.position)),vel=tuple(map(float,st.velocity)),
        view=(float(va[0]),float(va[1])),health=int(st.health),armor=int(st.armor),weapon=int(st.weapon),
        buttons=int(uc[1]),ducked=bool(pf&1) if pf>=0 else int(uc[5])<0,kills=int(stats.kills),
        deaths=int(stats.deaths),dmg_dealt=int(stats.damage_dealt))
def admit(players):
    # Never take over a real player (including spectators) or an unrelated bot.
    if any(not is_bot(p) for p in players):raise RuntimeError('human connected; lab stops')
    by={p.clean_name:p for p in players}
    if len(players)>2 or any(p.clean_name not in NAMES for p in players):raise RuntimeError('unexpected players; lab stops')
    return tuple(by.get(n) for n in NAMES)
class NativeDuel:
    def __init__(self,api,arena,specs,output,duration=90):
        self.api=api;self.arena=arena;self.specs=specs;self.pair=DuelPair(arena,specs)
        self.out=Path(output);self.out.mkdir(parents=True,exist_ok=True)
        self.trace=Trace(self.out/'ticks.jsonl.gz')
        self.duration=duration;self.first=None;self.prev_ms=None;self.frames=0;self.started=time.monotonic()
        self.prev_damage=None;self.gross=[0,0];self.exposure=[0.,0.];self.closed=False;self.missing_ms=0
        self.last_ids=None
    def _stop_inputs(self,players):
        for p in players:
            if p is not None and is_bot(p) and p.clean_name in NAMES:
                va=self.api.view_angles(p.id);self.api.set_bot_input(p.id,0,0,0,0,6,float(va[0]),float(va[1]))
    def tick(self,players,game_ms):
        seats=admit(players)
        if any(x is None for x in seats):return False
        ids=tuple(p.id for p in seats)
        if self.last_ids not in (None,ids):raise RuntimeError('bot identity changed')
        self.last_ids=ids
        if self.prev_ms is not None:
            delta=game_ms-self.prev_ms
            if delta<=0:raise RuntimeError('non-increasing native frame clock')
            self.missing_ms+=max(0,delta-25)
        else:self.first=game_ms
        self.prev_ms=game_ms
        t=100.+(game_ms-self.first)/1000.
        snap=[native_seat(self.api,p) for p in seats]
        out=self.pair.commands(t,snap,new_session=self.frames==0)
        # Compute all commands before applying either, even with native latency.
        for p,row in zip(seats,out):
            c=row['cmd'];self.api.set_bot_input(p.id,*[int(x) for x in c[:5]],float(c[5]),float(c[6]))
        raw=[0,0] if self.prev_damage is None else [s['dmg_dealt']-last for s,last in zip(snap,self.prev_damage)]
        if min(raw)<0:raise RuntimeError('native damage counter reset')
        self.prev_damage=[s['dmg_dealt'] for s in snap]
        self.gross=[a+b for a,b in zip(self.gross,raw)]
        # LOS/distance proxy explicitly distinguished from native trace/hit
        # events. No estimate of exact healing from HP net delta.
        exp=[bool(all(s['alive'] for s in snap) and math.dist(snap[i]['pos'],snap[1-i]['pos'])<=768
                  and self.arena.see(snap[i]['pos'],snap[1-i]['pos'],snap[i]['ducked'])) for i in range(2)]
        if self.frames:
            self.exposure=[a+delta/1000.*b for a,b in zip(self.exposure,exp)]
        self.trace.write(dict(tick=self.frames,t=t-100.,server_ms=game_ms,state=snap,commands=[r['cmd'] for r in out],
            planned=[r.get('duel_planned_intent') or r.get('intent') for r in out],execution=[r.get('duel_execution') for r in out],
            raw_counter_delta=raw,opportunity_proxy=exp,visible=[r.get('visible') for r in out],decision_ms=[r['ms'] for r in out]))
        self.frames+=1
        if game_ms-self.first>=round(self.duration*1000):
            self._stop_inputs(seats);self.finish('timeout');return True
        return False
    def finish(self,reason):
        if self.closed:return
        self.closed=True;self.trace.close()
        elapsed=max(0.,((self.prev_ms or 0)-(self.first or 0))/1000.)
        atomic_json(self.out/'summary.json',dict(backend='native_qzeroded',status='native_smoke_pending_review' if reason=='timeout' else 'technical_failure',
                  termination=reason,seconds=elapsed,frames=self.frames,raw_damage_counter_delta=self.gross,exposure_proxy_s=self.exposure,
                  missing_ms=self.missing_ms,wall_seconds=time.monotonic()-self.started,
                  limitations=['verify native gross damage counter and vamp cap','exposure proxy not authoritative','native initialization/restarts need separate validation']))
