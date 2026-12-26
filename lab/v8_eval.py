"""Pre-registered V7 vs V8 evaluation in qsim (real Thunderstruck BSP + body collision).
Measures kinematic hygiene (7+ human-grounded metrics) alongside exploratory combat
outcomes across all 6 archetypes, 5 structurally distinct opponents, and mix L1-L5.
Does NOT optimize hyperparameters on validation seeds; never promotes without human A/B.
"""
import argparse, collections, concurrent.futures, gzip, hashlib, json, math, random, statistics as st, time
from dataclasses import asdict
from pathlib import Path
from .core import Seat, Rules, ROOT, DT
from .runner import run_job, digest
from .telemetry import atomic_json
from .qsim_adapter import BACKEND

OPP_SUITE = (
    ("wide", "predictive", 5, "v5"),
    ("patient", "center", 4, "v5"),
    ("reactive", "rhythm", 5, "v5"),
    ("variable", "reactive", 2, "v5"),
    ("tight", "native", 4, "v7"),
)

ALL_STYLES = ("wide", "tight", "close", "reactive", "variable", "patient")


def build_jobs(mode, seeds_per_cell, seed_start, seconds):
    out = []
    if mode == "styles":
        for sty in ALL_STYLES:
            for i, (op, aim, lvl, opp_v) in enumerate(OPP_SUITE):
                for k in range(seeds_per_cell):
                    sd = seed_start + i * 100 + k
                    band = ("close", "mid", "far")[(k + i) % 3]
                    for side in (0, 1):
                        for v in ("v7", "v8"):
                            j = dict(
                                style=sty, opstyle=op, opp_aim=aim, opp_level=lvl, level=4,
                                seed=sd, side=side, variant=v, band=band, seconds=seconds,
                                cohort="v8_styles_eval",
                                seats=[
                                    asdict(Seat(v, sty, 4, "native", sd * 101 + 11)),
                                    asdict(Seat(opp_v, op, lvl, aim, sd * 101 + 33)),
                                ],
                                rules=asdict(Rules(fire_phase=(side, 1 - side))),
                            )
                            j["id"] = hashlib.sha256(json.dumps(j, sort_keys=True).encode()).hexdigest()[:16]
                            out.append(j)
    elif mode == "mix_levels":
        mix_opps = (
            ("wide", "predictive", 5, "v5"),
            ("patient", "center", 4, "v5"),
            ("variable", "reactive", 2, "v5"),
        )
        for lvl in range(1, 6):
            for i, (op, aim, op_lvl, opp_v) in enumerate(mix_opps):
                for k in range(seeds_per_cell):
                    sd = seed_start + lvl * 1000 + i * 100 + k
                    band = ("close", "mid", "far")[(k + i) % 3]
                    for side in (0, 1):
                        for v in ("v7", "v8"):
                            j = dict(
                                style="mix", opstyle=op, opp_aim=aim, opp_level=op_lvl, level=lvl,
                                seed=sd, side=side, variant=v, band=band, seconds=seconds,
                                cohort="v8_mix_levels",
                                seats=[
                                    asdict(Seat(v, "mix", lvl, "native", sd * 101 + 11)),
                                    asdict(Seat(opp_v, op, op_lvl, aim, sd * 101 + 33)),
                                ],
                                rules=asdict(Rules(fire_phase=(side, 1 - side))),
                            )
                            j["id"] = hashlib.sha256(json.dumps(j, sort_keys=True).encode()).hexdigest()[:16]
                            out.append(j)
    return json.loads(json.dumps(out))


def pct(xs, q):
    if not xs:
        return None
    a = sorted(xs)
    x = (len(a) - 1) * q
    i = math.floor(x)
    return a[i] if i == len(a) - 1 else a[i] + (a[i + 1] - a[i]) * (x - i)


def bootstrap_ci(values):
    if len(values) < 2:
        return [None, None]
    rng = random.Random(20261226)
    arr = sorted(st.mean(rng.choices(values, k=len(values))) for _ in range(3000))
    return [round(arr[int(0.025 * (len(arr) - 1))], 3), round(arr[int(0.975 * (len(arr) - 1))], 3)]


def analyze_trace_hygiene(trace_path):
    """Computes the 7 kinematic hygiene metrics + archetype diagnostics on seat 0."""
    rows = []
    with gzip.open(trace_path, "rt", encoding="utf-8") as f:
        for line in f:
            rows.append(json.loads(line))

    c = collections.Counter()
    durs_close = []
    durs_mid = []
    rad_leaks = []
    cm_short_flags = []  # per closed leg in close/mid: (dur<0.16 and disp<45)
    pre_trail_total = 0
    pre_trail_cuts = 0

    # Precompute per-tick kinematics for lookback (Armadilha A1 safe!)
    kin = []  # (combat_ok, dist, vlat, vrad, spd, ovlat, o_yaw, o_pos, b_pos, o_fire, raw_in, raw_out, hp0)
    for row in rows:
        a, b = row["state"]
        vis = bool(row["visible"][0])
        dx, dy = b["pos"][0] - a["pos"][0], b["pos"][1] - a["pos"][1]
        dist = math.hypot(dx, dy)
        ok = vis and a["ground"] and dist > 20.0 and dist < 500.0
        if dist > 1e-3:
            ux, uy = dx / dist, dy / dist
            rx, ry = uy, -ux
        else:
            ux, uy, rx, ry = 1.0, 0.0, 0.0, -1.0
        vlat = a["vel"][0] * rx + a["vel"][1] * ry
        vrad = a["vel"][0] * ux + a["vel"][1] * uy
        spd = math.hypot(a["vel"][0], a["vel"][1])
        ovlat = b["vel"][0] * rx + b["vel"][1] * ry
        kin.append((ok, dist, vlat, vrad, spd, ovlat, b["view"][1], b["pos"], a["pos"],
                    bool(row["commands"][1][3]), float(row["raw"][1]), float(row["raw"][0]),
                    float(row["hp_before"][0]), rx, ry))

    last_side = 0
    leg_start = -1
    leg_disp = 0.0
    prev_closed = False
    last_rev_i = -999

    for i, row in enumerate(rows):
        ok, dist, vlat, vrad, spd, ovlat, oyaw, opos, bpos, ofire, dmg_in, dmg_out, hp0, rx, ry = kin[i]
        cmd0 = row["commands"][0]
        ex0 = row["execution"][0]
        pl0 = row["planned"][0]

        if row["visible"][0] and dist < 500.0:
            c["vis_ticks"] += 1
            if dist < 280.0:
                c["vis_lt280"] += 1
                if not row["state"][0]["ground"]:
                    c["air_lt280"] += 1
            if dist < 120.0:
                c["lt120_ticks"] += 1
            if ex0 == "safety_redirect":
                c["safety_redirect"] += 1
                # Pure W/S wall slide: fwd!=0 and side==0 (applied lateral is zero!)
                if cmd0[0] != 0 and cmd0[1] == 0:
                    c["wall_slide_ws"] += 1
            if pl0:
                c["intent_" + pl0] += 1

        if not ok:
            last_side = 0
            leg_start = -1
            leg_disp = 0.0
            prev_closed = False
            continue

        c["combat_ticks"] += 1
        if abs(vlat) < 35.0:
            c["dead_zone"] += 1
        if abs(vlat) >= 35.0 and abs(ovlat) >= 35.0:
            band = "close" if dist < 180.0 else "mid" if dist < 265.0 else "far"
            pol = "mirror" if (vlat > 0) == (ovlat > 0) else "anti"
            c[f"pol_{band}_{pol}"] += 1

        if hp0 >= 194.0:
            c["capped_ticks"] += 1
            c["capped_dmg_in"] += dmg_in
            c["capped_dmg_out"] += dmg_out
            if hp0 >= 199.9 and dmg_out > 0 and dmg_in == 0:
                c["capped_wasted_hits"] += 1

        s = 1 if vlat > 35.0 else (-1 if vlat < -35.0 else 0)
        if s != 0:
            if last_side != 0 and s != last_side:
                dur = (i - leg_start) * DT
                if prev_closed:
                    c["real_revs"] += 1
                    if dist < 180.0:
                        durs_close.append(dur)
                    elif dist < 265.0:
                        durs_mid.append(dur)
                    if dist < 265.0:
                        cm_short_flags.append(dur < 0.16 and leg_disp < 45.0)
                    # Pre-decision trailing check (150ms before reversal, relative to last_side = v_old, true cone!)
                    if dist >= 125.0 and dur >= 0.175 and i >= 7:
                        kpre = kin[i - 6]  # -150ms
                        if kpre[0] and kpre[9] and (kpre[2] * last_side >= 35.0):
                            dmg150 = sum(kin[j][10] for j in range(i - 6, i + 1))
                            if dmg150 == 0.0:
                                pre_trail_total += 1
                                ya = math.radians(kpre[6])
                                cx = kpre[7][0] + math.cos(ya) * kpre[1]
                                cy = kpre[7][1] + math.sin(ya) * kpre[1]
                                cone_u = max(20.0, kpre[1] * math.tan(math.radians(min(9.0, math.degrees(math.atan2(19.0, max(60.0, kpre[1]))) + 1.0))))
                                lrel = ((cx - kpre[8][0]) * kpre[13] + (cy - kpre[8][1]) * kpre[14]) * last_side
                                if lrel < -cone_u:
                                    pre_trail_cuts += 1
                last_rev_i = i
                leg_start = i
                leg_disp = 0.0
                prev_closed = True
            elif last_side == 0:
                leg_start = i
                leg_disp = 0.0
                prev_closed = False
            last_side = s

        leg_disp += abs(vlat) * DT
        if 0 <= i - last_rev_i <= 4 and dist >= 125.0 and spd > 50.0:
            rad_leaks.append(abs(vrad) / spd)
            c["zc_ticks"] += 1
            if cmd0[0] != 0:
                c["zc_fwd_key"] += 1

    c["cm_legs"] = len(cm_short_flags)
    c["cm_single_short"] = sum(cm_short_flags)
    c["cm_consec2"] = sum(1 for a, b in zip(cm_short_flags, cm_short_flags[1:]) if a and b)
    c["cm_consec3"] = sum(1 for a, b, d in zip(cm_short_flags, cm_short_flags[1:], cm_short_flags[2:]) if a and b and d)
    c["pre_trail_total"] = pre_trail_total
    c["pre_trail_cuts"] = pre_trail_cuts
    return c, durs_close, durs_mid, rad_leaks


def summarize_variant(run_dir, rows, variant):
    tot_c = collections.Counter()
    durs_c, durs_m, rad_leaks = [], [], []
    step_meds, step_p99s = [], []
    shots = hits = 0
    dmg = recv = exp_s = tot_s = 0.0
    valid = 0
    for r in rows:
        if r["job"]["variant"] != variant or r["status"] != "valid_exploratory":
            continue
        valid += 1
        s0 = r["seats"][0]
        shots += s0["shots"]
        hits += s0["hits"]
        dmg += s0["damage"]
        recv += s0["received"]
        exp_s += s0["exposure_s"]
        tot_s += r["seconds"]
        step_meds.append(s0["step_median_ms"])
        step_p99s.append(s0["step_p99_ms"])
        tp = run_dir / r["job"]["id"] / f"attempt-{r.get('attempt', 1)}" / "ticks.jsonl.gz"
        c, dc, dm, rl = analyze_trace_hygiene(tp)
        tot_c.update(c)
        durs_c.extend(dc)
        durs_m.extend(dm)
        rad_leaks.extend(rl)

    ct = max(1, tot_c["combat_ticks"])
    vt = max(1, tot_c["vis_ticks"])
    p10_c, p50_c, p90_c = pct(durs_c, 0.10), pct(durs_c, 0.50), pct(durs_c, 0.90)
    p10_m, p50_m, p90_m = pct(durs_m, 0.10), pct(durs_m, 0.50), pct(durs_m, 0.90)
    pol_cm = tot_c["pol_close_mirror"]
    pol_ca = tot_c["pol_close_anti"]
    pol_mm = tot_c["pol_mid_mirror"]
    pol_ma = tot_c["pol_mid_anti"]
    intents = {k[7:]: round(v / vt * 100.0, 2) for k, v in tot_c.items() if k.startswith("intent_")}
    return dict(
        valid_bouts=valid,
        total_s=round(tot_s, 1),
        net_dps=round((dmg - recv) / max(1e-6, tot_s), 3),
        exposure_pct=round(exp_s / max(1e-6, tot_s) * 100.0, 2),
        lg_acc_pct=round(hits / max(1, shots) * 100.0, 2),
        # 7 Kinematic hygiene metrics
        dead_zone_pct=round(tot_c["dead_zone"] / ct * 100.0, 2),
        real_inv_per_s=round(tot_c["real_revs"] / (ct * DT), 3),
        single_short_pct=round(tot_c["cm_single_short"] / max(1, tot_c["cm_legs"]) * 100.0, 2),
        consec2_wiggle_pct=round(tot_c["cm_consec2"] / max(1, tot_c["cm_legs"] - 1) * 100.0, 2),
        consec3_wiggle_pct=round(tot_c["cm_consec3"] / max(1, tot_c["cm_legs"] - 2) * 100.0, 2),
        cut_radial_leak=round(st.mean(rad_leaks), 3) if rad_leaks else None,
        zc_fwd_key_pct=round(tot_c["zc_fwd_key"] / max(1, tot_c["zc_ticks"]) * 100.0, 2),
        safety_redirect_pct=round(tot_c["safety_redirect"] / vt * 100.0, 2),
        wall_slide_ws_pct=round(tot_c["wall_slide_ws"] / vt * 100.0, 3),
        close_dur_ms=dict(p10=round(p10_c * 1000) if p10_c else None, p50=round(p50_c * 1000) if p50_c else None, p90=round(p90_c * 1000) if p90_c else None, ratio=round(p90_c / max(0.025, p10_c), 2) if p10_c else None),
        mid_dur_ms=dict(p10=round(p10_m * 1000) if p10_m else None, p50=round(p50_m * 1000) if p50_m else None, p90=round(p90_m * 1000) if p90_m else None, ratio=round(p90_m / max(0.025, p10_m), 2) if p10_m else None),
        pre_trailing_cut_pct=round(tot_c["pre_trail_cuts"] / max(1, tot_c["pre_trail_total"]) * 100.0, 2),
        air_lt280_pct=round(tot_c["air_lt280"] / max(1, tot_c["vis_lt280"]) * 100.0, 3),
        lt120_time_pct=round(tot_c["lt120_ticks"] / vt * 100.0, 2),
        mirror_close_pct=round(pol_cm / max(1, pol_cm + pol_ca) * 100.0, 1),
        mirror_mid_pct=round(pol_mm / max(1, pol_mm + pol_ma) * 100.0, 1),
        capped_dmg_in_dps=round(tot_c["capped_dmg_in"] / max(0.025, tot_c["capped_ticks"] * DT), 2),
        capped_dmg_out_dps=round(tot_c["capped_dmg_out"] / max(0.025, tot_c["capped_ticks"] * DT), 2),
        capped_wasted_hits=int(tot_c["capped_wasted_hits"]),
        intents_pct=intents,
        step_median_ms=round(st.median(step_meds), 3) if step_meds else None,
        step_p99_ms=round(pct(step_p99s, 0.90), 3) if step_p99s else None,
    )


def analyze_paired(run_dir, rows):
    grouped = collections.defaultdict(dict)
    for r in rows:
        j = r["job"]
        key = (j["style"], j["level"], j["opp_aim"], j["opp_level"], j["seed"], j["side"], j["band"])
        grouped[key][j["variant"]] = r

    clusters = collections.defaultdict(list)
    by_opp = collections.defaultdict(list)
    by_style = collections.defaultdict(list)
    by_level = collections.defaultdict(list)
    exp_diffs = []
    matched = 0

    for key, pair in grouped.items():
        if not all(v in pair and pair[v]["status"] == "valid_exploratory" for v in ("v7", "v8")):
            continue
        matched += 1
        a, b = pair["v7"]["seats"][0], pair["v8"]["seats"][0]
        diff = b["net_dps"] - a["net_dps"]
        clusters[key[4]].append(diff)
        by_opp[f"{key[2]}:L{key[3]}"].append(diff)
        by_style[key[0]].append(diff)
        by_level[str(key[1])].append(diff)
        exp_diffs.append(b["exposure_share"] - a["exposure_share"])

    cluster_means = [st.mean(v) for v in clusters.values()]
    return dict(
        matched_pairs=matched,
        clusters=len(clusters),
        paired_net_dps_delta=round(st.mean(cluster_means), 3) if cluster_means else None,
        bootstrap_95=bootstrap_ci(cluster_means),
        exposure_delta_pp=round(st.mean(exp_diffs) * 100.0, 2) if exp_diffs else None,
        by_opponent={k: round(st.mean(v), 3) for k, v in sorted(by_opp.items())},
        by_style={k: round(st.mean(v), 3) for k, v in sorted(by_style.items())},
        by_level={k: round(st.mean(v), 3) for k, v in sorted(by_level.items())},
        v7=summarize_variant(run_dir, rows, "v7"),
        v8=summarize_variant(run_dir, rows, "v8"),
        per_style_hygiene={
            sty: {
                v: summarize_variant(run_dir, [r for r in rows if r["job"]["style"] == sty], v)
                for v in ("v7", "v8")
            }
            for sty in sorted({r["job"]["style"] for r in rows})
        },
    )


def main():
    p = argparse.ArgumentParser()
    for n in ("bsp", "upstream", "lib", "out"):
        p.add_argument("--" + n, required=True)
    p.add_argument("--mode", choices=("styles", "mix_levels"), default="styles")
    p.add_argument("--seeds", type=int, default=2)
    p.add_argument("--seed-start", type=int, default=81000)
    p.add_argument("--seconds", type=float, default=20.0)
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()

    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    paths = tuple(str(Path(x).resolve()) for x in (a.bsp, a.upstream, a.lib))
    tasks = build_jobs(a.mode, a.seeds, a.seed_start, a.seconds)

    manifest = dict(
        mode=a.mode, backend=BACKEND, seeds=a.seeds, seed_start=a.seed_start, seconds=a.seconds,
        files={
            "v7": digest(ROOT / "lab/baseline/kinesis_brain_v7.py"),
            "v8": digest(ROOT / "kinesis_brain.py"),
            "duel_v8": digest(ROOT / "duel_v8.py"),
            "bsp": digest(paths[0]),
            "lib": digest(paths[2]),
        },
        n_tasks=len(tasks),
    )
    atomic_json(out / "manifest.json", manifest)

    t0 = time.monotonic()
    rows = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=a.workers) as pool:
        for r in pool.map(run_job, [(j, paths, out, 512) for j in tasks]):
            rows.append(r)
            if len(rows) % 24 == 0 or len(rows) == len(tasks):
                print(f"[{a.mode}] {len(rows)}/{len(tasks)} bouts done ({time.monotonic() - t0:.1f}s)", flush=True)

    status_counts = dict(collections.Counter(r["status"] for r in rows))
    atomic_json(out / "batch.json", dict(status_counts=status_counts, wall_seconds=round(time.monotonic() - t0, 2), results=rows))
    report = analyze_paired(out, rows)
    report["status_counts"] = status_counts
    report["wall_seconds"] = round(time.monotonic() - t0, 2)
    atomic_json(out / "v8_eval_report.json", report)

    # Compact console summary (full per-style details saved in v8_eval_report.json)
    summary = {k: v for k, v in report.items() if k != "per_style_hygiene"}
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
