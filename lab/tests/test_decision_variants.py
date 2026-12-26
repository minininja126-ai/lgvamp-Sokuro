"""Guardrails for experimental Duel policy changes."""
import unittest
from lab.core import load_brain
import test_duel_coherence as tc
class VariantTests(unittest.TestCase):
    def test_unchanged_training_modes(self):
        base=load_brain('v6f')
        for v in ('gated','release','combined'):
            mod=load_brain(v)
            for mode in ('coach','fixed'):
                for seed in (1,4,17):
                    self.assertEqual(tc.replay(base,mode,'mix',4,seed,400)[0],tc.replay(mod,mode,'mix',4,seed,400)[0],(v,mode,seed))
    def test_release_requires_actual_delayed_firing(self):
        for v in ('v6f','release','combined'):
          for valid,fresh,pressure in ((True,True,False),(False,True,False),(True,False,False),(True,True,True)):
            m=load_brain(v); b=m.Kinesis(tc.Flat(),4,'duel',42,'tight')
            b.direction_since=99.9;b.intent='burst';b.burst_left=3;b.burst_flip_count=2
            b.burst_started=99.5;b.burst_due=100.0;b.duel_trailing_s=0
            b.last_cue=99.8 if fresh else 99.4;b.duel_lead_valid=valid
            b.miss_s=.25;b.cue_contact=.14 if not pressure else .8;b.beam=0;b.threat=.1 if not pressure else .8
            b.pursuing=False
            before=b.strafe;b._intent(100.0,200,False,aimerr=0,seen=True,dt=.025)
            expected=v in ('release','combined') and valid and fresh and not pressure
            if expected:
                self.assertEqual(b.burst_left,0);self.assertEqual(b.intent,'hold');self.assertEqual(b.strafe,before)
            else:self.assertEqual(b.burst_left,2)
    def test_engine_and_aim_code_equal(self):
        import inspect
        orig=load_brain('v6f')
        for v in ('gated','release','combined'):
            m=load_brain(v)
            self.assertEqual(m.PROFILES,orig.PROFILES)
            self.assertEqual(m.LG_STYLES,orig.LG_STYLES)
            for fn in ('_move','_aim','_pattern','_sample','step'):
                self.assertEqual(inspect.getsource(getattr(m.Kinesis,fn)),inspect.getsource(getattr(orig.Kinesis,fn)),v)
if __name__=='__main__':unittest.main()
