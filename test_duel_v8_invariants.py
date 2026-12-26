"""Deterministic side-by-side invariants suite for Kinesis LG V8 Duel evolution.
Tests physical, perceptual, geometric, kinematic, polarity, economic, anti-cheat,
and compatibility invariants. Run against V7 baseline BEFORE and AFTER editing:

    python test_duel_v8_invariants.py --baseline D:\\Gaymes\\Kinesis-LG-V7-Lab --verify
"""
from pathlib import Path
import importlib.util, json, math, statistics, sys, time

DT = 0.025


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, Path(path) / "kinesis_brain.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Flat:
    def see(self, *a):
        return True

    def safe(self, *a):
        return True


class WallArena:
    """Synthetic arena with a vertical solid wall at y = -wall_right_u (right side for yaw=0)
    and optional left/back walls, implementing .world.trace / contents_n / safe / duel_safe.
    In Quake Live at yaw=0 looking +X: +right is (0, -1) -> -Y!"""

    def __init__(self, wall_right_u=65.0, wall_left_u=260.0, wall_back_u=260.0):
        self.wall_right_u = float(wall_right_u)
        self.wall_left_u = float(wall_left_u)
        self.wall_back_u = float(wall_back_u)
        self.hazard = 0
        self.world = self

    def see(self, *a):
        return True

    def contents_n(self, pts):
        return [0] * len(pts)

    def trace(self, a, b, mins=None, maxs=None, **kw):
        pad_y_neg = abs(mins[1]) if mins else 0.0
        pad_y_pos = abs(maxs[1]) if maxs else 0.0
        pad_x_neg = abs(mins[0]) if mins else 0.0
        min_z = mins[2] if mins else 0.0

        def blocked(p):
            if p[2] + min_z < -0.5:
                return True
            if p[1] - pad_y_neg <= -self.wall_right_u:
                return True
            if p[1] + pad_y_pos >= self.wall_left_u:
                return True
            if p[0] - pad_x_neg <= -self.wall_back_u:
                return True
            return False

        start = blocked(a)
        steps = 100
        for i in range(1, steps + 1):
            t = i / steps
            p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
            if blocked(p):
                q = (
                    a[0] + (b[0] - a[0]) * (i - 1) / steps,
                    a[1] + (b[1] - a[1]) * (i - 1) / steps,
                    a[2] + (b[2] - a[2]) * (i - 1) / steps,
                )
                nrm = (0.0, 0.0, 1.0) if p[2] + min_z < -0.5 else (0.0, 1.0, 0.0)
                return dict(startsolid=start, allsolid=start, fraction=(i - 1) / steps, endpos=q, normal=nrm)
        return dict(startsolid=start, allsolid=False, fraction=1.0, endpos=b, normal=(0.0, 0.0, 1.0))

    def safe(self, p, direction, distance=105):
        dx, dy = direction
        ahead = (p[0] + dx * distance, p[1] + dy * distance, p[2] + 3.0)
        tr = self.trace((p[0], p[1], p[2] + 3.0), ahead, mins=(-15, -15, -23), maxs=(15, 15, 30))
        if tr["allsolid"] or tr["fraction"] < 0.70:
            return False
        g = self.trace(ahead, (ahead[0], ahead[1], ahead[2] - 90.0))
        return g["fraction"] < 0.99

    def duel_safe(self, p, direction, distance=100):
        return self.safe(p, direction, distance)


class PhysicsStepHarness:
    """Simplified 2D Quake Live ground physics (sv_friction=6, pm_accelerate=10, v_max=320)
    used exclusively in deterministic unit probes."""

    def __init__(self, pos=(0.0, 0.0, 24.0), vel=(0.0, 0.0, 0.0), v_max=320.0):
        self.pos = list(pos)
        self.vel = list(vel)
        self.v_max = v_max

    def step(self, fwd, right, yaw, dt=DT):
        # Ground friction (sv_friction=6, stopspeed=100)
        spd = math.hypot(self.vel[0], self.vel[1])
        if spd > 1e-6:
            control = max(spd, 100.0)
            drop = control * 6.0 * dt
            new_spd = max(0.0, spd - drop)
            scale = new_spd / spd
            self.vel[0] *= scale
            self.vel[1] *= scale
        # Wishdir from yaw
        a = math.radians(yaw)
        fx, fy = math.cos(a), math.sin(a)
        rx, ry = fy, -fx
        wx = fwd * fx + right * rx
        wy = fwd * fy + right * ry
        wn = math.hypot(wx, wy)
        if wn > 1e-6:
            wx, wy = wx / wn, wy / wn
            cur = self.vel[0] * wx + self.vel[1] * wy
            add = self.v_max - cur
            if add > 0.0:
                accel = min(add, 10.0 * self.v_max * dt)
                self.vel[0] += accel * wx
                self.vel[1] += accel * wy
        self.pos[0] += self.vel[0] * dt
        self.pos[1] += self.vel[1] * dt


def seat(pos=(0, 0, 24), vel=(0, 0, 0), view=(0, 0), buttons=1, damage=0, health=200):
    return dict(
        pos=tuple(pos),
        vel=tuple(vel),
        view=tuple(view),
        buttons=buttons,
        dmg_dealt=damage,
        health=health,
        armor=0,
        alive=True,
        ducked=False,
        weapon=6,
        kills=0,
    )


def run_probes(mod):
    res = {}

    # 1. Antilag close + somatic damage fusion (115u, aim_lead ~ -0.6, contact=False, 60 HP/s = 50% LG)
    b = mod.Kinesis(Flat(), 4, "duel", 17, "wide")
    # Prime delayed history (6 ticks, zero dmg) so bot starts in live combat (not pursuing)
    for k in range(7):
        tp = 99.825 + k * DT
        me_p = seat((0, 0, 24), (0, -320, 0), (0, 0), buttons=1, damage=0, health=200)
        op_p = seat((115, 0, 24), (0, -320, 0), (0, 164), buttons=1, damage=0, health=200)
        b.step(dict(t=tp, seats=[me_p, op_p], new_session=(k == 0)))
    b.strafe = 1
    b.direction_since = 99.6
    b.last_reversal = 99.6
    if hasattr(b, "belief"):
        b.belief.t_vel_reversed = 99.65
        b.belief.vel_reversed = True
    b.intent = "hold"
    b.intent_until = 101.2
    b.commit = 100.0
    b.yaw = 0.0
    b.pitch = 0.0
    b.was_alive = True
    b.pursuing = False
    opp_dmg = 0.0
    me_hp = 200.0
    reacted_t = None
    lag_under_dmg = 0
    max_eff_c = 0.0
    max_beam_or_dmg = 0.0
    for i in range(30):
        t = 100.0 + i * DT
        if i >= 2 and (i - 2) % 4 == 0:
            opp_dmg += 6.0
            me_hp = max(20.0, me_hp - 6.0)
        # Moving right (+strafe -> -Y at yaw=0); opp at (115,0) aims 16 deg trailing (+Y -> yaw=164) -> aim_lead < -0.5, contact=False!
        me = seat((0, 0, 24), (0, -320, 0), (0, 0), buttons=1, damage=0, health=me_hp)
        op = seat((115, 0, 24), (0, -320, 0), (0, 164), buttons=1, damage=opp_dmg, health=200)
        out = b.step(dict(t=t, seats=[me, op], new_session=False))
        if i >= 7:  # after delay (150ms): track peak before/during reaction
            eff = b.belief.effective_contact if hasattr(b, "belief") else b.cue_contact
            dmg_sig = b.belief.dmg_rate_in if hasattr(b, "belief") else b.beam
            max_eff_c = max(max_eff_c, eff)
            max_beam_or_dmg = max(max_beam_or_dmg, dmg_sig)
            if i >= 12 and getattr(b, "duel_trailing_s", 0.0) >= 0.05:
                lag_under_dmg += 1
            if b.strafe != 1 and reacted_t is None:
                reacted_t = round(t - 100.20, 3)
    res["p1_antilag_close"] = dict(
        lag_under_dmg_ticks=lag_under_dmg,
        max_eff_contact=round(max_eff_c, 3),
        max_dmg_signal=round(max_beam_or_dmg, 2),
        reacted_delay_s=reacted_t,
    )

    # 2. 50% LG (60 HP/s for 350ms) pure sensor sensitivity on a single leg (commit held to isolate sensor)
    b = mod.Kinesis(Flat(), 4, "duel", 19, "wide")
    b.strafe = 1
    b.commit = 105.0
    b.intent_until = 105.0
    opp_dmg = 0.0
    peak_recent = 0.0
    peak_rate = 0.0
    peak_eff = 0.0
    peak_beam = 0.0
    for i in range(25):
        t = 100.0 + i * DT
        if i >= 1 and i % 4 == 0:
            opp_dmg += 6.0
        b.strafe = 1
        b.commit = 105.0
        b.intent_until = 105.0
        me = seat((0, 0, 24), (0, -300, 0), (0, 0), buttons=1, damage=0, health=200 - opp_dmg)
        op = seat((200, 0, 24), (0, -300, 0), (0, 168), buttons=1, damage=opp_dmg, health=200)
        b.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
        if hasattr(b, "belief"):
            peak_recent = max(peak_recent, b.belief.recent_dmg_in)
            peak_rate = max(peak_rate, b.belief.dmg_rate_in)
            peak_eff = max(peak_eff, b.belief.effective_contact)
        else:
            peak_beam = max(peak_beam, b.beam)
    if hasattr(b, "belief"):
        res["p2_50pct_lg"] = dict(
            recent_dmg_in=round(peak_recent, 2),
            dmg_rate_in=round(peak_rate, 2),
            effective_contact=round(peak_eff, 3),
        )
    else:
        res["p2_50pct_lg"] = dict(beam=round(peak_beam, 2), threat=round(b.threat, 3))

    # 3. Physical sync t_vel_reversed vs lag & stale-fresh
    # Force reversal at t=100.0 from +320 right (-Y) to -320 left (+Y); opp aims trailing from t=100.09
    b = mod.Kinesis(Flat(), 4, "duel", 21, "wide")
    phys = PhysicsStepHarness(pos=(0.0, 0.0, 24.0), vel=(0.0, -320.0, 0.0))
    # Prime history with right-strafe
    for i in range(10):
        t = 99.75 + i * DT
        me = seat(phys.pos, phys.vel, (0, 0), buttons=1, damage=0, health=200)
        op = seat((220, phys.pos[1], 24), (0, 0, 0), (0, 180), buttons=1, damage=0, health=200)
        b.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
    # Now force reversal to strafe=-1 (+Y) at t=100.0
    b.strafe = -1
    b.direction_since = 100.0
    b.last_reversal = 100.0
    b.lock_s = 0.0
    b.duel_feedback_epoch = 100.0
    if hasattr(b, "belief"):
        b.belief.on_reversal(100.0, 0.30)
    b.intent = "short"
    b.intent_until = 100.50
    b.commit = 100.10
    first_lag_s = None
    stale_rev = 0
    for i in range(20):
        t = 100.0 + i * DT
        # Opp aims behind left-strafe (at -Y relative to bot -> yaw=165, trailing for strafe=-1!)
        # Wait: yaw=180 looks -X; +Y is left of bot (yaw=0), so right of opp (yaw=180) is +Y!
        # Trailing behind +Y movement means opp aims toward -Y -> angle from (220, y) to (0, y - 40) is > 180 (190 deg)!
        opp_yaw = 180.0 if t < 100.09 else 193.0
        me = seat(phys.pos, phys.vel, (0, 0), buttons=1, damage=0, health=200)
        op = seat((220, phys.pos[1], 24), (0, 0, 0), (0, opp_yaw), buttons=1, damage=0, health=200)
        out = b.step(dict(t=t, seats=[me, op], new_session=False))
        # Apply bot command to physics harness
        phys.step(out["cmd"][0], out["cmd"][1], 0.0, DT)
        if b.strafe != -1 and t < 100.24:
            stale_rev += 1
        thresh = 0.05 if hasattr(b, "belief") else 0.12
        if first_lag_s is None and getattr(b, "duel_trailing_s", 0.0) >= thresh:
            first_lag_s = round(t - 100.0, 3)
    res["p3_physical_sync"] = dict(first_lag_s=first_lag_s, stale_rev=stale_rev)

    # 4. Anti-collision radial quantization floor (<120u across all 6 styles x 3 spacings x dists 75,95,110)
    floor_pass = floor_total = 0
    for sty in mod.STYLE_NAMES:
        for sp in mod.SPACING:
            for d in (75.0, 95.0, 110.0):
                b = mod.Kinesis(Flat(), 4, "duel", 13, sty)
                b.spacing = sp
                b.strafe = 1
                b.yaw = 0.0
                b.intent = "hold"
                b.intent_until = 101.0
                b.last_visible = 100.0
                b.last_reversal = 99.5
                m = seat((0, 0, 24), (0, -300, 0), (0, 0), health=180)
                op = seat((d, 0, 24), (0, -300, 0), (0, 180), health=180)
                cmd = b._move(100.0, m, (99.85, m, op), d, True)
                floor_total += 1
                if cmd[0] == -127:
                    floor_pass += 1
    res["p4_floor_retreat"] = dict(pass_cases=floor_pass, total_cases=floor_total)

    # 5. A<->D decoupling during zero-crossing vs restored diagonal after 0.55*v_max
    b = mod.Kinesis(Flat(), 4, "duel", 13, "wide")
    b.spacing = "press"
    b.strafe = 1
    b.yaw = 0.0
    b.intent = "diagonal"
    b.intent_until = 101.0
    b.last_visible = 100.0
    b.last_reversal = 100.0
    # During zero-crossing (t=100.05, v_lat = 40 u/s < 0.55*320), enemy at 310u (wants forward W!)
    m_zc = seat((0, 0, 24), (0, -40, 0), (0, 0))
    op_far = seat((310, 0, 24), (0, 0, 0), (0, 180))
    if hasattr(b, "belief"):
        b.belief.update_proprioception(100.05, DT, m_zc, (99.90, m_zc, op_far), 1, (0, 127))
    cmd_zc = b._move(100.05, m_zc, (99.90, m_zc, op_far), 310.0, True)
    # After accelerating past 0.55*v_max (v_lat = 260 u/s)
    m_fast = seat((0, 0, 24), (0, -260, 0), (0, 0))
    if hasattr(b, "belief"):
        b.belief.update_proprioception(100.18, DT, m_fast, (100.03, m_fast, op_far), 1, (0, 127))
    cmd_fast = b._move(100.18, m_fast, (100.03, m_fast, op_far), 310.0, True)
    res["p5_ad_decoupling"] = dict(fwd_during_zc=cmd_zc[0], fwd_after_accel=cmd_fast[0])

    # 6. Anti-wiggle floor in close (140u, high pressure, 240 ticks x tight/reactive/close)
    close_burst_starts = 0
    consec_wiggle_chains = 0
    for sty in ("tight", "reactive", "close"):
        b = mod.Kinesis(Flat(), 4, "duel", 31, sty)
        phys = PhysicsStepHarness(pos=(0.0, 0.0, 24.0), vel=(0.0, -260.0, 0.0))
        opp_dmg = 0.0
        last_side = 0
        leg_start = 0
        leg_disp = 0.0
        short_flags = []
        for i in range(240):
            t = 100.0 + i * DT
            if i % 4 == 0:
                opp_dmg += 6.0
            me = seat(phys.pos, phys.vel, (0, 0), buttons=1, damage=(i // 5) * 6, health=140)
            op = seat((phys.pos[0] + 140.0, phys.pos[1], 24), (0, -150, 0), (0, 180), buttons=1, damage=opp_dmg, health=140)
            prev_bl = b.burst_left
            out = b.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
            if prev_bl == 0 and b.burst_left > 0:
                close_burst_starts += 1
            phys.step(out["cmd"][0], out["cmd"][1], out["cmd"][6], DT)
            vlat = -phys.vel[1]
            s = 1 if vlat > 35 else (-1 if vlat < -35 else 0)
            if s != 0:
                if last_side != 0 and s != last_side:
                    dur = (i - leg_start) * DT
                    short_flags.append(dur < 0.16 and leg_disp < 45.0)
                    leg_start = i
                    leg_disp = 0.0
                elif last_side == 0:
                    leg_start = i
                last_side = s
            leg_disp += abs(vlat) * DT
        consec_wiggle_chains += sum(1 for a, c in zip(short_flags, short_flags[1:]) if a and c)
    res["p6_close_anti_wiggle"] = dict(close_burst_starts=close_burst_starts, consec2_wiggle_chains=consec_wiggle_chains)

    # 7. Stutter primitive (mid 210u high speed vs close 140u prohibited)
    b = mod.Kinesis(Flat(), 4, "duel", 41, "close")
    phys = PhysicsStepHarness(pos=(0.0, 0.0, 24.0), vel=(0.0, -310.0, 0.0))
    stutter_mid_ok = False
    min_vlat_stutter = 999.0
    end_vlat_stutter = 0.0
    if hasattr(b, "belief"):
        # Prime delayed perception history in mid-range combat so bot is not pursuing
        for k in range(10):
            tp = 99.75 + k * DT
            me_p = seat(phys.pos, phys.vel, (0, 0), buttons=1, health=150)
            op_p = seat((phys.pos[0] + 210.0, phys.pos[1], 24), (0, 0, 0), (0, 180), buttons=1, health=150)
            b.step(dict(t=tp, seats=[me_p, op_p], new_session=(k == 0)))
        # Trigger stutter directly in mid and step through real QL-like physics
        b.strafe = 1
        b.yaw = 0.0
        b.pitch = 0.0
        b.was_alive = True
        b.pursuing = False
        b.intent = "stutter"
        b.stutter_phase = "brake"
        b.stutter_brake_until = 100.075
        b.intent_until = 100.35
        b.commit = 100.20
        b.direction_since = 99.6
        b.last_visible = 100.0
        max_reaccel_vlat = -999.0
        for i in range(12):
            t = 100.0 + i * DT
            me = seat(phys.pos, phys.vel, (0, 0), buttons=1, health=150)
            op = seat((phys.pos[0] + 210.0, phys.pos[1], 24), (0, 0, 0), (0, 180), buttons=1, health=150)
            out = b.step(dict(t=t, seats=[me, op], new_session=False))
            phys.step(out["cmd"][0], out["cmd"][1], 0.0, DT)
            vlat = -phys.vel[1]
            if i < 5:
                min_vlat_stutter = min(min_vlat_stutter, vlat)
            if i >= 4:
                max_reaccel_vlat = max(max_reaccel_vlat, vlat)
            end_vlat_stutter = max_reaccel_vlat
        stutter_mid_ok = (min_vlat_stutter <= 140.0 and min_vlat_stutter >= -45.0 and max_reaccel_vlat >= 240.0)
    # Check zero stutter activations in close across 200 ticks
    stutter_close_count = 0
    b2 = mod.Kinesis(Flat(), 4, "duel", 43, "close")
    for i in range(200):
        t = 100.0 + i * DT
        me = seat((0, 0, 24), (0, -300, 0), (0, 0), buttons=1, health=150)
        op = seat((140, 0, 24), (0, -300, 0), (0, 180), buttons=1, damage=(i // 4) * 6, health=150)
        out = b2.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
        if out.get("intent") == "stutter":
            stutter_close_count += 1
    res["p7_stutter"] = dict(
        mid_stutter_ok=stutter_mid_ok,
        min_vlat=round(min_vlat_stutter, 1),
        end_vlat=round(end_vlat_stutter, 1),
        close_stutter_ticks=stutter_close_count,
    )

    # 8. Polarity in close (sync unlocked under pressure in opposite; anti_pulse bounded <=175ms)
    b = mod.Kinesis(Flat(), 4, "duel", 51, "wide")
    # Close opposite under pressure: check sync is viable (not blocked by pressure >= 0.35)
    sync_picked = 0
    anti_pulse_max_dur = 0.0
    for sd in range(40):
        q = mod.Kinesis(Flat(), 4, "duel", sd + 100, "wide")
        q.strafe = 1
        q.last_opp_side = -1  # opposite!
        q.pattern = "opposite"
        q.pattern_s = 0.5
        q.contact_s = 0.35
        q.pattern_evidence["opposite"] = [1.0, 0.6]
        q.cue_contact = 0.65
        q.threat = 0.70
        if hasattr(q, "belief"):
            q.belief.effective_contact = 0.65
            q.belief.t_vel_reversed = 99.6
            q.belief.displacement = 90.0
        q.direction_since = 99.5
        q.last_reversal = 99.5
        q.last_cue = 100.0
        q.duel_feedback_epoch = 99.5
        q.duel_lead_side = 1
        q.duel_lead_valid = True
        q.duel_move_state = "combat"
        q.duel_applied_side = 1
        q.intent = "hold"
        q.intent_until = 99.9
        q.commit = 99.9
        q.next_decision = 99.9
        q._intent(100.0, 145.0, True, 2.0, True)
        if q.intent == "sync":
            sync_picked += 1
    # Close mirror under pressure -> check anti_pulse bounded <= 0.175s
    anti_pulse_picked = 0
    for sd in range(40):
        q = mod.Kinesis(Flat(), 4, "duel", sd + 200, "wide")
        q.strafe = 1
        q.last_opp_side = 1  # mirror!
        q.pattern = "mirror"
        q.pattern_s = 0.5
        q.contact_s = 0.4
        q.pattern_evidence["mirror"] = [1.0, 0.7]
        q.cue_contact = 0.75
        q.threat = 0.80
        if hasattr(q, "belief"):
            q.belief.effective_contact = 0.75
            q.belief.recent_dmg_net = -18.0
            q.belief.t_vel_reversed = 99.6
            q.belief.displacement = 90.0
        q.direction_since = 99.5
        q.last_reversal = 99.5
        q.last_cue = 100.0
        q.duel_feedback_epoch = 99.5
        q.duel_lead_side = 1
        q.duel_lead_valid = True
        q.duel_move_state = "combat"
        q.duel_applied_side = 1
        q.intent = "hold"
        q.intent_until = 99.9
        q.commit = 99.9
        q.next_decision = 99.9
        q._intent(100.0, 145.0, True, 2.0, True)
        if q.intent == "anti_pulse":
            anti_pulse_picked += 1
            anti_pulse_max_dur = max(anti_pulse_max_dur, round(q.intent_until - 100.0, 4))
    res["p8_polarity_close"] = dict(
        sync_under_pressure_count=sync_picked,
        anti_pulse_count=anti_pulse_picked,
        anti_pulse_max_dur=anti_pulse_max_dur,
    )

    # 9. Economy 200 HP cap (200 vs 160 -> capped_protect no forward push; 200 vs 75 -> finish allows push; 200 vs 200 -> neutral!)
    def econ_check(self_hp, est_opp_hp, dist_val):
        q = mod.Kinesis(Flat(), 4, "duel", 77, "tight")
        q.strafe = 1
        q.yaw = 0.0
        q.intent = "hold"
        q.intent_until = 101.0
        q.last_visible = 100.0
        q.last_reversal = 99.5
        q.trade_balance = 35.0 if est_opp_hp < 180 else 0.0
        m = seat((0, 0, 24), (0, -300, 0), (0, 0), health=self_hp)
        op = seat((dist_val, 0, 24), (0, -300, 0), (0, 180), health=200)  # true opp health hidden!
        if hasattr(q, "belief"):
            q.belief.self_hp_delayed = float(self_hp)
            q.belief.est_opp_hp = float(est_opp_hp)
            q.belief.opp_hp_confidence = 1.0
            q.belief.v_lat = 300.0
            q.belief.v_max_est = 320.0
            reg = q.belief.economy_regime(q.trade_balance)
        else:
            q.intent = "diagonal"
            reg = "n/a"
        cmd = q._move(100.0, m, (99.85, m, op), dist_val, True)
        return reg, cmd[0]

    r_cap, f_cap = econ_check(200, 160, 165.0)
    r_fin, f_fin = econ_check(200, 75, 110.0)
    r_open, f_open = econ_check(200, 200, 175.0)
    res["p9_economy_200hp"] = dict(
        capped_200v160=(r_cap, f_cap),
        finish_200v75=(r_fin, f_fin),
        opening_200v200=(r_open, f_open),
    )

    # 10. Wall-Lookahead & Lateral-First fallback (WallArena right wall at 55u & 85u)
    w55 = WallArena(wall_right_u=55.0)
    b = mod.Kinesis(w55, 4, "duel", 61, "wide")
    b.strafe = 1
    b.yaw = 0.0
    b.intent = "hold"
    b.intent_until = 101.0
    b.last_visible = 100.0
    m = seat((0, 0, 24), (0, -250, 0), (0, 0))
    op = seat((210, 0, 24), (0, 0, 0), (0, 180))
    cmd55 = b._move(100.0, m, (99.85, m, op), 210.0, True)
    ws_slide_55 = (cmd55[0] != 0 and cmd55[1] == 0)
    # Wall at 85u: check LocalGeometrySensor + proactive wall_cut in step()
    w85 = WallArena(wall_right_u=85.0)
    b2 = mod.Kinesis(w85, 4, "duel", 62, "wide")
    b2.strafe = 1
    b2.yaw = 0.0
    b2.pitch = 0.0
    b2.was_alive = True
    b2.direction_since = 99.6
    b2.last_reversal = 99.6
    b2.intent = "hold"
    b2.intent_until = 101.5
    b2.commit = 101.0
    preempt_cut = False
    for i in range(10):
        t = 100.0 + i * DT
        out = b2.step(dict(t=t, seats=[seat((0, 0, 24), (0, -280, 0), (0, 0)), seat((210, 0, 24), (0, 0, 0), (0, 180))], new_session=False))
        if b2.strafe == -1:
            preempt_cut = True
            break
    res["p10_wall_handling"] = dict(
        cmd_at_55u=list(cmd55),
        ws_slide_at_55u=ws_slide_55,
        applied_side_at_55u=getattr(b, "duel_applied_side", None),
        strafe_synced_at_55u=b.strafe,
        preempt_cut_at_85u=preempt_cut,
    )

    # 11. 1-frame occlusion flicker resilience vs >200ms occlusion wipe
    b = mod.Kinesis(Flat(), 4, "duel", 71, "wide")
    m = seat((0, 0, 24), (0, -280, 0), (0, 0), damage=18)
    op = seat((200, 0, 24), (0, -280, 0), (0, 180), damage=24)
    b._pattern(100.0, DT, (99.85, m, op), True, 0.0)
    b.opp_reversals.append(0.30)
    # 1-frame flicker (25ms)
    b._pattern(100.025, DT, (99.85, m, op), False, 0.0)
    kept_after_1frame = (b.cue_damage is not None and len(b.opp_reversals) == 1 and b.last_opp_side != 0)
    # Long occlusion (250ms)
    b._pattern(100.30, DT, (99.85, m, op), False, 0.0)
    cleared_after_250ms = (b.cue_damage is None and len(b.opp_reversals) == 0 and b.last_opp_side == 0)
    res["p11_flicker_resilience"] = dict(kept_after_1frame=kept_after_1frame, cleared_after_250ms=cleared_after_250ms)

    # 12. Anti-cheat: bit-identical output when opp["health"]=1 vs opp["health"]=200 (zero hidden HP read!)
    def run_hidden_hp(opp_hp_val):
        q = mod.Kinesis(Flat(), 4, "duel", 81, "wide")
        outs = []
        for i in range(120):
            t = 100.0 + i * DT
            me = seat((0, 0, 24), (0, -260 * q.strafe, 0), (0, 0), damage=(i // 5) * 6, health=170)
            op = seat((210, 40 * math.sin(i * 0.1), 24), (0, 150 * math.cos(i * 0.1), 0), (0, 180), damage=(i // 6) * 6, health=opp_hp_val)
            o = q.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
            outs.append((o["cmd"], o.get("intent"), o.get("pattern")))
        return outs

    identical_hidden_hp = (run_hidden_hp(1) == run_hidden_hp(200))
    # Anti-cheat delay test: sudden enemy reversal at random time -> zero output divergence before delay!
    delay_leaks = 0
    delay_s = mod.PROFILES[4]["delay"]
    delay_ticks = math.floor(delay_s / DT)
    for trial in range(25):
        q1 = mod.Kinesis(Flat(), 4, "duel", 500 + trial, "wide")
        q2 = mod.Kinesis(Flat(), 4, "duel", 500 + trial, "wide")
        flip_i = 20 + (trial % 15)
        for i in range(flip_i + delay_ticks):
            t = 100.0 + i * DT
            me = seat((0, 0, 24), (0, -250, 0), (0, 0), health=180)
            v1 = (0, -300, 0)
            v2 = (0, -300, 0) if i < flip_i else (0, 300, 0)
            y1 = 180.0
            y2 = 180.0 if i < flip_i else 168.0
            o1 = q1.step(dict(t=t, seats=[me, seat((200, 0, 24), v1, (0, y1))], new_session=(i == 0)))
            o2 = q2.step(dict(t=t, seats=[me, seat((200, 0, 24), v2, (0, y2))], new_session=(i == 0)))
            if i >= flip_i and i < flip_i + delay_ticks:
                if o1["cmd"] != o2["cmd"] or o1.get("intent") != o2.get("intent"):
                    delay_leaks += 1
                    break
    res["p12_anti_cheat"] = dict(hidden_opp_hp_identical=identical_hidden_hp, delay_leaks=delay_leaks, trials=25)

    # 13. feint action_memory actually gets recorded (was 100% dead code in V7!)
    b = mod.Kinesis(Flat(), 4, "duel", 91, "wide")
    b.strafe = 1
    b.direction_since = 99.6
    b.last_reversal = 99.6
    b.intent = "feint"
    b.intent_until = 100.125
    b.commit = 100.125
    b.duel_move_state = "combat"
    b.duel_applied_side = 1
    if hasattr(b, "belief"):
        b.response = ("mid", "mirror", "feint", 100.0, 0.70, 0.0, 0.0)
    else:
        b.response = ("mirror", "feint", 100.0, 0.70, 0.0, 0.0)
    for i in range(1, 28):
        t = 100.0 + i * DT
        b.last_cue = t - 0.15
        b._intent(t, 210.0, False, 1.0, True, DT)
    feint_mem_entries = {str(k): v for k, v in b.action_memory.items() if "feint" in str(k)}
    res["p13_feint_action_memory"] = dict(recorded=bool(feint_mem_entries), entries=feint_mem_entries)

    # 14. Synthetic step CPU timing
    b = mod.Kinesis(Flat(), 4, "duel", 111, "mix")
    times = []
    for i in range(1200):
        t = 100.0 + i * DT
        ang = 0.025 * i
        me = seat((0, 0, 24), (0, -260 * b.strafe, 0), (0, 0), damage=(i // 5) * 6)
        op = seat(
            (220 + 60 * math.sin(ang * 0.6), 70 * math.sin(ang * 2.0), 24),
            (36 * math.cos(ang * 0.6), 140 * math.cos(ang * 2.0), 0),
            (0, 180),
            buttons=(i % 60 < 45),
            damage=(i // 4) * 6,
        )
        o = b.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
        times.append(o["ms"])
    res["p14_cpu_ms"] = dict(median_ms=round(statistics.median(times), 4), p99_ms=round(sorted(times)[int(0.99 * len(times))], 4))

    # 15. No stale pre-reversal damage poisoning post-reversal trailing/urgent
    # Heavy hits occur BEFORE reversal (t=99.85..100.00), bot reverses at t=100.00,
    # physical velocity reverses at t=100.075, and after t=100.075 opponent misses behind (zero damage).
    # Delayed pre-reversal hits arrive into perception at t=100.00..100.15, AFTER reversal!
    # V8 must NOT count those pre-reversal hits as post-reversal lock or block Ride-the-Miss!
    b = mod.Kinesis(Flat(), 4, "duel", 151, "wide")
    stale_blocked_lag = False
    post_dmg_leaked = 0.0
    lag_reached_t = None
    opp_dmg = 0.0
    for i in range(40):
        t = 99.60 + i * DT
        if i < 16:  # t=99.60..99.975: strafing +1 under heavy hits
            if i % 2 == 0:
                opp_dmg += 6.0
            me = seat((0, 0, 24), (0, -280, 0), (0, 0), buttons=1, health=170)
            op = seat((210, 0, 24), (0, 0, 0), (0, 180), buttons=1, damage=opp_dmg, health=170)
            b.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
        else:
            if i == 16:  # t=100.000: force clean reversal to strafe=-1
                if hasattr(b, "_commit_reversal"):
                    b._commit_reversal(t, 0.40, -1, b.profile()["delay"])
                else:
                    b.strafe = -1
                    b.direction_since = t
                    b.last_reversal = t
                b.intent = "long"
                b.intent_until = t + 0.55
                b.commit = t + 0.16
            # Physical reversal happens at i=19 (t=100.075): vel becomes (0, +240, 0) (aligned to strafe=-1)
            v = (0, -80, 0) if i < 19 else (0, 240, 0)
            # Opponent keeps aiming at old +1 side (yaw=192 -> trailing behind strafe=-1) with ZERO new damage!
            me = seat((0, 0, 24), v, (0, 0), buttons=1, health=170)
            op = seat((210, 0, 24), (0, 0, 0), (0, 192.0), buttons=1, damage=opp_dmg, health=170)
            b.step(dict(t=t, seats=[me, op], new_session=False))
            if i >= 26 and hasattr(b, "belief"):  # t>=100.250 (post_settled!)
                post_dmg_leaked = max(post_dmg_leaked, b.belief.recent_dmg_in)
                if b.duel_lag_active and lag_reached_t is None:
                    lag_reached_t = round(t - 100.00, 3)
    res["p15_no_stale_pre_reversal_dmg"] = dict(
        post_dmg_leaked=round(post_dmg_leaked, 2),
        lag_reached_s=lag_reached_t,
    )

    # 16. Angled catwalk/corridor diagonal following (pure lateral blocked, diagonal open -> combat, zero safety_redirect)
    class AngledCatwalk(Flat):
        def safe(self, p, d, dist=105):
            # Only diagonal (+x,-y) or (-x,+y) corridor is safe (like Thunderstruck lower ledge)
            return abs(d[0] - (-d[1])) > 1.15
        def duel_safe(self, p, d, dist=100):
            return self.safe(p, d, dist)

    b = mod.Kinesis(AngledCatwalk(), 4, "duel", 161, "wide")
    b.yaw = 0.0
    b.pitch = 0.0
    b.strafe = 1
    b.was_alive = True
    b.pursuing = False
    b.intent = "hold"
    b.direction_since = 99.5
    b.last_reversal = 99.5
    b.last_visible = 100.0
    m = seat((0, 0, 24), (-180, -180, 0), (0, 0), health=170)
    op = seat((220, 0, 24), (0, 0, 0), (0, 180), health=170)
    cmd_cat = b._move(100.0, m, (99.85, m, op), 220.0, True)
    res["p16_angled_corridor"] = dict(
        execution=b.duel_move_state,
        cmd=list(cmd_cat[:2]),
    )

    return res


def verify_v8(res):
    # P1: Antilag close -> zero lag under real damage, strong somatic rate, reacted quickly despite visual contact=False
    p1 = res["p1_antilag_close"]
    assert p1["lag_under_dmg_ticks"] == 0, p1
    assert p1["max_dmg_signal"] >= 45.0, p1
    assert p1["reacted_delay_s"] is not None and p1["reacted_delay_s"] <= 0.45, p1

    # P2: 50% LG sensitivity (single-leg sensor isolation)
    p2 = res["p2_50pct_lg"]
    assert p2["recent_dmg_in"] >= 18.0 and p2["dmg_rate_in"] >= 45.0 and p2["effective_contact"] >= 0.42, p2

    # P3: Physical sync -> zero stale reversals, lag reachable <= 0.33s at L4
    p3 = res["p3_physical_sync"]
    assert p3["stale_rev"] == 0, p3
    assert p3["first_lag_s"] is not None and p3["first_lag_s"] <= 0.33, p3

    # P4: Floor retreat 100%
    p4 = res["p4_floor_retreat"]
    assert p4["pass_cases"] == p4["total_cases"], p4

    # P5: A<->D decoupling
    p5 = res["p5_ad_decoupling"]
    assert p5["fwd_during_zc"] == 0 and p5["fwd_after_accel"] == 127, p5

    # P6: Anti-wiggle in close
    p6 = res["p6_close_anti_wiggle"]
    assert p6["close_burst_starts"] == 0 and p6["consec2_wiggle_chains"] == 0, p6

    # P7: Stutter
    p7 = res["p7_stutter"]
    assert p7["mid_stutter_ok"] and p7["close_stutter_ticks"] == 0, p7

    # P8: Polarity in close
    p8 = res["p8_polarity_close"]
    assert p8["sync_under_pressure_count"] > 0, p8
    assert p8["anti_pulse_count"] > 0 and p8["anti_pulse_max_dur"] <= 0.175 + 1e-6, p8

    # P9: Economy 200 HP cap (including 200 vs 200 neutral opening!)
    p9 = res["p9_economy_200hp"]
    assert p9["capped_200v160"][0] == "capped_protect" and p9["capped_200v160"][1] <= 0, p9
    assert p9["finish_200v75"][0] == "finish" and p9["finish_200v75"][1] >= 0, p9
    assert p9["opening_200v200"][0] == "neutral", p9

    # P10: Wall handling
    p10 = res["p10_wall_handling"]
    assert not p10["ws_slide_at_55u"] and p10["applied_side_at_55u"] == -1 and p10["strafe_synced_at_55u"] == -1, p10
    assert p10["preempt_cut_at_85u"], p10

    # P11: Flicker resilience
    p11 = res["p11_flicker_resilience"]
    assert p11["kept_after_1frame"] and p11["cleared_after_250ms"], p11

    # P12: Anti-cheat
    p12 = res["p12_anti_cheat"]
    assert p12["hidden_opp_hp_identical"] and p12["delay_leaks"] == 0, p12

    # P13: Feint action_memory
    p13 = res["p13_feint_action_memory"]
    assert p13["recorded"], p13

    # P14: CPU timing
    p14 = res["p14_cpu_ms"]
    assert p14["median_ms"] < 0.25, p14

    # P15: No stale pre-reversal damage poisoning post-reversal lag/urgent
    p15 = res["p15_no_stale_pre_reversal_dmg"]
    assert p15["post_dmg_leaked"] == 0.0 and p15["lag_reached_s"] is not None and p15["lag_reached_s"] <= 0.35, p15

    # P16: Angled catwalk/corridor diagonal following -> combat (not safety_redirect!)
    p16 = res["p16_angled_corridor"]
    assert p16["execution"] == "combat" and p16["cmd"] in ([-127, 127], [127, 127]), p16

    return "PASS (16/16 probes)"


def main():
    mod = load(Path(__file__).resolve().parent, "candidate")
    out = {"candidate": run_probes(mod)}
    if "--verify" in sys.argv:
        out["verification"] = verify_v8(out["candidate"])
    if "--baseline" in sys.argv:
        base_path = sys.argv[sys.argv.index("--baseline") + 1]
        base = load(base_path, "baseline")
        out["baseline"] = run_probes(base)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
