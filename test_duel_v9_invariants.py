"""Deterministic side-by-side invariants suite for Kinesis LG V9 Duel evolution.
Covers all 16 V8 physical/anti-cheat/geometry invariants PLUS 7 V9 behavioral/physics
invariants (P17-P23): short-strafe execution, dist->dur monotonicity, radial commitment
without chatter, server 200-cap vs 400-overheal autodetection, 41% LG 1:1 trade reaction,
stationary-human anti-pendulum breathing, and 40 Hz vs 125 Hz dt-invariance.

Run against V8 baseline:
    python test_duel_v9_invariants.py --baseline D:\\Gaymes\\Kinesis-LG-V8-Lab --verify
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
    """2D Quake Live ground physics (sv_friction=6, pm_accelerate=10, v_max=320)."""

    def __init__(self, pos=(0.0, 0.0, 24.0), vel=(0.0, 0.0, 0.0), v_max=320.0):
        self.pos = list(pos)
        self.vel = list(vel)
        self.v_max = v_max

    def step(self, fwd, right, yaw, dt=DT):
        spd = math.hypot(self.vel[0], self.vel[1])
        if spd > 1e-6:
            control = max(spd, 100.0)
            drop = control * 6.0 * dt
            new_spd = max(0.0, spd - drop)
            scale = new_spd / spd
            self.vel[0] *= scale
            self.vel[1] *= scale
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


def _sim_closed_loop(mod, style, seed, dur_s, opp_dist=210.0, opp_move=True, opp_lg_rate=0.41, dt=DT, init_hp=200.0, allow_rad=True):
    """Run closed-loop QL physics duel against a synthetic opponent (stationary or moving)."""
    b = mod.Kinesis(Flat(), 4, "duel", seed, style)
    phys = PhysicsStepHarness(pos=(0.0, 0.0, 24.0), vel=(0.0, -240.0, 0.0))
    opp_pos = [float(opp_dist), 0.0, 24.0]
    n_steps = round(dur_s / dt)
    opp_dmg = 0.0
    own_dmg = 0.0
    me_hp = float(init_hp)
    hit_period = max(1, round((6.0 / max(1.0, opp_lg_rate * 120.0)) / dt))
    last_side = 0
    leg_start_t = None
    leg_pk = 0.0
    legs = []  # (dur, pk_vlat, dist)
    dists = []
    rad_cmds = []
    for i in range(n_steps):
        t = 100.0 + i * dt
        if opp_move:
            ang = i * dt
            opp_y = 95.0 * math.sin(ang * 1.4)
            opp_vy = 95.0 * 1.4 * math.cos(ang * 1.4)
            opp_x = opp_dist + 35.0 * math.sin(ang * 0.55)
            opp_vx = 35.0 * 0.55 * math.cos(ang * 0.55)
            opp_pos = [opp_x, opp_y, 24.0]
            opp_vel = (opp_vx, opp_vy, 0.0)
        else:
            opp_vel = (0.0, 0.0, 0.0)
        if not allow_rad:
            # Lock distance at opp_dist for pure band isolation tests
            dx0 = opp_pos[0] - phys.pos[0]
            dy0 = opp_pos[1] - phys.pos[1]
            d0 = max(1.0, math.hypot(dx0, dy0))
            opp_pos[0] = phys.pos[0] + (dx0 / d0) * opp_dist
            opp_pos[1] = phys.pos[1] + (dy0 / d0) * opp_dist
        dx = opp_pos[0] - phys.pos[0]
        dy = opp_pos[1] - phys.pos[1]
        d = max(1.0, math.hypot(dx, dy))
        opp_yaw = math.degrees(math.atan2(-dy, -dx)) % 360.0
        bot_yaw = math.degrees(math.atan2(dy, dx)) % 360.0
        if opp_lg_rate > 0 and i >= 8 and i % hit_period == 0:
            opp_dmg += 6.0
            me_hp = max(40.0, me_hp - 6.0)
            own_dmg += 6.0
            me_hp = min(init_hp, me_hp + 6.0)
        me = seat(phys.pos, phys.vel, (0.0, bot_yaw), buttons=1, damage=own_dmg, health=me_hp)
        op = seat(opp_pos, opp_vel, (0.0, opp_yaw), buttons=1, damage=opp_dmg, health=200.0)
        out = b.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
        fwd, side = out["cmd"][0], out["cmd"][1]
        phys.step(fwd if allow_rad else 0, side, out["cmd"][6], dt)
        ux, uy = dx / d, dy / d
        rx, ry = uy, -ux
        vlat = phys.vel[0] * rx + phys.vel[1] * ry
        dists.append(d)
        rad_cmds.append(out.get("duel_rad_cmd", 0) or (1 if fwd > 0 else (-1 if fwd < 0 else 0)))
        s = 1 if vlat > 35.0 else (-1 if vlat < -35.0 else 0)
        if s != 0:
            if last_side != 0 and s != last_side:
                if leg_start_t is not None:
                    legs.append((t - leg_start_t, leg_pk, d))
                leg_start_t = t
                leg_pk = abs(vlat)
            elif last_side == 0:
                leg_start_t = t
                leg_pk = abs(vlat)
            else:
                leg_pk = max(leg_pk, abs(vlat))
            last_side = s
    return legs, dists, rad_cmds, b


def run_probes(mod):
    res = {}

    # 1. Antilag close + somatic damage fusion
    b = mod.Kinesis(Flat(), 4, "duel", 17, "wide")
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
    b.duel_open_loop = False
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
        me = seat((0, 0, 24), (0, -320, 0), (0, 0), buttons=1, damage=0, health=me_hp)
        op = seat((115, 0, 24), (0, -320, 0), (0, 164), buttons=1, damage=opp_dmg, health=200)
        b.step(dict(t=t, seats=[me, op], new_session=False))
        if i >= 7:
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

    # 2. 50% LG (60 HP/s) sensor sensitivity on single leg
    b = mod.Kinesis(Flat(), 4, "duel", 19, "wide")
    opp_dmg = 0.0
    peak_recent = peak_rate = peak_eff = 0.0
    for i in range(25):
        t = 100.0 + i * DT
        if i >= 1 and i % 4 == 0:
            opp_dmg += 6.0
        b.strafe = 1
        b.commit = 105.0
        b.intent_until = 105.0
        b.duel_open_loop = False
        me = seat((0, 0, 24), (0, -300, 0), (0, 0), buttons=1, damage=0, health=200 - opp_dmg)
        op = seat((200, 0, 24), (0, -300, 0), (0, 168), buttons=1, damage=opp_dmg, health=200)
        b.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
        if hasattr(b, "belief"):
            peak_recent = max(peak_recent, b.belief.recent_dmg_in)
            peak_rate = max(peak_rate, b.belief.dmg_rate_in)
            peak_eff = max(peak_eff, b.belief.effective_contact)
    res["p2_50pct_lg"] = dict(
        recent_dmg_in=round(peak_recent, 2),
        dmg_rate_in=round(peak_rate, 2),
        effective_contact=round(peak_eff, 3),
    )

    # 3. Physical sync t_vel_reversed vs lag & stale-fresh
    b = mod.Kinesis(Flat(), 4, "duel", 21, "wide")
    phys = PhysicsStepHarness(pos=(0.0, 0.0, 24.0), vel=(0.0, -320.0, 0.0))
    for i in range(10):
        t = 99.75 + i * DT
        me = seat(phys.pos, phys.vel, (0, 0), buttons=1, damage=0, health=200)
        op = seat((220, phys.pos[1], 24), (0, 0, 0), (0, 180), buttons=1, damage=0, health=200)
        b.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
    b.strafe = -1
    b.direction_since = 100.0
    b.last_reversal = 100.0
    b.lock_s = 0.0
    b.duel_feedback_epoch = 100.0
    b.duel_open_loop = False
    if hasattr(b, "belief"):
        b.belief.on_reversal(100.0, 0.30)
    b.intent = "short"
    b.intent_until = 100.50
    b.commit = 100.10
    first_lag_s = None
    stale_rev = 0
    for i in range(20):
        t = 100.0 + i * DT
        opp_yaw = 180.0 if t < 100.09 else 193.0
        me = seat(phys.pos, phys.vel, (0, 0), buttons=1, damage=0, health=200)
        op = seat((220, phys.pos[1], 24), (0, 0, 0), (0, opp_yaw), buttons=1, damage=0, health=200)
        out = b.step(dict(t=t, seats=[me, op], new_session=False))
        phys.step(out["cmd"][0], out["cmd"][1], 0.0, DT)
        if b.strafe != -1 and t < 100.24:
            stale_rev += 1
        if first_lag_s is None and getattr(b, "duel_trailing_s", 0.0) >= 0.05:
            first_lag_s = round(t - 100.0, 3)
    res["p3_physical_sync"] = dict(first_lag_s=first_lag_s, stale_rev=stale_rev)

    # 4. Anti-collision radial floor (<115u across all 6 styles x 3 spacings x dists 75,95,110)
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
    b.strafe = 1
    b.yaw = 0.0
    b.intent = "long"
    b.intent_until = 101.0
    b.last_visible = 100.0
    b.last_reversal = 100.0
    if hasattr(b, "rad_ctrl"):
        b.rad_ctrl.mode = 1
        b.rad_ctrl.started = 99.9
        b.rad_ctrl.until = 100.8
        b.rad_ctrl.min_until = 100.1
    m_zc = seat((0, 0, 24), (0, -40, 0), (0, 0))
    op_far = seat((310, 0, 24), (0, 0, 0), (0, 180))
    if hasattr(b, "belief"):
        b.belief.update_proprioception(100.05, DT, m_zc, (99.90, m_zc, op_far), 1, (0, 127))
    cmd_zc = b._move(100.05, m_zc, (99.90, m_zc, op_far), 310.0, True)
    m_fast = seat((0, 0, 24), (0, -260, 0), (0, 0))
    if hasattr(b, "belief"):
        b.belief.update_proprioception(100.15, DT, m_fast, (100.00, m_fast, op_far), 1, (0, 127))
    cmd_fast = b._move(100.15, m_fast, (100.00, m_fast, op_far), 310.0, True)
    res["p5_ad_decoupling"] = dict(fwd_during_zc=cmd_zc[0], fwd_after_accel=cmd_fast[0])

    # 6. Anti-wiggle in close (140u, high pressure): zero close burst, zero low-speed consec3 close wiggle
    close_burst_starts = 0
    consec3_low_wiggle = 0
    for sty in ("tight", "reactive", "close"):
        b = mod.Kinesis(Flat(), 4, "duel", 31, sty)
        phys = PhysicsStepHarness(pos=(0.0, 0.0, 24.0), vel=(0.0, -260.0, 0.0))
        opp_dmg = 0.0
        last_side = 0
        leg_start = 0
        leg_pk = 0.0
        wflags = []
        for i in range(280):
            t = 100.0 + i * DT
            if i % 4 == 0:
                opp_dmg += 6.0
            me = seat(phys.pos, phys.vel, (0, 0), buttons=1, damage=(i // 5) * 6, health=140)
            op = seat((phys.pos[0] + 140.0, phys.pos[1], 24), (0, -150, 0), (0, 180), buttons=1, damage=opp_dmg, health=140)
            prev_bl = b.burst_left
            out = b.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
            if prev_bl == 0 and b.burst_left > 0:
                close_burst_starts += 1
            phys.step(0, out["cmd"][1], out["cmd"][6], DT)
            vlat = -phys.vel[1]
            s = 1 if vlat > 35 else (-1 if vlat < -35 else 0)
            if s != 0:
                if last_side != 0 and s != last_side:
                    dur = (i - leg_start) * DT
                    wflags.append(dur < 0.165 and leg_pk < 185.0)
                    leg_start = i
                    leg_pk = abs(vlat)
                elif last_side == 0:
                    leg_start = i
                    leg_pk = abs(vlat)
                else:
                    leg_pk = max(leg_pk, abs(vlat))
                last_side = s
        consec3_low_wiggle += sum(1 for a, c, d in zip(wflags, wflags[1:], wflags[2:]) if a and c and d)
    res["p6_close_anti_wiggle"] = dict(close_burst_starts=close_burst_starts, consec3_low_wiggle=consec3_low_wiggle)

    # 7. Stutter primitive (mid 210u high speed vs close 140u prohibited)
    b = mod.Kinesis(Flat(), 4, "duel", 41, "close")
    phys = PhysicsStepHarness(pos=(0.0, 0.0, 24.0), vel=(0.0, -310.0, 0.0))
    stutter_mid_ok = False
    min_vlat_stutter = 999.0
    end_vlat_stutter = 0.0
    if hasattr(b, "belief"):
        for k in range(10):
            tp = 99.75 + k * DT
            me_p = seat(phys.pos, phys.vel, (0, 0), buttons=1, health=150)
            op_p = seat((phys.pos[0] + 210.0, phys.pos[1], 24), (0, 0, 0), (0, 180), buttons=1, health=150)
            b.step(dict(t=tp, seats=[me_p, op_p], new_session=(k == 0)))
        b.strafe = 1; b.yaw = 0.0; b.pitch = 0.0; b.was_alive = True; b.pursuing = False
        b.intent = "stutter"; b.stutter_phase = "brake"; b.stutter_brake_until = 100.075
        b.intent_until = 100.35; b.commit = 100.20; b.direction_since = 99.6; b.last_visible = 100.0
        max_reaccel_vlat = -999.0
        for i in range(12):
            t = 100.0 + i * DT
            me = seat(phys.pos, phys.vel, (0, 0), buttons=1, health=150)
            op = seat((phys.pos[0] + 210.0, phys.pos[1], 24), (0, 0, 0), (0, 180), buttons=1, health=150)
            out = b.step(dict(t=t, seats=[me, op], new_session=False))
            phys.step(out["cmd"][0], out["cmd"][1], 0.0, DT)
            vlat = -phys.vel[1]
            if i < 5: min_vlat_stutter = min(min_vlat_stutter, vlat)
            if i >= 4: max_reaccel_vlat = max(max_reaccel_vlat, vlat)
            end_vlat_stutter = max_reaccel_vlat
        stutter_mid_ok = (min_vlat_stutter <= 140.0 and min_vlat_stutter >= -45.0 and max_reaccel_vlat >= 240.0)
    stutter_close_count = 0
    b2 = mod.Kinesis(Flat(), 4, "duel", 43, "close")
    for i in range(200):
        t = 100.0 + i * DT
        me = seat((0, 0, 24), (0, -300, 0), (0, 0), buttons=1, health=150)
        op = seat((140, 0, 24), (0, -300, 0), (0, 180), buttons=1, damage=(i // 4) * 6, health=150)
        out = b2.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
        if out.get("intent") == "stutter":
            stutter_close_count += 1
    res["p7_stutter"] = dict(mid_stutter_ok=stutter_mid_ok, min_vlat=round(min_vlat_stutter, 1), end_vlat=round(end_vlat_stutter, 1), close_stutter_ticks=stutter_close_count)

    # 8. Polarity in close
    sync_picked = 0; anti_pulse_picked = 0; anti_pulse_max_dur = 0.0
    for sd in range(40):
        q = mod.Kinesis(Flat(), 4, "duel", sd + 100, "wide")
        q.strafe = 1; q.last_opp_side = -1; q.pattern = "opposite"; q.pattern_s = 0.5; q.contact_s = 0.35
        q.pattern_evidence["opposite"] = [1.0, 0.6]; q.cue_contact = 0.65; q.threat = 0.70
        if hasattr(q, "belief"):
            q.belief.effective_contact = 0.65; q.belief.t_vel_reversed = 99.6; q.belief.displacement = 90.0
        q.direction_since = 99.5; q.last_reversal = 99.5; q.last_cue = 100.0; q.duel_feedback_epoch = 99.5
        q.duel_lead_side = 1; q.duel_lead_valid = True; q.duel_move_state = "combat"; q.duel_applied_side = 1
        q.intent = "hold"; q.intent_until = 99.9; q.commit = 99.9; q.next_decision = 99.9
        q._intent(100.0, 145.0, True, 2.0, True)
        if q.intent == "sync": sync_picked += 1
    for sd in range(40):
        q = mod.Kinesis(Flat(), 4, "duel", sd + 200, "wide")
        q.strafe = 1; q.last_opp_side = 1; q.pattern = "mirror"; q.pattern_s = 0.5; q.contact_s = 0.4
        q.pattern_evidence["mirror"] = [1.0, 0.7]; q.cue_contact = 0.75; q.threat = 0.80
        if hasattr(q, "belief"):
            q.belief.effective_contact = 0.75; q.belief.recent_dmg_net = -18.0; q.belief.t_vel_reversed = 99.6; q.belief.displacement = 90.0
        q.direction_since = 99.5; q.last_reversal = 99.5; q.last_cue = 100.0; q.duel_feedback_epoch = 99.5
        q.duel_lead_side = 1; q.duel_lead_valid = True; q.duel_move_state = "combat"; q.duel_applied_side = 1
        q.intent = "hold"; q.intent_until = 99.9; q.commit = 99.9; q.next_decision = 99.9
        q._intent(100.0, 145.0, True, 2.0, True)
        if q.intent == "anti_pulse":
            anti_pulse_picked += 1
            anti_pulse_max_dur = max(anti_pulse_max_dur, round(q.intent_until - 100.0, 4))
    res["p8_polarity_close"] = dict(sync_under_pressure_count=sync_picked, anti_pulse_count=anti_pulse_picked, anti_pulse_max_dur=anti_pulse_max_dur)

    # 9. Economy 200 HP cap
    def econ_check(self_hp, est_opp_hp, dist_val):
        q = mod.Kinesis(Flat(), 4, "duel", 77, "tight")
        q.strafe = 1; q.yaw = 0.0; q.intent = "hold"; q.intent_until = 101.0; q.last_visible = 100.0; q.last_reversal = 99.5
        q.trade_balance = 35.0 if est_opp_hp < 180 else 0.0
        m = seat((0, 0, 24), (0, -300, 0), (0, 0), health=self_hp)
        op = seat((dist_val, 0, 24), (0, -300, 0), (0, 180), health=200)
        if hasattr(q, "belief"):
            q.belief.self_hp_delayed = float(self_hp)
            q.belief.est_opp_hp = float(est_opp_hp)
            q.belief.opp_hp_confidence = 1.0
            q.belief.v_lat = 300.0; q.belief.v_max_est = 320.0
            reg = q.belief.economy_regime(q.trade_balance)
        else:
            reg = "n/a"
        cmd = q._move(100.0, m, (99.85, m, op), dist_val, True)
        return reg, cmd[0]
    res["p9_economy_200hp"] = dict(
        capped_200v160=econ_check(200, 160, 165.0),
        finish_200v75=econ_check(200, 75, 110.0),
        opening_200v200=econ_check(200, 200, 175.0),
    )

    # 10. Wall-Lookahead & Lateral-First fallback
    w55 = WallArena(wall_right_u=55.0)
    b = mod.Kinesis(w55, 4, "duel", 61, "wide")
    b.strafe = 1; b.yaw = 0.0; b.intent = "hold"; b.intent_until = 101.0; b.last_visible = 100.0
    m = seat((0, 0, 24), (0, -250, 0), (0, 0))
    op = seat((210, 0, 24), (0, 0, 0), (0, 180))
    cmd55 = b._move(100.0, m, (99.85, m, op), 210.0, True)
    ws_slide_55 = (cmd55[0] != 0 and cmd55[1] == 0)
    w85 = WallArena(wall_right_u=85.0)
    b2 = mod.Kinesis(w85, 4, "duel", 62, "wide")
    b2.strafe = 1; b2.yaw = 0.0; b2.pitch = 0.0; b2.was_alive = True
    b2.direction_since = 99.6; b2.last_reversal = 99.6; b2.intent = "hold"; b2.intent_until = 101.5; b2.commit = 101.0
    preempt_cut = False
    for i in range(10):
        t = 100.0 + i * DT
        b2.step(dict(t=t, seats=[seat((0, 0, 24), (0, -280, 0), (0, 0)), seat((210, 0, 24), (0, 0, 0), (0, 180))], new_session=False))
        if b2.strafe == -1:
            preempt_cut = True
            break
    res["p10_wall_handling"] = dict(cmd_at_55u=list(cmd55), ws_slide_at_55u=ws_slide_55, applied_side_at_55u=getattr(b, "duel_applied_side", None), strafe_synced_at_55u=b.strafe, preempt_cut_at_85u=preempt_cut)

    # 11. 1-frame occlusion flicker resilience vs >200ms wipe
    b = mod.Kinesis(Flat(), 4, "duel", 71, "wide")
    m = seat((0, 0, 24), (0, -280, 0), (0, 0), damage=18)
    op = seat((200, 0, 24), (0, -280, 0), (0, 180), damage=24)
    b._pattern(100.0, DT, (99.85, m, op), True, 0.0)
    b.opp_reversals.append(0.30)
    b._pattern(100.025, DT, (99.85, m, op), False, 0.0)
    kept_after_1frame = (b.cue_damage is not None and len(b.opp_reversals) == 1 and b.last_opp_side != 0)
    b._pattern(100.30, DT, (99.85, m, op), False, 0.0)
    cleared_after_250ms = (b.cue_damage is None and len(b.opp_reversals) == 0 and b.last_opp_side == 0)
    res["p11_flicker_resilience"] = dict(kept_after_1frame=kept_after_1frame, cleared_after_250ms=cleared_after_250ms)

    # 12. Anti-cheat: hidden opp["health"] identical + 0 delay leaks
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
    delay_leaks = 0
    delay_ticks = math.floor(mod.PROFILES[4]["delay"] / DT)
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
            if flip_i <= i < flip_i + delay_ticks and (o1["cmd"] != o2["cmd"] or o1.get("intent") != o2.get("intent")):
                delay_leaks += 1
                break
    res["p12_anti_cheat"] = dict(hidden_opp_hp_identical=identical_hidden_hp, delay_leaks=delay_leaks, trials=25)

    # 13. Feint action_memory
    b = mod.Kinesis(Flat(), 4, "duel", 91, "wide")
    b.strafe = 1; b.direction_since = 99.6; b.last_reversal = 99.6
    b.intent = "feint"; b.intent_until = 100.075; b.commit = 100.075
    b.duel_move_state = "combat"; b.duel_applied_side = 1
    b.response = ("mid", "mirror", "feint", 100.0, 0.70, 0.0, 0.0)
    for i in range(1, 28):
        t = 100.0 + i * DT
        b.last_cue = t - 0.15
        b._intent(t, 210.0, False, 1.0, True, DT)
    feint_mem_entries = {str(k): v for k, v in b.action_memory.items() if "feint" in str(k)}
    res["p13_feint_action_memory"] = dict(recorded=bool(feint_mem_entries), entries=feint_mem_entries)

    # 14. Synthetic CPU timing
    b = mod.Kinesis(Flat(), 4, "duel", 111, "mix")
    times = []
    for i in range(1200):
        t = 100.0 + i * DT
        ang = 0.025 * i
        me = seat((0, 0, 24), (0, -260 * b.strafe, 0), (0, 0), damage=(i // 5) * 6)
        op = seat((220 + 60 * math.sin(ang * 0.6), 70 * math.sin(ang * 2.0), 24), (36 * math.cos(ang * 0.6), 140 * math.cos(ang * 2.0), 0), (0, 180), buttons=(i % 60 < 45), damage=(i // 4) * 6)
        o = b.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
        times.append(o["ms"])
    res["p14_cpu_ms"] = dict(median_ms=round(statistics.median(times), 4), p99_ms=round(sorted(times)[int(0.99 * len(times))], 4))

    # 15. No stale pre-reversal damage poisoning post-reversal lag/urgent
    b = mod.Kinesis(Flat(), 4, "duel", 151, "wide")
    post_dmg_leaked = 0.0; lag_reached_t = None; opp_dmg = 0.0
    for i in range(40):
        t = 99.60 + i * DT
        if i < 16:
            if i % 2 == 0: opp_dmg += 6.0
            me = seat((0, 0, 24), (0, -280, 0), (0, 0), buttons=1, health=170)
            op = seat((210, 0, 24), (0, 0, 0), (0, 180), buttons=1, damage=opp_dmg, health=170)
            b.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
        else:
            if i == 16:
                b._commit_reversal(t, 0.40, -1, b.profile()["delay"])
                b.intent = "long"; b.intent_until = t + 0.55; b.commit = t + 0.16; b.duel_open_loop = False
            v = (0, -80, 0) if i < 19 else (0, 240, 0)
            me = seat((0, 0, 24), v, (0, 0), buttons=1, health=170)
            op = seat((210, 0, 24), (0, 0, 0), (0, 192.0), buttons=1, damage=opp_dmg, health=170)
            b.step(dict(t=t, seats=[me, op], new_session=False))
            if i >= 26 and hasattr(b, "belief"):
                post_dmg_leaked = max(post_dmg_leaked, b.belief.recent_dmg_in)
                if b.duel_lag_active and lag_reached_t is None:
                    lag_reached_t = round(t - 100.00, 3)
    res["p15_no_stale_pre_reversal_dmg"] = dict(post_dmg_leaked=round(post_dmg_leaked, 2), lag_reached_s=lag_reached_t)

    # 16. Angled catwalk/corridor diagonal following
    class AngledCatwalk(Flat):
        def safe(self, p, d, dist=105): return abs(d[0] - (-d[1])) > 1.15
        def duel_safe(self, p, d, dist=100): return self.safe(p, d, dist)
    b = mod.Kinesis(AngledCatwalk(), 4, "duel", 161, "wide")
    b.yaw = 0.0; b.pitch = 0.0; b.strafe = 1; b.was_alive = True; b.pursuing = False
    b.intent = "hold"; b.direction_since = 99.5; b.last_reversal = 99.5; b.last_visible = 100.0
    m = seat((0, 0, 24), (-180, -180, 0), (0, 0), health=170)
    op = seat((220, 0, 24), (0, 0, 0), (0, 180), health=170)
    cmd_cat = b._move(100.0, m, (99.85, m, op), 220.0, True)
    res["p16_angled_corridor"] = dict(execution=b.duel_move_state, cmd=list(cmd_cat[:2]))

    # =========================================================================
    # NEW V9 INVARIANTS (P17 - P23)
    # =========================================================================

    # P17. Short-strafe execution at 40 Hz (<180ms physical legs genuinely produced!)
    short_stats = {}
    for sty in ("wide", "tight"):
        all_legs = []
        for sd in (701, 702, 703):
            legs, _, _, _ = _sim_closed_loop(mod, sty, sd, 15.0, opp_dist=215.0, opp_move=True, opp_lg_rate=0.41)
            all_legs.extend(legs)
        durs = [l[0] for l in all_legs]
        short_pct = round(100.0 * sum(1 for d in durs if d < 0.180) / max(1, len(durs)), 1)
        p50 = round(statistics.median(durs) * 1000.0, 1) if durs else 0.0
        short_stats[sty] = dict(legs=len(durs), short_pct=short_pct, p50_ms=p50)
    res["p17_short_strafe_execution"] = short_stats

    # P18. Distance -> Duration monotonicity (Go figure 'close' & bulletin 'wide')
    mono = {}
    for sty in ("close", "wide"):
        d_cl, d_fa = [], []
        for sd in (801, 802, 803):
            lc, _, _, _ = _sim_closed_loop(mod, sty, sd, 14.0, opp_dist=145.0, opp_move=True, opp_lg_rate=0.35, allow_rad=False)
            lf, _, _, _ = _sim_closed_loop(mod, sty, sd + 50, 14.0, opp_dist=295.0, opp_move=True, opp_lg_rate=0.35, allow_rad=False)
            d_cl.extend(x[0] for x in lc)
            d_fa.extend(x[0] for x in lf)
        p50_cl = round(statistics.median(d_cl) * 1000.0, 1) if d_cl else 0.0
        p50_fa = round(statistics.median(d_fa) * 1000.0, 1) if d_fa else 0.0
        mono[sty] = dict(close_p50_ms=p50_cl, far_p50_ms=p50_fa, diff_ms=round(p50_cl - p50_fa, 1))
    res["p18_dist_duration_monotonicity"] = mono

    # P19. Radial commitment & anti-chatter (active app + ret in mid, no 25ms +1/-1 chatter!)
    _, dists_m, rcmds_m, _ = _sim_closed_loop(mod, "wide", 901, 25.0, opp_dist=210.0, opp_move=True, opp_lg_rate=0.41)
    n_rc = max(1, len(rcmds_m))
    app_pct = round(100.0 * sum(1 for x in rcmds_m if x > 0) / n_rc, 1)
    neu_pct = round(100.0 * sum(1 for x in rcmds_m if x == 0) / n_rc, 1)
    ret_pct = round(100.0 * sum(1 for x in rcmds_m if x < 0) / n_rc, 1)
    # Count rapid 1-tick +/-1 flips (25ms chatter)
    chatter_flips = sum(1 for a, b0, c in zip(rcmds_m, rcmds_m[1:], rcmds_m[2:]) if a != 0 and b0 != 0 and c != 0 and a != b0 and b0 != c)
    # Count committed app<->ret transitions per second
    nz = [x for x in rcmds_m if x != 0]
    rad_sw_s = round(sum(1 for a, b0 in zip(nz, nz[1:]) if a != b0) / 25.0, 2)
    res["p19_radial_commitment"] = dict(app_pct=app_pct, neu_pct=neu_pct, ret_pct=ret_pct, chatter_1tick=chatter_flips, rad_sw_s=rad_sw_s, dist_std=round(statistics.stdev(dists_m), 1))

    # P20. Server HP cap auto-detect (200-cap vs 400-overheal lg_vamp_bobby)
    b_cap = mod.Kinesis(Flat(), 4, "duel", 1001, "tight")
    for i in range(16):
        t = 100.0 + i * DT
        # Bot deals damage every 2 ticks while staying at 200 HP -> 200-cap server!
        me = seat((0, 0, 24), (0, -280, 0), (0, 0), damage=(i // 2) * 6, health=200)
        op = seat((180, 0, 24), (0, -280, 0), (0, 180), damage=0, health=max(100, 200 - (i // 2) * 6))
        b_cap.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
    cap200_reg = b_cap.belief.economy_regime(b_cap.trade_balance) if hasattr(b_cap, "belief") else "n/a"
    cap200_confirmed = getattr(b_cap.belief, "hp_cap_confirmed", None) if hasattr(b_cap, "belief") else None

    b_ov = mod.Kinesis(Flat(), 4, "duel", 1002, "tight")
    for i in range(20):
        t = 100.0 + i * DT
        # Overheal server: HP climbs to 240, then bot takes damage down to 211 vs 355!
        hp_me = 200 + i * 4 if i < 12 else 211
        me = seat((0, 0, 24), (0, -280, 0), (0, 0), damage=(i // 2) * 6 if i < 12 else 36, health=hp_me)
        op = seat((180, 0, 24), (0, -280, 0), (0, 180), damage=0 if i < 12 else (i - 11) * 18, health=355)
        b_ov.step(dict(t=t, seats=[me, op], new_session=(i == 0)))
    ov_reg = b_ov.belief.economy_regime(b_ov.trade_balance) if hasattr(b_ov, "belief") else "n/a"
    ov_hard_cap = getattr(b_ov.belief, "hp_hard_cap", None) if hasattr(b_ov, "belief") else None
    res["p20_server_hp_cap_autodetect"] = dict(
        cap200_regime=cap200_reg,
        cap200_confirmed=cap200_confirmed,
        overheal_211v355_regime=ov_reg,
        overheal_hard_cap=ov_hard_cap,
    )

    # P21. 41% LG 1:1 equal trade reacts cleanly (fixes V8's 450ms hit vs 301ms trailing inversion!)
    b_eq = mod.Kinesis(Flat(), 4, "duel", 1101, "wide")
    for k in range(8):
        tp = 99.80 + k * DT
        b_eq.step(dict(t=tp, seats=[seat((0, 0, 24), (0, -300, 0), (0, 0)), seat((200, 0, 24), (0, -300, 0), (0, 180))], new_session=(k == 0)))
    b_eq.strafe = 1; b_eq.direction_since = 99.6; b_eq.last_reversal = 99.6
    if hasattr(b_eq, "belief"):
        b_eq.belief.t_vel_reversed = 99.65; b_eq.belief.vel_reversed = True
    b_eq.intent = "hold"; b_eq.intent_until = 101.2; b_eq.commit = 100.0; b_eq.duel_open_loop = False
    b_eq.yaw = 0.0; b_eq.pitch = 0.0; b_eq.was_alive = True; b_eq.pursuing = False
    dmg_both = 0.0; eq_react_s = None
    for i in range(32):
        t = 100.0 + i * DT
        # 41% LG (~1 hit every 5 ticks = 125ms = 48 HP/s), EXACT 1:1 trade (own_dmg == opp_dmg, hp stays 200!)
        if i >= 2 and (i - 2) % 5 == 0:
            dmg_both += 6.0
        me = seat((0, 0, 24), (0, -300, 0), (0, 0), buttons=1, damage=dmg_both, health=200)
        # Opp slightly off center visually (contact=False 50% of time) to test somatic 41% LG!
        op = seat((200, 0, 24), (0, -300, 0), (0, 173 if i % 2 == 0 else 180), buttons=1, damage=dmg_both, health=200)
        b_eq.step(dict(t=t, seats=[me, op], new_session=False))
        if b_eq.strafe != 1 and eq_react_s is None:
            eq_react_s = round(t - 100.0, 3)
    res["p21_41pct_lg_1to1_trade"] = dict(reacted_s=eq_react_s)

    # P22. Stationary human probe (anti-pendulum & radial breathing!)
    legs_st, dists_st, rcmds_st, _ = _sim_closed_loop(mod, "wide", 1201, 25.0, opp_dist=205.0, opp_move=False, opp_lg_rate=0.0)
    durs_st = [l[0] for l in legs_st]
    st_short_pct = round(100.0 * sum(1 for d in durs_st if d < 0.180) / max(1, len(durs_st)), 1)
    st_ret_pct = round(100.0 * sum(1 for x in rcmds_st if x < 0) / max(1, len(rcmds_st)), 1)
    st_app_pct = round(100.0 * sum(1 for x in rcmds_st if x > 0) / max(1, len(rcmds_st)), 1)
    res["p22_stationary_human_probe"] = dict(
        legs=len(durs_st),
        short_pct=st_short_pct,
        dist_std=round(statistics.stdev(dists_st), 1),
        app_pct=st_app_pct,
        ret_pct=st_ret_pct,
    )

    # P23. 40 Hz (25ms) vs 125 Hz (8ms) dt-invariance
    l40, _, r40, _ = _sim_closed_loop(mod, "wide", 1301, 20.0, opp_dist=215.0, opp_move=True, opp_lg_rate=0.41, dt=0.025)
    l125, _, r125, _ = _sim_closed_loop(mod, "wide", 1301, 20.0, opp_dist=215.0, opp_move=True, opp_lg_rate=0.41, dt=0.008)
    d40 = [x[0] for x in l40]; d125 = [x[0] for x in l125]
    res["p23_dt_invariance_40_vs_125"] = dict(
        hz40=dict(inv_s=round(len(d40) / 20.0, 2), p50_ms=round(statistics.median(d40) * 1000, 1) if d40 else 0, short_pct=round(100 * sum(1 for d in d40 if d < 0.18) / max(1, len(d40)), 1)),
        hz125=dict(inv_s=round(len(d125) / 20.0, 2), p50_ms=round(statistics.median(d125) * 1000, 1) if d125 else 0, short_pct=round(100 * sum(1 for d in d125 if d < 0.18) / max(1, len(d125)), 1)),
    )

    return res


def verify_v9(res):
    p1 = res["p1_antilag_close"]
    assert p1["lag_under_dmg_ticks"] == 0 and p1["max_dmg_signal"] >= 45.0 and p1["reacted_delay_s"] is not None and p1["reacted_delay_s"] <= 0.45, p1
    p2 = res["p2_50pct_lg"]
    assert p2["recent_dmg_in"] >= 18.0 and p2["dmg_rate_in"] >= 45.0 and p2["effective_contact"] >= 0.50, p2
    p3 = res["p3_physical_sync"]
    assert p3["stale_rev"] == 0 and p3["first_lag_s"] is not None and p3["first_lag_s"] <= 0.33, p3
    p4 = res["p4_floor_retreat"]
    assert p4["pass_cases"] == p4["total_cases"], p4
    p5 = res["p5_ad_decoupling"]
    assert p5["fwd_during_zc"] == 0 and p5["fwd_after_accel"] == 127, p5
    p6 = res["p6_close_anti_wiggle"]
    assert p6["close_burst_starts"] == 0 and p6["consec3_low_wiggle"] == 0, p6
    p7 = res["p7_stutter"]
    assert p7["mid_stutter_ok"] and p7["close_stutter_ticks"] == 0, p7
    p8 = res["p8_polarity_close"]
    assert p8["sync_under_pressure_count"] > 0 and p8["anti_pulse_count"] > 0 and p8["anti_pulse_max_dur"] <= 0.175 + 1e-6, p8
    p9 = res["p9_economy_200hp"]
    assert p9["capped_200v160"][0] == "capped_protect" and p9["capped_200v160"][1] <= 0, p9
    assert p9["finish_200v75"][0] == "finish" and p9["finish_200v75"][1] >= 0, p9
    assert p9["opening_200v200"][0] == "neutral", p9
    p10 = res["p10_wall_handling"]
    assert not p10["ws_slide_at_55u"] and p10["applied_side_at_55u"] == -1 and p10["strafe_synced_at_55u"] == -1 and p10["preempt_cut_at_85u"], p10
    p11 = res["p11_flicker_resilience"]
    assert p11["kept_after_1frame"] and p11["cleared_after_250ms"], p11
    p12 = res["p12_anti_cheat"]
    assert p12["hidden_opp_hp_identical"] and p12["delay_leaks"] == 0, p12
    p13 = res["p13_feint_action_memory"]
    assert p13["recorded"], p13
    p14 = res["p14_cpu_ms"]
    assert p14["median_ms"] < 0.25, p14
    p15 = res["p15_no_stale_pre_reversal_dmg"]
    assert p15["post_dmg_leaked"] == 0.0 and p15["lag_reached_s"] is not None and p15["lag_reached_s"] <= 0.35, p15
    p16 = res["p16_angled_corridor"]
    assert p16["execution"] == "combat" and p16["cmd"] in ([-127, 127], [127, 127]), p16

    # V9 New Invariants
    p17 = res["p17_short_strafe_execution"]
    assert p17["wide"]["short_pct"] >= 20.0 and p17["tight"]["short_pct"] >= 22.0, p17
    p18 = res["p18_dist_duration_monotonicity"]
    assert p18["close"]["diff_ms"] >= 60.0 and p18["wide"]["diff_ms"] >= 25.0, p18
    p19 = res["p19_radial_commitment"]
    assert p19["app_pct"] >= 10.0 and p19["ret_pct"] >= 10.0 and p19["chatter_1tick"] == 0 and 0.4 <= p19["rad_sw_s"] <= 3.5, p19
    p20 = res["p20_server_hp_cap_autodetect"]
    assert p20["cap200_regime"] == "capped_protect" and p20["cap200_confirmed"] is True, p20
    assert p20["overheal_211v355_regime"] != "capped_protect" and p20["overheal_hard_cap"] >= 400.0, p20
    p21 = res["p21_41pct_lg_1to1_trade"]
    assert p21["reacted_s"] is not None and p21["reacted_s"] <= 0.55, p21
    p22 = res["p22_stationary_human_probe"]
    assert p22["dist_std"] >= 18.0 and p22["ret_pct"] >= 8.0 and p22["app_pct"] >= 8.0 and p22["short_pct"] >= 15.0, p22
    p23 = res["p23_dt_invariance_40_vs_125"]
    assert p23["hz40"]["short_pct"] >= 18.0 and p23["hz125"]["short_pct"] >= 18.0, p23
    assert abs(p23["hz40"]["inv_s"] - p23["hz125"]["inv_s"]) <= 1.2, p23

    return "PASS (23/23 probes)"


def main():
    mod = load(Path(__file__).resolve().parent, "candidate")
    out = {"candidate": run_probes(mod)}
    if "--verify" in sys.argv:
        out["verification"] = verify_v9(out["candidate"])
    if "--baseline" in sys.argv:
        base_path = sys.argv[sys.argv.index("--baseline") + 1]
        base = load(base_path, "baseline")
        out["baseline"] = run_probes(base)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
