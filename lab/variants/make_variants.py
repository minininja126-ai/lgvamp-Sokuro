"""Create predeclared Duel-only variants from frozen V6. No tuning aim or Coach."""
from pathlib import Path
p=Path(__file__).resolve().parents[1]
source=(p/'baseline/kinesis_brain_v6.py').read_text()
gate='''            # Prefer purposeful bursts: under weak measured pressure, reduce
            # the utility of a rapid sequence, not the ability to choose it.
            # Leave strong pressure, confirmed/urgent responses and all styles intact.
            if not (urgent or confirmed):
                scores["burst"]-=.30*clamp((.55-pressure)/.55,0.,1.)
'''
marker='''            if not style["near"]<=dist<=style["engage"]:scores["burst"]=-2.
'''
abort_from='''            elif now>=self.burst_due:
'''
abort_to='''            elif (self.mode=="duel" and self.burst_flip_count>=2 and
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
'''
assert source.count(marker)==1 and source.count(abort_from)==1
for name,gate_on,abort_on in [('gated',True,False),('release',False,True),('combined',True,True)]:
    out=source.replace(marker,marker+gate) if gate_on else source
    if abort_on:out=out.replace(abort_from,abort_to)
    (p/'variants'/f'kinesis_brain_{name}.py').write_text(out)
