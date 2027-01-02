"""Dopasowanie prostych krawędzi warstw BETBOARD do oryginalnego rastra (subpikselowo).

Wejście:  assets/betboard/betboard-layers.svg (wektor) + PNG źródłowy (osadzony w BetboardLogoWektor.svg)
Wyjście:  assets/betboard/betboard-layers-v3.svg (nowy plik, poprzednie wersje zostają)

Dla każdego prostego odcinka (L) mierzymy w rastrze, gdzie przebiega granica dwóch kolorów
(profil jasności prostopadle do krawędzi, przecięcie z progiem połówkowym), dopasowujemy prostą
metodą najmniejszych kwadratów i wyliczamy narożniki jako przecięcia sąsiednich prostych.
Krzywe (C) i ich połączenia z odcinkami nie są zmieniane.
"""

from __future__ import annotations

import base64
import io
import math
import re
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets" / "betboard"
SRC_VECTOR = ASSETS / "betboard-layers.svg"
OUT_VECTOR = ASSETS / "betboard-layers-v3.svg"
RASTER_SOURCE = ASSETS / "BetboardLogoWektor.svg"

SEARCH = 1.8      # maksymalne przesunięcie krawędzi (px) przy szukaniu przecięcia
PROFILE = 2.5     # zasięg profilu prostopadłego (px)
STEP = 0.1        # krok profilu
MIN_CONTRAST = 35 # minimalny kontrast granicy (0-255 jasności)


def load_reference() -> np.ndarray:
    text = RASTER_SOURCE.read_text(encoding="utf-8")
    m = re.search(r"base64,([A-Za-z0-9+/=]+)", text)
    img = Image.open(io.BytesIO(base64.b64decode(m.group(1)))).convert("RGBA")
    flat = Image.new("RGBA", img.size, (255, 255, 255, 255))
    flat.alpha_composite(img)
    gray = np.asarray(flat.convert("L")).astype(float)
    return gray


def sample(gray: np.ndarray, x: float, y: float) -> float:
    """Bilinear sampling; współrzędne w pikselach, środek piksela i to i+0.5."""
    xf, yf = x - 0.5, y - 0.5
    x0, y0 = int(math.floor(xf)), int(math.floor(yf))
    dx, dy = xf - x0, yf - y0
    h, w = gray.shape
    x0c, x1c = min(max(x0, 0), w - 1), min(max(x0 + 1, 0), w - 1)
    y0c, y1c = min(max(y0, 0), h - 1), min(max(y0 + 1, 0), h - 1)
    return (gray[y0c, x0c] * (1 - dx) * (1 - dy) + gray[y0c, x1c] * dx * (1 - dy)
            + gray[y1c, x0c] * (1 - dx) * dy + gray[y1c, x1c] * dx * dy)


def fill_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return 0.299 * r + 0.587 * g + 0.114 * b


def parse_subpaths(d: str):
    toks = re.findall(r"[MLCZ]|-?\d+\.?\d*", d)
    subs = []
    i = 0
    while i < len(toks):
        t = toks[i]
        if t == "M":
            subs.append({"start": (float(toks[i + 1]), float(toks[i + 2])), "segs": [], "closed": False})
            i += 3
        elif t == "L":
            subs[-1]["segs"].append(("L", (float(toks[i + 1]), float(toks[i + 2]))))
            i += 3
        elif t == "C":
            v = [float(x) for x in toks[i + 1:i + 7]]
            subs[-1]["segs"].append(("C", (v[0], v[1]), (v[2], v[3]), (v[4], v[5])))
            i += 7
        elif t == "Z":
            subs[-1]["closed"] = True
            i += 1
        else:
            i += 1
    return subs


def seg_end(seg):
    return seg[1] if seg[0] == "L" else seg[3]


def fit_segment(gray, p0, p1, lum_fill):
    """Zwraca dopasowaną prostą (punkt, kierunek) albo None."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dy)
    if length < 6.0:
        return None
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    offs = np.arange(-PROFILE, PROFILE + 1e-9, STEP)
    pts = []
    for t in np.linspace(0.15, 0.85, max(6, int(length / 2))):
        cx, cy = p0[0] + dx * t, p0[1] + dy * t
        prof = np.array([sample(gray, cx + nx * o, cy + ny * o) for o in offs])
        v_minus, v_plus = prof[0], prof[-1]
        outside = v_minus if abs(v_minus - lum_fill) > abs(v_plus - lum_fill) else v_plus
        contrast = abs(outside - lum_fill)
        if contrast < MIN_CONTRAST:
            continue
        thr = (lum_fill + outside) / 2
        # szukamy przejścia przez próg najbliżej zera
        best = None
        for k in range(len(offs) - 1):
            a, b = prof[k], prof[k + 1]
            if (a - thr) * (b - thr) <= 0 and a != b:
                s = offs[k] + (thr - a) / (b - a) * STEP
                if abs(s) <= SEARCH and (best is None or abs(s) < abs(best)):
                    best = s
        if best is not None:
            pts.append((cx + nx * best, cy + ny * best))
    if len(pts) < 5:
        return None
    P = np.array(pts)
    c = P.mean(axis=0)
    cov = np.cov((P - c).T)
    vals, vecs = np.linalg.eigh(cov)
    d = vecs[:, np.argmax(vals)]
    if d[0] * ux + d[1] * uy < 0:
        d = -d
    ang = math.degrees(math.acos(max(-1, min(1, d[0] * ux + d[1] * uy))))
    if ang > 8:  # zbyt duża zmiana kierunku — zostaw oryginał
        return None
    return c, d


def intersect(l1, l2):
    (p, d), (q, e) = l1, l2
    den = d[0] * e[1] - d[1] * e[0]
    if abs(den) < 1e-9:
        return None
    t = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / den
    return (p[0] + d[0] * t, p[1] + d[1] * t)


def project(line, pt):
    p, d = line
    t = (pt[0] - p[0]) * d[0] + (pt[1] - p[1]) * d[1]
    return (p[0] + d[0] * t, p[1] + d[1] * t)


def refine_d(d: str, gray, lum_fill: float, ox: float, oy: float) -> str:
    out_parts = []
    for sub in parse_subpaths(d):
        start = sub["start"]
        segs = sub["segs"]
        pts = [start] + [seg_end(s) for s in segs]
        # przesunięcie do współrzędnych rastra
        def to_px(p):
            return (p[0] + ox, p[1] + oy)
        def from_px(p):
            return (p[0] - ox, p[1] - oy)
        lines = []
        for i, s in enumerate(segs):
            if s[0] != "L":
                lines.append(None)
                continue
            p0, p1 = to_px(pts[i]), to_px(pts[i + 1])
            fit = fit_segment(gray, p0, p1, lum_fill)
            if fit is not None:
                c, dd = fit
                lines.append((from_px(c), dd))
            else:
                lines.append(None)
        new_pts = list(pts)
        # wierzchołki między dwoma dopasowanymi odcinkami: przecięcie prostych
        for i in range(1, len(pts) - 1):
            a, b = lines[i - 1], lines[i]
            if segs[i - 1][0] == "L" and segs[i][0] == "L" and a is not None and b is not None:
                x = intersect(a, b)
                if x is not None and math.dist(x, pts[i]) <= 2.0:
                    new_pts[i] = x
                    continue
            # tylko jedna strona dopasowana: rzut na jej prostą
            if segs[i - 1][0] == "L" and a is not None:
                new_pts[i] = project(a, pts[i])
            elif segs[i][0] == "L" and b is not None:
                new_pts[i] = project(b, pts[i])
        f = lambda v: ("%.2f" % v).rstrip("0").rstrip(".")
        parts = [f"M{f(new_pts[0][0])} {f(new_pts[0][1])}"]
        for i, s in enumerate(segs):
            if s[0] == "L":
                parts.append(f"L{f(new_pts[i + 1][0])} {f(new_pts[i + 1][1])}")
            else:
                # krzywe: zachowujemy punkty kontrolne, zmieniamy tylko koniec, jeśli został przesunięty
                end_old = pts[i + 1]
                end_new = new_pts[i + 1]
                c1, c2 = s[1], s[2]
                parts.append("C" + " ".join(f"{f(x)} {f(y)}" for x, y in (c1, c2, end_new)))
        if sub["closed"]:
            parts.append("Z")
        out_parts.append("".join(parts))
    return "".join(out_parts)


def estimate_offset(svg: str, gray: np.ndarray):
    """Znajduje przesunięcie układu SVG względem rastra (najmniejszy błąd)."""
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    from motionkit.svg_utils import render_png  # noqa: PLC0415
    vb = [float(x) for x in re.search(r'viewBox="([^"]+)"', svg).group(1).split()]
    vw, vh = round(vb[2]), round(vb[3])
    o = np.asarray(Image.open(io.BytesIO(render_png(svg, vw, vh, "#ffffff"))).convert("L")).astype(float)
    best = None
    for ox in range(5):
        for oy in range(5):
            r = gray[oy:oy + vh, ox:ox + vw]
            if r.shape != o.shape:
                continue
            err = np.abs(o - r).mean()
            if best is None or err < best[0]:
                best = (err, ox, oy)
    return best[1], best[2]


def main() -> None:
    svg = SRC_VECTOR.read_text(encoding="utf-8")
    gray = load_reference()
    ox, oy = estimate_offset(svg, gray)
    print(f"przesunięcie rastra: ({ox}, {oy})")

    def repl(m):
        tag = m.group(0)
        d = re.search(r' d="([^"]+)"', tag)
        fill_m = re.search(r' fill="(#[0-9A-Fa-f]{6})"', tag)
        if not d or not fill_m:
            return tag
        new_d = refine_d(d.group(1), gray, fill_luminance(fill_m.group(1)), ox, oy)
        return tag.replace(d.group(0), f' d="{new_d}"', 1)

    text = re.sub(r"<path\b[^>]*>", repl, svg)
    OUT_VECTOR.write_text(text, encoding="utf-8")
    print(f"zapisano: {OUT_VECTOR.name}")


if __name__ == "__main__":
    main()
