#!/usr/bin/env python3
"""Tiny isometric capsule renderer for the Delirium Human Zoo.
No GPU, no engine: PIL + numpy, draws 21-part humanoids and 26-part animals."""
import math
from PIL import Image, ImageDraw, ImageFont

W, H = 1024, 576
S = 26.0          # pixels per metre
SKY = (223, 233, 243)
GRASS = (143, 178, 116)
PATHC = (214, 196, 160)
PENFLOOR = (198, 186, 158)
FENCEC = (110, 82, 55)

F = ImageFont.load_default(size=13)

def proj(x, y, z):
    u = (x - y) * 0.866 * S + W / 2
    v = (x + y) * 0.5 * S * 0.62 - z * S + H * 0.52
    return u, v

def shade(color, lift=0):
    r, g, b = color
    k = 1 + lift * 0.12
    return (min(255, int(r * k)), min(255, int(g * k)), min(255, int(b * k)))

def quat_axis(q):
    x, y, z, w = q
    # rotate local +Y axis by quaternion: v' = q * (0,1,0) * conj(q)
    tx = 2 * (x * y + z * w)
    ty = 1 - 2 * (x * x + z * z)
    tz = 2 * (y * z + x * w)
    return tx, ty, tz

def draw_capsule(dr, color, pos, q, radius, half):
    ax, ay, az = quat_axis(q)
    x, y, z = pos
    p1 = proj(x - ax * half, y - ay * half, z - az * half)
    p2 = proj(x + ax * half, y + ay * half, z + az * half)
    px = max(2, int(2 * radius * S))
    dr.line([p1, p2], fill=color, width=px)
    r = px / 2
    dr.ellipse([p2[0] - r, p2[1] - r, p2[0] + r, p2[1] + r], fill=color)

def draw_wall(dr, centre, half):
    cx, cy, cz = centre
    hx, hy, hz = half
    top = cz + hz
    c1 = proj(cx - hx, cy - hy, 0); c2 = proj(cx + hx, cy - hy, 0)
    c3 = proj(cx + hx, cy + hy, 0); t1 = proj(cx - hx, cy - hy, top)
    t2 = proj(cx + hx, cy - hy, top); t3 = proj(cx + hx, cy + hy, top)
    dr.polygon([c1, c2, t2, t1], fill=shade(FENCEC, -1))
    dr.polygon([c2, c3, t3, t2], fill=shade(FENCEC, 0))
    dr.line([t1, t2, t3], fill=shade(FENCEC, 1), width=2)

def draw_box(dr, centre, half, color):
    cx, cy, cz = centre
    hx, hy, hz = half
    cor = []
    for dx in (-hx, hx):
        for dy in (-hy, hy):
            for dz in (-hz, hz):
                cor.append(proj(cx + dx, cy + dy, cz + dz))
    i = lambda a, b, c, d: dr.polygon([cor[a], cor[b], cor[c], cor[d]], fill=color)
    i(4, 5, 7, 6)   # top
    i(0, 1, 5, 4)   # front
    i(1, 3, 7, 5)   # right

def render_frame(humans, animals, walls, boxes, labels, title, tmin):
    img = Image.new("RGB", (W, H), SKY)
    dr = ImageDraw.Draw(img)
    grass = [proj(-11, -11, 0), proj(11, -11, 0), proj(11, 11, 0), proj(-11, 11, 0)]
    dr.polygon(grass, fill=GRASS)
    path = [proj(-11, -6, 0), proj(11, -6, 0), proj(11, -2, 0), proj(-11, -2, 0)]
    dr.polygon(path, fill=PATHC)
    for px0, px1 in [(-8, -4), (-2, 2), (4, 8)]:
        pen = [proj(px0, 4, 0), proj(px1, 4, 0), proj(px1, 8, 0), proj(px0, 8, 0)]
        dr.polygon(pen, fill=PENFLOOR)
    for gx in (-3.2, 3.2):
        u, v = proj(gx, -10.5, 0)
        u2, v2 = proj(gx, -10.5, 2.0)
        dr.line([(u, v), (u2, v2)], fill=(90, 70, 50), width=6)

    prims = []  # (depth, kind, args)
    for c, h in walls:
        prims.append((c[0] + c[1] - 0.05, "wall", (c, h)))
    for b in boxes:
        prims.append((b[0] + b[1], "box", (b[:3], b[7:10], (150, 96, 60))))
    for h in humans:
        for i, (pos, q) in enumerate(h["parts"]):
            g = h["geo"][i]
            color = shade(h["color"], 1 if i in (0, 7, 14) else 0)
            prims.append((pos[0] + pos[1] + 0.01, "cap", (pos, q, g["radius"], g["half"], color)))
    for a in animals:
        for i in range(a["nparts"]):
            p = a["frames"][i * 7:(i + 1) * 7]
            pos, q = p[:3], p[3:7]
            g = a["geo"][i]
            color = shade(a["color"], 1 if i == 0 else 0)
            prims.append((pos[0] + pos[1] + 0.02, "cap", (pos, q, g[1], g[2], color)))

    prims.sort(key=lambda t: t[0])
    for _, kind, args in prims:
        if kind == "wall":
            draw_wall(dr, *args)
        elif kind == "box":
            draw_box(dr, args[0], args[1], args[2])
        else:
            draw_capsule(dr, args[4], *args[:4])
    for x, y, z, text, col in labels:
        u, v = proj(x, y, z)
        tw = dr.textlength(text, font=F)
        dr.text((u - tw / 2, v - 16), text, fill=col, font=F)
    dr.text((14, 12), title, fill=(40, 48, 66), font=ImageFont.load_default(size=20))
    dr.text((14, 38), tmin, fill=(70, 80, 100), font=F)
    return img
