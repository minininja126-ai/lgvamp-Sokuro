"""minqlx plugin exclusively for the isolated laboratory server.
Mount this file as /ql/minqlx-plugins/lab_duel.py; never load on personal V5/V6.
"""
import os,sys,json,time
from pathlib import Path
import minqlx
ROOT=Path(os.environ.get('KINESIS_LAB_ROOT','/kinesis'))
sys.path.insert(0,str(ROOT))
from lab.native_adapter import NativeDuel,admit,NAMES,is_bot
from lab.core import Seat, load_brain
class lab_duel(minqlx.Plugin):
    def __init__(self):
        super().__init__()
        if os.environ.get('KINESIS_LAB_ENABLE')!='1':
            raise RuntimeError('lab disabled; requires isolated explicit launch')
        self.cfg=json.loads(Path(os.environ['KINESIS_LAB_CONFIG']).read_text())
        self.out=Path(os.environ['KINESIS_LAB_OUTPUT'])
        self.out.mkdir(parents=True,exist_ok=True)
        if (self.out/'summary.json').exists() or (self.out/'ticks.jsonl.gz').exists():
            raise RuntimeError('output already exists; choose another isolated run')
        self.begin=time.monotonic();self.duel=None;self.added=False;self.ready_sent=False;self.stop=False
        self.add_hook('frame',self.frame)
    def finish(self,reason):
        if self.stop:return
        self.stop=True
        try:
            if self.duel:
                self.duel._stop_inputs(self.players());self.duel.finish(reason)
            else:
                from lab.telemetry import atomic_json
                atomic_json(self.out/'summary.json',dict(backend='native_qzeroded',status='technical_failure',termination=reason))
        finally:
            # This plugin is loaded only in the disposable private lab process.
            minqlx.console_command('quit')
    def frame(self):
        if self.stop:return
        try:
            players=self.players()
            bots=admit(players)
            if minqlx.get_cvar('sv_master')!='0' or int(minqlx.get_cvar('sv_maxclients'))!=2:
                # Cvars come from the isolated launcher; do not change a live room.
                if time.monotonic()-self.begin>10:self.finish('unexpected server configuration')
                return
            if (minqlx.get_cvar('mapname') or '').lower()!='thunderstruck':
                if time.monotonic()-self.begin>15:self.finish('wrong map or startup timeout')
                return
            if (minqlx.get_cvar('g_factory') or '').lower()!='lg_vamp_bobby':
                if time.monotonic()-self.begin>15:self.finish('wrong factory')
                return
            if any(p is None for p in bots):
                if not self.added:
                    # Two independently named native carriers. Their commands
                    # are then overridden using the existing patched botctl API.
                    minqlx.console_command('addbot bones 5 free 0 "KinesisLabA"')
                    minqlx.console_command('addbot sarge 5 free 0 "KinesisLabB"')
                    self.added=True
                if time.monotonic()-self.begin>30:self.finish('two bots not present')
                return
            state=self.game.state if self.game else None
            if state!='in_progress':
                if not self.ready_sent and state=='warmup':
                    minqlx.console_command('allready');self.ready_sent=True
                if time.monotonic()-self.begin>45:self.finish('headless ready/round start unavailable')
                return
            if self.duel is None:
                for p in bots:
                    p.weapons(reset=True,lg=True);p.ammo(lg=-1);p.weapon(6);minqlx.set_bot_substeps(p.id,3)
                a=load_brain('v6').Arena(Path(os.environ['QLBOT2_DATA'])/'repo/data/maps/thunderstruck.bsp')
                self.duel=NativeDuel(minqlx,a,[Seat(**s) for s in self.cfg['seats']],self.out,float(self.cfg['seconds']))
            game_ms=int(minqlx.item_states()[0])
            if self.duel.tick(players,game_ms):self.finish('timeout')
        except Exception as exc:self.finish('native: '+repr(exc))
