"""Regularyzacja prostych kształtów BETBOARD: paski liter E/T -> zaokrąglone prostokąty,
czerwone kropki -> koła. Parametry mierzone subpikselowo w oryginalnym PNG.

Wejście:  assets/betboard/betboard-layers-v3.svg
Wyjście:  assets/betboard/betboard-layers-v4.svg
"""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

import numpy as np
from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from refine_layers import load_reference, sample, fill_luminance, estimate_offset  # noqa: E402

ASSETS = ROOT / "assets" / "betboard"
SRC = ASSETS / "betboard-layers-v3.svg"
OUT = ASSETS / "betboard-layers-v4.svg"
NS = "{http://www.w3.org/2000/svg}"
K = 0.5523  # stała aproksymacji łuku kubicznym
RECT_GROUPS = {"letter-E", "letter-T"}
CIRCLE_IDS = {"mark-red-2", "mark-red-4"}


def crossing_x(gray, y, x_from, x_to, thr):
    """Subpikselowe przejście przez próg między x_from a x_to (kierunek zgodny z kolejnością)."""
    xs = np.arange(x_from, x_to, 0.1 if x_to > x_from else -0.1)
    prev = sample(gray, xs[0], y)
    for x in xs[1:]:
        cur = sample(gray, x, y)
        if (prev - thr) * (cur - thr) <= 0 and prev != cur:
            return x - 0.1 * (cur - thr) / (cur - prev) * (1 if x_to > x_from else -1)
        prev = cur
    return None


def crossing_y(gray, x, y_from, y_to, thr):
    ys = np.arange(y_from, y_to, 0.1 if y_to > y_from else -0.1)
    prev = sample(gray, x, ys[0])
    for y in ys[1:]:
        cur = sample(gray, x, y)
        if (prev - thr) * (cur - thr) <= 0 and prev != cur:
            return y - 0.1 * (cur - thr) / (cur - prev) * (1 if y_to > y_from else -1)
        prev = cur
    return None


def bbox_of_path(d):
    nums = [float(v) for v in re.findall(r"-?\d+\.?\d*", d)]
    xs, ys = nums[0::2], nums[1::2]
    return min(xs), min(ys), max(xs), max(ys)


def fit_rect(gray, bb, thr):
    x0, y0, x1, y1 = bb
    m = 3.0
    lefts, rights, tops, bots = [], [], [], []
    h = y1 - y0
    w = x1 - x0
    for y in np.linspace(y0 + h * 0.3, y0 + h * 0.7, 12):
        a = crossing_x(gray, y, x0 - m, x0 + m, thr)
        b = crossing_x(gray, y, x1 + m, x1 - m, thr)
        if a is not None: lefts.append(a)
        if b is not None: rights.append(b)
    for x in np.linspace(x0 + w * 0.3, x0 + w * 0.7, 12):
        a = crossing_y(gray, x, y0 - m, y0 + m, thr)
        b = crossing_y(gray, x, y1 + m, y1 - m, thr)
        if a is not None: tops.append(a)
        if b is not None: bots.append(b)
    if not (lefts and rights and tops and bots):
        return None
    L, R = float(np.median(lefts)), float(np.median(rights))
    T, B = float(np.median(tops)), float(np.median(bots))
    # promień narożnika: dopasowanie profilu lewej krawędzi w górnych wierszach
    best = (1e9, 0.0)
    for r in np.arange(0.0, min(R - L, B - T) / 2 + 1e-9, 0.25):
        err = 0.0; n = 0
        for dy in np.arange(0.25, min(8.0, B - T), 0.5):
            obs = crossing_x(gray, T + dy, L - m, L + m * 2, thr)
            if obs is None: continue
            if r <= 0:
                pred = L
            else:
                if dy >= r:
                    pred = L
                else:
                    pred = L + r - math.sqrt(max(0.0, r * r - (r - dy) ** 2))
            err += (obs - pred) ** 2; n += 1
        if n and err / n < best[0]:
            best = (err / n, r)
    return L, T, R, B, best[1]


def rect_d(L, T, R, B, r):
    r = min(r, (R - L) / 2, (B - T) / 2)
    f = lambda v: ("%.2f" % v).rstrip("0").rstrip(".")
    if r < 0.2:
        return f"M{f(L)} {f(T)}L{f(R)} {f(T)}L{f(R)} {f(B)}L{f(L)} {f(B)}Z"
    k = K * r
    return (f"M{f(L + r)} {f(T)}L{f(R - r)} {f(T)}"
            f"C{f(R - r + k)} {f(T)} {f(R)} {f(T + r - k)} {f(R)} {f(T + r)}"
            f"L{f(R)} {f(B - r)}"
            f"C{f(R)} {f(B - r + k)} {f(R - r + k)} {f(B)} {f(R - r)} {f(B)}"
            f"L{f(L + r)} {f(B)}"
            f"C{f(L + r - k)} {f(B)} {f(L)} {f(B - r + k)} {f(L)} {f(B - r)}"
            f"L{f(L)} {f(T + r)}"
            f"C{f(L)} {f(T + r - k)} {f(L + r - k)} {f(T)} {f(L + r)} {f(T)}Z")


def circle_d(cx, cy, r):
    f = lambda v: ("%.2f" % v).rstrip("0").rstrip(".")
    k = K * r
    return (f"M{f(cx)} {f(cy - r)}"
            f"C{f(cx + k)} {f(cy - r)} {f(cx + r)} {f(cy - k)} {f(cx + r)} {f(cy)}"
            f"C{f(cx + r)} {f(cy + k)} {f(cx + k)} {f(cy + r)} {f(cx)} {f(cy + r)}"
            f"C{f(cx - k)} {f(cy + r)} {f(cx - r)} {f(cy + k)} {f(cx - r)} {f(cy)}"
            f"C{f(cx - r)} {f(cy - k)} {f(cx - k)} {f(cy - r)} {f(cx)} {f(cy - r)}Z")


def fit_circle(gray, bb, thr):
    """Środek i promień z przecięć granicy: poziomo (wiersze) i pionowo (kolumny)."""
    x0, y0, x1, y1 = bb
    m = 3.0
    cxs, rxs, cys, rys = [], [], [], []
    for y in np.linspace(y0 + (y1 - y0) * 0.35, y0 + (y1 - y0) * 0.65, 10):
        a = crossing_x(gray, y, x0 - m, x0 + m, thr)
        b = crossing_x(gray, y, x1 + m, x1 - m, thr)
        if a is not None and b is not None:
            cxs.append((a + b) / 2); rxs.append((b - a) / 2)
    for x in np.linspace(x0 + (x1 - x0) * 0.35, x0 + (x1 - x0) * 0.65, 10):
        a = crossing_y(gray, x, y0 - m, y0 + m, thr)
        b = crossing_y(gray, x, y1 + m, y1 - m, thr)
        if a is not None and b is not None:
            cys.append((a + b) / 2); rys.append((b - a) / 2)
    if len(rxs) < 4 or len(rys) < 4:
        return None
    cx = float(np.median(cxs)); cy = float(np.median(cys))
    r = (float(np.median(rxs)) + float(np.median(rys))) / 2
    return cx, cy, r


def main() -> None:
    from refine_layers import estimate_offset as _eo  # noqa: F401
    text = SRC.read_text(encoding="utf-8")
    gray = load_reference()
    ox, oy = estimate_offset(text, gray)
    print(f"przesunięcie rastra: ({ox}, {oy})")
    root = etree.fromstring(text.encode("utf-8"))
    changed = []
    parent_of = {c: p for p in root.iter() for c in p}
    for path in list(root.iter(NS + "path")):
        pid = path.get("id") or ""
        parent = parent_of.get(path)
        gid = (parent.get("id") or "") if parent is not None and parent.tag == NS + "g" else ""
        d = path.get("d")
        fill = path.get("fill") or (parent.get("fill") if parent is not None else None)
        if not d or not fill or not fill.startswith("#"):
            continue
        is_rect = gid in RECT_GROUPS
        is_circle = pid in CIRCLE_IDS
        if not (is_rect or is_circle):
            continue
        if True:
            bb = bbox_of_path(d)
            # przesunięcie do współrzędnych rastra
            rb = (bb[0] + ox, bb[1] + oy, bb[2] + ox, bb[3] + oy)
            thr = (fill_luminance(fill) + 255.0) / 2
            if is_rect:
                res = fit_rect(gray, rb, thr)
                if res is None:
                    continue
                L, T, R, B, r = res
                new = rect_d(L - ox, T - oy, R - ox, B - oy, r)
                changed.append((gid, "rect", [round(v - o, 2) for v, o in zip(res[:4], (ox, oy, ox, oy))], round(r, 2)))
            else:
                res = fit_circle(gray, rb, thr)
                if res is None:
                    continue
                cx, cy, r = res
                new = circle_d(cx - ox, cy - oy, r)
                changed.append((gid, "circle", round(r, 2)))
            path.set("d", new)
    OUT.write_text('<?xml version="1.0" encoding="UTF-8"?>\n' + etree.tostring(root, encoding="unicode") + "\n", encoding="utf-8")
    for c in changed:
        print(c)
    print(f"zapisano: {OUT.name} (zmienione: {len(changed)})")


if __name__ == "__main__":
    main()
