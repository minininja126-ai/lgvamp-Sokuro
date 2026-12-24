import pathlib,sys,time,math,statistics
sys.path.insert(0,"/kinesis")
from kinesis_brain import Kinesis,Arena,keys_for_world,angular_error
assert keys_for_world(1,0,0)==(127,0)
assert keys_for_world(0,-1,0)==(0,127)
class Flat:
    def see(self,*a):return True
    def safe(self,*a):return True
class Blocked(Flat):
    def see(self,*a):return False
def s(pos,vel,view,damage=0,buttons=1,alive=True):
    return dict(pos=pos,vel=vel,view=view,dmg_dealt=damage,buttons=buttons,alive=alive,ducked=False,health=200,armor=0,weapon=6)
m=Kinesis(Flat(),3,"duel",1); outs=[]
for i in range(1200):
    t=100+i*.025; y=130*math.sin(i*.075);v=390*math.cos(i*.075)
    # deterministic synthetic snapshot: logic rates only, not game physics
    o=s([400,y,32],[0,v,0],[0,180+math.degrees(math.atan2(y,400))],i//4*6)
    a=s([0,0,32],[0,0,0],[0,0],i//5*6)
    out=m.step(dict(t=t,seats=[a,o],new_session=i==0))
    outs.append(out)
assert sum(x['cmd'][3] for x in outs[:7])==0, "reacted before delayed acquisition"
assert sum(x["cmd"][3] for x in outs)>50
assert all(x["cmd"][4]==6 and all(v in (-127,0,127) for v in x["cmd"][:3]) for x in outs)
assert m.metrics.summary()["received_damage"]>0
b=Kinesis(Blocked(),3,"duel",1)
for i in range(100):
    a=b.step(dict(t=200+i*.025,seats=[s([0,0,32],[0,0,0],[0,0]),s([400,0,32],[0,0,0],[0,180])],new_session=i==0))
    assert a["cmd"][3]==0
print("PASS delay, occlusion, LG-only commands, bounded keys, metrics; synthetic fire frames",sum(x["cmd"][3] for x in outs))
p=pathlib.Path("/qlbot2data/repo/data/maps/thunderstruck.bsp"); arena=Arena(p); sp=arena.world.spawns(); print("map spawn points",len(sp))
print("first spawn",sp[0].get("origin"),"map bounds",arena.lo,arena.hi)
a=sp[0]["origin"]; b=sp[1]["origin"]; print("trace valid",arena.see(a,b))
# Smoke-test geometry and controller with map positions, not a simulated fight
g=Kinesis(arena,3,'duel',4)
for i in range(200):
    v=g.step(dict(t=1000+i*.025,seats=[s(a,[0,0,0],[0,0]),s(b,[0,0,0],[0,180])],new_session=i==0))
print("PASS geometry smoke",v["cmd"],"decision ms",v["ms"])
