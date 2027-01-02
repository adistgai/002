"""BETBOARD v5: prostowanie ciemnoczerwonych bloków bocznych (krzywe krawędzie,
uszka w narożnikach) i domknięcie styku z czarną bryłą (bez białego prześwitu).

Wejście:  assets/betboard/betboard-layers-v4.svg
Wyjście:  assets/betboard/betboard-layers-v5.svg
Metoda: próbkowanie konturu ścieżki, uproszczenie Douglasa-Peuckera (tolerancja
EPS w px) -> wielokąt o prostych krawędziach; prawa krawędź poszerzona pod czarną
bryłą o OVERLAP px, żeby nie prześwitywało białe tło.
"""
from __future__ import annotations
import math, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets" / "betboard"
SRC = ASSETS / "betboard-layers-v4.svg"
OUT = ASSETS / "betboard-layers-v5.svg"
DARK_RED = "#9A1319"
EPS = 2.5      # tolerancja DP (px)
OVERLAP = 1.2  # nachodzenie pod czarną bryłę (px)
TARGET_IDS = {"mark-dark-red-1", "mark-dark-red-2", "mark-dark-red-3"}


def parse(d):
    toks = re.findall(r"[MLCZmlcz]|-?\d*\.?\d+(?:e-?\d+)?", d)
    pts, cmd, i, cur, start = [], None, 0, (0.0, 0.0), None
    arity = {"M": 2, "L": 2, "C": 6, "Z": 0}
    out = []  # list of (cmd, args)
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t.upper(); i += 1
            if cmd == "Z":
                out.append(("Z", [])); continue
        n = arity[cmd]
        args = [float(v) for v in toks[i:i + n]]; i += n
        out.append((cmd, args))
    return out


def split_subpaths(segs):
    subs, cur = [], []
    for seg in segs:
        if seg[0] == "M" and cur:
            subs.append(cur); cur = []
        cur.append(seg)
    if cur:
        subs.append(cur)
    return subs


def polygon_area(pts):
    a = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % len(pts)]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2


def sample(segs):
    pts = []
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    for cmd, a in segs:
        if cmd == "M":
            cx, cy = sx, sy = a[0], a[1]; pts.append((cx, cy))
        elif cmd == "L":
            cx, cy = a[0], a[1]; pts.append((cx, cy))
        elif cmd == "C":
            x1, y1, x2, y2, x3, y3 = a
            for k in range(1, 9):
                t = k / 8; u = 1 - t
                x = u**3*cx + 3*u*u*t*x1 + 3*u*t*t*x2 + t**3*x3
                y = u**3*cy + 3*u*u*t*y1 + 3*u*t*t*y2 + t**3*y3
                pts.append((x, y))
            cx, cy = x3, y3
        elif cmd == "Z":
            cx, cy = sx, sy
    return pts


def rdp(pts, eps):
    if len(pts) < 3:
        return pts
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy) or 1e-9
    best, idx = -1.0, 0
    for i in range(1, len(pts) - 1):
        px, py = pts[i]
        d = abs(dy * px - dx * py + x1 * y0 - y1 * x0) / L
        if d > best:
            best, idx = d, i
    if best > eps:
        a = rdp(pts[:idx + 1], eps)
        b = rdp(pts[idx:], eps)
        return a[:-1] + b
    return [pts[0], pts[-1]]


def fmt(v):
    return ("%.2f" % v).rstrip("0").rstrip(".")


def poly_d(pts, overlap_x=0.0):
    xs = [p[0] for p in pts]
    xmax = max(xs)
    out = []
    for x, y in pts:
        if overlap_x and x > xmax - 3.0:
            x += overlap_x
        out.append((x, y))
    return "M" + "L".join(f"{fmt(x)} {fmt(y)}" for x, y in out) + "Z"


def main():
    text = SRC.read_text(encoding="utf-8")
    def repl(m):
        tag = m.group(0)
        idm = re.search(r'id="([^"]+)"', tag)
        if not idm or idm.group(1) not in TARGET_IDS:
            return tag
        d = re.search(r' d="([^"]+)"', tag).group(1)
        subs = split_subpaths(parse(d))
        # zachowaj największy podkontur (ciemnoczerwona bryła)
        pts = max((sample(sg) for sg in subs), key=polygon_area)
        if len(pts) > 1 and math.hypot(pts[0][0]-pts[-1][0], pts[0][1]-pts[-1][1]) < 1e-6:
            pts = pts[:-1]
        simp = rdp(pts, EPS)
        if len(simp) > 1 and math.hypot(simp[0][0]-simp[-1][0], simp[0][1]-simp[-1][1]) < 1e-6:
            simp = simp[:-1]
        nd = poly_d(simp, OVERLAP)
        return tag.replace(f' d="{d}"', f' d="{nd}"')
    new = re.sub(r"<path\b[^>]*/>", repl, text)
    OUT.write_text(new, encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
