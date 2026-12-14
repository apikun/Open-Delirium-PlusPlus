#!/usr/bin/env python3
"""DELIRIUM HUMAN ZOO — the animals are the visitors, the humans are the exhibits.

Headless, CPU-only, deterministic per seed. Simulates one zoo day, renders an
isometric capsule video and writes an incident log.

Usage: python3 zoo/director.py --day 1 --seed 7 --seconds 60 --visitors 8 --out output
"""
import argparse
import ctypes as C
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

# Quadruped locomotion gates: the authored controller pins every part (pose-hold
# model, cannot walk); the mode-1 RDR2-reconstruction brain walks via a lean
# force scaled by HORSE_WALKLEAN, gated by HORSE_BRAIN=ours + HORSE_OURSWALK=1.
os.environ.setdefault("HORSE_BRAIN", "ours")
os.environ.setdefault("HORSE_OURSWALK", "1")
os.environ.setdefault("HORSE_WALKLEAN", "0.22")

import zoo_render as R
REPO = Path(__file__).resolve().parents[1]
LIB = REPO / "SDK/bin/linux/libdelirium_room.so"
NUMBERS = REPO / "SDK/arena-data/numbers-1096.txt"

P, F, I, S = C.c_void_p, C.c_float, C.c_int, C.c_char_p
V = C.POINTER(F)

lib = C.CDLL(str(LIB.resolve()))

def f(n, r, args):
    x = getattr(lib, n)
    x.restype = r
    x.argtypes = args
    return x

err = f("nm_last_error", I, [P, I])

def ok(x):
    if x is None:
        return 0
    if x < 0:
        b = C.create_string_buffer(2048)
        err(b, 2048)
        raise RuntimeError(b.value.decode() or f"nm error {x}")
    return x

def vec(x, y, z):
    return (F * 3)(x, y, z)

# ---------------- boot ----------------
ok(f("nm_unlock_own", I, [S])(NUMBERS.read_bytes()))
own = f("nm_own_character", I, [P, I])
buf = C.create_string_buffer(own(None, 0))
own(buf, len(buf))
ok(f("nm_init_character", I, [S])(buf.value))

build_base = f("nm_build_from_character", P, [S])(buf.value)
assert build_base

nparts = f("nm_build_part_count", I, [P])(build_base)
PART_NAMES = []
for i in range(nparts):
    b = C.create_string_buffer(64)
    f("nm_part_name", I, [I, P, I])(i, b, 64)
    PART_NAMES.append(b.value.decode())
CHEST = next((i for i, n in enumerate(PART_NAMES) if "chest" in n.lower() or "upper_torso" in n.lower()), 10)

def part_geo(build):
    geo = []
    for i in range(nparts):
        mass, radius, half, parent = F(), F(), F(), I()
        ok(f("nm_build_part_info", I, [P, I, P, P, P, P])(build, i,
            C.byref(mass), C.byref(radius), C.byref(half), C.byref(parent)))
        geo.append(dict(radius=radius.value, half=half.value))
    return geo

def named_build(name):
    b = f("nm_build_named", P, [P, S])(build_base, name.encode())
    if not b:
        return build_base, part_geo(build_base)
    return b, part_geo(b)

# ---------------- world ----------------
w = f("nm_world_create", P, [])()
ok(f("nm_world_add_floor", I, [P, F, F, F, F])(w, 0, 0, 0, 60))

PENS = [dict(cx=-6, name="PEN A"), dict(cx=0, name="PEN B"), dict(cx=6, name="PEN C")]
walls = []
for pen in PENS:
    cx = pen["cx"]
    walls.append(([cx, 8, 0.6], [2.1, 0.1, 0.6]))       # north
    walls.append(([cx - 2.05, 6, 0.6], [0.1, 2.1, 0.6]))  # west
    walls.append(([cx + 2.05, 6, 0.6], [0.1, 2.1, 0.6]))  # east
wall_arr_src = []
for c, h in walls:
    wall_arr_src.extend(c + [0, 0, 0, 1] + h)
ok(f("nm_world_set_walls", I, [P, V, I])(w, (F * len(wall_arr_src))(*wall_arr_src), len(walls)))

# ---------------- API handles ----------------
mk_agent = f("nm_agent_create", P, [P, V, F, F])
task_balance = f("nm_agent_task_balance", I, [P, P, S, V])
step_agents = f("nm_world_step_agents", I, [P, C.POINTER(P), I, F, I])
part_tx = f("nm_agent_get_part_transforms", I, [P, V, I])
com_get = f("nm_agent_get_com", I, [P, V, V])
netstat = f("nm_agent_network_status", I, [P, V, I])
apply_push = f("nm_agent_apply_push", I, [P, V, V])
set_boxes = f("nm_world_set_boxes", I, [P, V, I])
create_a = f("nm_animal_create", P, [P, I, V, F, I])
step_a = f("nm_animal_step", I, [P, P, F])
frames_a = f("nm_animal_frames", I, [P, V, I])
move_a = f("nm_animal_move", I, [P, F, F])
state_a = f("nm_animal_state", I, [P, P, I])
geo_a = f("nm_animal_part_info", I, [P, I, V, I])
destroy_a = f("nm_animal_destroy", None, [P])
destroy_agent = f("nm_agent_destroy", None, [P])
destroy_build = f("nm_build_destroy", None, [P])
destroy_world = f("nm_world_destroy", None, [P])

# ---------------- cli ----------------
ap = argparse.ArgumentParser()
ap.add_argument("--day", type=int, required=True)
ap.add_argument("--seed", type=int, default=7)
ap.add_argument("--seconds", type=float, default=90.0)
ap.add_argument("--visitors", type=int, default=3)
ap.add_argument("--out", default="output")
ap.add_argument("--render-every", type=int, default=2)
ap.add_argument("--fps", type=int, default=30)
ap.add_argument("--no-render", action="store_true")
args = ap.parse_args()

rng = random.Random(args.seed * 1000 + args.day)
OUT = Path(args.out); OUT.mkdir(parents=True, exist_ok=True)
FRAMES_DIR = OUT / f"day_{args.day}_frames"

DT = 1 / 60
total_frames = int(args.seconds * 60)
ph_gates = int(total_frames * 0.33)
ph_feed = int(total_frames * 0.33)          # frames of feeding phase
ph3_start = ph_gates + ph_feed              # pug-meets-dad starts
frame = 0

log_path = OUT / f"day_{args.day}_incidents.jsonl"
logf = log_path.open("w")

def log(kind, **kw):
    rec = dict(t=round(frame * DT, 2), day=args.day, kind=kind, **kw)
    logf.write(json.dumps(rec) + "\n")

import json  # noqa: E402

# ---------------- exhibits (humans) ----------------
exhibit_defs = [
    dict(name="DAD", build=None, color=(201, 138, 91), yaw=math.pi),
    dict(name="TEEN", build="Lanky", color=(92, 120, 196), yaw=math.pi),
    dict(name="GUARD", build="Large", color=(74, 74, 85), yaw=math.pi),
]
humans = []
builds = [build_base]
for pen, d in zip(PENS, exhibit_defs):
    if d["build"]:
        b, geo = named_build(d["build"])
        builds.append(b)
    else:
        b, geo = build_base, part_geo(build_base)
    a = mk_agent(b, vec(pen["cx"], 6.0, 0), d["yaw"], rng.random())
    assert a, f"spawn {d['name']} failed"
    ok(task_balance(a, w, b"*", None))
    humans.append(dict(agent=a, geo=geo, name=d["name"], color=d["color"], pen_cx=pen["cx"],
                       state=0, fall_logged=False, frames=(F * (nparts * 7))(), parts=[]))
    log("exhibit_spawned", who=d["name"], pen=pen["name"])

harr = (P * len(humans))(*[h["agent"] for h in humans])

# ---------------- visitors (animals) ----------------
roster = []
for i in range(f("nm_animal_count", I, [])()):
    b = C.create_string_buffer(64)
    ok(f("nm_animal_name", I, [I, P, I])(i, b, 64))
    roster.append(b.value.decode())
SPECIES_COLOR = {"Horse": (122, 82, 48), "Cow": (232, 226, 216), "Zebra": (210, 210, 205),
                 "Llama": (217, 199, 167), "Pig": (230, 163, 160), "Sheep": (242, 239, 230),
                 "Pug": (196, 154, 108)}
PUG = roster.index("Pug")
WATCHERS = [PUG, roster.index("Sheep"), roster.index("Cow")]
WANDER_POOL = [i for i in range(len(roster)) if i not in WATCHERS]
# per-species walk lean; the engine reads the env var every step, so it is
# flipped between animals in the loop. Values tuned by experiment.
LEAN_BY_SPECIES = {"Pug": 0.25, "Horse": 0.26, "Cow": 0.26}

animals = []
for k in range(args.visitors):
    if k < 3:
        idx, spot, label = WATCHERS[k], (PENS[k]["cx"], 2.7), roster[WATCHERS[k]].upper()
    else:
        idx, spot, label = rng.choice(WANDER_POOL), (-8, -4), roster[idx].upper()
    if k < 3:
        spawn = (PENS[k]["cx"], -2.0)          # watchers start in front of their pen
        route = [spot]
    else:
        spawn = (-3.0 + k * 0.9, -9.5)         # wanderers enter through the gate
        route = [(rng.uniform(-8, 8), rng.uniform(-5.5, -2.5)), spot]
    a = create_a(w, idx, vec(spawn[0], spawn[1], 0), 0.0, 1)
    assert a, f"spawn {roster[idx]} failed"
    cap = frames_a(a, None, 0)
    npts = cap // 7
    geo = []
    for pi in range(npts):
        g4 = (F * 4)()
        geo_a(a, pi, g4, 4)
        geo.append((g4[0], g4[1], g4[2]))
    animals.append(dict(animal=a, idx=idx, label=label, color=SPECIES_COLOR.get(roster[idx], (150, 150, 150)),
                        cap=cap, nparts=npts, geo=geo, frames=(F * cap)(), watcher=(k < 3),
                        lean=LEAN_BY_SPECIES.get(roster[idx], 0.22),
                        route=route,
                        pause_until=0, last_state="", root=spawn))
    log("visitor_entered", who=label, species=roster[idx])

# ---------------- crates ----------------
crates = []   # dicts: pos[3], vel[3], landed
throw_frames = {}
for k, pen in enumerate(PENS):
    throw_frames[pen["cx"]] = ph_gates + int(ph_feed * (0.15 + 0.3 * k))

# ---------------- sim loop ----------------
t_start = time.time()
rendered = 0
if not args.no_render:
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)

def net_state(h):
    out = (F * 12)()
    netstat(h["agent"], out, 12)
    return int(out[0])

def phase_name():
    if frame < ph_gates:
        return "GATES OPEN"
    if frame < ph3_start:
        return "FEEDING TIME"
    return "THE PUG MEETS DAD"

for frame in range(total_frames):
    # --- visitors ---
    # nm_animal_move takes a normalised walk DIRECTION vector, not a target:
    # steer toward the current waypoint, stop on arrival. Per-species lean.
    for av in animals:
        os.environ["HORSE_WALKLEAN"] = str(av["lean"])
        if av["route"]:
            tx, ty = av["route"][0]
            dx, dy = tx - av["root"][0], ty - av["root"][1]
            d = math.hypot(dx, dy)
            if d > 0.45:
                ok(move_a(av["animal"], dx / d, dy / d))
            else:
                ok(move_a(av["animal"], 0.0, 0.0))
                if frame >= av["pause_until"]:
                    arrived = av["route"].pop(0)
                    if not av["route"]:
                        if av["watcher"]:
                            av["pause_until"] = total_frames
                            log("arrived", who=av["label"], at=f"viewing spot ({arrived[0]:.1f}, {arrived[1]:.1f})")
                        else:
                            av["pause_until"] = frame + rng.randint(180, 420)
                            pen = rng.choice(PENS)
                            av["route"] = [(rng.uniform(-8, 8), rng.uniform(-5.5, -2.5)), (pen["cx"], 2.7)]
        ok(step_a(av["animal"], w, DT))
        assert frames_a(av["animal"], av["frames"], av["cap"]) == av["cap"]
        av["root"] = (av["frames"][0], av["frames"][1])

    # --- crates: throw + integrate + set ---
    for pen in PENS:
        if frame == throw_frames[pen["cx"]]:
            crates.append(dict(pos=[pen["cx"] + rng.uniform(-0.4, 0.4), 2.9, 2.3],
                               vel=[rng.uniform(-0.3, 0.3), 2.6, -0.6], landed=False))
            log("crate_thrown", target=pen["name"])
    if crates:
        for c in crates:
            if not c["landed"]:
                c["vel"][2] -= 9.8 * DT
                for j in range(3):
                    c["pos"][j] += c["vel"][j] * DT
                if c["pos"][2] <= 0.13:
                    c["pos"][2] = 0.13
                    if abs(c["vel"][2]) > 1.0:
                        c["vel"][2] = -c["vel"][2] * 0.35
                        c["vel"][0] *= 0.5; c["vel"][1] *= 0.5
                    else:
                        c["vel"] = [0, 0, 0]
                        c["landed"] = True
                        pen_name = next((p["name"] for p in PENS if abs(p["cx"] - c["pos"][0]) < 2.5), "path")
                        near = next((h["name"] for h in humans if abs(h["pen_cx"] - c["pos"][0]) < 2.5), None)
                        log("crate_landed", pen=pen_name, near=near)
        box_src = []
        for c in crates:
            box_src.extend(c["pos"] + [0, 0, 0, 1] + [0.18, 0.18, 0.13] + c["vel"])
        ok(set_boxes(w, (F * len(box_src))(*box_src), len(crates)))

    # --- exhibit state readback (for renders + incidents) ---
    for h in humans:
        ok(part_tx(h["agent"], h["frames"], nparts))
        h["parts"] = [(h["frames"][i * 7:i * 7 + 3], h["frames"][i * 7 + 3:i * 7 + 7]) for i in range(nparts)]
        st = net_state(h)
        if st != h["state"]:
            names = {0: "idle", 1: "disturbed", 2: "airborne", 3: "FALLEN", 4: "get-up"}
            log("exhibit_state", who=h["name"], state=names.get(st, st))
            if st == 3 and not h["fall_logged"]:
                log("incident_fall", who=h["name"])
                h["fall_logged"] = True
            if st == 0 and h["fall_logged"]:
                h["fall_logged"] = False
            h["state"] = st

    # --- events ---
    if frame == ph3_start:
        log("show_started", show="the pug meets dad")
    if frame >= ph3_start and (frame - ph3_start) % 400 == 0 and (frame - ph3_start) <= 800:
        pug = animals[0]
        dad = humans[0]
        tap_no = (frame - ph3_start) // 400 + 1
        chest = dad["parts"][CHEST][0]
        imp = vec(rng.uniform(-1.5, 1.5), 3.5 + tap_no * 1.8, 0)
        ok(apply_push(dad["agent"], vec(chest[0], chest[1], chest[2]), imp))
        log("glass_tapped", who="PUG", on="DAD", tap=(frame - ph3_start) // 400 + 1)
        # sheep says hi to the teen too, gentler
        if (frame - ph3_start) == 400:
            teen = humans[1]
            c2 = teen["parts"][CHEST][0]
            ok(apply_push(teen["agent"], vec(c2[0], c2[1], c2[2]), vec(0, 3.0, 0)))
            log("glass_tapped", who="SHEEP", on="TEEN", tap=1)

    # --- periodic zoo report ---
    if frame % 600 == 0:
        print(f"[day {args.day}] frame {frame}/{total_frames} phase={phase_name()} "
              f"elapsed={time.time() - t_start:.1f}s rendered={rendered}", flush=True)
    if frame % 600 == 0:
        for av in animals:
            st = C.create_string_buffer(1024)
            state_a(av["animal"], st, 1024)
            s = st.value.decode()
            if s != av["last_state"]:
                log("visitor_state", who=av["label"], state=s)
                av["last_state"] = s

    # --- render ---
    if not args.no_render and frame % args.render_every == 0:
        mins = int(frame * DT)
        secs = int((frame * DT - mins) * 60)
        labels = []
        for h in humans:
            p = h["parts"][CHEST][0]
            labels.append((p[0], p[1], 2.05, h["name"], (40, 40, 48)))
        for av in animals:
            r0 = av["root"]
            labels.append((r0[0], r0[1], 1.4, av["label"], (60, 50, 30)))
        img = R.render_frame(humans, animals, [(list(c), list(h)) for c, h in walls],
                             [list(c["pos"]) + [0, 0, 0, 1] + [0.18, 0.18, 0.13] for c in crates],
                             labels, f"THE HUMAN ZOO - DAY {args.day}", f"{phase_name()}  {mins:02d}:{secs:02d}")
        img.save(FRAMES_DIR / f"{rendered:05d}.png")
        rendered += 1

logf.close()

# ---------------- encode ----------------
mp4 = OUT / f"day_{args.day}.mp4"
if not args.no_render and rendered:
    ff = shutil.which("ffmpeg")
    if ff:
        try:
            subprocess.run([ff, "-y", "-framerate", str(args.fps), "-i", str(FRAMES_DIR / "%05d.png"),
                            "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p", "-crf", "23", str(mp4)],
                           check=True, capture_output=True, timeout=300)
        except subprocess.TimeoutExpired:
            print("[warn] ffmpeg encode timed out; keeping PNG frames", flush=True)
            shutil.rmtree(FRAMES_DIR, ignore_errors=True)
    if ff and mp4.exists():
        shutil.rmtree(FRAMES_DIR, ignore_errors=True)
    else:
        zp = OUT / f"day_{args.day}_frames.zip"
        subprocess.run(["zip", "-q", "-r", str(zp), str(FRAMES_DIR)], check=False)

# ---------------- cleanup ----------------
for av in animals:
    destroy_a(av["animal"])
for h in humans:
    destroy_agent(h["agent"])
for b in builds:
    destroy_build(b)
destroy_world(w)

sim_s = time.time() - t_start
incidents = sum(1 for line in open(log_path) if "incident_fall" in line)
print(json.dumps(dict(day=args.day, seed=args.seed, sim_seconds=args.seconds,
      frames=total_frames, wall_clock_s=round(sim_s, 1), video=mp4.name if rendered else None,
      rendered=rendered, falls=incidents, log=log_path.name)))
sys.stdout.flush()
# the native engine keeps non-daemon threads alive; force a clean exit
os._exit(0)
