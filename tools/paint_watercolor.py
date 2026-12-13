"""Paints the booth's watercolor art: the night-sky backdrop, the paper the controls sit on,
and the watercolor swatches and shutter dabs.

Everything is original and drawn from code: a gouache night sky brushed in long horizontal
strokes, a cut-paper skyline of an invented castle and spires, pastel watercolor clouds,
a moon, stars and a glowing wand trail. The controls sit on torn pieces of cream watercolor
paper, and the colors are Mickey-shaped watercolor blots that pool darker at their edges.

Run from the repo root:   python3 tools/paint_watercolor.py [what ...]
  what: backdrop, paper, swatches, extras (default: all)
Needs numpy, scipy and Pillow.
"""
import os
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage as ndi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ART = os.path.join(ROOT, "art")
DAUBS = os.path.join(ROOT, "palette", "daubs")


# ---------------------------------------------------------------- helpers

def hexrgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255


def noise(rng, h, w, cy, cx):
    """Smooth value noise in [0,1]: a cy x cx random grid upsampled with bicubic filtering."""
    g = rng.random((max(2, int(cy)) + 2, max(2, int(cx)) + 2)).astype(np.float32)
    a = np.asarray(Image.fromarray(g, "F").resize((w, h), Image.BICUBIC), np.float32)
    lo, hi = np.percentile(a, 0.5), np.percentile(a, 99.5)
    return np.clip((a - lo) / (hi - lo + 1e-6), 0, 1)


def fbm(rng, h, w, base, octaves=4, aspect=1.0):
    """Fractal noise. aspect > 1 stretches it sideways, for brush streaks."""
    out = np.zeros((h, w), np.float32)
    amp = tot = 0
    amp = 1.0
    for o in range(octaves):
        c = base * 2 ** o
        out += amp * noise(rng, h, w, c * h / max(h, w) * aspect, c * w / max(h, w))
        tot += amp
        amp *= 0.5
    return out / tot


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def ramp(t, stops):
    """Color ramp: stops = [(pos, '#hex'), ...]"""
    t = np.clip(t, 0, 1)
    out = np.zeros(t.shape + (3,), np.float32)
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        m = (t >= p0) & (t <= p1)
        k = ((t - p0) / (p1 - p0))[..., None]
        out = np.where(m[..., None], hexrgb(c0) * (1 - k) + hexrgb(c1) * k, out)
    return out


def over(base, rgb, a):
    a = np.clip(a, 0, 1)[..., None]
    return base * (1 - a) + rgb * a


def wobble(mask, rng, amp, cells):
    """Displace a mask with smooth noise so cut or painted edges aren't machine-perfect."""
    h, w = mask.shape
    dx = (noise(rng, h, w, cells * h / max(h, w), cells * w / max(h, w)) - 0.5) * 2 * amp
    dy = (noise(rng, h, w, cells * h / max(h, w), cells * w / max(h, w)) - 0.5) * 2 * amp
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    return ndi.map_coordinates(mask, [yy + dy, xx + dx], order=1, mode="nearest")


def wash(mask, rng, edge_px, bloom=0.35, edge_dark=0.55, gran=0.18, rough=0.0):
    """Watercolor density for a painted shape: pigment pools at the edge where the wash dried,
    blooms drift through the middle, and grains settle into the paper.
    mask: float coverage 0..1 (soft edges okay). Returns density 0..1."""
    h, w = mask.shape
    inside = ndi.distance_transform_edt(mask > 0.5).astype(np.float32)
    rim = np.exp(-inside / max(edge_px, 1))
    blooms = fbm(rng, h, w, 3, 4)
    grains = noise(rng, h, w, h / 3, w / 3)
    d = 0.55 + bloom * (blooms - 0.5) * 1.6 + edge_dark * rim
    d = d * (1 - gran * 0.5 + gran * grains)
    if rough:
        d *= 1 - rough * smoothstep(0.62, 0.95, noise(rng, h, w, h / 5, w / 5)) * (1 - rim)
    return np.clip(d, 0, 1.2) * mask


def paper_grain(rng, h, w, strength=1.0):
    """Cold-press paper: soft tooth plus fine fibers."""
    tooth = fbm(rng, h, w, max(h, w) / 9, 2)
    fine = noise(rng, h, w, h / 1.5, w / 1.5)
    fib = noise(rng, h, w, h / 2, w / 18)
    g = (tooth - 0.5) * 0.06 + (fine - 0.5) * 0.04 + (fib - 0.5) * 0.025
    return 1 + g * strength


def save(img, path, **kw):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, **kw)
    print("wrote", os.path.relpath(path, ROOT), img.size, f"{os.path.getsize(path) / 1024:.0f} KB")


def to_img(rgb, alpha=None):
    rgb = (np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)
    if alpha is None:
        return Image.fromarray(rgb, "RGB")
    a = (np.clip(alpha, 0, 1) * 255 + 0.5).astype(np.uint8)
    return Image.fromarray(np.dstack([rgb, a]), "RGBA")


# ---------------------------------------------------------------- silhouettes

class Cutter:
    """Draws silhouette shapes (towers, cone roofs, spires, walls) into a supersampled mask."""

    def __init__(self, w, h, ss=2):
        self.ss = ss
        self.im = Image.new("L", (w * ss, h * ss), 0)
        self.d = ImageDraw.Draw(self.im)
        self.lights = []   # lit windows: (x, y, w, h)

    def S(self, pts):
        return [(x * self.ss, y * self.ss) for x, y in pts]

    def poly(self, pts, fill=255):
        self.d.polygon(self.S(pts), fill=fill)

    def rect(self, x0, y0, x1, y1, fill=255):
        self.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], fill)

    def ellipse(self, x0, y0, x1, y1, fill=255):
        self.d.ellipse([x0 * self.ss, y0 * self.ss, x1 * self.ss, y1 * self.ss], fill=fill)

    def cone(self, cx, base, w, h, flare=0.12, flag=None):
        """Conical roof with a little flared eave and an optional pennant."""
        e = w * flare
        self.poly([(cx - w / 2 - e, base), (cx - w / 2 + e * 0.3, base - h * 0.08),
                   (cx, base - h), (cx + w / 2 - e * 0.3, base - h * 0.08), (cx + w / 2 + e, base)])
        top = base - h
        if flag is not None:
            pole = h * 0.22
            self.rect(cx - 0.9, top - pole, cx + 0.9, top + 2)
            s = 1 if flag >= 0 else -1
            fl = abs(flag) or h * 0.16
            self.poly([(cx, top - pole), (cx + s * fl, top - pole + fl * 0.18 + 2), (cx + s * fl * 0.72, top - pole + fl * 0.28),
                       (cx + s * fl * 0.95, top - pole + fl * 0.5), (cx, top - pole + fl * 0.42)])

    def crenels(self, x0, x1, y, size):
        n = max(2, int((x1 - x0) / (size * 2)))
        step = (x1 - x0) / n
        for i in range(n):
            a = x0 + i * step
            self.rect(a, y - size, a + step * 0.55, y + 1)

    def tower(self, cx, base, w, h, roof_h, flag=None, windows=1, rng=None, battlement=False, light_p=0.5):
        self.rect(cx - w / 2, base - h, cx + w / 2, base)
        top = base - h
        if battlement:
            self.rect(cx - w / 2 - w * 0.08, top - w * 0.12, cx + w / 2 + w * 0.08, top + w * 0.06)
            self.crenels(cx - w / 2 - w * 0.08, cx + w / 2 + w * 0.08, top - w * 0.12, w * 0.1)
        if roof_h:
            self.cone(cx, top - (w * 0.12 if battlement else 0), w * 1.12, roof_h, flag=flag)
        for i in range(windows):
            wy = top + h * (0.18 + i * 0.26)
            ww, wh = w * 0.2, max(4, w * 0.36)
            if rng is not None and rng.random() < light_p:
                self.lights.append((cx - ww / 2, wy, ww, wh))

    def mask(self, rng, amp=1.2, cells=40):
        m = np.asarray(self.im, np.float32) / 255
        m = wobble(m, rng, amp * self.ss, cells)
        small = Image.fromarray((m * 255).astype(np.uint8), "L").resize(
            (self.im.width // self.ss, self.im.height // self.ss), Image.LANCZOS)
        return np.asarray(small, np.float32) / 255


def castle(c, x, base, s, rng, mirror=False):
    """An invented castle: a tall central keep with a needle spire, round towers stepping down
    on either side, curtain walls with crenels and a gate. s = scale (keep height ~ 520*s)."""
    f = -1 if mirror else 1
    X = lambda dx: x + f * dx * s
    # curtain wall and gate
    c.rect(min(X(-250), X(250)), base - 120 * s, max(X(-250), X(250)), base)
    c.crenels(min(X(-250), X(250)), max(X(-250), X(250)), base - 120 * s, 10 * s)
    # central keep
    c.rect(min(X(-70), X(70)), base - 330 * s, max(X(-70), X(70)), base)
    c.crenels(min(X(-80), X(80)), max(X(-80), X(80)), base - 330 * s, 9 * s)
    c.rect(min(X(-80), X(80)), base - 338 * s, max(X(-80), X(80)), base - 326 * s)
    c.tower(X(0), base - 330 * s, 64 * s, 120 * s, 230 * s, flag=26 * s * f, rng=rng, windows=2)
    c.tower(X(-48), base - 330 * s, 34 * s, 50 * s, 120 * s, flag=None)
    c.tower(X(48), base - 330 * s, 34 * s, 70 * s, 140 * s, flag=None)
    # tall round towers either side
    for dx, h, w, rh, fl in ((-150, 300, 58, 150, -20), (150, 250, 54, 140, 20), (-245, 210, 50, 120, -16), (245, 170, 46, 110, 16)):
        c.tower(X(dx), base, w * s, h * s, rh * s, flag=fl * s * f, rng=rng, windows=3, light_p=0.45)
    # little turrets clinging to the keep
    for dx, y, w, rh in ((-92, 250, 20, 60), (92, 280, 20, 64), (-112, 160, 18, 48), (112, 150, 18, 50)):
        c.rect(X(dx) - w * s / 2, base - y * s, X(dx) + w * s / 2, base - (y - 40) * s)
        c.cone(X(dx), base - y * s, w * 1.1 * s, rh * s)
    # gate arch: lit from inside
    gw, gh = 44 * s, 70 * s
    c.lights.append((x - gw / 2, base - gh, gw, gh, "arch"))
    for dx, y in ((-30, 260), (30, 250), (0, 210), (-200, 70), (200, 80)):
        if rng.random() < 0.7:
            c.lights.append((X(dx) - 5 * s, base - y * s, 10 * s, 18 * s))


def spire_cluster(c, x, base, s, rng):
    """A slender town spire with a gabled hall and a couple of gothic pinnacles."""
    c.rect(x - 40 * s, base - 260 * s, x + 40 * s, base)
    c.crenels(x - 44 * s, x + 44 * s, base - 260 * s, 8 * s)
    c.rect(x - 32 * s, base - 380 * s, x + 32 * s, base - 255 * s)
    # lantern stage with a round lit face
    c.rect(x - 38 * s, base - 392 * s, x + 38 * s, base - 378 * s)
    c.cone(x, base - 390 * s, 72 * s, 330 * s, flare=0.04, flag=None)
    c.rect(x - 1.2 * s, base - 760 * s, x + 1.2 * s, base - 700 * s)
    c.poly([(x - 9 * s, base - 735 * s), (x, base - 748 * s), (x + 9 * s, base - 735 * s), (x, base - 742 * s)])
    for dx in (-32, 32):
        c.cone(x + dx * s, base - 392 * s, 10 * s, 70 * s, flare=0)
    c.lights.append((x - 17 * s, base - 352 * s, 34 * s, 34 * s, "round"))
    # hall with steep gables beside it
    c.rect(x + 30 * s, base - 150 * s, x + 210 * s, base)
    for gx in (70, 130, 190):
        c.poly([(x + (gx - 30) * s, base - 148 * s), (x + gx * s, base - 220 * s), (x + (gx + 30) * s, base - 148 * s)])
        if rng.random() < 0.8:
            c.lights.append((x + (gx - 6) * s, base - 120 * s, 12 * s, 22 * s))
    for dx, h in ((-70, 200), (-110, 150)):
        c.tower(x + dx * s, base, 30 * s, h * s, 90 * s, rng=rng, windows=2, light_p=0.5)


def pines(c, x0, x1, base, rng, hmin, hmax):
    x = x0
    while x < x1:
        h = rng.uniform(hmin, hmax)
        w = h * rng.uniform(0.32, 0.42)
        tiers = 4
        for t in range(tiers):
            ty = base - h * t / tiers * 0.85
            tw = w * (1 - t / tiers * 0.65)
            c.poly([(x - tw / 2, ty), (x, ty - h * 0.42), (x + tw / 2, ty)])
        c.rect(x - w * 0.05, base - h * 0.2, x + w * 0.05, base + 4)
        x += w * rng.uniform(0.45, 0.8)


# ---------------------------------------------------------------- backdrop

def clouds_mask(rng, W, H, baseline, puff_r, spread, x0=None, x1=None, jitter=0.35):
    """A bank of billowing clouds: overlapping puffs along a wavy baseline."""
    x0 = -puff_r if x0 is None else x0
    x1 = W + puff_r if x1 is None else x1
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    x = x0
    while x < x1:
        r = puff_r * rng.uniform(0.6, 1.25)
        y = baseline(x) - r * rng.uniform(0.0, spread)
        d.ellipse([x - r, y - r, x + r, y + r * 0.9], fill=255)
        d.rectangle([x - r * 0.75, y, x + r * 0.75, H], fill=255)
        x += r * rng.uniform(0.55, 0.95) * (1 - jitter * rng.random())
    # fill below the puffs
    for xi in range(0, W, 4):
        d.rectangle([xi, int(baseline(xi)), xi + 4, H], fill=255)
    m = np.asarray(im, np.float32) / 255
    m = wobble(m, rng, puff_r * 0.08, max(W, H) / (puff_r * 0.9))
    return ndi.gaussian_filter(m, 1.2)


def glow_line(W, H, pts, width, blur):
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    d.line(pts, fill=255, width=max(1, int(width)), joint="curve")
    a = np.asarray(im, np.float32) / 255
    return ndi.gaussian_filter(a, blur) if blur else a


def curve(ctrl, n=600):
    """Catmull-Rom through the control points."""
    P = np.array(ctrl, np.float32)
    P = np.vstack([P[0], P, P[-1]])
    out = []
    seg = n // (len(P) - 3)
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for t in np.linspace(0, 1, seg, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(P[-2])
    return np.array(out)


def star_shape(d, x, y, r, rng):
    """Four-point twinkle with uneven arms, like an inked sparkle."""
    arms = [r * rng.uniform(0.8, 1.2) for _ in range(4)]
    w = r * 0.16
    pts = [(x, y - arms[0]), (x + w, y - w), (x + arms[1], y), (x + w, y + w),
           (x, y + arms[2]), (x - w, y + w), (x - arms[3], y), (x - w, y - w)]
    d.polygon(pts, fill=255)


def paint_backdrop(W=2560, H=1440, seed=7):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    v = yy / H

    # gouache sky: deep navy up top into teal, brushed in long horizontal strokes
    warp = (fbm(rng, H, W, 2, 3) - 0.5) * 0.10
    sky = ramp(v + warp, [(0, "#0b1730"), (0.22, "#13284a"), (0.45, "#1f4d68"), (0.66, "#2e6f82"),
                          (0.82, "#4f8f9c"), (1.0, "#79aab0")])
    streak = fbm(rng, H, W, 3, 5, aspect=14)
    strokes = fbm(rng, H, W, 2, 4, aspect=30)
    sky *= (1 + (streak - 0.5) * 0.22 + (strokes - 0.5) * 0.14)[..., None]
    # a darker sweep of the brush across the upper sky
    band_y = H * (0.13 + 0.05 * np.sin(xx / W * 3.1 + 0.6) - 0.06 * (xx / W))
    band = np.exp(-((yy - band_y) / (H * 0.035)) ** 2) * smoothstep(0.02, 0.35, xx / W) * smoothstep(1.02, 0.6, xx / W)
    band *= 0.5 + 0.8 * fbm(rng, H, W, 3, 4, aspect=20)
    sky = over(sky, hexrgb("#0a1430"), band * 0.75)
    # pale wisps drifting across the middle, dry-brushed
    for cy, amp, x_a, x_b in ((0.40, 0.22, 0.45, 1.05), (0.50, 0.18, -0.05, 0.4), (0.58, 0.16, 0.6, 1.05)):
        wy = H * cy + np.sin(xx / W * 5 + cy * 9) * H * 0.012
        wisp = np.exp(-((yy - wy) / (H * 0.018)) ** 2)
        wisp *= smoothstep(x_a, x_a + 0.15, xx / W) * smoothstep(x_b, x_b - 0.15, xx / W)
        wisp *= smoothstep(0.45, 0.85, fbm(rng, H, W, 4, 4, aspect=25))
        sky = over(sky, hexrgb("#d7e6ea"), wisp * amp * 2.2)

    # moon, top right, chalky and mottled
    mx, my, mr = W * 0.905, H * 0.15, H * 0.045
    md = np.hypot(xx - mx, yy - my)
    halo = np.exp(-np.maximum(md - mr, 0) / (mr * 1.6)) * 0.35
    sky = over(sky, hexrgb("#cfe3e6"), halo)
    moon = smoothstep(mr + 1.5, mr - 1.5, md)
    mott = fbm(rng, H, W, 40, 3)
    sky = over(sky, ramp(mott, [(0, "#d8d3c2"), (1, "#f6f1e2")]), moon)

    # stars: specks everywhere, a few inked twinkles
    st = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(st)
    for _ in range(520):
        x, y = rng.random() * W, (rng.random() ** 1.6) * H * 0.7
        r = rng.choice([0.9, 1.2, 1.6, 2.1], p=[0.45, 0.3, 0.17, 0.08])
        d.ellipse([x - r, y - r, x + r, y + r], fill=int(150 + rng.random() * 105))
    for x, y, r in ((W * 0.76, H * 0.09, 20), (W * 0.06, H * 0.12, 16), (W * 0.035, H * 0.36, 11),
                    (W * 0.965, H * 0.33, 13), (W * 0.32, H * 0.06, 12), (W * 0.58, H * 0.2, 9), (W * 0.13, H * 0.05, 9)):
        star_shape(d, x, y, r, rng)
    s = np.asarray(st, np.float32) / 255
    sky = over(sky, hexrgb("#fbf6e6"), ndi.gaussian_filter(s, 0.6) * 1.0)
    sky = over(sky, hexrgb("#fbf3d2"), ndi.gaussian_filter(s, 5) * 0.6)

    # the wand trail: rises from behind the castle, loops across the sky and ends near the moon
    trail = curve([(W * 0.17, H * 0.70), (W * 0.06, H * 0.50), (W * 0.10, H * 0.30), (W * 0.30, H * 0.22),
                   (W * 0.55, H * 0.27), (W * 0.74, H * 0.34), (W * 0.90, H * 0.30), (W * 0.955, H * 0.42),
                   (W * 0.91, H * 0.52), (W * 0.86, H * 0.46)], 900)
    pts = [tuple(p) for p in trail]
    # thin at both ends: draw in pieces with growing then shrinking width
    core = np.zeros((H, W), np.float32)
    n = len(pts)
    for i in range(0, n - 8, 8):
        t = i / n
        wdt = 1.5 + 4.5 * np.sin(np.pi * min(1, t * 1.15)) ** 0.7
        core = np.maximum(core, glow_line(W, H, pts[i:i + 9], wdt, 0))
    core = ndi.gaussian_filter(core, 1.0)
    glow = ndi.gaussian_filter(core, 14) * 3.2 + ndi.gaussian_filter(core, 40) * 4
    sky = sky + hexrgb("#e9e7a8") * np.clip(glow, 0, 1)[..., None] * 0.45
    sky = over(sky, hexrgb("#fbf7d6"), core * 0.95)
    # glitter shaken off the trail
    gl = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(gl)
    for i in range(0, n, 3):
        x, y = pts[i]
        for _ in range(2):
            ox, oy = rng.normal(0, 16), rng.normal(10, 22)
            r = rng.choice([0.8, 1.2, 1.8], p=[0.6, 0.3, 0.1])
            if rng.random() < 0.45:
                d.ellipse([x + ox - r, y + oy - r, x + ox + r, y + oy + r], fill=255)
    for i in (int(n * 0.35), int(n * 0.62), int(n * 0.93)):
        star_shape(d, pts[i][0], pts[i][1] - 6, 14, rng)
    g = np.asarray(gl, np.float32) / 255
    sky = over(sky, hexrgb("#fff8da"), g)
    sky = sky + hexrgb("#f5eeb0") * ndi.gaussian_filter(g, 4)[..., None] * 0.5

    # far clouds, back layer: soft periwinkle, they sit behind the skyline
    def cloud_layer(img, baseline, puff, spread, top_col, low_col, alpha, seed_off, x0=None, x1=None, light="#ffffff"):
        r = np.random.default_rng(seed + seed_off)
        m = clouds_mask(r, W, H, baseline, puff, spread, x0, x1)
        dens = wash(m, r, edge_px=puff * 0.18, bloom=0.4, edge_dark=0.35, gran=0.22)
        top_y = np.argmax(m > 0.5, axis=0).astype(np.float32)[None, :]
        top = np.clip((yy - top_y) / (puff * 2.2), 0, 1)
        col = ramp(top + (fbm(r, H, W, 5, 3) - 0.5) * 0.5, [(0, top_col), (1, low_col)])
        # sunlit tops: a paler rim on the upper edge of every puff
        up = np.clip(m - np.roll(m, int(puff * 0.12), axis=0), 0, 1)
        col = over(col, hexrgb(light), ndi.gaussian_filter(up, puff * 0.05) * 0.6)
        # the wash pools darker where it dried and lighter where it bloomed, but stays opaque
        # enough that nothing behind shows through
        col = col * (1 - np.clip(dens - 0.6, -0.3, 0.5)[..., None] * 0.5)
        col = over(col, hexrgb("#efc9d2"), smoothstep(0.55, 0.85, fbm(r, H, W, 3, 3)) * 0.35)
        return over(img, col, np.clip(0.93 + 0.07 * dens, 0, 1) * alpha * m)

    sky = cloud_layer(sky, lambda x: H * (0.82 + 0.04 * np.sin(x / W * 7.0)), H * 0.065, 1.3,
                      "#9fb5d6", "#6f87b4", 0.92, 1)

    # cut-paper skyline: an invented castle on the left, a slender spire and pines on the right
    cut = Cutter(W, H, ss=2)
    castle(cut, W * 0.115, H * 0.835, 0.92, rng)
    spire_cluster(cut, W * 0.905, H * 0.85, 0.78, rng)
    pines(cut, W * 0.80, W * 0.86, H * 0.86, rng, 70, 150)
    pines(cut, W * 0.94, W * 1.02, H * 0.86, rng, 80, 170)
    pines(cut, W * -0.01, W * 0.03, H * 0.90, rng, 90, 170)
    pines(cut, W * 0.22, W * 0.27, H * 0.89, rng, 60, 120)
    sil = cut.mask(rng, amp=1.0, cells=55)
    # the silhouette is painted, not printed: a little tonal drift and a lighter haze toward its foot
    silcol = ramp(fbm(rng, H, W, 6, 3) * 0.6 + smoothstep(H * 0.55, H * 0.95, yy) * 0.5,
                  [(0, "#0b1630"), (0.6, "#142545"), (1, "#22385e")])
    sky = over(sky, silcol, sil)
    # lit windows and the gate glow warm gold, like the clock face in a night painting
    li = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(li)
    for L in cut.lights:
        x, y, w_, h_ = L[:4]
        kind = L[4] if len(L) > 4 else "win"
        if kind == "round":
            d.ellipse([x, y, x + w_, y + h_], fill=255)
        elif kind == "arch":
            d.rectangle([x, y + w_ / 2, x + w_, y + h_], fill=255)
            d.ellipse([x, y, x + w_, y + w_], fill=255)
        else:
            d.rectangle([x, y + w_ / 2, x + w_, y + h_], fill=255)
            d.ellipse([x, y, x + w_, y + w_], fill=255)
    lm = np.asarray(li, np.float32) / 255 * (sil > 0.5)
    sky = sky + hexrgb("#f3c56b") * ndi.gaussian_filter(lm, 9)[..., None] * 0.35
    sky = over(sky, ramp(fbm(rng, H, W, 30, 2), [(0, "#e2ac52"), (1, "#f7dc95")]), lm * 0.95)

    # near clouds in pastel watercolor: lilac and blush, palest in front
    sky = cloud_layer(sky, lambda x: H * (0.90 + 0.03 * np.sin(x / W * 9.0 + 1.2)), H * 0.055, 1.0,
                      "#c9bfe0", "#9d9cc9", 0.95, 2)
    sky = cloud_layer(sky, lambda x: H * (0.955 + 0.03 * np.sin(x / W * 11.0 + 2.5)), H * 0.055, 1.1,
                      "#f2d4d6", "#c9b3d4", 0.96, 3, light="#fff8f2")

    # paper texture over everything, and a soft vignette
    sky *= paper_grain(rng, H, W, 1.2)[..., None]
    vig = 1 - 0.22 * smoothstep(0.55, 1.15, np.hypot((xx / W - 0.5) * 1.3, (yy / H - 0.45) * 1.1) * 1.6)
    sky *= vig[..., None]
    return to_img(sky)


# ---------------------------------------------------------------- paper

def paper_piece(w, h, seed, pad, radius=0.0, tint=None, deckle=1.0, shadow=0.38, tone="#f5eee0"):
    """A torn piece of cream watercolor paper: deckled edges, fibers, a faint wash,
    and a soft shadow so it seems to lie on top of the scene. pad = room for the shadow."""
    rng = np.random.default_rng(seed)
    S = 2
    W_, H_ = (w + 2 * pad) * S, (h + 2 * pad) * S
    yy, xx = np.mgrid[0:H_, 0:W_].astype(np.float32)
    # rounded rectangle distance
    r = radius * S
    qx = np.abs(xx - W_ / 2) - (w * S / 2 - r)
    qy = np.abs(yy - H_ / 2) - (h * S / 2 - r)
    sd = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
    # torn edge: a slow wander plus fibrous fuzz
    wander = (fbm(rng, H_, W_, max(W_, H_) / (70 * S), 3) - 0.5) * 5 * S * deckle
    fuzz = (noise(rng, H_, W_, H_ / (1.6 * S), W_ / (1.6 * S)) - 0.5) * 1.6 * S * deckle
    e = sd + wander + fuzz
    alpha = smoothstep(0.8 * S, -0.8 * S, e)
    # paper body
    base = np.broadcast_to(hexrgb(tone), (H_, W_, 3)).copy()
    base *= paper_grain(rng, H_, W_, 1.1)[..., None]
    if tint:
        for col, amt, cells in tint:
            m = smoothstep(0.45, 0.85, fbm(rng, H_, W_, cells, 4))
            base = over(base, hexrgb(col), m * amt)
    # the torn rim is whiter (bare fibers) with a thin darker lip just inside
    rim = smoothstep(-2.5 * S, -0.2 * S, e)
    base = over(base, hexrgb("#fffdf8"), rim * 0.7)
    lip = np.exp(-((e + 3.2 * S) / (1.2 * S)) ** 2)
    base *= (1 - lip * 0.05)[..., None]
    # shadow under the paper
    sh = ndi.gaussian_filter(alpha, 7 * S)
    sh = np.roll(sh, int(3 * S), axis=0)
    a_sh = sh * shadow
    out_a = alpha + a_sh * (1 - alpha)
    out_rgb = (base * alpha[..., None] + hexrgb("#07101f") * (a_sh * (1 - alpha))[..., None]) / np.maximum(out_a, 1e-4)[..., None]
    img = to_img(out_rgb, out_a)
    return img.resize((W_ // S * 2, H_ // S * 2), Image.LANCZOS)   # stored at 2x for retina


def ink_rule(w, h, seed):
    """A hand-inked wavy line, for dividers."""
    rng = np.random.default_rng(seed)
    S = 3
    im = Image.new("L", (w * S, h * S), 0)
    d = ImageDraw.Draw(im)
    xs = np.linspace(4 * S, (w - 4) * S, 120)
    ys = h * S / 2 + np.sin(xs / (w * S) * 9 + 1) * 1.6 * S + np.cumsum(rng.normal(0, 0.12, len(xs))) * S
    wid = 1.6 * S
    for i in range(len(xs) - 1):
        t = i / len(xs)
        ww = wid * (0.5 + 0.7 * np.sin(np.pi * t))
        d.line([(xs[i], ys[i]), (xs[i + 1], ys[i + 1])], fill=255, width=max(1, int(ww)))
    a = np.asarray(im.resize((w * 2, h * 2), Image.LANCZOS), np.float32) / 255
    return to_img(np.broadcast_to(hexrgb("#1f2b4a"), a.shape + (3,)), a * 0.85)


# ---------------------------------------------------------------- swatches

WC = {   # watercolor pigments matched to the booth's wand colors
    "blue":   dict(pig="#2f7fd0", deep="#1b4f98", seed=11),
    "green":  dict(pig="#4fb468", deep="#24773d", seed=23),
    "pink":   dict(pig="#d955b8", deep="#9c2783", seed=37),
    "purple": dict(pig="#9248c4", deep="#5c2287", seed=41),
    "red":    dict(pig="#d64052", deep="#99202f", seed=67),
    "gold":   dict(pig="#e2a52a", deep="#a86a0a", seed=53),
    "silver": dict(pig="#9aa4b6", deep="#5c6578", seed=79),
}


def blot(mask, spec, rng, S):
    """Paint a watercolor blot inside mask (supersampled), returns RGBA image array pieces."""
    h, w = mask.shape
    m = wobble(mask, rng, 2.2 * S, 7)
    m = ndi.gaussian_filter(m, 0.7 * S)
    dens = wash(m > 0.5, rng, edge_px=5 * S, bloom=0.45, edge_dark=0.65, gran=0.3)
    dens = ndi.gaussian_filter(dens, 0.6 * S) * smoothstep(0.35, 0.65, m)
    # a lighter, wetter middle where the brush was loaded with more water
    pig, deep = hexrgb(spec["pig"]), hexrgb(spec["deep"])
    k = np.clip(dens - 0.55, 0, 1)[..., None] * 1.6
    col = pig * (1 - k) + deep * k
    # back-run: a cauliflower bloom drifting in from one side
    bloom = smoothstep(0.62, 0.8, fbm(rng, h, w, 4, 4))
    col = over(col, np.minimum(pig * 1.25, 1), bloom * 0.35)
    a = np.clip(dens * 1.05, 0, 0.97)
    return col, a


def paint_mickey(name, spec, OUT=192):
    """Mickey ears blot. Same proportions and placement as the old oil-paint swatch, so the
    swatch's hit area and layout don't move: head radius 54 px, ears 0.62 of it at 45 degrees."""
    rng = np.random.default_rng(spec["seed"] + 900)
    S = 2
    N = OUT * S
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
    k = 0.54
    R, re, D = 100 * k, 62 * k, np.hypot(95, 95) * k
    cx, cy = OUT / 2, OUT / 2 + 28.5 * k
    circles = [(cx, cy, R * 0.97)] + [(cx + np.cos(np.radians(a)) * D, cy + np.sin(np.radians(a)) * D, re * 0.97) for a in (225, 315)]
    mask = np.zeros((N, N), np.float32)
    for ox, oy, r in circles:
        mask = np.maximum(mask, (np.hypot(xx - ox * S, yy - oy * S) < r * S).astype(np.float32))
    col, a = blot(mask, spec, rng, S)
    img = to_img(col, a)
    return img.resize((OUT, OUT), Image.LANCZOS)


def paint_shutter(name, spec, OUT=192):
    rng = np.random.default_rng(spec["seed"] + 500)
    S = 2
    N = OUT * S
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
    c = N / 2
    mask = (np.hypot(xx - c, (yy - c) * 1.02) < 80 * S).astype(np.float32)
    col, a = blot(mask, spec, rng, S)
    # the camera reads in ink on top, so keep the middle lighter
    mid = np.exp(-(np.hypot(xx - c, yy - c) / (46 * S)) ** 2)
    col = over(col, np.minimum(hexrgb(spec["pig"]) * 0.5 + 0.55, 1), mid * 0.35)
    return to_img(col, a).resize((OUT, OUT), Image.LANCZOS)


def paint_wash_card(w, h, col, seed, alpha=0.5):
    """A loose rectangle of watercolor wash, for the help screen steps."""
    rng = np.random.default_rng(seed)
    S = 1
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    inset = 10
    qx = np.abs(xx - w / 2) - (w / 2 - inset - 18)
    qy = np.abs(yy - h / 2) - (h / 2 - inset - 18)
    sd = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - 18
    sd += (fbm(rng, h, w, 6, 4) - 0.5) * 16
    m = smoothstep(1, -1, sd)
    dens = wash(m > 0.5, rng, edge_px=7, bloom=0.5, edge_dark=0.5, gran=0.25)
    dens = ndi.gaussian_filter(dens, 0.8)
    return to_img(np.broadcast_to(hexrgb(col), (h, w, 3)), np.clip(dens, 0, 1) * alpha)


def paint_castle_vignette(w=520, h=300, seed=19):
    """A small cut-paper castle on a watercolor cloud, for the corner of the help page."""
    rng = np.random.default_rng(seed)
    cut = Cutter(w, h, ss=3)
    castle(cut, w * 0.5, h * 0.80, 0.29, rng)
    sil = cut.mask(rng, amp=0.6, cells=30)
    # a cloud of a dozen puffs under the castle, fading out at the bottom
    im = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(im)
    for i in range(14):
        t = i / 13
        cx = w * (0.12 + 0.76 * t) + rng.normal(0, 6)
        r = h * (0.07 + 0.06 * np.sin(np.pi * t)) * rng.uniform(0.85, 1.15)
        cy = h * 0.80 - r * rng.uniform(0.1, 0.5)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    d.ellipse([w * 0.1, h * 0.74, w * 0.9, h * 0.98], fill=255)
    m = np.asarray(im, np.float32) / 255
    m = ndi.gaussian_filter(wobble(m, rng, 3, 16), 0.8)
    cdens = wash(m > 0.5, rng, edge_px=6, bloom=0.4, edge_dark=0.5, gran=0.25) * m
    ccol = ramp(np.linspace(0, 1, h)[:, None] * np.ones((1, w)), [(0, "#c9d2ee"), (0.8, "#b4bfe0"), (1, "#e9c9d3")])
    ccol = ccol * (1 - np.clip(cdens - 0.6, -0.3, 0.5)[..., None] * 0.4)
    ca = smoothstep(0.3, 0.7, m) * smoothstep(h * 0.99, h * 0.86, np.arange(h))[:, None]
    col = over(np.broadcast_to(hexrgb("#1d3157"), (h, w, 3)).copy(), ccol, ca / np.maximum(np.maximum(sil, ca), 1e-4))
    a = np.maximum(sil, ca)
    return to_img(col, a)


# ---------------------------------------------------------------- main

def main(what):
    if "backdrop" in what:
        save(paint_backdrop(), os.path.join(ART, "backdrop.jpg"), quality=86, optimize=True, progressive=True)
    if "paper" in what:
        warm = [("#f1d9d6", 0.35, 3), ("#d9e0f0", 0.3, 4)]
        save(paper_piece(76, 446, 101, 18, radius=14, tint=warm), os.path.join(ART, "paper-rail.webp"), quality=88, method=6)
        save(paper_piece(300, 80, 102, 18, radius=16, tint=warm), os.path.join(ART, "paper-bar.webp"), quality=88, method=6)
        save(paper_piece(330, 38, 103, 14, radius=10, tint=warm, deckle=0.7, shadow=0.3), os.path.join(ART, "paper-hint.webp"), quality=88, method=6)
        save(paper_piece(860, 660, 104, 24, radius=6, deckle=1.4, shadow=0.45,
                         tint=[("#f0d3d3", 0.45, 2), ("#d6dff2", 0.4, 3), ("#efe2c8", 0.3, 2)]),
             os.path.join(ART, "paper-page.webp"), quality=88, method=6)
    if "swatches" in what:
        for name, spec in WC.items():
            save(paint_mickey(name, spec), os.path.join(DAUBS, f"wc-mickey-{name}.png"), optimize=True)
            save(paint_shutter(name, spec), os.path.join(DAUBS, f"wc-shutter-{name}.png"), optimize=True)
    if "extras" in what:
        for i, col in enumerate(["#8fb2e3", "#e7a9c4", "#e9c27a", "#9dcfa8"]):
            save(paint_wash_card(380, 300, col, 200 + i, alpha=0.42), os.path.join(ART, f"wash-{i + 1}.png"), optimize=True)
        save(ink_rule(400, 14, 300), os.path.join(ART, "ink-rule.png"), optimize=True)
        save(paint_castle_vignette(), os.path.join(ART, "castle-vignette.png"), optimize=True)


if __name__ == "__main__":
    main(sys.argv[1:] or ["backdrop", "paper", "swatches", "extras"])
