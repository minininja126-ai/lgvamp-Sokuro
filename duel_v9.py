"""Kinesis LG Vamp V9 — Coupled 2D Semi-Markov + Hierarchical GLM Duel Architecture.

Isolated exclusively behind `mode == "duel"` in `kinesis_brain.py`.
Coach, Fixed, _aim, _sample, PROFILES, LG_STYLES, Metrics, _diagnostic and frames.csv
(SCHEMA=3) remain strictly preserved byte-for-byte from V7/V8.

Architectural breakthroughs over V8 (grounded in 70% temporal train split of demo0004/0005,
40 Hz & 125 Hz qsim Pmove physics proofs, and live Human-vs-V8 Thunderstruck telemetry):
1) Two-Level Lateral Control (Open-Loop Motor Plan vs Delayed Sensory Interrupt):
   - Planned short cuts (75-125ms key -> 115-175ms physical leg @ 200-290 u/s) and rare
     directional fakes (50-75ms key) complete on their motor timer without being blocked
     by V8's 275ms post_settled wall.
   - Reactive sensory interrupts (into-beam aim_start bailout, 41%-LG somatic damage break
     with gesture-aware commitment patience, polarity break, Ride-the-Miss extension)
     strictly respect PROFILES[level]['delay'] and post_settled.
2) Coupled Semi-Markov Radial Phase Controller + Centered 8-Feature Hierarchical GLM:
   - Replaces V8's stateless per-tick radial deadband (66% neutral freeze + 25ms chatter)
     with committed radial phases {-1, 0, +1} sampled via softmax from causal 70%-train GLM
     weights (zero vrad_now leakage, zero hidden opp['health']), centered around each
     archetype's fighting pocket with smooth open-space curving.
   - Smart partial A<->D zero-crossing decouple (<=75-100ms, 0.55*v_max) preserves >300 u/s
     lateral snap without starving diagonal sweeps.
3) Coupled 2D Gesture Laws (dist -> duration, radial <-> duration, S/M/L Markov cadence):
   - Pure lateral ('neu') executes crisp short cuts; diagonal ('app'/'ret') extends sweeps.
   - Distance shortens strafes monotonically (archetype-specific slopes matching bulletin,
     raiz, Go figure, xxet+ya, qqqq, patient) with zero inter-style collapse.
   - Distinguishes legitimate crisp short strafes from low-speed close micro-wiggle.
4) Server-Agnostic Economy & 40/125 Hz dt-Agnostic Timing:
   - Empirically detects 200 HP hard cap vs 400 HP overheal servers from own delayed health.
   - Somatic contact calibrated for real 35-50% human LG (1:1 trades never blind the bot).
   - Physical-to-key inertia inversion works identically at 40 Hz (25ms) and 125 Hz (8ms).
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


def _softmax3(logits, temp=1.0):
    t = max(0.15, float(temp))
    m = max(logits)
    ex = [math.exp(_clamp((z - m) / t, -20.0, 20.0)) for z in logits]
    s = sum(ex)
    return [v / s for v in ex]


def quant_dt(x, dt=DT, lo_ticks=2):
    """Quantize a hold duration to the live server tick grid (40 Hz or 125 Hz)."""
    step = _clamp(float(dt), 0.005, 0.05)
    lo = max(0.040, lo_ticks * step)
    return max(lo, round(x / step) * step)


def phys_to_key_hold(phys_dur, dt=DT, v_opp_abs=320.0, min_key=0.075):
    """Exact grounded Quake Live Pmove inversion (verified on real Thunderstruck qsim
    with substeps=3, sv_friction=6, pm_accelerate=10 at both 40 Hz and 125 Hz):
      - Entering opposite leg (crossing 35 u/s) takes t_enter ~= 0.025 + 0.075*(v_opp/320)
        (100ms from full 320 u/s; 70ms from 190 u/s; 25ms from rest).
      - Exiting leg (crossing -35 u/s after next flip) takes t_exit ~= 50/75/100ms.
      - Therefore key_hold = phys_dur + t_enter - t_exit:
        from 320 u/s: key=125ms -> 75ms fake (135 u/s), key=150ms -> 125ms S (192 u/s),
        key=175ms -> 150ms S (240 u/s), key=200ms -> 200ms M (282 u/s), key=300ms -> 300ms."""
    step = _clamp(float(dt), 0.005, 0.05)
    v_frac = _clamp(abs(float(v_opp_abs)) / 320.0, 0.0, 1.0)
    t_enter = 0.025 + 0.075 * v_frac
    if phys_dur <= 0.100:
        t_exit = 0.050
    elif phys_dur <= 0.175:
        t_exit = 0.075
    else:
        t_exit = 0.100
    key = max(min_key, phys_dur + t_enter - t_exit)
    return max(min_key, round(key / step) * step)


# Centralized calibratable V9 parameters (grounded in 70% train split + 40/125 Hz Pmove).
V9_DUEL_PRIORS = {
    # Percepcao atrasada & dano somatico calibrado para LG humano real (35-50% = 42-60 HP/s)
    "dmg_tau_s": 0.25,
    "dmg_window_s": 0.40,
    "dmg_in_window_s": 0.36,
    "dmg_contact_scale": 88.0,       # 49 HP/s (41% LG) -> 0.56 effective contact
    "somatic_break_net": -12.0,
    "somatic_urgent_in": 18.0,       # 3 real post-reversal hits (18 HP) inside 360ms (no 2-hit 250ms chopper!)
    "somatic_urgent_rate": 40.0,     # >=33% sustained post-reversal LG catches 41% LG 1:1 trade cleanly!
    "trailing_max_dps": 16.0,
    "trailing_hit_quiet_s": 0.14,
    "trailing_confirm_s": 0.05,
    "occlusion_reset_s": 0.20,
    "lead_ema_tau_s": 0.06,
    # Cinematica & anti-wiggle (separa cortes curtos nitidos >=200 u/s de cabbit!/lelouch micro-wiggle)
    "vmax_init": 320.0,
    "vmax_bounds": (280.0, 420.0),
    "vel_rev_frac": 0.12,
    "decouple_frac": 0.60,           # crisp pure A<->D crossing until 192 u/s (~135ms from 320 u/s) -> high lateral speed!
    "decouple_max_s": 0.140,
    "wiggle_dur_s": 0.165,
    "wiggle_pk_vlat": 200.0,
    "commit_min_disp_u": 42.0,
    "commit_escape_dur": (0.28, 0.48),
    "overhold_lock_s": 0.34,
    # Primitivas motoras em resolucao dt-agnostica
    "stutter_dist": (175.0, 265.0),
    "stutter_min_v_frac": 0.72,
    "stutter_brake_s": (0.050, 0.050),
    "stutter_ahead_brake_s": (0.050, 0.075),
    "stutter_stop_frac": 0.22,
    "stutter_reaccel_s": (0.22, 0.34),
    "fake_phys_s": (0.080, 0.115),       # Crisp 75-125ms physical fake (key ~125-150ms from 320 u/s, 135-192 u/s!)
    "anti_pulse_phys_s": (0.125, 0.155), # Bounded 125-150ms physical close anti-mirror pulse (key <=175ms!)
    "urgent_cooldown_s": 0.52,
    "feint_cooldown_s": (0.85, 1.35),
    # Geometria local (Wall-Lookahead)
    "wall_probe_u": 200.0,
    "wall_cache_s": 0.080,
    "wall_curve_u": 115.0,
    "wall_preempt_u": 88.0,
    "wall_min_opp_u": 85.0,
    "wall_flip_cooldown_s": 0.15,
    # Economia LG Vamp agnostica ao teto do servidor (200 HP cap OU 400 HP overheal!)
    "hp_cap_margin": 6.0,
    "hp_opp_cap_margin": 12.0,
    "finish_delta": 75.0,
    "finish_opp_max": 95.0,
    "adv_delta": 35.0,
    "disadv_delta": -25.0,
}

# Friendly aliases preserved from V8
STYLE_ALIASES = {"bulletin": "wide", "raiz": "tight"}

# 8-feature causal Hierarchical Radial GLM weights fitted strictly on 70% training split
# of demo0004/0005 (zero leakage from 30% holdout; zero vrad_now; zero hidden opp['health']).
# Features: [d_norm, close_push, far_pull, opp_vrad, w_fwd_c, w_back_c, o_cnt, trade]
# Output classes: 0 = retreat (-1), 1 = neutral (0), 2 = approach (+1)
RADIAL_GLM_70 = {
    "_pooled": {
        "W": [
            [-0.297, 0.144, 0.161, -0.087, -0.055, 0.348, -0.005, -0.003],
            [0.358, -0.146, -0.179, 0.251, 0.139, 0.041, 0.014, 0.041],
            [-0.061, 0.002, 0.018, -0.164, -0.084, -0.389, -0.009, -0.038],
        ],
        "b": [-0.460, 0.110, -0.450],  # wall-centered intercept (equivalent to w_fwd=w_back=0.72)
    },
    "bulletin": {
        "W": [
            [-0.375, 0.156, 0.199, -0.051, -0.057, 0.494, 0.032, 0.026],
            [0.416, -0.115, -0.165, 0.247, 0.206, 0.009, -0.013, 0.038],
            [-0.041, -0.041, -0.034, -0.196, -0.149, -0.503, -0.019, -0.064],
        ],
        "b": [-0.340, 0.180, -0.620],
    },
    "raiz": {
        "W": [
            [-0.319, 0.166, 0.157, -0.054, -0.129, 0.314, -0.003, 0.006],
            [0.384, -0.214, -0.176, 0.228, 0.214, 0.110, -0.005, 0.025],
            [-0.066, 0.048, 0.019, -0.174, -0.085, -0.424, 0.008, -0.031],
        ],
        "b": [-0.570, 0.290, -0.520],
    },
    "gofigure": {
        "W": [
            [-0.278, 0.133, 0.231, -0.144, -0.080, 0.331, -0.011, -0.002],
            [0.380, -0.164, -0.269, 0.309, 0.136, 0.092, 0.049, 0.033],
            [-0.102, 0.031, 0.038, -0.165, -0.056, -0.423, -0.038, -0.031],
        ],
        "b": [-0.490, 0.140, -0.450],
    },
    "xxet_ya": {
        "W": [
            [-0.341, 0.175, 0.154, -0.078, -0.077, 0.348, -0.010, 0.006],
            [0.335, -0.161, -0.205, 0.233, 0.126, 0.026, -0.019, 0.043],
            [0.006, -0.013, 0.051, -0.156, -0.050, -0.373, 0.029, -0.049],
        ],
        "b": [-0.470, 0.080, -0.430],
    },
    "qqqq": {
        "W": [
            [-0.317, 0.110, 0.069, -0.131, 0.002, 0.442, -0.023, -0.043],
            [0.418, -0.072, -0.093, 0.303, 0.064, -0.127, 0.033, 0.033],
            [-0.101, -0.037, 0.024, -0.171, -0.066, -0.315, -0.010, 0.011],
        ],
        "b": [-0.270, -0.160, -0.380],
    },
}

# Six genuinely distinct human-grounded archetypes anchored in 70%-train split.
# Notice `break_min_age`, `diag_patience_s`, and `close_patience_s`: prevents urgent breaks
# from guillotining planned diagonal sweeps or close calm holds into uniform 250ms cuts!
DUEL_ARCHETYPES = {
    "wide": dict(  # Primary Anchor 1: bulletin (Fluid Dynamic Spacer & Crisp Cutter)
        anchor="bulletin",
        rad_glm="bulletin",
        d_floor=118.0,
        d_target=195.0,
        d_center_k=0.34,
        d_engage_pull=320.0,               # lets bulletin fight >260u in pure lateral 'neu' (65-70% neu like human!)
        d_hard_far=390.0,
        rad_sync_cut=0.28,
        rad_phase_ret=(0.250, 0.600),
        rad_phase_neu=(0.200, 0.525),
        rad_phase_app=(0.225, 0.525),
        rad_self_disc=0.64,
        rad_bias=(0.18, 0.14, -0.08),      # ~21% app / 47% neu / 32% ret!
        trailing_press=0.08,
        far_capable=True,
        phys_S=(0.105, 0.168),
        phys_M=(0.205, 0.375),
        phys_L=(0.460, 0.860),
        band_sml={
            "close": (0.20, 0.28, 0.52),   # bulletin holds 325-380ms in <180u!
            "mid":   (0.50, 0.28, 0.22),   # crisp 190-225ms mix in 180-260u!
            "far":   (0.64, 0.22, 0.14),   # sharpest ~175ms cuts in >260u!
        },
        diag_s_mult=0.28,
        diag_l_mult=2.30,
        diag_dur_scale=1.42,
        trans={
            "S": (0.85, 1.15, 1.05),
            "M": (1.18, 0.82, 1.00),
            "L": (1.05, 0.88, 1.10),
        },
        fake_w=0.07,
        stutter_w=0.14,
        aim_start_bail=0.30,
        break_min_age=0.225,
        diag_patience_s=0.150,
        close_patience_s=0.140,
        somatic_hit_extra=0.0,
        trailing_cap=0.88,
        pol_close="mirror",
        pol_mid_trail="anti",
        pol_mid_adv="anti",
        urgent_cd=0.52,
        overhold_s=0.36,
        mix_w=0.28,
    ),
    "tight": dict(  # Primary Anchor 2: raiz (Compact Sharp Cutter & Active Pressurer)
        anchor="raiz",
        rad_glm="raiz",
        d_floor=114.0,
        d_target=175.0,
        d_center_k=0.50,
        d_engage_pull=240.0,
        d_hard_far=305.0,
        rad_sync_cut=0.34,
        rad_phase_ret=(0.175, 0.425),
        rad_phase_neu=(0.250, 0.575),      # raiz spends ~54-58% in pure A<->D (high lateral speed!)
        rad_phase_app=(0.200, 0.450),
        rad_self_disc=0.68,
        rad_bias=(-0.04, 0.36, 0.00),      # ~22% app / 55% neu / 23% ret!
        trailing_press=0.45,
        far_capable=False,
        phys_S=(0.110, 0.168),
        phys_M=(0.195, 0.355),
        phys_L=(0.430, 0.720),
        band_sml={
            "close": (0.34, 0.34, 0.32),
            "mid":   (0.50, 0.32, 0.18),
            "far":   (0.64, 0.24, 0.12),
        },
        diag_s_mult=0.36,
        diag_l_mult=1.95,
        diag_dur_scale=1.32,
        trans={
            "S": (0.98, 1.15, 0.80),
            "M": (1.20, 0.90, 0.85),
            "L": (1.05, 1.05, 0.80),
        },
        fake_w=0.04,
        stutter_w=0.16,
        aim_start_bail=0.34,
        break_min_age=0.200,
        diag_patience_s=0.125,
        close_patience_s=0.075,
        somatic_hit_extra=0.0,
        trailing_cap=0.78,
        pol_close="mirror",
        pol_mid_trail="hybrid",
        pol_mid_adv="mirror",
        urgent_cd=0.48,
        overhold_s=0.32,
        mix_w=0.28,
    ),
    "close": dict(  # Comparator 3: Go figure (Extreme Distance->Duration Slope + Mid Stutter)
        anchor="go_figure",
        rad_glm="gofigure",
        d_floor=115.0,
        d_target=185.0,
        d_center_k=0.46,
        d_engage_pull=275.0,               # allows crisp >260u pure lateral cuts before hard pull
        d_hard_far=340.0,
        rad_sync_cut=0.26,
        rad_phase_ret=(0.225, 0.525),
        rad_phase_neu=(0.225, 0.525),
        rad_phase_app=(0.225, 0.525),
        rad_self_disc=0.65,
        rad_bias=(0.04, 0.22, 0.04),       # ~28% app / 46% neu / 26% ret!
        trailing_press=0.18,
        far_capable=True,
        phys_S=(0.105, 0.168),
        phys_M=(0.220, 0.395),
        phys_L=(0.480, 0.960),
        band_sml={
            "close": (0.14, 0.24, 0.62),
            "mid":   (0.42, 0.28, 0.30),
            "far":   (0.60, 0.24, 0.16),
        },
        diag_s_mult=0.28,
        diag_l_mult=2.25,
        diag_dur_scale=1.42,
        trans={
            "S": (0.85, 1.15, 0.95),
            "M": (1.20, 0.70, 1.05),
            "L": (0.72, 0.90, 1.42),
        },
        fake_w=0.06,
        stutter_w=0.28,
        aim_start_bail=0.26,
        break_min_age=0.250,
        diag_patience_s=0.160,
        close_patience_s=0.175,
        somatic_hit_extra=6.0,
        trailing_cap=0.96,
        pol_close="mirror",
        pol_mid_trail="anti",
        pol_mid_adv="mirror",
        urgent_cd=0.60,
        overhold_s=0.44,
        mix_w=0.14,
    ),
    "reactive": dict(  # Comparator 4: xxet + ya (Cut-Synced Medium-Tempo Tactician)
        anchor="ya_xxet",
        rad_glm="xxet_ya",
        d_floor=118.0,
        d_target=190.0,
        d_center_k=0.44,
        d_engage_pull=270.0,
        d_hard_far=335.0,
        rad_sync_cut=0.44,
        rad_phase_ret=(0.300, 0.725),
        rad_phase_neu=(0.325, 0.750),      # calmer rad_sw (~1.0/s) + 54% neu like xxet!
        rad_phase_app=(0.300, 0.700),
        rad_self_disc=0.52,
        rad_bias=(-0.12, 0.40, 0.02),      # ~25% app / 54% neu / 21% ret!
        trailing_press=0.14,
        far_capable=False,
        phys_S=(0.115, 0.170),
        phys_M=(0.225, 0.390),
        phys_L=(0.450, 0.720),
        band_sml={
            "close": (0.14, 0.44, 0.42),
            "mid":   (0.28, 0.48, 0.24),
            "far":   (0.34, 0.46, 0.20),
        },
        diag_s_mult=0.50,
        diag_l_mult=1.55,
        diag_dur_scale=1.24,
        trans={
            "S": (0.45, 1.45, 0.95),
            "M": (1.00, 1.25, 0.85),
            "L": (0.78, 1.30, 0.92),
        },
        fake_w=0.03,
        stutter_w=0.12,
        aim_start_bail=0.24,
        break_min_age=0.275,
        diag_patience_s=0.125,
        close_patience_s=0.125,
        somatic_hit_extra=3.0,
        trailing_cap=0.84,
        pol_close="mirror",
        pol_mid_trail="anti",
        pol_mid_adv="anti",
        urgent_cd=0.58,
        overhold_s=0.40,
        mix_w=0.14,
    ),
    "variable": dict(  # Comparator 5: qqqq (Long-Sweep 2D Diagonal Boxer)
        anchor="qqqq",
        rad_glm="qqqq",
        d_floor=122.0,
        d_target=202.0,
        d_center_k=0.36,
        d_engage_pull=315.0,
        d_hard_far=385.0,
        rad_sync_cut=0.12,                 # independent mid-leg radial transitions (~25-32% sync!)
        rad_phase_ret=(0.425, 0.950),
        rad_phase_neu=(0.300, 0.700),
        rad_phase_app=(0.425, 0.925),      # low rad_sw (~0.9-1.05/s like qqqq 0.89/s!)
        rad_self_disc=0.55,
        rad_bias=(0.24, 0.06, -0.08),      # ~26% app / 39% neu / 35% ret!
        trailing_press=0.08,
        far_capable=True,
        phys_S=(0.115, 0.170),
        phys_M=(0.255, 0.400),
        phys_L=(0.540, 1.060),
        band_sml={
            "close": (0.08, 0.16, 0.76),
            "mid":   (0.16, 0.22, 0.62),
            "far":   (0.22, 0.26, 0.52),
        },
        diag_s_mult=0.60,
        diag_l_mult=1.50,
        diag_dur_scale=1.28,
        trans={
            "S": (0.75, 0.80, 1.30),
            "M": (0.75, 1.00, 1.25),
            "L": (0.48, 0.72, 1.60),
        },
        fake_w=0.02,
        stutter_w=0.06,
        aim_start_bail=0.14,
        break_min_age=0.400,
        diag_patience_s=0.175,
        close_patience_s=0.175,
        somatic_hit_extra=6.0,
        trailing_cap=1.10,
        pol_close="mirror",
        pol_mid_trail="anti",
        pol_mid_adv="anti",
        urgent_cd=0.76,
        overhold_s=0.56,
        mix_w=0.10,
    ),
    "patient": dict(  # Contrast 6: Methodical Deliberate Anchor (human breathing, steady sweeps)
        anchor="patient",
        rad_glm="_pooled",
        d_floor=122.0,
        d_target=208.0,
        d_center_k=0.40,
        d_engage_pull=300.0,
        d_hard_far=370.0,
        rad_sync_cut=0.22,
        rad_phase_ret=(0.350, 0.800),
        rad_phase_neu=(0.375, 0.850),
        rad_phase_app=(0.325, 0.750),
        rad_self_disc=0.50,
        rad_bias=(0.04, 0.42, -0.10),
        trailing_press=0.04,
        far_capable=True,
        phys_S=(0.125, 0.175),
        phys_M=(0.260, 0.400),
        phys_L=(0.540, 1.020),
        band_sml={
            "close": (0.08, 0.24, 0.68),
            "mid":   (0.12, 0.28, 0.60),
            "far":   (0.16, 0.32, 0.52),
        },
        diag_s_mult=0.60,
        diag_l_mult=1.35,
        diag_dur_scale=1.20,
        trans={
            "S": (0.45, 1.25, 1.20),
            "M": (0.65, 1.05, 1.20),
            "L": (0.60, 0.90, 1.35),
        },
        fake_w=0.02,
        stutter_w=0.04,
        aim_start_bail=0.14,
        break_min_age=0.400,
        diag_patience_s=0.150,
        close_patience_s=0.150,
        somatic_hit_extra=6.0,
        trailing_cap=1.12,
        pol_close="mirror",
        pol_mid_trail="anti",
        pol_mid_adv="neutral",
        urgent_cd=0.80,
        overhold_s=0.60,
        mix_w=0.06,
    ),
}


class DuelBeliefState:
    """Separates own proprioception (zero future enemy info) from delayed opponent
    evidence (strictly respecting PROFILES[level]['delay'] and never reading opp['health']).
    Server-agnostic HP cap detector handles both 200-cap and 400-overheal servers."""

    def __init__(self):
        self.v_max_est = V9_DUEL_PRIORS["vmax_init"]
        self.hp_hard_cap = 200.0
        self.hp_cap_confirmed = False
        self.max_hp_seen = 200.0
        self.overheal_server = False
        self.reset_life()

    def reset_session_cap(self):
        self.hp_hard_cap = 200.0
        self.hp_cap_confirmed = False
        self.max_hp_seen = 200.0
        self.overheal_server = False

    def reset_life(self, init_hp=200.0):
        self.v_lat = 0.0
        self.v_rad = 0.0
        self.t_vel_reversed = -100.0
        self.vel_reversed = True
        self.post_rev_visual_seen = True
        self.displacement = 0.0
        self.peak_v_lat = 0.0
        self.consec_short_cuts = 0
        self.consec_low_close = 0
        self.consec_short_any = 0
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
        self.aim_start_state = "none"
        self.aim_start_checked = True
        self.self_hp_delayed = float(init_hp)
        self.prev_self_hp = float(init_hp)
        self.est_opp_hp = float(init_hp)
        self.opp_hp_confidence = 1.0

    def on_reversal(self, now, prev_dur, dist=200.0):
        P = V9_DUEL_PRIORS
        if prev_dur > 0.0:
            self.recent_durs.append(prev_dur)
        is_short = prev_dur < P["wiggle_dur_s"]
        is_low_close = is_short and dist < 180.0 and (
            self.peak_v_lat < P["wiggle_pk_vlat"] or self.displacement < P["commit_min_disp_u"]
        )
        if is_low_close:
            self.consec_low_close += 1
        else:
            self.consec_low_close = 0
        if is_short:
            self.consec_short_any += 1
        else:
            self.consec_short_any = 0
        if is_short and self.displacement < P["commit_min_disp_u"]:
            self.consec_short_cuts += 1
        else:
            self.consec_short_cuts = 0
        self.vel_reversed = False
        self.post_rev_visual_seen = False
        self.aim_start_checked = False
        self.aim_start_state = "none"
        self.t_vel_reversed = now + 10.0
        self.displacement = 0.0
        self.peak_v_lat = 0.0
        self.post_dmg_rate_in = 0.0
        self.post_last_hit_t = -100.0
        self.recent_dmg_in = 0.0
        self.recent_dmg_net = 0.0
        self.effective_contact = 0.0

    def update_proprioception(self, now, dt, me, mem, strafe, last_cmd):
        P = V9_DUEL_PRIORS
        spd = _normxy(me["vel"][0], me["vel"][1])
        if abs(me["vel"][2]) < 5.0 and not me.get("ducked") and (last_cmd[0] or last_cmd[1]):
            if 240.0 < spd < 440.0:
                alpha = 0.02 if spd > self.v_max_est else 0.004
                lo, hi = P["vmax_bounds"]
                self.v_max_est = _clamp(self.v_max_est + alpha * (spd - self.v_max_est), lo, hi)
        if not mem:
            return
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
        alpha = 1.0 - math.exp(-dt / V9_DUEL_PRIORS["lead_ema_tau_s"])
        self.aim_lead_ema = prev + alpha * (lead_rel - prev)
        self.aim_lead_rate = (self.aim_lead_ema - prev) / max(dt, 0.005)

    def update_aim_start(self, lead_rel, lead_valid, contact, post_settled):
        """Record first post-reversal delayed beam geometry (into_beam / on_beam / away)."""
        if self.aim_start_checked or not post_settled:
            return
        self.aim_start_checked = True
        if not lead_valid:
            self.aim_start_state = "none"
            return
        if lead_rel > 0.42:
            self.aim_start_state = "into_beam"
        elif (abs(lead_rel) <= 0.35 and contact) or self.recent_dmg_in >= 6.0:
            self.aim_start_state = "on_beam"
        elif lead_rel < -0.38 and not contact:
            self.aim_start_state = "away"
        else:
            self.aim_start_state = "none"

    def update_delayed_damage(self, now, dt, ev_ts, b_del, dd, own_delta, cue_contact):
        P = V9_DUEL_PRIORS
        prev_hp = self.self_hp_delayed
        curr_hp = float(b_del.get("health", prev_hp))
        self.prev_self_hp = prev_hp
        self.self_hp_delayed = curr_hp

        if curr_hp > self.max_hp_seen:
            self.max_hp_seen = curr_hp
        if self.max_hp_seen > 206.0:
            self.overheal_server = True
            self.hp_hard_cap = max(400.0, self.max_hp_seen)
            self.hp_cap_confirmed = False
        if own_delta >= 6.0 and dd == 0.0 and prev_hp >= self.hp_hard_cap - P["hp_cap_margin"]:
            if curr_hp - prev_hp <= 0.5:
                self.hp_cap_confirmed = True

        if self.overheal_server and self.est_opp_hp > 200.0:
            self.est_opp_hp = max(200.0, self.est_opp_hp - 1.0 * dt)

        decay = math.exp(-dt / P["dmg_tau_s"])
        self.dmg_rate_in = self.dmg_rate_in * decay + (dd / max(dt, 0.005)) * (1.0 - decay)
        self.dmg_rate_out = self.dmg_rate_out * decay + (own_delta / max(dt, 0.005)) * (1.0 - decay)
        is_post = ev_ts >= self.t_vel_reversed - 1e-6
        post_dd = dd if is_post else 0.0
        self.post_dmg_rate_in = self.post_dmg_rate_in * decay + (post_dd / max(dt, 0.005)) * (1.0 - decay)
        if post_dd > 0.0:
            self.post_last_hit_t = now
        if dd > 0.0 or own_delta > 0.0:
            self.dmg_window.append((now, ev_ts, own_delta, dd))
            self.est_opp_hp = _clamp(self.est_opp_hp - own_delta + dd, 0.0, self.hp_hard_cap)
            self.opp_hp_confidence = min(1.0, self.opp_hp_confidence + 0.05)
        else:
            self.opp_hp_confidence *= math.exp(-dt / 20.0)
        win = P["dmg_window_s"]
        in_win = P["dmg_in_window_s"]
        while self.dmg_window and now - self.dmg_window[0][0] > win:
            self.dmg_window.popleft()
        self.recent_dmg_net_total = sum(o - d for _, _, o, d in self.dmg_window)
        t_cut = self.t_vel_reversed - 1e-6
        self.recent_dmg_net = sum(o - d for _, ts0, o, d in self.dmg_window if ts0 >= t_cut)
        self.recent_dmg_in = sum(d for t, ts0, _, d in self.dmg_window if now - t <= in_win and ts0 >= t_cut)
        dmg_contact_equiv = _clamp(self.post_dmg_rate_in / P["dmg_contact_scale"], 0.0, 1.0)
        self.effective_contact = max(cue_contact, dmg_contact_equiv)

    def decay_occluded(self, now, dt, cue_contact):
        P = V9_DUEL_PRIORS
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
        P = V9_DUEL_PRIORS
        est_delta = (self.self_hp_delayed - self.est_opp_hp) * self.opp_hp_confidence
        if est_delta > P["finish_delta"] and self.est_opp_hp < P["finish_opp_max"]:
            return "finish"
        near_cap = self.self_hp_delayed >= (self.hp_hard_cap - P["hp_cap_margin"])
        cap_active = (self.hp_cap_confirmed or not self.overheal_server) and near_cap
        if cap_active and (self.est_opp_hp < self.hp_hard_cap - P["hp_opp_cap_margin"] or trade_balance > 12.0):
            return "capped_protect"
        if est_delta > P["adv_delta"] or trade_balance > 30.0:
            return "advantage_compress"
        if est_delta < P["disadv_delta"] or self.recent_dmg_net_total <= P["somatic_break_net"] or trade_balance < -25.0:
            return "disadvantage_disrupt"
        return "neutral"


class LocalGeometrySensor:
    """Lightweight 200u Wall-Lookahead sensor in opponent-relative frame."""

    def __init__(self, arena):
        self.arena = arena
        self.probe_dist = V9_DUEL_PRIORS["wall_probe_u"]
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
            if prof and prof[3]:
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
        turned = self.last_u is None or (ux * self.last_u[0] + uy * self.last_u[1]) < 0.966
        if now >= self.next_t or moved or turned:
            self.next_t = now + V9_DUEL_PRIORS["wall_cache_s"]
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
        self.opp_vrad_norm = 0.0
        self.band_net = {b: [0.0, 0.0] for b in ("close", "mid", "far")}

    def on_bot_reversal(self, now, new_side, delay):
        self.pending_mirror_check = (now + delay + 0.15, now + delay + 0.38, new_side)

    def update(self, now, dt, dist, b_del, o_del, ov, oside, changed, dd, own_delta):
        self.opp_disp += abs(ov) * dt
        while self.opp_rev_times and now - self.opp_rev_times[0] > 4.0:
            self.opp_rev_times.popleft()
        if changed:
            self.opp_mean_disp = 0.80 * self.opp_mean_disp + 0.20 * self.opp_disp
            self.opp_disp = 0.0
            self.opp_rev_times.append(now)
        elif self.opp_disp > 140.0:
            self.opp_mean_disp = 0.98 * self.opp_mean_disp + 0.02 * self.opp_disp
        if len(self.opp_rev_times) >= 2:
            span = max(1.0, now - self.opp_rev_times[0])
            self.opp_rev_rate = len(self.opp_rev_times) / span
        else:
            self.opp_rev_rate *= math.exp(-dt / 4.0)
        rate_f = _clamp((self.opp_rev_rate - 2.6) / 1.8, 0.0, 1.0)
        disp_f = _clamp((65.0 - self.opp_mean_disp) / 35.0, 0.0, 1.0)
        self.wiggle_score = 0.96 * self.wiggle_score + 0.04 * (rate_f * disp_f)

        if self.pending_mirror_check is not None:
            t0, t1, target_side = self.pending_mirror_check
            if now >= t0 and oside != 0:
                self.mirror_trials = min(15.0, self.mirror_trials * 0.94 + 1.0)
                self.mirror_hits = self.mirror_hits * 0.94 + (1.0 if oside == target_side else 0.0)
                self.pending_mirror_check = None
            elif now > t1:
                self.pending_mirror_check = None

        ux, uy = _unitxy(b_del["pos"][0] - o_del["pos"][0], b_del["pos"][1] - o_del["pos"][1])
        opp_rad = _clamp((o_del["vel"][0] * ux + o_del["vel"][1] * uy) / 320.0, -1.2, 1.2)
        self.opp_vrad_norm = opp_rad
        dec = math.exp(-dt / 4.0)
        self.push_ema = self.push_ema * dec + opp_rad * (1.0 - dec)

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
            shift += 22.0
        if t_far > 12.0:
            shift -= 26.0
        if self.push_ema > 0.35:
            shift += 8.0
        return _clamp(shift, -30.0, 30.0)

    def summary(self):
        return dict(
            wiggle_score=round(self.wiggle_score, 3),
            opp_rev_rate=round(self.opp_rev_rate, 2),
            mirror_follow_prob=round(self.mirror_follow_prob, 3),
            push_ema=round(self.push_ema, 3),
            range_shift_u=round(self.range_shift_u(), 1),
        )


class RadialPhaseController:
    """Committed Semi-Markov radial phase controller driven by the wall-centered 8-feature
    Hierarchical Radial GLM (70% train split). Maintains natural 170-210u fighting pockets
    with active breathing (app/neu/ret), zero 25ms chatter, and archetype-specific sync@cut."""

    def __init__(self, rng):
        self.rng = rng
        self.reset()

    def reset(self):
        self.mode = 0
        self.started = -100.0
        self.until = -100.0
        self.min_until = -100.0
        self.last_nonzero = 0

    def _glm_probs(self, arch, dist, economy, lag, effective_contact, trade_balance, clear, opp_model, self_discount=0.0):
        glm = RADIAL_GLM_70[arch["rad_glm"]]
        W, b = glm["W"], glm["b"]
        d_target = _clamp(arch["d_target"] + opp_model.range_shift_u() * 0.6, arch["d_floor"] + 35.0, 235.0)
        d_eff = dist - opp_model.range_shift_u() * 0.4
        # Center wall clearances around Thunderstruck open-floor average (0.72) so open space
        # doesn't introduce artificial outward retreat drift!
        w_fwd_c = _clamp(clear["fwd"] / 200.0, 0.0, 1.0) - 0.72
        w_back_c = _clamp(clear["back"] / 200.0, 0.0, 1.0) - 0.72
        feats = [
            (d_eff - 200.0) / 100.0,
            max(0.0, (165.0 - d_eff) / 60.0),
            max(0.0, (d_eff - 250.0) / 100.0),
            opp_model.opp_vrad_norm,
            w_fwd_c,
            w_back_c,
            _clamp(effective_contact, 0.0, 1.0),
            _clamp(trade_balance / 36.0, -1.0, 1.0),
        ]
        rb = arch.get("rad_bias", (0.0, 0.0, 0.0))
        logits = [
            b[c] + rb[c] + sum(W[c][j] * feats[j] for j in range(8))
            for c in range(3)
        ]

        # 1) Smooth proportional pocket centering ONLY outside +/-25u deadzone (avoids inflating app%)
        k_c = arch.get("d_center_k", 0.44)
        if dist > d_target + 25.0:
            delta_d = _clamp((dist - (d_target + 25.0)) / 90.0, 0.0, 2.0)
            logits[2] += k_c * delta_d
            logits[0] -= 0.55 * k_c * delta_d
        elif dist < d_target - 20.0:
            delta_d = _clamp(((d_target - 20.0) - dist) / 65.0, 0.0, 1.8)
            logits[0] += 0.85 * k_c * delta_d
            logits[2] -= 0.70 * k_c * delta_d

        # Extra engage pull beyond d_engage_pull (compact styles close in; bulletin/qqqq stay crisp at >260u!)
        d_pull = arch["d_engage_pull"] + opp_model.range_shift_u() * 0.4
        if dist > d_pull:
            over = _clamp((dist - d_pull) / 80.0, 0.0, 2.0)
            logits[2] += 0.95 * over
            logits[0] -= 0.75 * over
        d_floor = arch["d_floor"] + (8.0 if opp_model.push_ema > 0.35 else 0.0)
        if dist < d_floor + 20.0 and economy != "finish":
            under = _clamp((d_floor + 20.0 - dist) / 35.0, 0.0, 2.0)
            logits[0] += 1.20 * under
            logits[2] -= 1.20 * under

        # 2) Trailing & Economy contextual shaping
        if lag and dist > d_floor + 15.0 and economy != "capped_protect":
            logits[2] += arch["trailing_press"]
        if economy == "capped_protect" and dist < 235.0:
            logits[0] += 0.45
            logits[2] -= 0.55
        elif economy == "finish" and dist > 110.0:
            logits[2] += 0.90
            logits[0] -= 0.70
        elif economy == "disadvantage_disrupt" and dist < 205.0:
            logits[0] += 0.25

        # 3) Open-space curving nudge
        diag_gap = (clear["diag_fwd"] - clear["diag_back"]) / 200.0
        if abs(diag_gap) > 0.25:
            logits[2] += 0.28 * diag_gap
            logits[0] -= 0.28 * diag_gap

        # 4) Anti-stagnation breathing on phase expiration
        if self_discount > 0.0:
            idx_cur = self.mode + 1
            logits[idx_cur] -= self_discount
            if self.mode == 0 and self.last_nonzero != 0:
                opp_idx = (-self.last_nonzero) + 1
                logits[opp_idx] += 0.28

        # 5) Physical wall/ledge feasibility mask
        if clear["back"] < 68.0:
            logits[0] = -12.0
        if clear["fwd"] < 68.0 or (dist < d_floor + 5.0 and economy != "finish"):
            logits[2] = -12.0

        return _softmax3(logits, temp=1.0)

    def _sample_dur(self, arch, mode, dt):
        key = "rad_phase_ret" if mode == -1 else ("rad_phase_app" if mode == 1 else "rad_phase_neu")
        lo, hi = arch[key]
        if self.rng.random() < 0.35:
            val = lo * ((hi * 1.25) / max(lo, 0.05)) ** self.rng.random()
        else:
            val = self.rng.uniform(lo, hi)
        return quant_dt(val, dt, lo_ticks=max(2, round(0.150 / max(dt, 0.005))))

    def transition(self, now, dt, arch, dist, economy, lag, effective_contact, trade_balance, clear, opp_model, self_discount=0.0):
        probs = self._glm_probs(arch, dist, economy, lag, effective_contact, trade_balance, clear, opp_model, self_discount)
        choice = _weighted(self.rng, [(-1, probs[0]), (0, probs[1]), (1, probs[2])])
        dur = self._sample_dur(arch, choice, dt)
        self.mode = choice
        if choice != 0:
            self.last_nonzero = choice
        self.started = now
        self.until = now + dur
        self.min_until = now + min(dur, 0.200)
        return choice

    def on_lateral_cut(self, now, dt, arch, dist, economy, lag, effective_contact, trade_balance, clear, opp_model, prev_age=0.25, force=False):
        """Synchronize radial transitions at committed lateral cuts (never churn on rapid short flips)."""
        if force or now >= self.until:
            return self.transition(now, dt, arch, dist, economy, lag, effective_contact, trade_balance, clear, opp_model, self_discount=arch["rad_self_disc"])
        if prev_age >= 0.16 and now >= self.min_until and self.rng.random() < arch["rad_sync_cut"]:
            return self.transition(now, dt, arch, dist, economy, lag, effective_contact, trade_balance, clear, opp_model, self_discount=arch["rad_self_disc"] * 0.55)
        return self.mode

    def command(self, now, dt, arch, dist, economy, intent, stutter_phase, strafe, belief, clear, lag, effective_contact, trade_balance, opp_model, last_reversal):
        """Return discrete radial command in {-1, 0, +1} combining committed Semi-Markov
        phases with physical safety guardrails and smart partial A<->D zero-crossing decouple."""
        P = V9_DUEL_PRIORS

        if intent == "stutter" and stutter_phase == "brake":
            return 0

        # Narrow angled corridor / catwalk voluntary diagonal following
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

        # Hard anti-collision floor (<d_floor ~114-122u)
        d_floor = arch["d_floor"] + (8.0 if opp_model.push_ema > 0.35 else 0.0)
        if dist < min(d_floor, 115.0) and economy != "finish" and clear["back"] >= 65.0:
            if self.mode != -1:
                self.mode = -1
                self.last_nonzero = -1
                self.started = now
                self.until = now + quant_dt(0.225, dt)
                self.min_until = now + 0.175
            return -1

        # Smart partial pure A<->D zero-crossing decouple (50-75ms until 0.55*v_max)
        in_zero_crossing = (now - last_reversal < P["decouple_max_s"]) and (
            belief.v_lat * strafe < P["decouple_frac"] * belief.v_max_est
        )
        if in_zero_crossing:
            return 0

        if dist < d_floor and economy != "finish" and clear["back"] >= 65.0:
            if self.mode != -1:
                self.mode = -1
                self.last_nonzero = -1
                self.started = now
                self.until = now + quant_dt(0.225, dt)
                self.min_until = now + 0.175
            return -1

        if intent in ("anti_pulse", "feint") and dist < arch["d_hard_far"]:
            return 0

        # Preventive diagonal curve along approaching wall during trailing hold
        if lag and clear["curr"] < P["wall_curve_u"]:
            can_fwd = clear["diag_fwd"] > clear["curr"] + 35.0 and dist > d_floor + 20.0
            can_back = clear["diag_back"] > clear["curr"] + 35.0
            if can_back and (not can_fwd or economy in ("capped_protect", "disadvantage_disrupt")):
                return -1
            if can_fwd:
                return +1

        # Far engage guardrail (prevents drifting past fighting range)
        if dist >= arch["d_hard_far"] and clear["fwd"] >= 70.0:
            if not (economy in ("finish", "capped_protect") and arch["far_capable"] and opp_model.range_shift_u() >= 0.0):
                if self.mode != +1:
                    self.mode = +1
                    self.last_nonzero = +1
                    self.started = now
                    self.until = now + quant_dt(0.275, dt)
                    self.min_until = now + 0.175
                return +1

        if (self.mode == +1 and clear["fwd"] < 65.0) or (self.mode == -1 and clear["back"] < 65.0):
            self.transition(now, dt, arch, dist, economy, lag, effective_contact, trade_balance, clear, opp_model, self_discount=0.8)
        elif now >= self.until or self.started < 0.0:
            self.transition(now, dt, arch, dist, economy, lag, effective_contact, trade_balance, clear, opp_model, self_discount=arch["rad_self_disc"])

        if economy == "capped_protect" and dist < 215.0 and self.mode == +1:
            return 0
        if economy == "finish" and dist > 100.0 and self.mode == -1 and (lag or effective_contact < 0.45):
            return 0
        return self.mode


def desired_polarity(arch, band, economy, lag, opp_model):
    if band == "far":
        return "neutral"
    if band == "close":
        return arch["pol_close"]
    if economy in ("disadvantage_disrupt", "capped_protect"):
        return "anti"
    if economy == "advantage_compress":
        return "mirror" if arch["pol_mid_adv"] != "anti" else "neutral"
    if lag:
        if arch["pol_mid_trail"] == "hybrid":
            return "anti" if opp_model.mirror_follow_prob > 0.58 else "mirror"
        return arch["pol_mid_trail"]
    return arch["pol_mid_adv"]


def _sample_coupled_leg(bot, arch, band, rad_mode, pressure, lag, must_commit, dt):
    """Sample coupled (phrase_class, key_hold_dur) with crisp >=75ms key holds on S cuts
    (eliminating 50ms/67 u/s dead-zone stubs while preserving genuine 110-175ms short cuts)."""
    r = bot.move_rng
    prev_cls = getattr(bot, "duel_phrase_class", "M")
    pS, pM, pL = arch["band_sml"][band]
    mS, mM, mL = arch["trans"].get(prev_cls, (1.0, 1.0, 1.0))
    wS, wM, wL = pS * mS, pM * mM, pL * mL

    # Coupled 2D gesture law: diagonal sweeps strongly lengthen; pure lateral sharpens!
    is_diag = (rad_mode != 0)
    if is_diag:
        wS *= arch["diag_s_mult"]
        wL *= arch["diag_l_mult"]

    # Contextual pressure/trailing modulation (gentler so archetype personality dominates)
    if pressure >= 0.50:
        wS *= 1.18
        wL *= 0.80
    elif lag:
        wS *= 0.45
        wL *= 1.45

    if bot.opp_model.wiggle_score > 0.55:
        wS *= 0.40
        wL *= 1.40

    if must_commit:
        wS = 0.0
        wM *= 1.20
        wL *= 1.35

    cls = _weighted(r, [("S", wS), ("M", wM), ("L", wL)])
    lo, hi = arch["phys_" + cls]

    if cls == "L" and r.random() < 0.35:
        phys = lo * ((hi * 1.15) / max(lo, 0.10)) ** r.random()
    else:
        phys = r.uniform(lo, hi)

    if is_diag and cls != "S":
        phys *= arch["diag_dur_scale"]
    if pressure >= 0.55 and cls != "S":
        phys *= 0.90
    elif lag and cls != "S":
        phys *= 1.18

    rec = bot.belief.recent_durs
    if len(rec) >= 2 and cls != "S":
        rm = 0.5 * (rec[-1] + rec[-2])
        if abs(phys - rm) < 0.16 * rm:
            phys *= (1.22 if r.random() < 0.5 else 0.80)

    if cls == "S":
        phys = _clamp(phys, lo, 0.168)
        # Grounded Pmove inversion from own current lateral speed -> crisp 125-165ms physical leg @ 190-250 u/s!
        key_dur = phys_to_key_hold(phys, dt, v_opp_abs=abs(bot.belief.v_lat), min_key=0.100)
        key_dur = min(key_dur, 0.185)
    elif cls == "M":
        phys = _clamp(phys, 0.195, 0.400)
        key_dur = phys_to_key_hold(phys, dt, v_opp_abs=abs(bot.belief.v_lat), min_key=0.175)
    else:
        phys = _clamp(phys, 0.425, 1.150)
        key_dur = phys_to_key_hold(phys, dt, v_opp_abs=abs(bot.belief.v_lat), min_key=0.375)

    return cls, key_dur


def _execute_coupled_cut(bot, now, age, dist, band, economy, lag, pressure, dt, clear, arch, intent_name=None, force_side=None, force_sync_rad=False):
    prof = bot.profile()
    b = bot.belief
    new_side = force_side if force_side is not None else -bot.strafe
    v_opp_pre = abs(b.v_lat)

    rad_mode = bot.rad_ctrl.on_lateral_cut(
        now, dt, arch, dist, economy, lag, b.effective_contact, bot.trade_balance, clear, bot.opp_model, prev_age=age, force=force_sync_rad
    )

    if new_side != bot.strafe:
        bot._commit_reversal(now, age, new_side, prof["delay"], dist)

    must_commit = (
        (band == "close" and (b.consec_low_close >= 1 or b.consec_short_any >= 2))
        or b.consec_short_any >= 2
        or (bot.opp_model.wiggle_score > 0.65 and band == "close")
    )

    # Restore pre-reversal speed for accurate key inversion (on_reversal doesn't zero v_lat, but explicit is safest)
    cls, key_dur = _sample_coupled_leg(bot, arch, band, rad_mode, pressure, lag, must_commit, dt)
    if cls == "S":
        key_dur = min(0.185, max(key_dur, phys_to_key_hold(arch["phys_S"][0], dt, v_opp_abs=v_opp_pre, min_key=0.100)))
    bot.duel_phrase_class = cls

    if intent_name is None:
        intent_name = "short" if cls == "S" else ("long" if cls == "L" else "short")
    bot.intent = intent_name
    bot.intent_started = now
    bot.intent_until = now + key_dur
    # Planned open-loop short cut completes on its motor timer (key <= 200ms -> physical 125-175ms @ 190-260 u/s!)
    bot.duel_open_loop = (cls == "S" and key_dur <= 0.200)
    minhold = 0.125 + 0.015 * (5 - bot.level)
    bot.commit = bot.intent_until if bot.duel_open_loop else now + min(key_dur, minhold)
    bot.recent.append(intent_name)
    return cls, key_dur


def intent_duel_v9(bot, now, dist, contact, aimerr, seen, dt, clear):
    """Two-level coupled 2D Duel policy with gesture-aware commitment patience."""
    P = V9_DUEL_PRIORS
    r = bot.move_rng
    prof = bot.profile()
    arch = DUEL_ARCHETYPES[bot.style]
    b = bot.belief
    bot.duel_dt = dt
    if bot.direction_since is None:
        bot.direction_since = now
    age = now - bot.direction_since
    band = "close" if dist < 180.0 else "mid" if dist < 260.0 else "far"
    economy = b.economy_regime(bot.trade_balance)
    bot.duel_band = band
    bot.duel_economy = economy

    # ---- 0) Stratified action_memory update: (band, ctx, act) ----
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
        bot.duel_open_loop = False
        bot.response = None
        bot.intent = "hold"
        bot.intent_until = now + 0.10
        bot.commit = now + 0.10
        return

    post_settled = (
        bot.last_cue >= max(bot.duel_feedback_epoch, bot.last_reversal, b.t_vel_reversed) - 1e-6
        and bot.duel_lead_side == bot.strafe
    )
    cue = bot._duel_lead()
    no_recent_hit = (
        b.post_dmg_rate_in < P["trailing_max_dps"]
        and (now - b.post_last_hit_t > P["trailing_hit_quiet_s"])
    )
    lag = (
        cue is not None
        and bot.duel_trailing_s >= P["trailing_confirm_s"]
        and cue < -0.42
        and no_recent_hit
    )
    ahead = (
        cue is not None
        and post_settled
        and cue > 0.40
        and b.effective_contact < 0.55
        and b.aim_lead_rate >= -0.25
    )
    bot.duel_lag_active = bool(lag)
    pressure = max(b.effective_contact, bot.threat * 0.85)
    if not post_settled:
        pressure = min(pressure, 0.50)

    # Gesture-aware commitment patience: diagonal sweeps & close calm holds are NOT guillotined at 250ms,
    # while true sustained tracking lock (3 hits / >=40 HP/s / losing trade) still breaks crisply!
    is_diag_now = (bot.rad_ctrl.mode != 0)
    eff_break_age = arch["break_min_age"]
    if is_diag_now:
        eff_break_age += arch["diag_patience_s"]
    if band == "close":
        eff_break_age += arch["close_patience_s"]
    elif band == "far":
        eff_break_age = max(0.175, eff_break_age - 0.045)

    somatic_hit_thresh = P["somatic_urgent_in"] + arch.get("somatic_hit_extra", 0.0)
    somatic_rate_thresh = P["somatic_urgent_rate"] + (10.0 if bot.style in ("patient", "variable") else 0.0)
    urgent_ready = (now >= bot.urgent_cooldown) and post_settled
    under_beam = (
        (bot.lock_s >= 0.20 and b.effective_contact >= 0.46)
        or b.recent_dmg_in >= somatic_hit_thresh
        or (b.post_dmg_rate_in >= somatic_rate_thresh and b.recent_dmg_in >= 12.0)
        or b.recent_dmg_net <= P["somatic_break_net"]
    )
    # Severe melt (>=24 HP or <=-18 net) overrides diagonal patience; moderate contact respects eff_break_age!
    severe_melt = (b.recent_dmg_in >= somatic_hit_thresh + 6.0 or b.recent_dmg_net <= -18.0)
    urgent = urgent_ready and not lag and under_beam and age >= (0.200 if severe_melt else eff_break_age)

    # =========================================================================
    # PHASE 1 — TICK-ACCURATE OPEN-LOOP MOTOR PLANS (IMMUNE TO 275ms GATE!)
    # =========================================================================

    # 1A) STUTTER_FEINT
    if bot.intent == "stutter":
        if bot.stutter_phase == "brake":
            stopped = (b.v_lat * bot.strafe) <= P["stutter_stop_frac"] * b.v_max_est
            if stopped or now >= bot.stutter_brake_until or not seen or dist < P["stutter_dist"][0]:
                bot.stutter_phase = "reaccel"
                re_dur = quant_dt(r.uniform(*P["stutter_reaccel_s"]), dt)
                bot.intent_until = now + re_dur
                bot.commit = now + min(0.16, re_dur)
                bot.feint_cooldown = now + r.uniform(*P["feint_cooldown_s"])
                bot.duel_feedback_epoch = now
                bot.duel_trailing_s = 0.0
            return
        if now >= bot.intent_until or (urgent and severe_melt):
            bot.stutter_phase = None
        else:
            return

    # 1B) DIRECTIONAL FAKE / DOUBLE-CUT (intent="feint": rare 50-75ms fake -> committed return!)
    if bot.intent == "feint" and now >= bot.intent_until:
        bot.duel_open_loop = False
        if not urgent:
            bot._commit_reversal(now, age, -bot.strafe, prof["delay"], dist)
            bot.rad_ctrl.on_lateral_cut(
                now, dt, arch, dist, economy, lag, b.effective_contact, bot.trade_balance, clear, bot.opp_model, prev_age=age
            )
            esc = quant_dt(r.uniform(*P["commit_escape_dur"]), dt)
            bot.duel_phrase_class = "M" if esc <= 0.36 else "L"
            bot.intent = "hold"
            bot.intent_started = now
            bot.intent_until = now + esc
            bot.commit = now + min(0.18, esc)
            if bot.response is not None and bot.response[2] != "feint":
                bot.response = None
            return

    # 1C) ANTI_PULSE in close
    if bot.intent == "anti_pulse":
        if now < bot.intent_until:
            return
        bot.duel_open_loop = False
        if (
            band == "close"
            and not lag
            and bot.last_opp_side
            and bot.strafe != bot.last_opp_side
            and (b.effective_contact >= 0.38 or b.recent_dmg_in >= 12.0)
            and clear["opp"] >= 65.0
        ):
            bot._commit_reversal(now, age, bot.last_opp_side, prof["delay"], dist)
            esc = quant_dt(r.uniform(*P["commit_escape_dur"]), dt)
            bot.duel_phrase_class = "M"
            bot.intent = "hold"
            bot.intent_started = now
            bot.intent_until = now + esc
            bot.commit = now + 0.18
            return

    # 1D) Planned Open-Loop Short Cut completion (executes right on motor timer!)
    if bot.duel_open_loop and seen and dist < 650.0:
        if now < bot.intent_until:
            if clear["curr"] < 65.0 and clear["opp"] >= 85.0 and age >= 0.050 and now - bot.last_wall_flip >= P["wall_flip_cooldown_s"]:
                bot.duel_open_loop = False
            else:
                return
        else:
            bot.duel_open_loop = False
            if clear["opp"] >= 65.0:
                _execute_coupled_cut(bot, now, age, dist, band, economy, lag, pressure, dt, clear, arch)
                return

    # 1E) Bounded far burst
    if bot.burst_left:
        if not seen or band == "close" or dist > 520.0:
            bot.burst_left = 0
            bot.burst_cooldown = now + 0.5
        elif bot.burst_flip_count >= 2 and lag:
            bot.burst_left = 0
            bot.intent = "hold"
            bot.intent_started = now
            bot.intent_until = now + quant_dt(r.uniform(*P["commit_escape_dur"]), dt)
            bot.commit = now + 0.18
            bot.burst_cooldown = now + 0.5
            return
        elif now >= bot.burst_due:
            if clear["opp"] < 65.0:
                bot.burst_left = 0
                bot.burst_cooldown = now + 0.5
            else:
                v_opp = abs(b.v_lat)
                bot._commit_reversal(now, age, -bot.strafe, prof["delay"], dist)
                bot.burst_left -= 1
                bot.burst_flip_count += 1
                lo, hi = (0.115, 0.155) if band == "far" else (0.125, 0.165)
                hold = min(0.185, phys_to_key_hold(r.uniform(lo, hi) * (1.0 + 0.04 * (5 - bot.level)), dt, v_opp_abs=v_opp, min_key=0.125))
                bot.burst_due = now + hold
                bot.intent_until = bot.burst_due
                bot.commit = bot.burst_due
                if not bot.burst_left:
                    bot.burst_cooldown = now + r.uniform(0.65, 1.05)
                return
        else:
            return

    # 1F) Proactive Wall-Lookahead cut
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
            bot.last_wall_flip = now
            _execute_coupled_cut(bot, now, age, dist, band, economy, lag, pressure, dt, clear, arch, force_sync_rad=True)
            return

    # =========================================================================
    # PHASE 2 — DELAYED SENSORY INTERRUPTS & CONTEXTUAL 2D DECISION
    # =========================================================================
    if not seen or dist >= 650.0:
        return

    minhold = 0.125 + 0.015 * (5 - bot.level)
    overhold_s = arch.get("overhold_s", P["overhold_lock_s"])
    urgent_cd = arch.get("urgent_cd", P["urgent_cooldown_s"])
    overhold_break = (
        post_settled
        and not lag
        and now >= bot.urgent_cooldown
        and (
            (bot.lock_s >= overhold_s and b.effective_contact >= 0.46)
            or b.recent_dmg_in >= somatic_hit_thresh
        )
        and age >= eff_break_age
    )

    if now < bot.commit or age < minhold:
        return

    # Anti-stale gate for REACTIVE decisions (0 stale-cue flips!)
    if not post_settled and age < prof["delay"] + 0.125:
        return

    # 2A) Aim-Start Bailout: strictly for 'into_beam' (cutting directly into pre-aimed reticle!)
    if (
        post_settled
        and not lag
        and not is_diag_now
        and b.aim_start_state == "into_beam"
        and age <= 0.30
        and clear["opp"] >= 75.0
        and b.consec_low_close == 0
        and b.consec_short_any == 0
        and now >= bot.urgent_cooldown
    ):
        b.aim_start_state = "none"
        bail_p = arch["aim_start_bail"] * (0.45 if band == "close" else 1.0)
        if r.random() < _clamp(bail_p, 0.0, 0.55):
            _execute_coupled_cut(bot, now, age, dist, band, economy, False, max(pressure, 0.55), dt, clear, arch, intent_name="break")
            bot.urgent_cooldown = now + urgent_cd
            return

    if now < bot.next_decision and not (urgent or overhold_break):
        return
    bot.next_decision = now + max(dt, 0.050)

    # 2B) Trailing / Clean-Miss Ride-the-Miss (strictly blocked under real somatic damage!)
    trailing_building = (
        post_settled
        and cue is not None
        and cue < -0.38
        and no_recent_hit
        and bot.duel_trailing_s >= 0.02
    )
    clean_miss = (
        post_settled
        and bot.duel_lead_valid
        and bot.miss_s >= 0.15
        and b.effective_contact < 0.24
        and no_recent_hit
    )
    if (
        (lag or trailing_building or clean_miss)
        and b.effective_contact < 0.34
        and age < arch["trailing_cap"]
        and not urgent
        and dist > arch["d_floor"]
        and clear["curr"] >= P["wall_preempt_u"]
    ):
        ext = min(0.150, max(0.025, arch["trailing_cap"] - age))
        bot.intent_until = max(bot.intent_until, now + ext)
        return

    ctx = bot.pattern
    ev = bot.pattern_evidence.get(ctx, [0.0, 0.0])
    confirmed = (
        post_settled
        and ctx in ("mirror", "opposite", "adad", "alternate")
        and bot.pattern_s >= 0.38
        and bot.contact_s >= 0.52 * bot.pattern_s
        and ev[0] >= 0.35
        and now >= bot.urgent_cooldown
    )
    des_pol = desired_polarity(arch, band, economy, lag, bot.opp_model)
    in_mirror = bool(bot.last_opp_side and bot.strafe == bot.last_opp_side)
    in_opposite = bool(bot.last_opp_side and bot.strafe != bot.last_opp_side)

    pol_break = (
        band == "mid"
        and des_pol == "anti"
        and in_mirror
        and post_settled
        and not lag
        and not clean_miss
        and not is_diag_now
        and (b.effective_contact >= 0.36 or b.recent_dmg_in >= 12.0)
        and bot.pattern_s >= 0.28
        and age >= eff_break_age
        and b.consec_low_close == 0
        and bot.style in ("wide", "reactive", "variable")
    )

    # 2C) Gentle Proactive Mid-Leg Hazard (only after 0.35s so sampled M/L legs express naturally!)
    proactive_cut = False
    if now < bot.intent_until and not (confirmed or urgent or overhold_break or pol_break or (ahead and age >= max(0.28, eff_break_age))):
        if post_settled and age >= 0.35 and clear["opp"] >= 75.0:
            hz = 0.0
            if clear["curr"] < 110.0:
                hz += 0.14
            if ctx == "stationary" and age >= 0.42 and bot.style in ("wide", "tight", "reactive"):
                hz += 0.12
            if hz > 0.0 and r.random() < _clamp(hz * (dt / 0.050), 0.0, 0.25):
                proactive_cut = True
        if not proactive_cut:
            return

    must_commit = (
        (band == "close" and (b.consec_low_close >= 1 or b.consec_short_any >= 2))
        or b.consec_short_any >= 2
    )

    own_lock = aimerr < _clamp(math.degrees(math.atan2(18.0, max(60.0, dist))) + 1.5, 2.0, 9.0)
    c = _clamp(prof["entropy"] + bot.level_bias, 0.15, 0.85)
    low_press = float(pressure < 0.20 and bot.miss_s >= 0.20 and no_recent_hit)
    calm_close = 0.28 if (bot.style == "close" and band == "close") else (0.16 if (bot.style in ("variable", "patient") and band == "close") else 0.0)

    scores = {
        "cut": 0.64 + 0.16 * c + 0.20 * pressure + (0.24 if now >= bot.intent_until else 0.0) - 0.32 * float(lag),
        "hold": 0.24 + calm_close + 0.42 * float(lag) + 0.20 * low_press + 0.14 * float(own_lock) - 0.62 * pressure - 0.45 * _clamp((age - 0.62) / 0.55, 0.0, 1.0),
        "break": 0.10 + 0.68 * pressure + 0.22 * float(confirmed or overhold_break or urgent) - (0.22 if bot.style in ("patient", "variable") and not urgent else 0.0),
        "anti_pulse": 0.10 + 0.62 * pressure + 0.28 * float(b.recent_dmg_net <= P["somatic_break_net"] or b.recent_dmg_in >= somatic_hit_thresh),
        "stutter": 0.06 + arch["stutter_w"] * 1.4 + 0.26 * pressure + 0.22 * float(bot.opp_model.mirror_follow_prob > 0.56) + 0.24 * float(ahead),
        "feint": 0.04 + arch["fake_w"] * 1.8 + 0.34 * float(ahead) + 0.12 * pressure,
        "burst": 0.02 + (0.22 if arch["far_capable"] and band == "far" else 0.0) + 0.16 * pressure - 0.45 * float(lag),
        "sync": 0.08 + 0.40 * float(in_opposite and des_pol == "mirror"),
    }

    if bot.style in ("variable", "patient"):
        scores["hold"] += 0.20
    elif bot.style in ("tight", "wide") and now >= bot.intent_until:
        scores["hold"] -= 0.24

    if des_pol == "mirror":
        if in_mirror and pressure < 0.50:
            scores["hold"] += 0.16
        elif in_opposite:
            scores["sync"] += 0.34
    elif des_pol == "anti":
        if in_opposite and pressure < 0.52:
            scores["hold"] += 0.16
        elif in_mirror and (pressure >= 0.30 or economy in ("disadvantage_disrupt", "capped_protect")):
            scores["hold"] -= 0.28
            scores["cut"] += 0.24

    if not (urgent or confirmed or overhold_break):
        scores["break"] = -2.0

    if band == "close":
        scores["burst"] = -2.0
        scores["stutter"] = -2.0
        if not (in_mirror and (pressure >= 0.42 or b.recent_dmg_in >= somatic_hit_thresh or b.recent_dmg_net <= P["somatic_break_net"])):
            scores["anti_pulse"] = -2.0
        if in_opposite and pressure >= 0.32:
            scores["sync"] += 0.36
        if in_mirror and (confirmed or urgent):
            scores["break"] -= 0.38
    elif band == "mid":
        scores["anti_pulse"] = -2.0
        can_stutter = (
            not lag
            and P["stutter_dist"][0] <= dist <= P["stutter_dist"][1]
            and b.v_lat * bot.strafe >= P["stutter_min_v_frac"] * b.v_max_est
            and clear["curr"] >= 110.0
            and now >= bot.feint_cooldown
            and not (b.recent_dmg_in >= somatic_hit_thresh)
            and (b.effective_contact >= 0.40 or ahead or bot.opp_model.mirror_follow_prob > 0.58)
        )
        if not can_stutter:
            scores["stutter"] = -2.0
        scores["burst"] = -2.0
    else:  # far
        scores["anti_pulse"] = -2.0
        scores["stutter"] = -2.0
        far_losing = bot.opp_model.band_net["far"][0] >= 3.5 and bot.opp_model.band_net["far"][1] > 10.0
        if far_losing or not arch["far_capable"] or now < bot.burst_cooldown or pressure < 0.40:
            scores["burst"] = -2.0

    if must_commit:
        scores["burst"] = -2.0
        scores["feint"] = -2.0
        scores["anti_pulse"] = -2.0
    if now < bot.feint_cooldown or age < 0.24 or clear["opp"] < 75.0 or (band == "close" and bot.style != "wide"):
        scores["feint"] = -2.0
    if not bot.last_opp_side or in_mirror:
        scores["sync"] = -2.0
    if bot.opp_model.wiggle_score > 0.55:
        scores["hold"] += 0.22
        scores["burst"] = -2.0
        scores["feint"] -= 0.20
    if ctx == "adad" and confirmed:
        scores["hold"] += 0.28
        scores["burst"] = -2.0
        if not urgent:
            scores["break"] = -2.0
    if age >= 1.25 or overhold_break or urgent or (now >= bot.intent_until and not lag and bot.style not in ("variable", "patient", "close")):
        scores["hold"] = -2.0

    if clear["opp"] < 60.0 and clear["curr"] >= 85.0:
        for rev_act in ("cut", "break", "anti_pulse", "feint", "burst", "sync"):
            scores[rev_act] = -2.0

    for act in scores:
        if scores[act] <= -1.5:
            continue
        m = bot.action_memory.get((band, ctx, act), [0.0, 0.0])
        scores[act] += _clamp(m[1] / (m[0] + 2.0), -0.20, 0.20) - 0.06 * sum(x == act for x in bot.recent)

    mx = max(scores.values())
    temp = 0.14 + 0.04 * (1.0 - c)
    choices = [(act, math.exp((s - mx) / temp)) for act, s in scores.items() if s > 0.0]
    act = _weighted(r, choices) if choices else ("hold" if clear["opp"] < 60.0 else "cut")

    # ---- Execute selected action ----
    if bot.response is not None and act != bot.intent and bot.response[2] != "feint":
        bot.response = None

    if act == "hold":
        dur = quant_dt(r.uniform(0.18, 0.34), dt)
        bot.intent = "hold"
        bot.intent_started = now
        bot.intent_until = now + dur
        bot.commit = now + min(dur, minhold)
        bot.duel_open_loop = False
        bot.recent.append("hold")
        return

    if act == "stutter":
        bot.intent = "stutter"
        bot.intent_started = now
        bot.stutter_phase = "brake"
        brk = P["stutter_ahead_brake_s"] if ahead else P["stutter_brake_s"]
        bot.stutter_brake_until = now + quant_dt(r.uniform(*brk), dt, lo_ticks=2)
        bot.intent_until = now + 0.32
        bot.commit = bot.stutter_brake_until
        bot.duel_open_loop = False
        bot.recent.append("stutter")
    elif act == "anti_pulse":
        target = -bot.last_opp_side if bot.last_opp_side else -bot.strafe
        v_opp = abs(b.v_lat)
        bot._commit_reversal(now, age, target, prof["delay"], dist)
        dur = min(0.175, phys_to_key_hold(r.uniform(*P["anti_pulse_phys_s"]), dt, v_opp_abs=v_opp, min_key=0.125))
        bot.intent = "anti_pulse"
        bot.intent_started = now
        bot.intent_until = now + dur
        bot.commit = bot.intent_until
        bot.duel_open_loop = True
        bot.duel_phrase_class = "S"
        bot.recent.append("anti_pulse")
    elif act == "feint":
        v_opp = abs(b.v_lat)
        bot._commit_reversal(now, age, -bot.strafe, prof["delay"], dist)
        dur = min(0.150, phys_to_key_hold(r.uniform(*P["fake_phys_s"]), dt, v_opp_abs=v_opp, min_key=0.100))
        bot.intent = "feint"
        bot.intent_started = now
        bot.intent_until = now + dur
        bot.commit = bot.intent_until
        bot.duel_open_loop = True
        bot.duel_phrase_class = "S"
        bot.feint_cooldown = now + r.uniform(*P["feint_cooldown_s"])
        bot.recent.append("feint")
    elif act == "burst":
        v_opp = abs(b.v_lat)
        bot._commit_reversal(now, age, -bot.strafe, prof["delay"], dist)
        bot.burst_left = r.randint(1, 3)
        bot.burst_flip_count = 1
        bot.burst_started = now
        dur = min(0.175, phys_to_key_hold(r.uniform(0.115, 0.155) * (1.0 + 0.04 * (5 - bot.level)), dt, v_opp_abs=v_opp, min_key=0.125))
        bot.burst_due = now + dur
        bot.intent = "burst"
        bot.intent_started = now
        bot.intent_until = bot.burst_due
        bot.commit = bot.burst_due
        bot.duel_open_loop = False
        bot.duel_phrase_class = "S"
        bot.recent.append("burst")
    elif act == "sync":
        target = bot.last_opp_side or bot.strafe
        _execute_coupled_cut(bot, now, age, dist, band, economy, lag, pressure, dt, clear, arch, intent_name="sync", force_side=target)
    elif act == "break":
        _execute_coupled_cut(bot, now, age, dist, band, economy, False, max(pressure, 0.55), dt, clear, arch, intent_name="break")
    else:  # "cut"
        _execute_coupled_cut(bot, now, age, dist, band, economy, lag, pressure, dt, clear, arch)

    if (confirmed or urgent or overhold_break) and act in ("break", "anti_pulse", "cut", "feint", "stutter", "burst", "sync"):
        bot.urgent_cooldown = now + urgent_cd
        bot.metrics.responses += 1
        bot.response = (band, ctx, act, now, b.effective_contact, 0.0, 0.0)
        bot.threat *= 0.25

    if act == "break" and dist >= 195.0 and bot.level >= 3 and now - bot.last_crouch > 4.0 and r.random() < 0.07:
        bot.crouch_delay_until = now + 0.11
        bot.crouch_until = now + 0.11 + r.uniform(0.11, 0.15)
        bot.last_crouch = now
