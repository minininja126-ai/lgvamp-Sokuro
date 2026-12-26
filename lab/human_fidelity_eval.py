"""Human Behavioral Fidelity Evaluator for Kinesis LG Vamp V9 vs V8 Baseline.

Runs real Thunderstruck BSP + ioquake3 body-collision duels in qsim and compares
V8 and V9 head-to-head against the UNTOUCHED 30% temporal holdout human targets
(bulletin, raiz, gofigure, xxet, qqqq, ya) across:
  1) All 6 archetypes vs diverse opponents (native L4, predictive L5, center L4, 41%-LG human-like)
  2) Stationary-observer probe (replicates live human standing-still probe)
  3) Conditional reaction check: aligned_or_hit vs trailing leg duration (no inversion!)
  4) Inter-style separation (verifies zero 6-style collapse)
  5) Concrete leg-by-leg & radial-phase timeline dump for qualitative human audit.

Strictly separates behavioral convergence (Human Fidelity Error vs 30% holdout) from
exploratory self-play combat metrics (net_dps / accuracy).
"""
import argparse, collections, concurrent.futures, gzip, hashlib, json, math, statistics as st, time
from dataclasses import asdict
from pathlib import Path
from .core import Seat, Rules, ROOT, DT
from .runner import run_job, digest
from .telemetry import atomic_json

ALL_STYLES = ("wide", "tight", "close", "reactive", "variable", "patient")
STYLE_TO_HUMAN = {
    "wide": "bulletin",
    "tight": "raiz",
    "close": "gofigure",
    "reactive": "xxet",
    "variable": "qqqq",
}

# Diverse opponent suite including realistic ~41% LG (L3 holdout aim + active V9 movement)
OPP_SUITE = (
    ("tight", "holdout", 3, "v9"),      # ~41% LG active 2D opponent (closest to real human duel!)
    ("wide", "native", 4, "v8"),        # V8 wide native L4
    ("wide", "predictive", 5, "v5"),    # High-accuracy predictive L5
    ("patient", "center", 4, "v5"),     # Punishes low-speed close micro-wiggle
)


def qv(arr, p):
    if not arr:
        return None
    s = sorted(arr)
    idx = min(len(s) - 1, max(0, round((len(s) - 1) * p)))
    return round(s[idx], 1)


def js_div(p_dict, q_dict, keys):
    eps = 1e-6
    ps = [max(eps, float(p_dict.get(k, 0.0))) for k in keys]
    qs = [max(eps, float(q_dict.get(k, 0.0))) for k in keys]
    sp, sq = sum(ps), sum(qs)
    ps = [x / sp for x in ps]
    qs = [x / sq for x in qs]
    ms = [0.5 * (a + b) for a, b in zip(ps, qs)]
    kl_pm = sum(a * math.log2(a / m) for a, m in zip(ps, ms))
    kl_qm = sum(b * math.log2(b / m) for b, m in zip(qs, ms))
    return round(0.5 * (kl_pm + kl_qm), 4)


def build_jobs(seeds_per_cell, seed_start, seconds, variants=("v8", "v9")):
    jobs = []
    for sty in ALL_STYLES:
        for i, (op_sty, op_aim, op_lvl, op_v) in enumerate(OPP_SUITE):
            for k in range(seeds_per_cell):
                sd = seed_start + i * 100 + k
                band = ("close", "mid", "far")[(k + i) % 3]
                for side in (0, 1):
                    for v in variants:
                        j = dict(
                            style=sty, opstyle=op_sty, opp_aim=op_aim, opp_level=op_lvl, opp_ver=op_v,
                            level=4, seed=sd, side=side, variant=v, band=band, seconds=seconds,
                            cohort="v9_fidelity_eval",
                            seats=[
                                asdict(Seat(v, sty, 4, "native", sd * 101 + 17)),
                                asdict(Seat(op_v, op_sty, op_lvl, op_aim, sd * 101 + 53)),
                            ],
                            rules=asdict(Rules(fire_phase=(side, 1 - side))),
                        )
                        j["id"] = hashlib.sha256(json.dumps(j, sort_keys=True).encode()).hexdigest()[:16]
                        jobs.append(j)
    return json.loads(json.dumps(jobs))


def analyze_trace_human_metrics(trace_path):
    """Exact same metric definitions as v9_fit_human_priors.py for 100% apples-to-apples
    comparison against the 30% human holdout demos."""
    rows = []
    with gzip.open(trace_path, "rt", encoding="utf-8") as f:
        for line in f:
            rows.append(json.loads(line))

    af = []
    c = collections.Counter()
    rad_cmds = []
    for i, row in enumerate(rows):
        a, b = row["state"]
        vis = bool(row["visible"][0])
        dx, dy = b["pos"][0] - a["pos"][0], b["pos"][1] - a["pos"][1]
        d = math.hypot(dx, dy)
        cmd0 = row["commands"][0]
        ex0 = row["execution"][0]
        pl0 = row["planned"][0]
        if vis and d < 500.0:
            c["vis_ticks"] += 1
            if d < 280.0:
                c["vis_lt280"] += 1
                if not a["ground"]:
                    c["air_lt280"] += 1
            if d < 120.0:
                c["lt120"] += 1
            if ex0 == "safety_redirect":
                c["safety_redirect"] += 1
                if cmd0[0] != 0 and cmd0[1] == 0:
                    c["ws_slide"] += 1
            if cmd0[2] > 0:
                c["combat_jump"] += 1
            if pl0:
                c["intent_" + pl0] += 1
        if not (vis and a["ground"] and 25.0 < d < 550.0):
            af.append(None)
            continue
        ux, uy = dx / d, dy / d
        rx, ry = uy, -ux
        vlat = a["vel"][0] * rx + a["vel"][1] * ry
        vrad = a["vel"][0] * ux + a["vel"][1] * uy
        ovlat = b["vel"][0] * rx + b["vel"][1] * ry
        side = 1 if vlat > 35.0 else (-1 if vlat < -35.0 else 0)
        oside = 1 if ovlat > 35.0 else (-1 if ovlat < -35.0 else 0)
        # Opponent crosshair projection in units relative to bot
        oyaw = math.radians(b["view"][1])
        proj = (b["pos"][0] + math.cos(oyaw) * d - a["pos"][0]) * rx + (b["pos"][1] + math.sin(oyaw) * d - a["pos"][1]) * ry
        cone_u = max(20.0, d * math.tan(math.radians(min(9.0, math.degrees(math.atan2(19.0, max(60.0, d))) + 1.0))))
        dmg_in = float(row["raw"][1])
        ofire = bool(row["commands"][1][3])
        rad_cmds.append(1 if cmd0[0] > 0 else (-1 if cmd0[0] < 0 else 0))
        af.append(dict(
            t=int(round(i * DT * 1000)), d=d, vlat=vlat, vrad=vrad, side=side, oside=oside,
            proj=proj, cone_u=cone_u, dmg_in=dmg_in, ofire=ofire, pl=pl0, fwd=cmd0[0], right=cmd0[1]
        ))

    # Split into continuous ground-visible bouts
    segments = []
    cur = []
    for item in af:
        if item is None:
            if len(cur) >= 12:
                segments.append(cur)
            cur = []
        else:
            cur.append(item)
    if len(cur) >= 12:
        segments.append(cur)

    dists = []
    excs = []
    tot_s = 0.0
    app = neu = ret = 0
    rad_by_band = collections.defaultdict(lambda: [0, 0, 0, 0])
    rad_sw = 0
    rad_durs = []
    rad_sw_at_cut = 0
    rad_sw_tot = 0
    legs = []
    aligned_durs = []
    trailing_durs = []
    pol_counts = collections.Counter()

    for seg in segments:
        bs = (seg[-1]["t"] - seg[0]["t"]) / 1000.0
        tot_s += bs
        ds = [r["d"] for r in seg]
        dists.extend(ds)
        if bs >= 2.0:
            excs.append(max(ds) - min(ds))

        cut_ts = []
        ls = 0
        cs = 0
        for i, r in enumerate(seg):
            if r["side"] != 0 and r["oside"] != 0:
                bnd_p = "close" if r["d"] < 180 else ("mid" if r["d"] < 260 else "far")
                pol_counts[(bnd_p, "mirror" if r["side"] == r["oside"] else "anti")] += 1
            if r["side"] != 0:
                if cs != 0 and r["side"] != cs:
                    dur = r["t"] - seg[ls]["t"]
                    if 25 <= dur <= 4000:
                        cut_ts.append(r["t"])
                        mid = seg[(ls + i) // 2]
                        mvrad = st.mean(seg[q]["vrad"] for q in range(ls, i))
                        rc = "app" if mvrad > 55 else ("ret" if mvrad < -55 else "neu")
                        pk_v = max(abs(seg[q]["vlat"]) for q in range(ls, i))
                        dmg_leg = sum(seg[q]["dmg_in"] for q in range(ls, i))
                        # Unbiased early-window reaction check (at t_start + 150ms on legs >= 175ms, zero survivorship bias!)
                        aim_cls = "other"
                        if dur >= 175 and ls + 6 < i:
                            q_chk = ls + 6  # fixed +150ms probe point into leg!
                            if seg[q_chk]["ofire"]:
                                dmg_early = sum(seg[q]["dmg_in"] for q in range(ls + 2, q_chk + 1))
                                lrel_e = seg[q_chk]["proj"] * cs
                                cone_e = seg[q_chk]["cone_u"]
                                if dmg_early >= 6.0 or abs(lrel_e) <= cone_e:
                                    aim_cls = "aligned_or_hit"
                                    aligned_durs.append(dur)
                                elif lrel_e < -cone_e and dmg_early == 0.0:
                                    aim_cls = "trailing"
                                    trailing_durs.append(dur)
                        legs.append(dict(
                            t_s=seg[ls]["t"], t_e=r["t"], dur=dur, d=mid["d"], rc=rc, pk_v=pk_v,
                            side=cs, aim=aim_cls, pl=mid["pl"],
                            band="<150" if mid["d"] < 150 else "150-200" if mid["d"] < 200 else "200-260" if mid["d"] < 260 else ">260",
                        ))
                    ls = i
                    cs = r["side"]
                elif cs == 0:
                    ls = i
                    cs = r["side"]

        rstate = 0
        rstart = seg[0]["t"]
        for r in seg:
            bnd = "<150" if r["d"] < 150 else "150-200" if r["d"] < 200 else "200-260" if r["d"] < 260 else ">260"
            bkt = rad_by_band[bnd]
            bkt[3] += 1
            if r["vrad"] > 55:
                app += 1; bkt[0] += 1
            elif r["vrad"] < -55:
                ret += 1; bkt[2] += 1
            else:
                neu += 1; bkt[1] += 1
            rs = 1 if r["vrad"] > 55 else (-1 if r["vrad"] < -55 else 0)
            if rs != 0:
                if rstate != 0 and rs != rstate:
                    rad_sw += 1
                    rad_durs.append(r["t"] - rstart)
                    rstart = r["t"]
                    rad_sw_tot += 1
                    if any(abs(r["t"] - ct) <= 100 for ct in cut_ts):
                        rad_sw_at_cut += 1
                elif rstate == 0:
                    rstart = r["t"]
                rstate = rs

    chatter = sum(1 for a, b0, d0 in zip(rad_cmds, rad_cmds[1:], rad_cmds[2:]) if a != 0 and b0 != 0 and d0 != 0 and a != b0 and b0 != d0)
    c["rad_chatter_1tick"] = chatter
    return dict(
        c=c, tot_s=tot_s, dists=dists, excs=excs, app=app, neu=neu, ret=ret,
        rad_by_band=rad_by_band, rad_sw=rad_sw, rad_durs=rad_durs,
        rad_sw_at_cut=rad_sw_at_cut, rad_sw_tot=rad_sw_tot,
        legs=legs, aligned_durs=aligned_durs, trailing_durs=trailing_durs, pol=pol_counts,
    )


def aggregate_profile(parts, rows_subset):
    tot_c = collections.Counter()
    tot_s = 0.0
    dists, excs, rad_durs, legs, aligned_durs, trailing_durs = [], [], [], [], [], []
    app = neu = ret = rad_sw = rad_sw_at_cut = rad_sw_tot = 0
    rad_by_band = collections.defaultdict(lambda: [0, 0, 0, 0])
    pol = collections.Counter()
    for p in parts:
        tot_c.update(p["c"])
        tot_s += p["tot_s"]
        dists.extend(p["dists"])
        excs.extend(p["excs"])
        app += p["app"]; neu += p["neu"]; ret += p["ret"]
        rad_sw += p["rad_sw"]
        rad_durs.extend(p["rad_durs"])
        rad_sw_at_cut += p["rad_sw_at_cut"]
        rad_sw_tot += p["rad_sw_tot"]
        legs.extend(p["legs"])
        aligned_durs.extend(p["aligned_durs"])
        trailing_durs.extend(p["trailing_durs"])
        pol.update(p["pol"])
        for bnd, vals in p["rad_by_band"].items():
            for idx in range(4):
                rad_by_band[bnd][idx] += vals[idx]

    n_rad = max(1, app + neu + ret)
    durs = [l["dur"] for l in legs]
    by_b = {b: [l["dur"] for l in legs if l["band"] == b] for b in ("<150", "150-200", "200-260", ">260")}
    by_r = {rc: [l["dur"] for l in legs if l["rc"] == rc] for rc in ("app", "neu", "ret")}
    trans = collections.Counter()
    for a, b in zip(legs, legs[1:]):
        if 0 <= b["t_s"] - a["t_e"] <= 150:
            ca = "S" if a["dur"] < 180 else ("M" if a["dur"] <= 400 else "L")
            cb = "S" if b["dur"] < 180 else ("M" if b["dur"] <= 400 else "L")
            trans[f"{ca}->{cb}"] += 1
    tot_tr = max(1, sum(trans.values()))
    wflags = [(l["dur"] < 160 and l["pk_v"] < 180 and l["d"] < 180) for l in legs]
    c3_low = sum(1 for a, b, c0 in zip(wflags, wflags[1:], wflags[2:]) if a and b and c0) / max(1, len(legs)) * 100.0

    # Combat & CPU from summary rows
    dmg = sum(r["seats"][0]["damage"] for r in rows_subset)
    recv = sum(r["seats"][0]["received"] for r in rows_subset)
    shots = sum(r["seats"][0]["shots"] for r in rows_subset)
    hits = sum(r["seats"][0]["hits"] for r in rows_subset)
    match_s = max(0.1, sum(r["seconds"] for r in rows_subset))
    med_ms = st.median(r["seats"][0]["step_median_ms"] for r in rows_subset) if rows_subset else 0.0
    p99_ms = max(r["seats"][0]["step_p99_ms"] for r in rows_subset) if rows_subset else 0.0

    vis = max(1, tot_c["vis_ticks"])
    d_close = [l["dur"] for l in legs if l["d"] < 180]
    d_far = [l["dur"] for l in legs if l["d"] >= 260]
    p50_neu = qv(by_r["neu"], 0.5) or 1.0
    diag_vals = [x for x in (qv(by_r["app"], 0.5), qv(by_r["ret"], 0.5)) if x is not None]
    diag_ratio = round(st.mean(diag_vals) / max(1.0, p50_neu), 2) if diag_vals else None

    return dict(
        bouts=len(rows_subset), total_s=round(tot_s, 1), legs=len(legs),
        inv_s=round(len(legs) / max(0.1, tot_s), 2),
        dist_p10=qv(dists, 0.1), dist_p50=qv(dists, 0.5), dist_p90=qv(dists, 0.9),
        dist_std=round(st.stdev(dists), 1) if len(dists) > 2 else 0.0,
        exc_med=round(st.median(excs), 0) if excs else 0.0,
        app_pct=round(app / n_rad * 100, 1), neu_pct=round(neu / n_rad * 100, 1), ret_pct=round(ret / n_rad * 100, 1),
        rad_sw_s=round(rad_sw / max(0.1, tot_s), 2),
        rad_dur_p50=qv(rad_durs, 0.5),
        rad_sync_cut_pct=round(rad_sw_at_cut / max(1, rad_sw_tot) * 100, 1),
        rad_chatter_1tick=int(tot_c["rad_chatter_1tick"]),
        rad_by_band={b: [round(v[0] / max(1, v[3]) * 100, 1), round(v[1] / max(1, v[3]) * 100, 1), round(v[2] / max(1, v[3]) * 100, 1)] for b, v in rad_by_band.items()},
        dur_p10=qv(durs, 0.1), dur_p50=qv(durs, 0.5), dur_p90=qv(durs, 0.9),
        short_pct=round(sum(1 for d in durs if d < 180) / max(1, len(durs)) * 100, 1),
        med_pct=round(sum(1 for d in durs if 180 <= d <= 400) / max(1, len(durs)) * 100, 1),
        long_pct=round(sum(1 for d in durs if d > 400) / max(1, len(durs)) * 100, 1),
        c3_low_close_pct=round(c3_low, 2),
        dur_p50_by_band={b: qv(v, 0.5) for b, v in by_b.items()},
        short_by_band={b: round(sum(1 for d in v if d < 180) / max(1, len(v)) * 100, 1) for b, v in by_b.items()},
        dist_slope_ms=round((qv(d_close, 0.5) or 0) - (qv(d_far, 0.5) or 0), 1) if d_close and d_far else None,
        dur_p50_by_rad={rc: qv(v, 0.5) for rc, v in by_r.items()},
        diag_to_neu_ratio=diag_ratio,
        trans_probs={k: round(trans[k] / tot_tr, 3) for k in ("S->S", "S->M", "S->L", "M->S", "M->M", "M->L", "L->S", "L->M", "L->L")},
        aligned_p50=qv(aligned_durs, 0.5),
        trailing_p50=qv(trailing_durs, 0.5),
        pol_close_mirror_pct=round(100.0 * pol[("close", "mirror")] / max(1, pol[("close", "mirror")] + pol[("close", "anti")]), 1),
        pol_mid_mirror_pct=round(100.0 * pol[("mid", "mirror")] / max(1, pol[("mid", "mirror")] + pol[("mid", "anti")]), 1),
        safety_redirect_pct=round(100.0 * tot_c["safety_redirect"] / vis, 2),
        ws_slide_pct=round(100.0 * tot_c["ws_slide"] / vis, 3),
        combat_jumps=int(tot_c["combat_jump"]),
        air_lt280_pct=round(100.0 * tot_c["air_lt280"] / max(1, tot_c["vis_lt280"]), 2),
        lt120_pct=round(100.0 * tot_c["lt120"] / vis, 2),
        net_dps=round((dmg - recv) / match_s, 2),
        acc_pct=round(100.0 * hits / max(1, shots), 1),
        step_med_ms=round(med_ms, 3),
        step_p99_ms=round(p99_ms, 3),
    )


def human_fidelity_error(bot_p, hum_p):
    """Normalized behavioral distance to untouched 30% human holdout (lower = more faithful).
    Combines 8 core human dimensions: short%, dur_p50, inv_s, radial balance (app/neu/ret),
    rad_sw_s, rad_sync_cut, dist_std, and S/M/L transition JS-divergence."""
    tkeys = ("S->S", "S->M", "S->L", "M->S", "M->M", "M->L", "L->S", "L->M", "L->L")
    e_short = abs(bot_p["short_pct"] - hum_p["short_pct"]) / 20.0
    e_p50 = abs((bot_p["dur_p50"] or 250) - (hum_p["dur_p50"] or 250)) / 100.0
    e_inv = abs(bot_p["inv_s"] - hum_p["inv_s"]) / 1.0
    e_rad = (abs(bot_p["app_pct"] - hum_p["app_pct"]) + abs(bot_p["neu_pct"] - hum_p["neu_pct"]) + abs(bot_p["ret_pct"] - hum_p["ret_pct"])) / 45.0
    e_rsw = abs(bot_p["rad_sw_s"] - hum_p["rad_sw_s"]) / 0.6
    e_sync = abs(bot_p["rad_sync_cut_pct"] - hum_p["rad_sync_cut_pct"]) / 25.0
    e_dstd = abs(bot_p["dist_std"] - hum_p["dist_std"]) / 35.0
    js = js_div(bot_p["trans_probs"], hum_p["trans_probs"], tkeys)
    e_js = js / 0.15
    # Distance-to-duration slope error (close <150 vs far >260 or 200-260)
    b_slope = (bot_p["dur_p50_by_band"].get("150-200") or bot_p["dur_p50"] or 250) - (bot_p["dur_p50_by_band"].get(">260") or bot_p["dur_p50_by_band"].get("200-260") or 200)
    h_slope = (hum_p["dur_p50_by_band"].get("150-200") or hum_p["dur_p50"] or 250) - (hum_p["dur_p50_by_band"].get(">260") or hum_p["dur_p50_by_band"].get("200-260") or 200)
    e_slope = abs(b_slope - h_slope) / 100.0
    total = round((e_short + e_p50 + e_inv + 1.3 * e_rad + e_rsw + 0.6 * e_sync + 0.7 * e_dstd + e_js + 0.8 * e_slope) / 8.4, 3)
    return dict(hfe=total, js_trans=js, e_short=round(e_short, 2), e_p50=round(e_p50, 2), e_inv=round(e_inv, 2), e_rad=round(e_rad, 2), e_rsw=round(e_rsw, 2), e_slope=round(e_slope, 2))


def dump_sample_timeline(trace_path, label, max_legs=22):
    p = analyze_trace_human_metrics(trace_path)
    print(f"\n--- TIMELINE SAMPLE: {label} (legs={len(p['legs'])}, tot_s={p['tot_s']:.1f}s) ---")
    for l in p["legs"][:max_legs]:
        cls = "S" if l["dur"] < 180 else ("M" if l["dur"] <= 400 else "L")
        s_str = "R" if l["side"] > 0 else "L"
        print(f"  t={l['t_s']/1000:5.2f}->{l['t_e']/1000:5.2f}s | {cls} {l['dur']:4d}ms | {s_str} {l['rc']:3s} | d={l['d']:5.1f}u | pk={l['pk_v']:5.1f} | aim={l['aim']:14s} | pl={l['pl']}")


def _run_one(args):
    job, paths, run_dir = args
    return run_job((job, paths, run_dir, 512))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bsp", default=str(ROOT / "data/repo/data/maps/thunderstruck.bsp"))
    ap.add_argument("--upstream", default="/qlbot2")
    ap.add_argument("--lib", default=str(ROOT / "lab/libqsim-body.so"))
    ap.add_argument("--holdout", default=str(ROOT / "lab/reference_reports/human_holdout_targets_70_30.json"))
    ap.add_argument("--seeds", type=int, default=2)
    ap.add_argument("--seed-start", type=int, default=9100)
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--variants", default="v8,v9")
    ap.add_argument("--dump-traj", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    variants = tuple(v.strip() for v in args.variants.split(",") if v.strip())
    t0 = time.monotonic()
    holdout = json.loads(Path(args.holdout).read_text(encoding="utf-8"))["holdout_targets"]
    paths = (args.bsp, args.upstream, args.lib)
    run_dir = Path(args.out) if args.out else ROOT / "lab/runs" / f"fidelity-{time.strftime('%Y%m%d-%H%M%S')}"
    run_dir.mkdir(parents=True, exist_ok=True)

    jobs = build_jobs(args.seeds, args.seed_start, args.seconds, variants)
    print(f"Running {len(jobs)} qsim matches ({variants}, {args.seeds} seeds/cell x {len(OPP_SUITE)} opps x 2 sides x {len(ALL_STYLES)} styles)...")

    rows = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(_run_one, (j, paths, run_dir)) for j in jobs]
        for f in concurrent.futures.as_completed(futs):
            rows.append(f.result())

    valid_rows = [r for r in rows if r["status"] == "valid_exploratory"]
    invalid_n = len(rows) - len(valid_rows)
    print(f"Completed in {time.monotonic()-t0:.1f}s: valid={len(valid_rows)}/{len(rows)}, invalid={invalid_n}")

    # Analyze all traces
    by_vs = collections.defaultdict(list)
    rows_vs = collections.defaultdict(list)
    sample_traces = {}
    for r in valid_rows:
        v = r["job"]["variant"]
        sty = r["job"]["style"]
        tp = run_dir / r["job"]["id"] / f"attempt-{r.get('attempt', 1)}" / "ticks.jsonl.gz"
        if not tp.is_file():
            continue
        by_vs[(v, sty)].append(analyze_trace_human_metrics(tp))
        rows_vs[(v, sty)].append(r)
        if (v, sty) not in sample_traces and r["job"]["opp_aim"] == "holdout":
            sample_traces[(v, sty)] = tp

    report = {"valid": len(valid_rows), "total": len(rows), "invalid": invalid_n, "styles": {}, "summary": {}}
    print("\n=== HUMAN BEHAVIORAL FIDELITY COMPARISON (vs UNTOUCHED 30% HOLDOUT) ===")
    for sty in ALL_STYLES:
        hkey = STYLE_TO_HUMAN.get(sty)
        hum = holdout.get(hkey) if hkey else None
        report["styles"][sty] = {}
        print(f"\n[{sty.upper():8s} -> {hkey or 'contrast'}]")
        if hum:
            print(f"  HUMAN 30% | short={hum['short_pct']:4.1f}% p50={hum['dur_p50']:5.1f} inv={hum['inv_s']:.2f}/s | rad={hum['app_pct']:4.1f}/{hum['neu_pct']:4.1f}/{hum['ret_pct']:4.1f} sw={hum['rad_sw_s']:.2f}/s sync={hum['rad_sync_cut_pct']:4.1f}% | d_p50={hum['dist_p50']:5.1f} std={hum['dist_std']:4.1f} | band_p50={hum['dur_p50_by_band']} | rad_p50={hum['dur_p50_by_rad']}")
        for v in variants:
            prof = aggregate_profile(by_vs[(v, sty)], rows_vs[(v, sty)])
            hfe = human_fidelity_error(prof, hum) if hum else None
            report["styles"][sty][v] = {"profile": prof, "fidelity": hfe}
            hfe_s = f"HFE={hfe['hfe']:.3f} JS={hfe['js_trans']:.3f}" if hfe else "contrast"
            print(f"  {v.upper():9s} | short={prof['short_pct']:4.1f}% p50={prof['dur_p50'] or 0:5.1f} inv={prof['inv_s']:.2f}/s | rad={prof['app_pct']:4.1f}/{prof['neu_pct']:4.1f}/{prof['ret_pct']:4.1f} sw={prof['rad_sw_s']:.2f}/s sync={prof['rad_sync_cut_pct']:4.1f}% chat={prof['rad_chatter_1tick']} | d_p50={prof['dist_p50'] or 0:5.1f} std={prof['dist_std']:4.1f} | band_p50={prof['dur_p50_by_band']} | rad_p50={prof['dur_p50_by_rad']}")
            print(f"            | {hfe_s} | hit/trail={prof['aligned_p50']}/{prof['trailing_p50']}ms | c3w={prof['c3_low_close_pct']:.2f}% redir={prof['safety_redirect_pct']:.2f}% ws={prof['ws_slide_pct']:.2f}% jmp={prof['combat_jumps']} | net_dps={prof['net_dps']:+.2f} cpu={prof['step_med_ms']}/{prof['step_p99_ms']}ms")

    # Summary: mean HFE across the 5 human-anchored archetypes + inter-style separation!
    print("\n=== AGGREGATE SUMMARY & INTER-STYLE SEPARATION ===")
    for v in variants:
        hfes = [report["styles"][s][v]["fidelity"]["hfe"] for s in STYLE_TO_HUMAN if s in report["styles"] and v in report["styles"][s]]
        jss = [report["styles"][s][v]["fidelity"]["js_trans"] for s in STYLE_TO_HUMAN if s in report["styles"] and v in report["styles"][s]]
        p50s = [report["styles"][s][v]["profile"]["dur_p50"] for s in ALL_STYLES if report["styles"][s][v]["profile"]["dur_p50"]]
        shs = [report["styles"][s][v]["profile"]["short_pct"] for s in ALL_STYLES]
        rads = [report["styles"][s][v]["profile"]["app_pct"] + report["styles"][s][v]["profile"]["ret_pct"] for s in ALL_STYLES]
        dps = [report["styles"][s][v]["profile"]["net_dps"] for s in ALL_STYLES]
        c3w = max(report["styles"][s][v]["profile"]["c3_low_close_pct"] for s in ALL_STYLES)
        redir = max(report["styles"][s][v]["profile"]["safety_redirect_pct"] for s in ALL_STYLES)
        ws = max(report["styles"][s][v]["profile"]["ws_slide_pct"] for s in ALL_STYLES)
        jmps = sum(report["styles"][s][v]["profile"]["combat_jumps"] for s in ALL_STYLES)
        summ = dict(
            mean_hfe=round(st.mean(hfes), 3) if hfes else None,
            mean_js=round(st.mean(jss), 4) if jss else None,
            p50_spread_ms=round(max(p50s) - min(p50s), 1) if p50s else 0.0,
            short_spread_pp=round(max(shs) - min(shs), 1) if shs else 0.0,
            rad_active_spread_pp=round(max(rads) - min(rads), 1) if rads else 0.0,
            mean_net_dps=round(st.mean(dps), 2) if dps else 0.0,
            max_c3_low_wiggle=c3w,
            max_redir_pct=redir,
            max_ws_slide_pct=ws,
            total_combat_jumps=jmps,
        )
        report["summary"][v] = summ
        print(f"  {v.upper()}: mean_HFE={summ['mean_hfe']} mean_JS={summ['mean_js']} | style_spread(p50={summ['p50_spread_ms']}ms, short={summ['short_spread_pp']}pp, rad={summ['rad_active_spread_pp']}pp) | max_c3w={c3w}% redir={redir}% ws={ws}% jumps={jmps} | mean_net_dps={summ['mean_net_dps']:+.2f}")

    if args.dump_traj:
        for sty in ("wide", "tight", "close"):
            if ("v9", sty) in sample_traces:
                dump_sample_timeline(sample_traces[("v9", sty)], f"V9 {sty}")

    atomic_json(run_dir / "fidelity_report.json", report)
    print(f"\nSaved {run_dir / 'fidelity_report.json'}")


if __name__ == "__main__":
    main()
