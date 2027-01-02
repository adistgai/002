"""Geometry cleanup for traced paths: rebuild wobble into real lines and smooth curves.

Tracer odwzorowuje szum JPEG-a: długa prosta krawędź składa się z dziesiątek drgających
mikro-krzywych, a łuk „garbi się” co kilka pikseli. Oko czyta to jako tandetny, rozjechany
wektor, choć kontur jest wierny pikselowo.

Dwie funkcje, obie bez zmiany sensu kształtu (tolerancja w pikselach):

* :func:`refit_path` — spłaszcza ścieżkę, upraszcza ją (RDP) i odtwarza z punktów świetnych
  gładkie krzywe Catmull-Roma z ostrymi narożnikami. Efekt: proste są proste, łuki gładkie.
* :func:`straighten` — lekki wariant: skleja sąsiednie segmenty w odcinek, dopóki mieszczą się
  w tolerancji, zostawiając krzywe nietknięte. Dobry jako druga warstwa czyszczenia.
"""

from __future__ import annotations

import math
import re

_TOKEN = re.compile(r"[MmLlCcSsQqTtHhVvZz]|-?(?:\d+\.?\d*|\.\d+)")
_ARGS = {"M": 2, "L": 2, "C": 6, "S": 4, "Q": 4, "T": 2, "H": 1, "V": 1, "Z": 0}


def _fmt(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _parse(d: str) -> list[dict]:
    """Rozbij ścieżkę na segmenty z punktami kontrolnymi (współrzędne absolutne)."""
    tokens = _TOKEN.findall(d)
    segs: list[dict] = []
    x = y = sx = sy = 0.0
    cmd = "M"
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if not tok[0].isdigit() and tok[0] not in "-.":
            cmd = tok
            i += 1
            if cmd.upper() == "Z":
                segs.append({"type": "Z", "p0": (x, y), "ctrl": [], "end": (sx, sy)})
                x, y = sx, sy
            continue
        need = _ARGS.get(cmd.upper(), 2)
        args: list[float] = []
        while i < len(tokens) and len(args) < need:
            val = tokens[i]
            if not val[0].isdigit() and val[0] not in "-.":
                break
            args.append(float(val))
            i += 1
        if len(args) < need:
            break
        rel = cmd.islower()
        c = cmd.upper()
        if c == "M":
            px, py = (x + args[0], y + args[1]) if rel else (args[0], args[1])
            segs.append({"type": "M", "p0": (x, y), "ctrl": [], "end": (px, py)})
            x, y = sx, sy = px, py
            cmd = "l" if rel else "L"
        elif c == "C":
            pts = [(args[0], args[1]), (args[2], args[3]), (args[4], args[5])]
            if rel:
                pts = [(x + qx, y + qy) for qx, qy in pts]
            segs.append({"type": "C", "p0": (x, y), "ctrl": pts[:2], "end": pts[2]})
            x, y = pts[2]
        elif c == "L":
            px, py = (x + args[0], y + args[1]) if rel else (args[0], args[1])
            segs.append({"type": "L", "p0": (x, y), "ctrl": [], "end": (px, py)})
            x, y = px, py
        elif c == "H":
            px = x + args[0] if rel else args[0]
            segs.append({"type": "L", "p0": (x, y), "ctrl": [], "end": (px, y)})
            x = px
        elif c == "V":
            py = y + args[0] if rel else args[0]
            segs.append({"type": "L", "p0": (x, y), "ctrl": [], "end": (x, py)})
            y = py
        elif c in ("S", "Q", "T"):
            ex, ey = args[-2], args[-1]
            if rel:
                ex, ey = x + ex, y + ey
            segs.append({"type": "L", "p0": (x, y), "ctrl": [], "end": (ex, ey)})
            x, y = ex, ey
    return segs


def _serialize(segs: list[dict]) -> str:
    out: list[str] = []
    for seg in segs:
        if seg["type"] in ("M", "L"):
            out.append(f"{seg['type'][0]}{_fmt(seg['end'][0])} {_fmt(seg['end'][1])}")
        elif seg["type"] == "C":
            c = seg["ctrl"]
            out.append(
                f"C{_fmt(c[0][0])} {_fmt(c[0][1])} {_fmt(c[1][0])} {_fmt(c[1][1])} "
                f"{_fmt(seg['end'][0])} {_fmt(seg['end'][1])}"
            )
        else:
            out.append("Z")
    return "".join(out)


def _dist_to_segment(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    norm = math.hypot(dx, dy)
    if norm < 1e-9:
        return math.hypot(px - ax, py - ay)
    return abs(dy * (px - ax) - dx * (py - ay)) / norm


def _angle(a, b, c) -> float:
    """Kąt w stopniach między b→a i b→c; 180° = współliniowe."""
    v1 = (a[0] - b[0], a[1] - b[1])
    v2 = (c[0] - b[0], c[1] - b[1])
    n1, n2 = math.hypot(*v1), math.hypot(*v2)
    if n1 < 1e-9 or n2 < 1e-9:
        return 180.0
    cos = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(cos))


def flatten_path(d: str, steps: int = 8) -> list[list[tuple[float, float]]]:
    """Ścieżka → lista polilinii (jedna na subpath)."""
    subpaths: list[list[tuple[float, float]]] = []
    cur: list[tuple[float, float]] = []
    for seg in _parse(d):
        if seg["type"] == "M":
            if cur:
                subpaths.append(cur)
            cur = [seg["end"]]
        elif seg["type"] == "L":
            cur.append(seg["end"])
        elif seg["type"] == "C":
            p0 = cur[-1] if cur else seg["p0"]
            c1, c2, p1 = seg["ctrl"][0], seg["ctrl"][1], seg["end"]
            for i in range(1, steps + 1):
                t = i / steps
                mt = 1 - t
                cur.append((
                    mt ** 3 * p0[0] + 3 * mt * mt * t * c1[0] + 3 * mt * t * t * c2[0] + t ** 3 * p1[0],
                    mt ** 3 * p0[1] + 3 * mt * mt * t * c1[1] + 3 * mt * t * t * c2[1] + t ** 3 * p1[1],
                ))
        elif seg["type"] == "Z":
            if cur:
                subpaths.append(cur)
            cur = []
    if cur:
        subpaths.append(cur)
    return subpaths


def _rdp(points: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    if len(points) < 3:
        return points[:]
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        lo, hi = stack.pop()
        ax, ay = points[lo]
        bx, by = points[hi]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy)
        best, idx = -1.0, -1
        for k in range(lo + 1, hi):
            px, py = points[k]
            dist = math.hypot(px - ax, py - ay) if norm < 1e-9 else abs(dy * (px - ax) - dx * (py - ay)) / norm
            if dist > best:
                best, idx = dist, k
        if best > eps and idx > 0:
            keep[idx] = True
            stack.append((lo, idx))
            stack.append((idx, hi))
    return [p for p, k in zip(points, keep) if k]


def _emit_curve_run(points: list[tuple[float, float]]) -> list[str]:
    out: list[str] = []
    n = len(points)
    for i in range(n - 1):
        p0, p1 = points[i], points[i + 1]
        prev = points[i - 1] if i > 0 else p0
        nxt = points[i + 2] if i + 2 < n else p1
        if _angle(prev, p0, p1) > 170 and _angle(p0, p1, nxt) > 170 and i + 2 < n:
            out.append(f"L{_fmt(p1[0])} {_fmt(p1[1])}")
            continue
        t0 = ((p1[0] - prev[0]) / 6.0, (p1[1] - prev[1]) / 6.0)
        t1 = ((nxt[0] - p0[0]) / 6.0, (nxt[1] - p0[1]) / 6.0)
        c1 = (p0[0] + t0[0], p0[1] + t0[1])
        c2 = (p1[0] - t1[0], p1[1] - t1[1])
        out.append(f"C{_fmt(c1[0])} {_fmt(c1[1])} {_fmt(c2[0])} {_fmt(c2[1])} {_fmt(p1[0])} {_fmt(p1[1])}")
    return out


def refit_path(d: str, tolerance: float = 0.6, corner_deg: float = 50.0, steps: int = 8) -> str:
    """Odtwórz geometrię: proste → odcinki, łuki → gładkie krzywe, ostre narożniki zostają."""
    if tolerance <= 0:
        return d
    parts: list[str] = []
    for sub in flatten_path(d, steps):
        if len(sub) < 4:
            # bardzo małe fragmenty (kropki, cienkie detale) zostawiamy bez zmian
            if len(sub) == 1:
                parts.append(f"M{_fmt(sub[0][0])} {_fmt(sub[0][1])}Z")
            continue
        closed = math.hypot(sub[0][0] - sub[-1][0], sub[0][1] - sub[-1][1]) < 0.75
        pts = sub[:-1] if closed else sub
        simplified = _rdp(pts, tolerance)
        if closed and len(simplified) > 2:
            simplified = simplified + [simplified[0]]
        if len(simplified) < 3:
            continue
        runs: list[list[tuple[float, float]]] = [[simplified[0]]]
        for i in range(1, len(simplified) - 1):
            runs[-1].append(simplified[i])
            if _angle(simplified[i - 1], simplified[i], simplified[i + 1]) < corner_deg:
                runs.append([simplified[i]])
        runs[-1].append(simplified[-1])
        segs = [f"M{_fmt(simplified[0][0])} {_fmt(simplified[0][1])}"]
        for run in runs:
            if len(run) >= 2:
                segs.extend(_emit_curve_run(run))
        if closed:
            segs.append("Z")
        parts.append("".join(segs))
    return "".join(parts)


def straighten(d: str, tol: float = 0.6, min_run: int = 2) -> str:
    """Sklej drgające mikro-segmenty w odcinek, dopóki mieszczą się w tolerancji."""
    segs = _parse(d)
    out: list[dict] = []
    i, n = 0, len(segs)
    while i < n:
        seg = segs[i]
        if seg["type"] not in ("C", "L"):
            out.append(seg)
            i += 1
            continue
        straightish = seg["type"] == "L" or all(
            _dist_to_segment(pt, seg["p0"], seg["end"]) <= tol for pt in seg["ctrl"]
        )
        start = seg["p0"]
        best_end, j = i, i
        while j < n and segs[j]["type"] in ("C", "L"):
            cand = segs[j]
            if cand["type"] == "C" and any(
                _dist_to_segment(pt, cand["p0"], cand["end"]) > tol for pt in cand["ctrl"]
            ):
                break
            end = cand["end"]
            if any(_dist_to_segment(segs[k]["end"], start, end) > tol for k in range(i, j + 1)):
                break
            best_end = j
            j += 1
        if best_end - i + 1 >= min_run:
            out.append({"type": "L", "p0": start, "ctrl": [], "end": segs[best_end]["end"]})
            i = best_end + 1
            continue
        out.append({"type": "L", "p0": start, "ctrl": [], "end": seg["end"]} if straightish else seg)
        i += 1
    return _serialize(out)


def scale_path(d: str, k: float) -> str:
    """Przeskaluj wszystkie liczby w ścieżce (np. gdy trace liczymy w połowie rozdzielczości)."""
    if k == 1.0:
        return d

    def repl(m: "re.Match[str]") -> str:
        tok = m.group(0)
        if tok[0].isalpha():
            return tok
        return _fmt(float(tok) * k)

    return _TOKEN.sub(repl, d)


def path_bbox(d: str, tight: bool = True) -> tuple[float, float, float, float]:
    """Dokładny bbox ścieżki: (x, y, w, h).

    Liczony z geometrii (z ekstremami Bézierów), a nie z rysowania — dzięki temu
    przycięcie viewBoxa nie zależy od rozdzielczości podglądu i nie przesuwa logo
    o ułamek piksela (co psuło pomiar zgodności z oryginałem).
    """
    segs = _parse(d)
    if not segs:
        return (0.0, 0.0, 0.0, 0.0)
    xs: list[float] = []
    ys: list[float] = []

    def _add(x: float, y: float) -> None:
        xs.append(x)
        ys.append(y)

    def _cubic_extrema(p0: float, p1: float, p2: float, p3: float) -> list[float]:
        out = [p0, p3]
        a = -p0 + 3 * p1 - 3 * p2 + p3
        b = 2 * (p0 - 2 * p1 + p2)
        c = p1 - p0
        if abs(a) > 1e-12:
            disc = b * b - 4 * a * c
            if disc >= 0:
                r = math.sqrt(disc)
                for t in ((-b + r) / (2 * a), (-b - r) / (2 * a)):
                    if 0.0 < t < 1.0:
                        mt = 1 - t
                        out.append(
                            mt ** 3 * p0 + 3 * mt ** 2 * t * p1 + 3 * mt * t ** 2 * p2 + t ** 3 * p3
                        )
        elif abs(b) > 1e-12:
            t = -c / b
            if 0.0 < t < 1.0:
                mt = 1 - t
                out.append(mt ** 3 * p0 + 3 * mt ** 2 * t * p1 + 3 * mt * t ** 2 * p2 + t ** 3 * p3)
        return out

    for seg in segs:
        p0 = seg["p0"]
        end = seg["end"]
        if seg["type"] == "C":
            ctrl = seg["ctrl"]
            pts = [p0] + list(ctrl) + [end]
            for t in _cubic_extrema(pts[0][0], pts[1][0], pts[2][0], pts[3][0]):
                xs.append(t)
            for t in _cubic_extrema(pts[0][1], pts[1][1], pts[2][1], pts[3][1]):
                ys.append(t)
            _add(end[0], end[1])
        elif seg["type"] in ("L", "H", "V"):
            _add(p0[0], p0[1])
            _add(end[0], end[1])
        else:  # M / Z — sam punkt końcowy (p0 bywa „(0,0)" przed pierwszym M)
            _add(end[0], end[1])
    return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def path_stats(d: str) -> dict[str, int]:
    segs = _parse(d)
    return {
        "segments": len(segs),
        "curves": sum(1 for s in segs if s["type"] == "C"),
        "lines": sum(1 for s in segs if s["type"] == "L"),
        "subpaths": sum(1 for s in segs if s["type"] == "M"),
    }
