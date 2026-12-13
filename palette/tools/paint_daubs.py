"""Paints the wand color swatches as little daubs of oil paint.

Each daub is a squeezed dollop of tube color with a brush smear dragged out of it,
streaked with white the way paint mixes on a real palette. Paint is simulated as a
height field (bristle ridges, a lip where the brush lifts, dry-brush breaks) and lit
from the top left, so the thick paint catches light like wet impasto.

Run:  python3 paint_daubs.py <out_dir>
Needs numpy and Pillow.
"""
import sys
import os
import numpy as np
from PIL import Image

SS = 2            # supersampling
OUT = 192         # output px (square)
N = OUT * SS


def value_noise(rng, shape, cells):
    """Smooth noise in [0,1] by upsampling a random grid with bicubic filtering."""
    g = rng.random((cells[0] + 3, cells[1] + 3)).astype(np.float32)
    img = Image.fromarray(g, mode="F").resize((shape[1] + 0, shape[0] + 0), Image.BICUBIC)
    a = np.asarray(img, dtype=np.float32)
    a = (a - a.min()) / (np.ptp(a) + 1e-6)
    return a


def fbm(rng, shape, base=4, octaves=4):
    out = np.zeros(shape, np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        c = base * 2 ** o
        out += amp * value_noise(rng, shape, (c, c))
        tot += amp
        amp *= 0.5
    return out / tot


def blur(a, sigma):
    if sigma <= 0:
        return a
    r = int(sigma * 3) + 1
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-x * x / (2 * sigma * sigma))
    k /= k.sum()
    a = np.apply_along_axis(lambda m: np.convolve(m, k, mode="same"), 0, a)
    a = np.apply_along_axis(lambda m: np.convolve(m, k, mode="same"), 1, a)
    return a


def noise1d(rng, n, cells):
    g = rng.random(cells + 3).astype(np.float32)
    xs = np.linspace(1, cells + 1, n)
    i = np.floor(xs).astype(int)
    t = xs - i
    t = t * t * (3 - 2 * t)
    return g[i] * (1 - t) + g[i + 1] * t


def bezier(p, n=220):
    p = np.asarray(p, np.float32)
    t = np.linspace(0, 1, n, dtype=np.float32)[:, None]
    if len(p) == 3:
        pts = (1 - t) ** 2 * p[0] + 2 * (1 - t) * t * p[1] + t ** 2 * p[2]
    else:
        pts = (1 - t) ** 3 * p[0] + 3 * (1 - t) ** 2 * t * p[1] + 3 * (1 - t) * t ** 2 * p[2] + t ** 3 * p[3]
    return pts


def stroke_uv(X, Y, pts):
    """Per pixel: u in [0,1] along the stroke, signed distance from its spine."""
    tang = np.gradient(pts, axis=0)
    tang /= np.linalg.norm(tang, axis=1, keepdims=True) + 1e-6
    flatx, flaty = X.ravel(), Y.ravel()
    best_d = np.full(flatx.shape, 1e9, np.float32)
    best_i = np.zeros(flatx.shape, np.int32)
    for s in range(0, len(pts), 32):
        P = pts[s:s + 32]
        d = (flatx[:, None] - P[None, :, 0]) ** 2 + (flaty[:, None] - P[None, :, 1]) ** 2
        i = d.argmin(1)
        dm = d[np.arange(len(i)), i]
        m = dm < best_d
        best_d[m] = dm[m]
        best_i[m] = i[m] + s
    P = pts[best_i]
    T = tang[best_i]
    dx, dy = flatx - P[:, 0], flaty - P[:, 1]
    side = np.sign(T[:, 0] * dy - T[:, 1] * dx)
    u = best_i / (len(pts) - 1)
    along = dx * T[:, 0] + dy * T[:, 1]
    past = ((best_i == len(pts) - 1) & (along > 0)) | ((best_i == 0) & (along < 0))
    d = np.where(past, 1e6, np.sqrt(best_d) * side)
    return u.reshape(X.shape).astype(np.float32), d.reshape(X.shape).astype(np.float32)


def hex2rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)], np.float32)


def mix(a, b, t):
    return a * (1 - t[..., None]) + b * t[..., None]


class Canvas:
    def __init__(self, rng):
        self.rng = rng
        y, x = np.mgrid[0:N, 0:N].astype(np.float32)
        # warp coordinates a touch so no edge is mathematically clean
        wx = (fbm(rng, (N, N), 3, 3) - 0.5) * 9 * SS
        wy = (fbm(rng, (N, N), 3, 3) - 0.5) * 9 * SS
        self.X, self.Y = x + wx, y + wy
        self.h = np.zeros((N, N), np.float32)
        self.a = np.zeros((N, N), np.float32)
        self.c = np.zeros((N, N, 3), np.float32)

    def lay(self, cov, height, col):
        """Wet-on-wet: new paint covers the old, height partly piles up."""
        cov = np.clip(cov, 0, 1)
        self.c = mix(self.c, col, cov)
        self.h = self.h * (1 - 0.6 * cov) + height * cov
        self.a = np.maximum(self.a, cov)

    def dollop(self, cx, cy, r, tube, deep, swirl=1.0):
        rng = self.rng
        dx, dy = (self.X - cx * SS) / (r * SS), (self.Y - cy * SS) / (r * SS)
        rr = np.sqrt(dx * dx + dy * dy)
        th = np.arctan2(dy, dx)
        n = fbm(rng, (N, N), 5, 3)
        edge = 1 + (n - 0.5) * 0.35
        cov = np.clip((edge - rr) * 10, 0, 1)
        # a squeezed curl of paint: folds that spiral in toward a peak
        lumps = fbm(rng, (N, N), 4, 3)
        folds = 0.5 + 0.5 * np.sin(th + rr * 4.5 * swirl + lumps * 7)
        grit = fbm(rng, (N, N), 16, 3)
        knife = 0.5 + 0.5 * np.sin((dx * 0.8 + dy) * 14 + lumps * 6)
        height = (np.clip(1 - rr / edge, 0, 1) ** 0.6) * (8 + 3.5 * folds + 4 * lumps + 2.5 * grit + 1.5 * knife) * SS
        t = np.clip(rr * 0.7 + (n - 0.5) * 0.6, 0, 1)
        col = mix(np.broadcast_to(deep, (N, N, 3)), np.broadcast_to(tube, (N, N, 3)), t)
        self.lay(cov, height, col)

    def smear(self, ctrl, width, tube, light, white_amt=0.5, load_drop=0.8, streak=7, thick=5.0):
        rng = self.rng
        pts = bezier([(px * SS, py * SS) for px, py in ctrl])
        u, d = stroke_uv(self.X, self.Y, pts)
        hw = width * SS / 2
        v = d / hw                                   # -1..1 across the brush
        vi = np.clip(((v + 1.4) / 2.8) * 511, 0, 511).astype(int)
        bristle = noise1d(rng, 512, 90)[vi]          # fine bristle ridges
        clump = noise1d(rng, 512, 14)[vi]            # bristle clumps
        ramp = np.clip((u - 0.5) / 0.5, 0, 1)
        load = np.clip(1 - load_drop * ramp * ramp * (3 - 2 * ramp) + (fbm(rng, (N, N), 6, 2) - 0.5) * 0.25, 0, 1)
        side = 1 + (noise1d(rng, 512, 6)[np.clip((u * 511).astype(int), 0, 511)] - 0.5) * 0.35
        inside = np.abs(v) < side
        # rounded where the brush lands, bristles thin out and break as it runs dry
        start = np.clip(u * 22, 0, 1)
        dry = (clump * 0.6 + bristle * 0.4) < (1.05 - load * 1.1)
        cov = inside * start * (~dry) * np.clip((side - np.abs(v)) * 6, 0, 1)
        ridge = 0.45 + 0.55 * bristle
        lip = np.exp(-((np.abs(v) - side * 0.9) ** 2) / 0.02) * 0.6     # paint pushed to the sides
        height = (ridge + lip) * thick * SS * (0.35 + 0.65 * load)
        # white folded into the color in long streaks, like a palette knife pull
        sm = fbm(rng, (N, N), 4, 3)
        streaks = noise1d(rng, 512, streak)[vi]
        wmix = np.clip((streaks * 0.7 + sm * 0.4 - (1.12 - white_amt)) * 2.6, 0, 1) * (0.25 + 0.6 * u)
        tone = np.clip(0.5 + (clump - 0.5) * 0.9 + (sm - 0.5) * 0.5, 0, 1)
        base = mix(np.broadcast_to(tube, (N, N, 3)), np.broadcast_to(light, (N, N, 3)), tone * 0.55)
        col = mix(base, np.broadcast_to(np.array([0.97, 0.96, 0.93], np.float32), (N, N, 3)), wmix)
        self.lay(cov.astype(np.float32), height, col)

    def render(self, glitter=0.0, glitter_tint=(1, 0.95, 0.8), sheen=0.0):
        rng = self.rng
        h = blur(self.h * self.a, 0.9 * SS)
        gy, gx = np.gradient(h)
        nx, ny, nz = -gx * 0.9, -gy * 0.9, np.ones_like(h)
        ln = np.sqrt(nx * nx + ny * ny + nz * nz)
        nx, ny, nz = nx / ln, ny / ln, nz / ln
        L = np.array([-0.55, -0.65, 0.6]); L /= np.linalg.norm(L)
        Hv = L + np.array([0, 0, 1.0]); Hv /= np.linalg.norm(Hv)
        diff = np.clip(nx * L[0] + ny * L[1] + nz * L[2], 0, 1)
        spec = np.clip(nx * Hv[0] + ny * Hv[1] + nz * Hv[2], 0, 1) ** 24
        cav = np.clip((h - blur(h, 4 * SS)) * 0.08, -0.35, 0.2)
        shade = 0.42 + 0.72 * diff + cav
        rgb = self.c * shade[..., None] + spec[..., None] * 0.5
        if sheen:   # pearly shift across the paint, for metallic colors
            s = fbm(rng, (N, N), 3, 3)
            rgb += (np.stack([s, 1 - s, 0.6 + 0.4 * s], -1) - 0.5) * sheen * diff[..., None]
        if glitter:
            fl = (rng.random((N, N)) > 1 - 0.0035 * glitter) & (self.a > 0.9)
            fl = blur(fl.astype(np.float32), 0.6 * SS) * 9
            rgb += fl[..., None] * np.array(glitter_tint) * (0.4 + 0.6 * diff[..., None])
        rgb = np.clip(rgb, 0, 1)
        a = np.clip(self.a, 0, 1)
        # soft contact shadow under the paint so it sits on the rail
        sh = blur(np.roll(np.roll(a, 3 * SS, 0), 2 * SS, 1), 3 * SS) * 0.45
        out_a = a + sh * (1 - a)
        out_rgb = (rgb * a[..., None]) / np.maximum(out_a, 1e-4)[..., None]
        img = np.dstack([out_rgb, out_a])
        im = Image.fromarray((img * 255).astype(np.uint8), "RGBA")
        return im.resize((OUT, OUT), Image.LANCZOS)


# Blue, green, pink, purple and red are sampled from the Disney Channel bumper screenshots
# Madison shared; gold and silver are the booth's own.
DAUBS = {
    "blue":   dict(tube="#2a8edb", deep="#125ea6", light="#6bbbef", seed=11, white=0.55),
    "green":  dict(tube="#5fd46c", deep="#2a9a3a", light="#9cecA2", seed=23, white=0.5),
    "pink":   dict(tube="#e655d2", deep="#b22aa2", light="#f293e6", seed=37, white=0.5),
    "purple": dict(tube="#b23ed6", deep="#7e1ca6", light="#d17ce8", seed=41, white=0.55),
    "gold":   dict(tube="#e0a21c", deep="#9a5a08", light="#ffd34d", seed=53, white=0.3, glitter=1.6, sheen=0.0),
    "red":    dict(tube="#dc3a4e", deep="#a3202f", light="#f07482", seed=67, white=0.35),
    "silver": dict(tube="#a3abb8", deep="#4f5664", light="#e6e9ef", seed=79, white=0.45, glitter=1.4, sheen=0.22,
                   tint=(0.95, 0.97, 1.0)),
}


def paint(name, spec):
    rng = np.random.default_rng(spec["seed"])
    cv = Canvas(rng)
    tube, deep, light = (hex2rgb(spec[k]) for k in ("tube", "deep", "light"))
    j = lambda s=1.0: (rng.random() - 0.5) * 2 * s
    fx = lambda x: x   # every daub faces the same way: dollop lower left, smear to the upper right
    # the smear: pulled diagonally across, a little curve, starting in the dollop
    a = (fx(54 + j(6)), 118 + j(8))
    b = (fx(92 + j(10)), 78 + j(10))
    c = (fx(156 + j(6)), 82 + j(10))
    cv.smear([a, b, c], width=78 + j(6), tube=tube, light=light, white_amt=spec["white"],
             load_drop=0.75, streak=int(6 + rng.integers(0, 4)))
    # a second, thinner pass with more white in it, like the brush going back
    a2 = (fx(72 + j(6)), 126 + j(6))
    c2 = (fx(160 + j(6)), 112 + j(8))
    cv.smear([a2, (fx(112 + j(8)), 130 + j(8)), c2], width=38 + j(4), tube=light, light=tube,
             white_amt=min(0.85, spec["white"] + 0.25), load_drop=0.9, streak=5, thick=3.5)
    # squeezed tube color sitting on top at one end
    cv.dollop(fx(58 + j(5)), 124 + j(5), 38 + j(3), tube, deep, swirl=1 + j(0.3))
    return cv.render(glitter=spec.get("glitter", 0), glitter_tint=spec.get("tint", (1, 0.93, 0.7)),
                     sheen=spec.get("sheen", 0))


def paint_button(name, spec):
    """A round dab of solid tube color for the shutter, smoothed flat with a palette knife."""
    rng = np.random.default_rng(spec["seed"] + 500)
    cv = Canvas(rng)
    tube = hex2rgb(spec["tube"])
    c = OUT / 2
    dx, dy = (cv.X - c * SS) / (78 * SS), (cv.Y - c * SS) / (78 * SS)
    rr = np.sqrt(dx * dx + dy * dy)
    n = fbm(rng, (N, N), 5, 3)
    edge = 1 + (n - 0.5) * 0.1
    cov = np.clip((edge - rr) * 14, 0, 1)
    # a few broad, flat knife passes and soft lumps, no spiral
    lumps = fbm(rng, (N, N), 3, 3)
    knife = 0.5 + 0.5 * np.sin((dx * 0.35 + dy) * 5 + lumps * 3)
    grit = fbm(rng, (N, N), 22, 2)
    height = (np.clip(1 - rr / edge, 0, 1) ** 0.35) * (7 + 2.5 * lumps + 1.2 * knife + 0.8 * grit) * SS
    # same paint as the Mickey swatch: lit from inside and glittering, so the two always match
    light = hex2rgb(spec["light"])
    inner = np.clip(1 - rr, 0, 1)
    col = mix(np.broadcast_to(tube, (N, N, 3)), np.broadcast_to(light, (N, N, 3)), inner ** 1.5 * 0.55)
    cv.lay(cov, height, col)
    tint = spec.get("tint", tuple(0.55 + 0.45 * light))
    return cv.render(glitter=max(spec.get("glitter", 0), 2.2), glitter_tint=tint, sheen=0)


def paint_mickey(name, spec):
    """A solid dab of tube color in the Disney ears silhouette (head plus two ears), for the swatches.
    Proportions match earsShape() in the booth: ears at 45 degrees, 0.62 of the head's size."""
    rng = np.random.default_rng(spec["seed"] + 900)
    cv = Canvas(rng)
    tube = hex2rgb(spec["tube"])
    k = 0.54                                    # booth units (head radius 100) to output px
    R, re, D = 100 * k, 62 * k, np.hypot(95, 95) * k
    cx, cy = OUT / 2, OUT / 2 + 28.5 * k
    circles = [(cx, cy, R)]
    for a in (225, 315):
        t = np.radians(a)
        circles.append((cx + np.cos(t) * D, cy + np.sin(t) * D, re))
    n = fbm(rng, (N, N), 6, 3)
    lumps = fbm(rng, (N, N), 3, 3)
    grit = fbm(rng, (N, N), 22, 2)
    cov = np.zeros((N, N), np.float32)
    dome = np.zeros((N, N), np.float32)
    for (ox, oy, r) in circles:
        dx, dy = (cv.X - ox * SS) / (r * SS), (cv.Y - oy * SS) / (r * SS)
        rr = np.sqrt(dx * dx + dy * dy)
        edge = 1 + (n - 0.5) * 0.12
        cov = np.maximum(cov, np.clip((edge - rr) * 14 * r / R, 0, 1))
        dome = np.maximum(dome, np.clip(1 - rr / edge, 0, 1) ** 0.35)
    height = dome * (7 + 2.5 * lumps + 0.8 * grit) * SS
    # lit from inside like the wand line: paler toward the middle of each lobe
    inner = np.zeros((N, N), np.float32)
    for (ox, oy, r) in circles:
        dx, dy = (cv.X - ox * SS) / (r * SS), (cv.Y - oy * SS) / (r * SS)
        inner = np.maximum(inner, np.clip(1 - np.sqrt(dx * dx + dy * dy), 0, 1))
    light = hex2rgb(spec["light"])
    col = mix(np.broadcast_to(tube, (N, N, 3)), np.broadcast_to(light, (N, N, 3)), inner ** 1.5 * 0.55)
    cv.lay(cov, height, col)
    # every color sparkles, like the glitter the wand leaves behind
    tint = spec.get("tint", tuple(0.55 + 0.45 * light))
    return cv.render(glitter=max(spec.get("glitter", 0), 2.2), glitter_tint=tint, sheen=0)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out, exist_ok=True)
    only = sys.argv[2:] or list(DAUBS)
    for name in only:
        im = paint(name, DAUBS[name])
        bbox = im.getbbox()
        im.save(os.path.join(out, f"{name}.png"), optimize=True)
        paint_mickey(name, DAUBS[name]).save(os.path.join(out, f"mickey-{name}.png"), optimize=True)
        paint_button(name, DAUBS[name]).save(os.path.join(out, f"shutter-{name}.png"), optimize=True)
        print(name, bbox)
