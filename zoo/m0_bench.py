#!/usr/bin/env python3
"""M0 probe: boot the Open-Delirium++ hybrid SDK headless, verify the Human Zoo
ingredients (animal visitors + human exhibits), benchmark the roster."""
import ctypes as C
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "SDK/bin/linux/libdelirium_room.so"
NUMBERS = ROOT / "SDK/arena-data/numbers-1096.txt"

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

# ---------- boot ----------
missing = ok(f("nm_unlock_own", I, [S])(NUMBERS.read_bytes()))
print(f"[boot] nm_unlock_own(numbers-1096.txt) -> missing entries: {missing}")
own = f("nm_own_character", I, [P, I])
cap = own(None, 0)
buf = C.create_string_buffer(cap)
own(buf, cap)
ok(f("nm_init_character", I, [S])(buf.value))
print(f"[boot] character json {cap} bytes -> nm_init_character ok")

build = f("nm_build_from_character", P, [S])(buf.value)
assert build, "build_from_character failed"

nparts = f("nm_build_part_count", I, [P])(build)
part_names = []
for i in range(nparts):
    b = C.create_string_buffer(64)
    f("nm_part_name", I, [I, P, I])(i, b, 64)
    part_names.append(b.value.decode())
print(f"[boot] humanoid build: {nparts} parts: {part_names[:4]}...{part_names[-2:]}")

# per-part capsule geometry for the renderer
part_geo = []
for i in range(nparts):
    mass, radius, half, parent = F(), F(), F(), I()
    ok(f("nm_build_part_info", I, [P, I, P, P, P, P])(build, i,
        C.byref(mass), C.byref(radius), C.byref(half), C.byref(parent)))
    part_geo.append(dict(mass=mass.value, radius=radius.value, half=half.value, parent=parent.value))
total_mass = sum(g["mass"] for g in part_geo)
print(f"[boot] humanoid mass {total_mass:.1f} kg, e.g. Buttocks r={part_geo[0]['radius']:.3f} half={part_geo[0]['half']:.3f}")

# ---------- animal roster ----------
roster = []
for i in range(f("nm_animal_count", I, [])()):
    b = C.create_string_buffer(64)
    ok(f("nm_animal_name", I, [I, P, I])(i, b, 64))
    roster.append(b.value.decode())
print(f"[roster] {roster}")
PUG = roster.index("Pug") if "Pug" in roster else 0

# ---------- world ----------
w = f("nm_world_create", P, [])()
ok(f("nm_world_add_floor", I, [P, F, F, F, F])(w, 0, 0, 0, 60))

# ---------- animal probe: spawn pug, walk it, poke it ----------
create_a = f("nm_animal_create", P, [P, I, V, F, I])
step_a = f("nm_animal_step", I, [P, P, F])
frames_a = f("nm_animal_frames", I, [P, V, I])
move_a = f("nm_animal_move", I, [P, F, F])
hit_a = f("nm_animal_hit", I, [P, I, V, V, F])
state_a = f("nm_animal_state", I, [P, P, I])
destroy_a = f("nm_animal_destroy", None, [P])

pug = create_a(w, PUG, vec(0, -8, 0), 0.0, 0)
assert pug, "pug spawn failed"
cap = frames_a(pug, None, 0)
print(f"[pug] frame capacity {cap} -> {cap // 7} parts")
aparts = cap // 7
geo_probe = (F * 8)()
rc = f("nm_animal_part_info", I, [P, I, V, I])(pug, 0, geo_probe, 8)
print(f"[pug] part_info(0) rc={rc} raw={list(geo_probe)}")

pos_log = []
out = (F * cap)()
for frame in range(300):
    # walk target: 8 m along +Y
    ok(move_a(pug, 0.0, 0.0 + 8.0))
    ok(step_a(pug, w, 1 / 60))
    assert frames_a(pug, out, cap) == cap
    pos_log.append((out[0], out[1], out[2]))
    if frame == 150:
        root = [out[7 * k + j] for k in range(1) for j in range(3)]
        ok(hit_a(pug, 11, vec(root[0], root[1] + 0.5, root[2]), vec(30, 0, 0), 5))
        print("[pug] poked at frame 150 (part 11, impulse 30 Ns)")
d0, d300 = pos_log[0], pos_log[-1]
moved = math.dist(d0, d300)
st = C.create_string_buffer(1024)
state_a(pug, st, 1024)
print(f"[pug] moved {moved:.2f} m in 300 frames (0->8m target); final root={d300}")
print(f"[pug] state: {st.value.decode()}")
finite = all(math.isfinite(v) for v in out)
print(f"[pug] all parts finite: {finite}")
destroy_a(pug)

# ---------- humanoid exhibit probe: balance + running task ----------
mk_agent = f("nm_agent_create", P, [P, V, F, F])
h = mk_agent(build, vec(0, 0, 0), 0.0, 0.3)
assert h, "agent spawn failed"
ok(f("nm_agent_task_balance", I, [P, P, S, V])(h, w, b"*", None))
step_agents = f("nm_world_step_agents", I, [P, C.POINTER(P), I, F, I])
agents = (P * 1)(h)
com = f("nm_agent_get_com", I, [P, V, V])
cp, cv = (F * 3)(), (F * 3)()
com(h, cp, cv)
print(f"[human] spawn com={list(cp)}")
coms = []
for frame in range(300):
    if frame == 120:
        rc = f("nm_agent_task_running", I, [P])(h)
        print(f"[human] task_running -> rc={rc}")
    ok(step_agents(w, agents, 1, 1 / 60, 1))
    com(h, cp, cv)
    coms.append(tuple(cp))
print(f"[human] com start={coms[0]} end={coms[-1]} drift={math.dist(coms[0], coms[-1]):.3f} m")
ok(f("nm_agent_destroy", None, [P])(h))

# ---------- benchmark: full roster 8 animals + 4 humans ----------
print("[bench] building roster: 8 animals + 4 human exhibits")
animals = []
seats = [(-4, -8), (-2, -8), (0, -8), (2, -8), (4, -8), (-6, -8), (6, -8), (0, -10)]
for i, idx in enumerate([PUG, (PUG + 1) % len(roster), (PUG + 2) % len(roster), (PUG + 3) % len(roster),
                          (PUG + 4) % len(roster), (PUG + 5) % len(roster), (PUG + 6) % len(roster), PUG]):
    x, y = seats[i]
    animals.append(create_a(w, idx, vec(x, y, 0), 0.0, 0))
humans = []
for i, (x, yaw, seed) in enumerate([(2, 0.5, 0.2), (-2, 1.0, 0.4), (0, 2.0, 0.6), (4, 3.0, 0.8)]):
    ha = mk_agent(build, vec(x, 0, 4 + i), yaw, seed)
    ok(f("nm_agent_task_balance", I, [P, P, S, V])(ha, w, b"*", None))
    humans.append(ha)
harr = (P * 4)(*humans)

def run_frames(n, move=False):
    t0 = time.perf_counter()
    for _ in range(n):
        if move:
            for a in animals:
                move_a(a, 0.0, 8.0)
        for a in animals:
            ok(step_a(a, w, 1 / 60))
        ok(step_agents(w, harr, 4, 1 / 60, 2))
    return (time.perf_counter() - t0) / n * 1000.0

warm = run_frames(60)
t_still = run_frames(300)
t_walk = run_frames(300, move=True)
print(f"[bench] warmup {warm:.2f} ms/frame; still roster {t_still:.2f} ms/frame; walking+anim {t_walk:.2f} ms/frame")
week_frames = 8 * 3600 * 60 * 7
print(f"[bench] projected wall-clock for full 24/7 week: {week_frames * t_walk / 1000 / 3600:.1f} h "
      f"(opening-hours week: {week_frames * 8 / 24 * t_walk / 1000 / 3600:.1f} h)")

# cleanup
for a in animals:
    destroy_a(a)
for ha in humans:
    f("nm_agent_destroy", None, [P])(ha)
f("nm_build_destroy", None, [P])(build)
f("nm_world_destroy", None, [P])(w)
print("[done] M0 probe complete")
