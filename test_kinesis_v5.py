import sys,statistics
sys.path.insert(0,"/kinesis")
from kinesis_brain import Kinesis
class Flat:
 def see(self,*a):return True
 def safe(self,*a):return True
b=Kinesis(Flat(),3,"coach",27,"reactive")
me={"kills":0};op={"kills":0};b._coach_score(me,op)
for i in range(40):
 if i%5<3:op["kills"]+=1
 else:me["kills"]+=1
 b._coach_score(me,op)
assert b.coach_rating>3,(b.coach_rating,b.coach_last_share)
for i in range(40):
 if i%5<2:op["kills"]+=1
 else:me["kills"]+=1
 b._coach_score(me,op)
assert abs(b.coach_rating-3)<.01
for i in range(40):
 if i%2:op["kills"]+=1
 else:me["kills"]+=1
 b._coach_score(me,op)
assert abs(b.coach_rating-3)<.01
# Repeated matched contrast across two independent observation windows.
for time in (40,80):
 b.coach_cells[("mid","mirror")]=[5,120]
 b.coach_cells[("mid","opposite")]=[5,300]
 b.metrics.t=time;b._coach_tick()
assert b.coach_phase=="focus" and b.coach_focus=="mirror"
rating=b.coach_rating;style=b.style
for i in range(80):op["kills"]+=1;b._coach_score(me,op)
assert b.coach_rating==rating and b.style==style
b.metrics.t=110;b._coach_tick();assert b.coach_phase=="retest" and b.coach_focus is None
b.coach_cells[("mid","mirror")]=[5,240];b.coach_cells[("mid","opposite")]=[5,300];b.metrics.t=150;b._coach_tick()
assert b.coach_phase=="observe" and b.coach_result["difference"]>0 and b.coach_rating==rating
print("PASS 50-55% win-share target (scored eliminations, 2x20), no changes in focus/retest, matched diagnose-focus-retest",b.coach_result)
# No sample must not create a diagnosis.
b=Kinesis(Flat(),4,"coach",2)
for time in (40,80,120):b.metrics.t=time;b._coach_tick()
assert b.coach_phase=="observe" and b.coach_focus is None
print("PASS small/empty sample never invents bottleneck")

