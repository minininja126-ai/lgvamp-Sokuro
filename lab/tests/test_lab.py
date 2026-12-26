import unittest, tempfile, types, json
from pathlib import Path
from lab.core import DuelPair,Seat,Rules
from lab.qsim_adapter import ray_box,vamp_hp
from lab.native_adapter import NativeDuel,admit
class Flat:
    def see(self,*a):return True
    def safe(self,*a):return True
def state(x,y=0,yaw=0):
    return dict(pos=(x,y,24),vel=(0,0,0),view=(0,yaw),buttons=1,dmg_dealt=0,alive=True,ducked=False,health=200,armor=0,weapon=6,kills=0)
class FakePlayer:
    def __init__(self,name,i,human=False):
        self.clean_name=name;self.id=i;self.steam_id=123 if human else int('9007199'+str(i))
        self.state=types.SimpleNamespace(position=(i*200,0,24),velocity=(0,0,0),health=200,armor=0,weapon=6)
        self.stats=types.SimpleNamespace(kills=0,deaths=0,damage_dealt=0)
class FakeAPI:
    def __init__(self):self.calls=[]
    def view_angles(self,id):return (0.,0. if id==0 else 180.)
    def ran_usercmd(self,id):return (0,1,0,0,0,0)
    def set_bot_input(self,*args):self.calls.append(args)
class LabTests(unittest.TestCase):
    def test_ray(self):
        self.assertEqual(ray_box((0,0,0),(1,0,0),(20,-2,-2),(24,2,2),30),20)
        self.assertIsNone(ray_box((0,0,0),(1,0,0),(20,-2,-2),(24,2,2),10))
        self.assertIsNone(ray_box((0,3,0),(1,0,0),(20,-2,-2),(24,2,2),30))
    def test_vamp(self):
        self.assertEqual(vamp_hp([200,200],[6,0]),([200,194],[0.,0.]))
        self.assertEqual(vamp_hp([100,100],[6,6]),([100,100],[6.,6.]))
        self.assertEqual(vamp_hp([199,50],[6,0]),([200,44],[1,0.]))
    def test_pair_isolation(self):
        pair=DuelPair(Flat(),[Seat(seed=1),Seat(seed=2)])
        original=[state(0),state(240,yaw=180)]
        captured=[]
        old=pair.brains[0].step
        def spy(snap):
            captured.append(snap['seats'][1]['health'])
            snap['seats'][0]['health']=1
            snap['seats'][1]['health']=1
            return old(snap)
        pair.brains[0].step=spy
        old2=pair.brains[1].step
        def spy2(snap):
            captured.append(snap['seats'][0]['health'])
            captured.append(snap['seats'][1]['health'])
            return old2(snap)
        pair.brains[1].step=spy2
        cmd=pair.commands(100.,original,True)
        self.assertEqual(captured,[200,200,200]);self.assertEqual(original[0]['health'],200)
        self.assertEqual(len(cmd),2)
        self.assertRaises(ValueError,pair.commands,100.,original)
        self.assertRaises(ValueError,DuelPair,Flat(),[Seat(seed=2),Seat(seed=2)])
    def test_native_boundary(self):
        self.assertRaises(RuntimeError,admit,[FakePlayer('KinesisLabA',0,True)])
        self.assertRaises(RuntimeError,admit,[FakePlayer('Unrelated',0)])
        a,b=FakePlayer('KinesisLabA',0),FakePlayer('KinesisLabB',1)
        api=FakeAPI()
        with tempfile.TemporaryDirectory() as out:
            duel=NativeDuel(api,Flat(),[Seat(seed=1),Seat(seed=2)],out,duration=.05)
            self.assertFalse(duel.tick([a,b],100))
            self.assertFalse(duel.tick([a,b],125))
            a.stats.damage_dealt=6
            self.assertTrue(duel.tick([a,b],150))
            self.assertGreaterEqual(len(api.calls),6)
            for call in api.calls:self.assertEqual(call[5],6)
            report=json.loads((Path(out)/'summary.json').read_text())
            self.assertEqual(report['frames'],3);self.assertEqual(report['raw_damage_counter_delta'],[6,0])
    def test_rules(self):
        self.assertRaises(ValueError,Rules,tick_ms=24)
        self.assertRaises(ValueError,Rules,max_hp=-1)
if __name__=='__main__':unittest.main()
