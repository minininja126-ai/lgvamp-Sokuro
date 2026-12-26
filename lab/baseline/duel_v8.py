"""Kinesis LG Vamp V8 — Duel contextual movement & decision architecture.

Isolated exclusively behind `mode == "duel"` in `kinesis_brain.py`.
Coach, Fixed, _aim, PROFILES, LG_STYLES, Metrics, _diagnostic and frames.csv (SCHEMA=3)
remain untouched.

Empirical grounding:
- Primary human references: bulletin (wide) and raiz (tight) in demo0005.csv (125 Hz).
- Contextual comparators: Go figure (close), ya/xxet (reactive), qqqq (variable), patient.
- Native Quake Live lg_vamp_bobby telemetry (g_knockback_lg=0, g_spawnItemHealth=0, 200 HP cap).
- Kbit strictly excluded (0 empirical data).
"""
import collections
import math

DT = 0.025


def _clamp(x, a, b):
    return min(b, max(a, x))


def _sign(x):
    return (x > 0) - (x < 0)


def _normxy(x, y):
    return math.hypot(x, y)


def _unitxy(x, y):
    n = math.hypot(x, y)
    return (x / n, y / n) if n > 1e-6 else (1.0, 0.0)


def _weighted(rng, items):
    total = sum(max(0.0, v) for _, v in items)
    if total <= 0.0:
        return items[-1][0]
    x = rng.random() * total
    for name, weight in items:
        x -= max(0.0, weight)
        if x <= 0.0:
            return name
    return items[-1][0]


def quant25(x, lo=0.05):
    return max(lo, round(x / DT) * DT)


# Centralized calibratable parameters (separated from control logic).
# Calibrated with local 125 Hz demo0005.csv extractions (P1-P6), qsim grounded Pmove
# measurements, and native V7 Thunderstruck human telemetry; still open to human A/B tuning.
V8_DUEL_PRIORS = {
    # Percepcao atrasada & fusao de dano somatico (anti falso negativo g_unlagged em close)
    "dmg_tau_s": 0.28,
    "dmg_window_s": 0.40,
    "dmg_in_window_s": 0.35,
    "dmg_contact_scale": 110.0,
    "somatic_break_net": -12.0,
    "somatic_urgent_in": 18.0,
    "trailing_max_dps": 18.0,
    "trailing_hit_quiet_s": 0.14,
    "trailing_confirm_s": 0.05,
    "occlusion_reset_s": 0.20,
    "lead_ema_tau_s": 0.06,
    # Cinematica e compromisso anti-wiggle (verificado em qsim Pmove + demo0005 P2)
    "vmax_init": 320.0,
    "vmax_bounds": (280.0, 420.0),
    "vel_rev_frac": 0.12,
    "decouple_frac": 0.78,
    "decouple_max_s": 0.20,
    "commit_min_dur_s": 0.16,
    "commit_min_disp_u": 45.0,
    "commit_escape_dur": (0.26, 0.44),
    "overhold_lock_s": 0.36,
    # Primitivas motoras em resolucao nativa de 25ms (verificado em qsim Pmove + demo0005 P5)
    "stutter_dist": (175.0, 265.0),
    "stutter_min_v_frac": 0.72,
    "stutter_brake_s": (0.050, 0.050),
    "stutter_ahead_brake_s": (0.050, 0.075),
    "stutter_stop_frac": 0.22,
    "stutter_reaccel_s": (0.22, 0.34),
    "double_cut_s": (0.100, 0.150),
    "anti_pulse_s": (0.125, 0.175),
    "urgent_cooldown_s": 0.45,
    "feint_cooldown_s": (0.75, 1.15),
    # Geometria local (Wall-Lookahead)
    "wall_probe_u": 200.0,
    "wall_cache_s": 0.080,
    "wall_curve_u": 115.0,
    "wall_preempt_u": 90.0,
    "wall_min_opp_u": 85.0,
    "wall_flip_cooldown_s": 0.15,
    # Economia LG Vamp 100% cap 200 HP (lg_vamp_bobby: g_spawnItemHealth=0)
    "hp_cap_thresh": 194.0,
    "hp_opp_cap_margin": 188.0,
    "finish_delta": 75.0,
    "finish_opp_max": 95.0,
    "adv_delta": 35.0,
    "disadv_delta": -25.0,
}

# Multi-axis coherent archetypes mapped to STYLE_NAMES (zero averaging between styles).
# Optional friendly aliases map to the two primary anchors without changing STYLE_NAMES.
STYLE_ALIASES = {"bulletin": "wide", "raiz": "tight"}

DUEL_ARCHETYPES = {
    "wide": dict(  # P1 — Primary Anchor: bulletin (Homeostatic Precision Spacer)
        anchor="bulletin",
        d_floor=122.0,
        d_close_edge=175.0,
        d_target=215.0,
        d_far_edge=265.0,
        radial_mode="homeostatic",
        far_capable=True,
        short=(0.14, 0.28),
        long=(0.38, 0.76),
        tail_prob=0.40,
        trailing_cap=0.86,
        stutter_w=0.14,
        double_cut_w=0.26,
        far_jitter_w=0.24,
        pol_close="mirror",
        pol_mid_trail="anti",
        pol_mid_adv="anti",
        hold_bias=0.04,
        long_bias=0.06,
        short_bias=0.0,
        close_calm=0.04,
        urgent_cd=0.46,
        overhold_s=0.38,
        mix_w=0.28,
    ),
    "tight": dict(  # P2 — Primary Anchor: raiz (Compact Pressurer & Pure A<->D Cutter)
        anchor="raiz",
        d_floor=122.0,
        d_close_edge=165.0,
        d_target=185.0,
        d_far_edge=245.0,
        radial_mode="trailing_press",
        far_capable=False,
        short=(0.12, 0.24),
        long=(0.32, 0.64),
        tail_prob=0.34,
        trailing_cap=0.78,
        stutter_w=0.18,
        double_cut_w=0.24,
        far_jitter_w=0.08,
        pol_close="mirror",
        pol_mid_trail="hybrid",
        pol_mid_adv="mirror",
        hold_bias=-0.04,
        long_bias=0.0,
        short_bias=0.10,
        close_calm=0.0,
        urgent_cd=0.38,
        overhold_s=0.32,
        mix_w=0.28,
    ),
    "close": dict(  # P3 — Comparator: Go figure (Calm Close-Hold + Mid Stutter + Far Jitter)
        anchor="go_figure",
        d_floor=118.0,
        d_close_edge=155.0,
        d_target=172.0,
        d_far_edge=230.0,
        radial_mode="target_band",
        far_capable=True,
        short=(0.18, 0.34),
        long=(0.44, 0.84),
        tail_prob=0.42,
        trailing_cap=0.95,
        stutter_w=0.28,
        double_cut_w=0.20,
        far_jitter_w=0.38,
        pol_close="mirror",
        pol_mid_trail="anti",
        pol_mid_adv="mirror",
        hold_bias=0.10,
        long_bias=0.14,
        short_bias=-0.08,
        close_calm=0.24,
        urgent_cd=0.56,
        overhold_s=0.46,
        mix_w=0.14,
    ),
    "reactive": dict(  # P4 — Comparator: ya + xxet (High-Commitment Anti-Mirror)
        anchor="ya_xxet",
        d_floor=122.0,
        d_close_edge=170.0,
        d_target=205.0,
        d_far_edge=255.0,
        radial_mode="target_band",
        far_capable=False,
        short=(0.14, 0.26),
        long=(0.34, 0.66),
        tail_prob=0.34,
        trailing_cap=0.82,
        stutter_w=0.12,
        double_cut_w=0.20,
        far_jitter_w=0.12,
        pol_close="mirror",
        pol_mid_trail="anti",
        pol_mid_adv="anti",
        hold_bias=0.0,
        long_bias=0.02,
        short_bias=0.06,
        close_calm=0.0,
        urgent_cd=0.42,
        overhold_s=0.34,
        mix_w=0.14,
    ),
    "variable": dict(  # P5 — Comparator: qqqq (Active Mid-Far Spacer, long holds, 0% air <280u)
        anchor="qqqq",
        d_floor=130.0,
        d_close_edge=190.0,
        d_target=240.0,
        d_far_edge=275.0,
        radial_mode="target_band",
        far_capable=True,
        short=(0.22, 0.38),
        long=(0.50, 0.96),
        tail_prob=0.42,
        trailing_cap=1.00,
        stutter_w=0.08,
        double_cut_w=0.14,
        far_jitter_w=0.16,
        pol_close="mirror",
        pol_mid_trail="anti",
        pol_mid_adv="anti",
        hold_bias=0.16,
        long_bias=0.22,
        short_bias=-0.16,
        close_calm=0.12,
        urgent_cd=0.58,
        overhold_s=0.48,
        mix_w=0.10,
    ),
    "patient": dict(  # P6 — Methodical low-frequency contrast
        anchor="patient",
        d_floor=125.0,
        d_close_edge=175.0,
        d_target=215.0,
        d_far_edge=260.0,
        radial_mode="homeostatic",
        far_capable=True,
        short=(0.26, 0.46),
        long=(0.58, 1.08),
        tail_prob=0.45,
        trailing_cap=1.05,
        stutter_w=0.04,
        double_cut_w=0.08,
        far_jitter_w=0.04,
        pol_close="mirror",
        pol_mid_trail="anti",
        pol_mid_adv="neutral",
        hold_bias=0.28,
        long_bias=0.32,
        short_bias=-0.26,
        close_calm=0.18,
        urgent_cd=0.72,
        overhold_s=0.58,
        mix_w=0.06,
    ),
}


class DuelBeliefState:
    """Separates own proprioception (zero future enemy info) from delayed opponent
    evidence (strictly respecting PROFILES[level]['delay'] and never reading opp['health'])."""

    def __init__(self):
        self.v_max_est = V8_DUEL_PRIORS["vmax_init"]
        self.reset_life()

    def reset_life(self, init_hp=200.0):
        self.v_lat = 0.0
        self.v_rad = 0.0
        self.t_vel_reversed = -100.0
        self.vel_reversed = True
        self.post_rev_visual_seen = True
        self.displacement = 0.0
        self.peak_v_lat = 0.0
        self.consec_short_cuts = 0
        self.recent_durs = collections.deque(maxlen=4)
        self.dmg_rate_in = 0.0
        self.dmg_rate_out = 0.0
        self.post_dmg_rate_in = 0.0
        self.post_last_hit_t = -100.0
        self.dmg_window = collections.deque()
        self.recent_dmg_net = 0.0
        self.recent_dmg_net_total = 0.0
        self.recent_dmg_in = 0.0
        self.effective_contact = 0.0
        self.aim_lead_ema = None
        self.aim_lead_rate = 0.0
        self.self_hp_delayed = float(init_hp)
        self.est_opp_hp = float(init_hp)
        self.opp_hp_confidence = 1.0

    def on_reversal(self, now, prev_dur):
        P = V8_DUEL_PRIORS
        if prev_dur > 0.0:
            self.recent_durs.append(prev_dur)
        if prev_dur < P["commit_min_dur_s"] or self.displacement < P["commit_min_disp_u"]:
            self.consec_short_cuts += 1
        else:
            self.consec_short_cuts = 0
        self.vel_reversed = False
        self.post_rev_visual_seen = False
        self.t_vel_reversed = now + 10.0
        self.displacement = 0.0
        self.peak_v_lat = 0.0
        self.post_dmg_rate_in = 0.0
        self.post_last_hit_t = -100.0
        self.recent_dmg_in = 0.0
        self.recent_dmg_net = 0.0
        self.effective_contact = 0.0

    def update_proprioception(self, now, dt, me, mem, strafe, last_cmd):
        P = V8_DUEL_PRIORS
        spd = _normxy(me["vel"][0], me["vel"][1])
        # Auto-calibrate ground v_max gently only on flat ground without crouch/jump spikes
        if abs(me["vel"][2]) < 5.0 and not me.get("ducked") and (last_cmd[0] or last_cmd[1]):
            if 240.0 < spd < 440.0:
                alpha = 0.02 if spd > self.v_max_est else 0.004
                lo, hi = P["vmax_bounds"]
                self.v_max_est = _clamp(self.v_max_est + alpha * (spd - self.v_max_est), lo, hi)
        if not mem:
            return
        # Strictly use delayed snapshot LOS axis (zero undelayed enemy position read)
        _, b_del, o_del = mem
        ux, uy = _unitxy(o_del["pos"][0] - b_del["pos"][0], o_del["pos"][1] - b_del["pos"][1])
        rx, ry = uy, -ux
        self.v_lat = me["vel"][0] * rx + me["vel"][1] * ry
        self.v_rad = me["vel"][0] * ux + me["vel"][1] * uy
        aligned_v = self.v_lat * strafe
        if not self.vel_reversed and aligned_v >= P["vel_rev_frac"] * self.v_max_est:
            self.vel_reversed = True
            self.t_vel_reversed = now
        if aligned_v > 0.0:
            self.displacement += aligned_v * dt
            if aligned_v > self.peak_v_lat:
                self.peak_v_lat = aligned_v

    def update_lead_rate(self, dt, lead_rel, valid):
        if not valid:
            self.aim_lead_ema = None
            self.aim_lead_rate = 0.0
            return
        if self.aim_lead_ema is None:
            self.aim_lead_ema = lead_rel
            self.aim_lead_rate = 0.0
            return
        prev = self.aim_lead_ema
        alpha = 1.0 - math.exp(-dt / V8_DUEL_PRIORS["lead_ema_tau_s"])
        self.aim_lead_ema = prev + alpha * (lead_rel - prev)
        self.aim_lead_rate = (self.aim_lead_ema - prev) / max(dt, 0.01)

    def update_delayed_damage(self, now, dt, ev_ts, b_del, dd, own_delta, cue_contact):
        P = V8_DUEL_PRIORS
        self.self_hp_delayed = float(b_del.get("health", self.self_hp_delayed))
        decay = math.exp(-dt / P["dmg_tau_s"])
        self.dmg_rate_in = self.dmg_rate_in * decay + (dd / max(dt, 0.01)) * (1.0 - decay)
        self.dmg_rate_out = self.dmg_rate_out * decay + (own_delta / max(dt, 0.01)) * (1.0 - decay)
        is_post = ev_ts >= self.t_vel_reversed - 1e-6
        post_dd = dd if is_post else 0.0
        self.post_dmg_rate_in = self.post_dmg_rate_in * decay + (post_dd / max(dt, 0.01)) * (1.0 - decay)
        if post_dd > 0.0:
            self.post_last_hit_t = now
        if dd > 0.0 or own_delta > 0.0:
            self.dmg_window.append((now, ev_ts, own_delta, dd))
            # Legitimate 100% vampirism conservation (never reads opp['health'])
            self.est_opp_hp = _clamp(self.est_opp_hp - own_delta + dd, 0.0, 200.0)
            self.opp_hp_confidence = min(1.0, self.opp_hp_confidence + 0.05)
        else:
            self.opp_hp_confidence *= math.exp(-dt / 20.0)
        win = P["dmg_window_s"]
        in_win = P["dmg_in_window_s"]
        while self.dmg_window and now - self.dmg_window[0][0] > win:
            self.dmg_window.popleft()
        self.recent_dmg_net_total = sum(o - d for _, _, o, d in self.dmg_window)
        # Only hits that occurred AFTER physical velocity reversal count against the CURRENT strafe leg!
        t_cut = self.t_vel_reversed - 1e-6
        self.recent_dmg_net = sum(o - d for _, ts0, o, d in self.dmg_window if ts0 >= t_cut)
        self.recent_dmg_in = sum(d for t, ts0, _, d in self.dmg_window if now - t <= in_win and ts0 >= t_cut)
        dmg_contact_equiv = _clamp(self.post_dmg_rate_in / P["dmg_contact_scale"], 0.0, 1.0)
        self.effective_contact = max(cue_contact, dmg_contact_equiv)

    def decay_occluded(self, now, dt, cue_contact):
        P = V8_DUEL_PRIORS
        decay = math.exp(-dt / P["dmg_tau_s"])
        self.dmg_rate_in *= decay
        self.dmg_rate_out *= decay
        self.post_dmg_rate_in *= decay
        while self.dmg_window and now - self.dmg_window[0][0] > P["dmg_window_s"]:
            self.dmg_window.popleft()
        t_cut = self.t_vel_reversed - 1e-6
        self.recent_dmg_net_total = sum(o - d for _, _, o, d in self.dmg_window)
        self.recent_dmg_net = sum(o - d for _, ts0, o, d in self.dmg_window if ts0 >= t_cut)
        self.recent_dmg_in = sum(d for t, ts0, _, d in self.dmg_window if now - t <= P["dmg_in_window_s"] and ts0 >= t_cut)
        dmg_contact_equiv = _clamp(self.post_dmg_rate_in / P["dmg_contact_scale"], 0.0, 1.0)
        self.effective_contact = max(cue_contact, dmg_contact_equiv)

    def economy_regime(self, trade_balance):
        P = V8_DUEL_PRIORS
        est_delta = (self.self_hp_delayed - self.est_opp_hp) * self.opp_hp_confidence
        is_capped = self.self_hp_delayed >= P["hp_cap_thresh"]
        if est_delta > P["finish_delta"] and self.est_opp_hp < P["finish_opp_max"]:
            return "finish"
        # Cap asymmetry applies when WE are capped AND opponent has lifesteal room below cap
        # (prevents spurious capped_protect backpedaling on 200 vs 200 duel openings!).
        if is_capped and (self.est_opp_hp < P["hp_opp_cap_margin"] or trade_balance > 10.0):
            return "capped_protect"
        if est_delta > P["adv_delta"] or trade_balance > 30.0:
            return "advantage_compress"
        if est_delta < P["disadv_delta"] or self.recent_dmg_net_total <= P["somatic_break_net"] or trade_balance < -25.0:
            return "disadvantage_disrupt"
        return "neutral"


class LocalGeometrySensor:
    """Lightweight 200u Wall-Lookahead sensor in opponent-relative frame.
    Caches positive/negative lateral clearances independently so reversing `strafe`
    immediately swaps curr<->opp without stale wall readings or redundant BSP traces."""

    def __init__(self, arena):
        self.arena = arena
        self.probe_dist = V8_DUEL_PRIORS["wall_probe_u"]
        self.reset()

    def reset(self):
        self.next_t = -100.0
        self.last_pos = None
        self.last_u = None
        self.last_strafe = 0
        self._base = dict(pos=200.0, neg=200.0, fwd=200.0, back=200.0)
        self._diag = dict(diag_fwd=200.0, diag_back=200.0)

    def neutral(self):
        d = self.probe_dist
        return dict(curr=d, opp=d, fwd=d, back=d, diag_fwd=d, diag_back=d)

    def _clearance_along(self, pos, dxy):
        if not hasattr(self.arena, "world"):
            safe_fn = getattr(self.arena, "duel_safe", self.arena.safe)
            return self.probe_dist if safe_fn(pos, dxy, 100) else 0.0
        w = self.arena.world
        start = (pos[0], pos[1], pos[2] + 3.0)
        end = (pos[0] + dxy[0] * self.probe_dist, pos[1] + dxy[1] * self.probe_dist, pos[2] + 3.0)
        tr = w.trace(start, end, mins=(-15, -15, -23), maxs=(15, 15, 30))
        if tr["allsolid"] or tr["startsolid"]:
            return 0.0
        wall_d = float(tr["fraction"]) * self.probe_dist
        if wall_d < 75.0 and hasattr(self.arena, "_duel_walk_profile"):
            target = (pos[0] + dxy[0] * 80.0, pos[1] + dxy[1] * 80.0, pos[2])
            prof = self.arena._duel_walk_profile(pos, target)
            if prof and prof[3]:  # walkable ramp or <=18u step
                wall_d = max(wall_d, 100.0)
        safe_d = 0.0
        hazard = getattr(self.arena, "hazard", 0)
        for step in (55.0, 115.0, 175.0):
            dist = min(step, wall_d - 6.0)
            if dist <= safe_d + 5.0:
                break
            px, py = pos[0] + dxy[0] * dist, pos[1] + dxy[1] * dist
            g = w.trace((px, py, pos[2] + 18.0), (px, py, pos[2] - 78.0))
            if g["startsolid"] or g["fraction"] >= 0.99 or g["normal"][2] < 0.60:
                return safe_d
            if hazard:
                gz = float(g["endpos"][2])
                if int(w.contents_n([(px, py, gz + 5.0)])[0]) & hazard:
                    return safe_d
            safe_d = dist
        return min(wall_d, safe_d + 25.0) if safe_d > 0.0 else 0.0

    def query(self, now, pos, ux, uy, rx, ry, strafe):
        moved = self.last_pos is None or _normxy(pos[0] - self.last_pos[0], pos[1] - self.last_pos[1]) > 16.0
        turned = self.last_u is None or (ux * self.last_u[0] + uy * self.last_u[1]) < 0.966  # >15 deg
        if now >= self.next_t or moved or turned:
            self.next_t = now + V8_DUEL_PRIORS["wall_cache_s"]
            self.last_pos = (pos[0], pos[1], pos[2])
            self.last_u = (ux, uy)
            self._base = {
                "pos": self._clearance_along(pos, (rx, ry)),
                "neg": self._clearance_along(pos, (-rx, -ry)),
                "fwd": self._clearance_along(pos, (ux, uy)),
                "back": self._clearance_along(pos, (-ux, -uy)),
            }
            s_rx, s_ry = strafe * rx, strafe * ry
            self._diag = {
                "diag_fwd": self._clearance_along(pos, _unitxy(s_rx + ux, s_ry + uy)),
                "diag_back": self._clearance_along(pos, _unitxy(s_rx - ux, s_ry - uy)),
            }
            self.last_strafe = strafe
        elif strafe != self.last_strafe:
            # Strafe flipped inside cache window: curr<->opp swap instantly, re-probe only the 2 active diagonals!
            s_rx, s_ry = strafe * rx, strafe * ry
            self._diag = {
                "diag_fwd": self._clearance_along(pos, _unitxy(s_rx + ux, s_ry + uy)),
                "diag_back": self._clearance_along(pos, _unitxy(s_rx - ux, s_ry - uy)),
            }
            self.last_strafe = strafe
        return {
            "curr": self._base["pos"] if strafe >= 0 else self._base["neg"],
            "opp": self._base["neg"] if strafe >= 0 else self._base["pos"],
            "fwd": self._base["fwd"],
            "back": self._base["back"],
            "diag_fwd": self._diag["diag_fwd"],
            "diag_back": self._diag["diag_back"],
        }


class OpponentOnlineModel:
    """Session-persistent delayed online estimator of opponent style (zero hidden info)."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.opp_disp = 0.0
        self.opp_rev_times = collections.deque(maxlen=24)
        self.opp_rev_rate = 2.2
        self.opp_mean_disp = 95.0
        self.wiggle_score = 0.0
        self.mirror_trials = 0.0
        self.mirror_hits = 0.0
        self.pending_mirror_check = None
        self.push_ema = 0.0
        self.band_net = {b: [0.0, 0.0] for b in ("close", "mid", "far")}

    def on_bot_reversal(self, now, new_side, delay):
        self.pending_mirror_check = (now + delay + 0.15, now + delay + 0.38, new_side)

    def update(self, now, dt, dist, b_del, o_del, ov, oside, changed, dd, own_delta):
        # 1) Wiggle detector using real sliding window rate (fixes 1/dt bug) + displacement
        self.opp_disp += abs(ov) * dt
        while self.opp_rev_times and now - self.opp_rev_times[0] > 4.0:
            self.opp_rev_times.popleft()
        if changed:
            self.opp_mean_disp = 0.80 * self.opp_mean_disp + 0.20 * self.opp_disp
            self.opp_disp = 0.0
            self.opp_rev_times.append(now)
        elif self.opp_disp > 140.0:
            # Long sustained hold quickly lowers wiggle belief
            self.opp_mean_disp = 0.98 * self.opp_mean_disp + 0.02 * self.opp_disp
        if len(self.opp_rev_times) >= 2:
            span = max(1.0, now - self.opp_rev_times[0])
            self.opp_rev_rate = len(self.opp_rev_times) / span
        else:
            self.opp_rev_rate *= math.exp(-dt / 4.0)
        rate_f = _clamp((self.opp_rev_rate - 2.6) / 1.8, 0.0, 1.0)
        disp_f = _clamp((65.0 - self.opp_mean_disp) / 35.0, 0.0, 1.0)
        self.wiggle_score = 0.96 * self.wiggle_score + 0.04 * (rate_f * disp_f)

        # 2) Mirror-follow detector (dyadic agency with human lag)
        if self.pending_mirror_check is not None:
            t0, t1, target_side = self.pending_mirror_check
            if now >= t0 and oside != 0:
                self.mirror_trials = min(15.0, self.mirror_trials * 0.94 + 1.0)
                self.mirror_hits = self.mirror_hits * 0.94 + (1.0 if oside == target_side else 0.0)
                self.pending_mirror_check = None
            elif now > t1:
                self.pending_mirror_check = None

        # 3) Radial push/kite tendency of opponent
        ux, uy = _unitxy(b_del["pos"][0] - o_del["pos"][0], b_del["pos"][1] - o_del["pos"][1])
        opp_rad = (o_del["vel"][0] * ux + o_del["vel"][1] * uy) / 320.0
        dec = math.exp(-dt / 4.0)
        self.push_ema = self.push_ema * dec + opp_rad * (1.0 - dec)

        # 4) Net damage threat by range band (only under active combat)
        if (o_del["buttons"] & 1) or own_delta > 0.0 or dd > 0.0:
            band = "close" if dist < 180.0 else "mid" if dist < 265.0 else "far"
            s = self.band_net[band]
            bdec = math.exp(-dt / 35.0)
            s[0] = s[0] * bdec + dt
            s[1] = s[1] * bdec + (dd - own_delta)

    @property
    def mirror_follow_prob(self):
        return (self.mirror_hits + 1.0) / (self.mirror_trials + 2.0)

    def range_shift_u(self):
        def threat(band):
            t, net = self.band_net[band]
            return (net / max(t, 1.0)) if t >= 3.5 else 0.0

        t_close, t_far = threat("close"), threat("far")
        shift = 0.0
        if t_close > 12.0:
            shift += 25.0
        if t_far > 12.0:
            shift -= 30.0
        if self.push_ema > 0.35:
            shift += 10.0
        return _clamp(shift, -35.0, 35.0)

    def summary(self):
        return dict(
            wiggle_score=round(self.wiggle_score, 3),
            opp_rev_rate=round(self.opp_rev_rate, 2),
            mirror_follow_prob=round(self.mirror_follow_prob, 3),
            push_ema=round(self.push_ema, 3),
            range_shift_u=round(self.range_shift_u(), 1),
        )


def sample_entropic_dur(rng, lo, hi, tail_prob, recent_durs, scale=1.0, min_dur=0.075):
    """Long-tail bimodal/log-uniform duration sampler (p90/p10 >= 3x) with anti-metronome rejection."""
    base_lo = max(min_dur, lo * scale)
    base_hi = max(base_lo + 0.05, hi * scale)
    recent_mean = (sum(list(recent_durs)[-2:]) / 2.0) if len(recent_durs) >= 2 else None
    best = base_lo
    for _ in range(4):
        if rng.random() < tail_prob:
            u = rng.random()
            val = base_lo * ((base_hi * 1.45) / max(base_lo, 0.05)) ** u
        else:
            val = rng.uniform(base_lo, base_hi)
        best = val
        if recent_mean is None or abs(val - recent_mean) > 0.22 * recent_mean:
            break
    return quant25(best, lo=min_dur)


def desired_polarity(arch, band, economy, lag, opp_model):
    """Returns 'mirror', 'anti', or 'neutral' conditioned on range physics & vamp economy."""
    if band == "far":
        return "neutral"
    if band == "close":
        return arch["pol_close"]  # mirror baseline; anti only via bounded ANTI_PULSE
    # band == "mid" (180-265u)
    if economy in ("disadvantage_disrupt", "capped_protect"):
        return "anti"
    if economy == "advantage_compress":
        return "mirror" if arch["pol_mid_adv"] != "anti" else "neutral"
    if lag:
        if arch["pol_mid_trail"] == "hybrid":
            return "anti" if opp_model.mirror_follow_prob > 0.58 else "mirror"
        return arch["pol_mid_trail"]
    return arch["pol_mid_adv"]


def duel_discrete_radial(
    arch,
    dist,
    economy,
    intent,
    stutter_phase,
    strafe,
    belief,
    clear,
    lag,
    effective_contact,
    opp_model,
    now,
    last_reversal,
):
    """Explicit discrete radial command in {-1, 0, +1} (immune to 8-way quantization collapse).
    Enforces hard anti-collision floor (<d_floor) and pure A<->D zero-crossing decoupling."""
    P = V8_DUEL_PRIORS
    # 1) Stutter brake: pure lateral brake speed!
    if intent == "stutter" and stutter_phase == "brake":
        return 0
    # 1B) Narrow angled corridor / catwalk following: when pure lateral is blocked (<75u)
    #     but an aligned diagonal along the walkway is open (>=95u), follow the walkway
    #     voluntarily in `combat` instead of slamming pure A/D into the wall/ledge.
    if clear["curr"] < 75.0:
        can_fwd = clear["diag_fwd"] >= 95.0 and clear["diag_fwd"] > clear["curr"] + 30.0
        can_back = clear["diag_back"] >= 95.0 and clear["diag_back"] > clear["curr"] + 30.0
        if can_fwd and can_back:
            if dist < arch["d_floor"] + 15.0 and economy != "finish":
                return -1
            if dist > arch["d_target"] + 20.0 or economy == "finish":
                return +1
            return +1 if clear["diag_fwd"] >= clear["diag_back"] else -1
        if can_fwd and (dist >= 105.0 or not can_back):
            return +1
        if can_back:
            return -1
    if intent in ("anti_pulse", "feint", "burst"):
        # Only override with floor retreat on extreme collision distance
        d_floor = arch["d_floor"] + (10.0 if opp_model.push_ema > 0.35 else 0.0)
        if dist < d_floor and economy != "finish" and clear["back"] >= 65.0:
            return -1
        return 0

    # 2) Rigid anti-collision floor (<d_floor ~118-130u), immune to SPACING!
    # Allow extreme collision (<115u) to override zero-crossing; between 115..d_floor
    # respect pure A<->D first so lateral escape velocity isn't halved.
    d_floor = arch["d_floor"] + (10.0 if opp_model.push_ema > 0.35 else 0.0)
    if dist < min(d_floor, 115.0) and economy != "finish" and clear["back"] >= 65.0:
        return -1

    # 3) Pure A<->D decoupling during zero-crossing through 0.78*v_max (reaches 250-295 u/s cleanly!)
    in_zero_crossing = (now - last_reversal < P["decouple_max_s"]) and (
        belief.v_lat * strafe < P["decouple_frac"] * belief.v_max_est
    )
    if in_zero_crossing:
        return 0

    if dist < d_floor and economy != "finish" and clear["back"] >= 65.0:
        return -1

    # 4) Preventive diagonal wall curve during trailing hold (avoid forced cut back into beam)
    if lag and clear["curr"] < P["wall_curve_u"]:
        can_fwd = clear["diag_fwd"] > clear["curr"] + 35.0 and dist > d_floor + 20.0
        can_back = clear["diag_back"] > clear["curr"] + 35.0
        if can_back and (not can_fwd or economy in ("capped_protect", "disadvantage_disrupt")):
            return -1
        if can_fwd:
            return +1

    # 5) Far range (>=270u): close distance unless favorable/finish & far_capable
    d_target = _clamp(arch["d_target"] + opp_model.range_shift_u(), d_floor + 20.0, 265.0)
    if dist >= 270.0:
        if economy in ("finish", "capped_protect") and arch["far_capable"] and opp_model.range_shift_u() >= 0.0:
            return 0
        return +1 if clear["fwd"] >= 70.0 else 0

    # 6) 200 HP cap asymmetry protection: prefer safe mid spacing, never linear backpedal under heavy lock
    if economy == "capped_protect" and dist < 225.0 and clear["back"] >= 75.0:
        return -1 if (lag or effective_contact < 0.55) else 0

    # 7) Finish override: controlled compression allowed down to ~105u
    if economy == "finish" and dist > 115.0 and (lag or effective_contact < 0.45) and clear["fwd"] >= 70.0:
        return +1

    # 8) Archetype-specific radial policy (only on consolidated holds!)
    mode = arch["radial_mode"]
    if mode == "homeostatic":  # bulletin / patient
        if dist < arch["d_close_edge"] and clear["back"] >= 70.0 and effective_contact < 0.62:
            return -1
        if dist > arch["d_far_edge"] and clear["fwd"] >= 70.0:
            return +1
        return 0
    if mode == "trailing_press":  # raiz
        if lag and dist > d_floor + 15.0 and economy not in ("capped_protect", "advantage_compress"):
            return +1 if clear["fwd"] >= 70.0 else 0
        if economy == "advantage_compress" and dist < 195.0 and clear["back"] >= 70.0 and effective_contact < 0.55:
            return -1
        if dist > arch["d_far_edge"] and clear["fwd"] >= 70.0:
            return +1
        return 0

    # target_band (Go figure / ya_xxet / qqqq)
    if dist > d_target + 35.0 and clear["fwd"] >= 70.0:
        return +1
    if dist < d_target - 30.0 and clear["back"] >= 70.0 and effective_contact < 0.58:
        return -1
    return 0


def intent_duel_v8(bot, now, dist, contact, aimerr, seen, dt, clear):
    """Full V8 Duel tactical policy with native 25ms primitive transitions,
    somatic+visual threat fusion, anti-wiggle commitment, polarity awareness,
    long-tail entropy, and Wall-Lookahead preemption."""
    P = V8_DUEL_PRIORS
    r = bot.move_rng
    prof = bot.profile()
    arch = DUEL_ARCHETYPES[bot.style]
    b = bot.belief
    if bot.direction_since is None:
        bot.direction_since = now
    age = now - bot.direction_since
    band = "close" if dist < 180.0 else "mid" if dist < 265.0 else "far"
    economy = b.economy_regime(bot.trade_balance)
    bot.duel_band = band
    bot.duel_economy = economy

    # ---- 0) Stratified action_memory update: (band, ctx, act), fused with somatic damage ----
    if bot.response is not None:
        r_band, r_ctx, r_act, start, pre, n, post = bot.response
        if 0.192 <= now - start <= 0.56 and seen:
            bot.response = (r_band, r_ctx, r_act, start, pre, n + dt, post + dt * b.effective_contact)
        elif now - start > 0.56:
            if n >= 0.17:
                e = bot.action_memory[(r_band, r_ctx, r_act)]
                e[0] = min(12.0, e[0] * 0.88 + 1.0)
                e[1] = _clamp(e[1] * 0.88 + _clamp(pre - post / n, -0.6, 0.6), -4.0, 4.0)
            bot.response = None

    # Out-of-exchange style rotation (never mid-fight; weighted toward primary anchors in mix)
    if bot.style_until <= 0.0:
        bot.style_until = now + r.uniform(30.0, 50.0)
    if (
        bot.style_choice == "mix"
        and now >= bot.style_until
        and not bot.burst_left
        and bot.stutter_phase is None
        and not seen
        and bot.pursuing
        and now - bot.last_visible > 0.38
    ):
        bot.style = bot._pick_style()
        bot.spacing = bot._pick_spacing()
        bot.style_until = now + r.uniform(30.0, 50.0)
        arch = DUEL_ARCHETYPES[bot.style]

    if bot.pursuing:
        if bot.burst_left:
            bot.burst_cooldown = now + 0.5
        bot.burst_left = 0
        bot.stutter_phase = None
        bot.response = None
        bot.intent = "hold"
        bot.intent_until = now + 0.10
        bot.commit = now + 0.10
        return

    # Delayed post-action perceptual signals (anti-stale + antilag-hardened)
    post_settled = (
        bot.last_cue >= max(bot.duel_feedback_epoch, bot.last_reversal, b.t_vel_reversed) - 1e-6
        and bot.duel_lead_side == bot.strafe
    )
    cue = bot._duel_lead()
    no_recent_hit = b.post_dmg_rate_in < P["trailing_max_dps"] and (now - b.post_last_hit_t > P["trailing_hit_quiet_s"])
    lag = (
        cue is not None
        and bot.duel_trailing_s >= P["trailing_confirm_s"]
        and cue < -0.42
        and no_recent_hit
    )
    ahead = (
        cue is not None
        and post_settled
        and cue > 0.42
        and b.effective_contact < 0.55
        and b.aim_lead_rate >= -0.25
    )
    bot.duel_lag_active = bool(lag)
    pressure = max(b.effective_contact, bot.threat * 0.85)
    if not post_settled:
        pressure = min(pressure, 0.54)
    urgent_ready = (now >= bot.urgent_cooldown) and (post_settled or age >= prof["delay"] + 0.12)
    urgent = (
        urgent_ready
        and not lag
        and (
            (bot.lock_s >= 0.18 and b.effective_contact >= 0.48)
            or b.recent_dmg_in >= P["somatic_urgent_in"]
            or b.recent_dmg_net <= P["somatic_break_net"]
        )
        and age >= 0.20
    )

    # =========================================================================
    # PHASE 1 — NATIVE 25ms PRIMITIVE TRANSITIONS (ZERO 75ms POLLING JITTER)
    # =========================================================================

    # 1A) STUTTER_FEINT (2-phase active brake 50-75ms -> same-direction re-acceleration)
    if bot.intent == "stutter":
        if bot.stutter_phase == "brake":
            stopped = (b.v_lat * bot.strafe) <= P["stutter_stop_frac"] * b.v_max_est
            if stopped or now >= bot.stutter_brake_until or not seen or dist < P["stutter_dist"][0]:
                bot.stutter_phase = "reaccel"
                re_dur = r.uniform(*P["stutter_reaccel_s"])
                bot.intent_until = now + re_dur
                bot.commit = now + min(0.16, re_dur)
                bot.feint_cooldown = now + r.uniform(*P["feint_cooldown_s"])
                bot.duel_feedback_epoch = now
                bot.duel_trailing_s = 0.0
            return
        if now >= bot.intent_until or (urgent and b.recent_dmg_in >= P["somatic_urgent_in"]):
            bot.stutter_phase = None
        else:
            return

    # 1B) OVERSHOOT_DOUBLE_CUT (intent="feint": clean return + committed escape, preserves action_memory!)
    if bot.intent == "feint" and now >= bot.intent_until:
        if not urgent:
            bot._commit_reversal(now, age, -bot.strafe, prof["delay"])
            esc = r.uniform(*P["commit_escape_dur"])
            bot.intent = "hold"
            bot.intent_started = now
            bot.intent_until = now + esc
            bot.commit = now + min(0.18, esc)
            # Preserve self.response when evaluating this feint!
            if bot.response is not None and bot.response[2] != "feint":
                bot.response = None
            return

    # 1C) ANTI_PULSE in close (bounded 125-175ms anti-mirror break -> return to mirror if pressured)
    if bot.intent == "anti_pulse":
        if now < bot.intent_until:
            return
        if (
            band == "close"
            and not lag
            and bot.last_opp_side
            and bot.strafe != bot.last_opp_side
            and b.effective_contact >= 0.40
            and clear["opp"] >= 65.0
        ):
            bot._commit_reversal(now, age, bot.last_opp_side, prof["delay"])
            esc = r.uniform(*P["commit_escape_dur"])
            bot.intent = "hold"
            bot.intent_started = now
            bot.intent_until = now + esc
            bot.commit = now + 0.18
            return

    # 1D) FAR_ENTROPY_JITTER / bounded mid burst (PROHIBITED in close; V7 Release preserved)
    if bot.burst_left:
        if not seen or band == "close" or dist > 480.0:
            bot.burst_left = 0
            bot.burst_cooldown = now + 0.5
        elif bot.burst_flip_count >= 2 and lag:
            bot.burst_left = 0
            bot.intent = "hold"
            bot.intent_started = now
            bot.intent_until = now + r.uniform(*P["commit_escape_dur"])
            bot.commit = now + 0.18
            bot.burst_cooldown = now + 0.5
            return
        elif (
            bot.burst_flip_count >= 2
            and now >= bot.burst_started + prof["delay"] + 0.10
            and bot.last_cue >= bot.burst_started
            and bot.duel_lead_valid
            and bot.miss_s >= 0.22
            and b.effective_contact < 0.30
            and b.recent_dmg_in < 6.0
            and bot.threat < 0.55
        ):
            bot.burst_left = 0
            bot.intent = "hold"
            bot.intent_started = now
            bot.intent_until = now + r.uniform(*P["commit_escape_dur"])
            bot.commit = now + 0.18
            bot.burst_cooldown = now + 0.5
            return
        elif now >= bot.burst_due:
            if clear["opp"] < 65.0:
                bot.burst_left = 0
                bot.burst_cooldown = now + 0.5
            else:
                bot._commit_reversal(now, age, -bot.strafe, prof["delay"])
                bot.burst_left -= 1
                bot.burst_flip_count += 1
                lo, hi = (0.125, 0.185) if band == "mid" else (0.100, 0.225)
                hold = quant25(r.uniform(lo, hi) * (1.0 + 0.05 * (5 - bot.level)), lo=0.100)
                bot.burst_due = now + hold
                bot.intent_until = bot.burst_due
                bot.commit = bot.burst_due
                if not bot.burst_left:
                    bot.burst_cooldown = now + r.uniform(0.55, 0.95)
                return
        else:
            return

    # 1E) Proactive Wall-Lookahead cut (before hitting <70u safety_redirect!)
    wall_ahead_open_opp = clear["curr"] < P["wall_preempt_u"] and clear["opp"] >= P["wall_min_opp_u"]
    corridor_dead_end = max(clear["curr"], clear["diag_fwd"], clear["diag_back"]) < 85.0 and (
        clear["opp"] >= 50.0 or max(clear["fwd"], clear["back"]) >= 100.0
    )
    if seen and dist < 650.0 and (wall_ahead_open_opp or corridor_dead_end):
        can_curve = (
            lag
            and max(clear["diag_fwd"], clear["diag_back"]) >= 100.0
            and max(clear["diag_fwd"], clear["diag_back"]) > clear["curr"] + 35.0
        )
        min_wall_age = 0.20 if (corridor_dead_end and not wall_ahead_open_opp) else 0.12
        min_wall_cd = 0.25 if (corridor_dead_end and not wall_ahead_open_opp) else P["wall_flip_cooldown_s"]
        if (corridor_dead_end or not can_curve) and age >= min_wall_age and (now - bot.last_wall_flip >= min_wall_cd):
            bot._commit_reversal(now, age, -bot.strafe, prof["delay"])
            bot.last_wall_flip = now
            # Under low pressure with open space behind, stride across the open arena (long) instead of bouncing back toward the wall!
            if pressure < 0.35 and clear["opp"] >= 130.0:
                dur = sample_entropic_dur(r, *arch["long"], arch["tail_prob"], b.recent_durs, min_dur=0.275)
                bot.intent = "long"
            else:
                dur = sample_entropic_dur(r, *arch["short"], arch["tail_prob"], b.recent_durs, min_dur=0.175)
                bot.intent = "short"
            bot.intent_started = now
            bot.intent_until = now + dur
            bot.commit = now + min(0.18, dur)
            return

    # =========================================================================
    # PHASE 2 — CONTEXTUAL UTILITY (POLARITY + ECONOMY + ANTI-WIGGLE + ENTROPY)
    # =========================================================================
    if not seen or dist >= 650.0:
        return
    minhold = 0.125 + 0.018 * (5 - bot.level)
    overhold_s = arch.get("overhold_s", P["overhold_lock_s"])
    urgent_cd = arch.get("urgent_cd", P["urgent_cooldown_s"])
    somatic_thresh = P["somatic_urgent_in"] + (6.0 if bot.style == "patient" else 0.0)
    overhold_break = (
        post_settled
        and not lag
        and now >= bot.urgent_cooldown
        and (
            (bot.lock_s >= overhold_s and b.effective_contact >= 0.48)
            or b.recent_dmg_in >= somatic_thresh
        )
        and age >= 0.24
    )
    # Check commit/minhold BEFORE advancing next_decision!
    if now < bot.commit or age < minhold:
        return
    if now < bot.next_decision and not (urgent or overhold_break):
        return
    bot.next_decision = now + 0.050

    # Anti-stale gate: wait for physically post-reversal observation
    if not post_settled and age < prof["delay"] + 0.125:
        return

    # Trailing-building guard: if trailing just started on tick 1 (0.025s), wait 1 tick for confirmation
    trailing_building = (
        post_settled
        and cue is not None
        and cue < -0.42
        and no_recent_hit
        and bot.duel_trailing_s >= 0.02
    )
    # Clean sustained opponent miss while firing (e.g. lagging/center aimer whiffing cleanly)
    clean_miss = (
        post_settled
        and bot.duel_lead_valid
        and bot.miss_s >= 0.22
        and b.effective_contact < 0.18
        and no_recent_hit
    )
    # Ride the Miss: extend hold under genuine trailing or clean sustained miss (no recent hits, clear wall, above floor)
    if (
        (lag or trailing_building or clean_miss)
        and b.effective_contact < 0.35
        and age < arch["trailing_cap"]
        and not urgent
        and dist > arch["d_floor"]
        and clear["curr"] >= P["wall_preempt_u"]
    ):
        bot.intent_until = max(bot.intent_until, now + 0.10)
        return

    ctx = bot.pattern
    ev = bot.pattern_evidence.get(ctx, [0.0, 0.0])
    confirmed = (
        post_settled
        and ctx in ("mirror", "opposite", "adad", "alternate")
        and bot.pattern_s >= 0.38
        and bot.contact_s >= 0.55 * bot.pattern_s
        and ev[0] >= 0.35
        and now >= bot.urgent_cooldown
    )
    des_pol = desired_polarity(arch, band, economy, lag, bot.opp_model)
    in_mirror = bool(bot.last_opp_side and bot.strafe == bot.last_opp_side)
    in_opposite = bool(bot.last_opp_side and bot.strafe != bot.last_opp_side)
    # Allow mid anti-mirror archetypes to break unwanted mirror early ONLY when opponent is actually threatening
    pol_break = (
        band == "mid"
        and des_pol == "anti"
        and in_mirror
        and post_settled
        and not lag
        and not clean_miss
        and (b.effective_contact >= 0.32 or b.recent_dmg_in >= 6.0)
        and bot.pattern_s >= 0.26
        and age >= 0.24
        and b.consec_short_cuts == 0
        and bot.style in ("wide", "reactive", "variable")
    )
    if now < bot.intent_until and not (confirmed or urgent or overhold_break or pol_break or (ahead and age >= 0.26)):
        return

    # Anti-wiggle commitment floor (allows crisp single short cuts, blocks consec2+ chains)
    must_commit = band in ("close", "mid") and (
        b.consec_short_cuts >= 1 or (age < 0.22 and b.displacement < P["commit_min_disp_u"])
    )
    own_lock = aimerr < _clamp(math.degrees(math.atan2(18.0, max(60.0, dist))) + 1.5, 2.0, 9.0)
    c = _clamp(prof["entropy"] + bot.level_bias, 0.15, 0.85)
    ready = _clamp((age - 0.18) / 0.45, 0.0, 1.0)
    calm_close = arch.get("close_calm", 0.0) if band == "close" else 0.0
    low_press = float(pressure < 0.22 and bot.miss_s >= 0.20 and no_recent_hit)

    scores = {
        "hold": 0.56 + arch.get("hold_bias", 0.0) + calm_close + 0.42 * float(lag) + 0.26 * low_press + 0.20 * float(own_lock) - 0.62 * pressure - 0.34 * _clamp((age - 0.68) / 0.65, 0.0, 1.0),
        "long": 0.44 + arch.get("long_bias", 0.0) + calm_close * 0.8 + 0.18 * low_press + 0.22 * (1.0 - c) + 0.12 * float(lag) - 0.12 * pressure + 0.26 * float(must_commit),
        "short": 0.24 + arch.get("short_bias", 0.0) - calm_close * 0.7 - 0.18 * low_press + 0.24 * c + 0.20 * ready + 0.22 * pressure - 0.28 * float(lag),
        "break": 0.10 + 0.72 * pressure + 0.20 * float(confirmed or overhold_break) - (0.20 if bot.style == "patient" and not urgent else 0.0),
        "anti_pulse": 0.08 + 0.64 * pressure + 0.28 * float(b.recent_dmg_net <= P["somatic_break_net"]),
        "stutter": 0.06 + arch["stutter_w"] + 0.28 * pressure + 0.24 * float(bot.opp_model.mirror_follow_prob > 0.56) + 0.24 * float(ahead),
        "feint": 0.04 + arch["double_cut_w"] + 0.44 * float(ahead) + 0.16 * pressure,
        "burst": 0.02 + arch["far_jitter_w"] + 0.18 * pressure - 0.45 * float(lag),
        "sync": 0.06 + 0.38 * float(in_opposite and des_pol == "mirror"),
    }

    # --- Polarity shaping (shapes action probabilities without turning cuts into no-ops!) ---
    if des_pol == "mirror":
        if in_mirror and pressure < 0.55:
            scores["hold"] += 0.24
        elif in_opposite:
            scores["sync"] += 0.34
    elif des_pol == "anti":
        if in_opposite and pressure < 0.58:
            scores["hold"] += 0.26
            scores["short"] -= 0.14
        elif in_mirror and (pressure >= 0.30 or economy in ("disadvantage_disrupt", "capped_protect")):
            scores["hold"] -= 0.28
            scores["short"] += 0.30
            scores["long"] += 0.24

    # --- Physical & range guardrails ---
    if not (urgent or confirmed or overhold_break):
        scores["break"] = -2.0

    if band == "close":
        scores["burst"] = -2.0       # PROHIBITED micro-burst in close
        scores["stutter"] = -2.0     # PROHIBITED stutter in close (Go figure 34% self-hit)
        if not (in_mirror and (pressure >= 0.45 or b.recent_dmg_net <= P["somatic_break_net"])):
            scores["anti_pulse"] = -2.0
        if in_opposite and pressure >= 0.35:
            scores["sync"] += 0.36   # UNLOCKED sync under pressure in close opposite!
        if in_mirror and (confirmed or urgent):
            scores["break"] -= 0.42  # Prefer bounded anti_pulse over 270-540ms close anti break
    elif band == "mid":
        scores["anti_pulse"] = -2.0
        # Gate stutter on live tracking / overshoot / mirror-follow (never brake when opp is already trailing!)
        can_stutter = (
            not lag
            and P["stutter_dist"][0] <= dist <= P["stutter_dist"][1]
            and b.v_lat * bot.strafe >= P["stutter_min_v_frac"] * b.v_max_est
            and clear["curr"] >= 110.0
            and now >= bot.feint_cooldown
            and not (b.recent_dmg_in >= P["somatic_urgent_in"])
            and (b.effective_contact >= 0.42 or ahead or bot.opp_model.mirror_follow_prob > 0.60)
        )
        if not can_stutter:
            scores["stutter"] = -2.0
        if pressure < 0.55 or now < bot.burst_cooldown or must_commit:
            scores["burst"] = -2.0
    else:  # far (>=265u)
        scores["anti_pulse"] = -2.0
        scores["stutter"] = -2.0
        far_losing = bot.opp_model.band_net["far"][0] >= 3.5 and bot.opp_model.band_net["far"][1] > 10.0
        if far_losing or not arch["far_capable"] or now < bot.burst_cooldown:
            scores["burst"] = -2.0
        elif not (urgent or confirmed):
            scores["burst"] -= 0.30 * _clamp((0.55 - pressure) / 0.55, 0.0, 1.0)

    # Anti-wiggle floor + online opponent adaptation
    if must_commit:
        scores["burst"] = -2.0
        scores["feint"] = -2.0
        scores["anti_pulse"] = -2.0
        scores["short"] -= 0.30
        scores["hold"] += 0.16
        scores["long"] += 0.24
    if now < bot.feint_cooldown or age < 0.22 or clear["opp"] < 75.0:
        scores["feint"] = -2.0
    if not bot.last_opp_side or in_mirror:
        scores["sync"] = -2.0  # sync only makes sense when actually transitioning into mirror
    if bot.opp_model.wiggle_score > 0.55:
        # Calm Mode-A counter against micro-wigglers (harry vs raiz Ex.1/5, cabbit!)
        scores["hold"] += 0.24
        scores["long"] += 0.18
        scores["burst"] = -2.0
        scores["feint"] -= 0.22
    if ctx == "adad" and confirmed:
        scores["hold"] += 0.32
        scores["long"] += 0.22
        scores["short"] -= 0.18
        scores["burst"] = -2.0
        if not urgent:
            scores["break"] = -2.0
    if age >= 1.35 or overhold_break:
        scores["hold"] = -2.0

    # Wall safety: never choose a reversal if opposite side is blocked while current is open
    if clear["opp"] < 60.0 and clear["curr"] >= 85.0:
        for rev_act in ("short", "long", "break", "anti_pulse", "feint", "burst", "sync"):
            scores[rev_act] = -2.0

    # Stratified contextual action_memory + mild repetition penalty
    for act in scores:
        if scores[act] <= -1.5:
            continue
        m = bot.action_memory.get((band, ctx, act), [0.0, 0.0])
        scores[act] += _clamp(m[1] / (m[0] + 2.0), -0.20, 0.20) - 0.08 * sum(x == act for x in bot.recent)

    mx = max(scores.values())
    temp = 0.13 + 0.045 * (1.0 - c)
    choices = [(act, math.exp((s - mx) / temp)) for act, s in scores.items() if s > 0.0]
    act = _weighted(r, choices) if choices else ("hold" if clear["opp"] < 60.0 else "long")

    # ---- Execute selected action ----
    dur_scale = 0.88 if (pressure > 0.55 and bot.style != "patient") else 1.15 if (lag or low_press) else 1.0
    min_cut_dur = 0.225 if must_commit else (0.100 if pressure >= 0.45 else 0.125)
    if bot.response is not None and act != bot.intent:
        bot.response = None
    bot.intent = act
    bot.intent_started = now
    bot.recent.append(act)

    if act == "hold":
        dur = r.uniform(0.20, 0.38)
    elif act == "stutter":
        bot.stutter_phase = "brake"
        brk = P["stutter_ahead_brake_s"] if ahead else P["stutter_brake_s"]
        bot.stutter_brake_until = now + quant25(r.uniform(*brk), lo=0.050)
        dur = 0.35  # overwritten upon entering reaccel
    elif act == "anti_pulse":
        target = -bot.last_opp_side if bot.last_opp_side else -bot.strafe
        bot._commit_reversal(now, age, target, prof["delay"])
        dur = quant25(r.uniform(*P["anti_pulse_s"]), lo=0.125)
    elif act == "feint":
        bot._commit_reversal(now, age, -bot.strafe, prof["delay"])
        dur = quant25(r.uniform(*P["double_cut_s"]), lo=0.100)
        bot.feint_cooldown = now + r.uniform(*P["feint_cooldown_s"])
    elif act == "burst":
        bot._commit_reversal(now, age, -bot.strafe, prof["delay"])
        bot.burst_left = 1 if band == "mid" else r.randint(1, 3)
        bot.burst_flip_count = 1
        bot.burst_started = now
        lo, hi = (0.125, 0.175) if band == "mid" else (0.100, 0.225)
        dur = quant25(r.uniform(lo, hi) * (1.0 + 0.05 * (5 - bot.level)), lo=0.100)
        bot.burst_due = now + dur
    elif act == "sync":
        target = bot.last_opp_side or bot.strafe
        if target != bot.strafe:
            bot._commit_reversal(now, age, target, prof["delay"])
        dur = sample_entropic_dur(r, *arch["short"], arch["tail_prob"], b.recent_durs, dur_scale, min_dur=max(0.175, min_cut_dur))
    elif act == "break":
        bot._commit_reversal(now, age, -bot.strafe, prof["delay"])
        dur = sample_entropic_dur(r, *arch["short"], arch["tail_prob"], b.recent_durs, 0.95, min_dur=max(0.175, min_cut_dur))
    elif act == "short":
        bot._commit_reversal(now, age, -bot.strafe, prof["delay"])
        dur = sample_entropic_dur(r, *arch["short"], arch["tail_prob"], b.recent_durs, dur_scale, min_dur=min_cut_dur)
    else:  # "long"
        bot._commit_reversal(now, age, -bot.strafe, prof["delay"])
        dur = sample_entropic_dur(r, *arch["long"], arch["tail_prob"], b.recent_durs, dur_scale, min_dur=max(0.225, min_cut_dur))

    bot.intent_until = now + dur
    bot.commit = bot.intent_until if act in ("feint", "anti_pulse") else now + min(dur, minhold)
    if (confirmed or urgent or overhold_break) and act in ("break", "anti_pulse", "short", "feint", "stutter", "burst", "sync"):
        bot.urgent_cooldown = now + urgent_cd
        bot.metrics.responses += 1
        bot.response = (band, ctx, act, now, b.effective_contact, 0.0, 0.0)
        bot.threat *= 0.25
    # Crouch only outside close (>=190u) and delayed past zero-crossing (+110ms)
    if act == "break" and dist >= 190.0 and bot.level >= 3 and now - bot.last_crouch > 4.0 and r.random() < 0.08:
        bot.crouch_delay_until = now + 0.11
        bot.crouch_until = now + 0.11 + r.uniform(0.11, 0.16)
        bot.last_crouch = now
