"""Sub-pixel wektoryzacja płaskich obrazów: poziomice pokrycia + dopasowanie Bézierów.

Tor klasyczny (kwantyzacja → binarna maska → tracer) gubi dwie rzeczy, które oko widzi
natychmiast: krawędź ląduje na siatce pikseli (±0,5 px), a zaokrąglone narożniki
rozjeżdżają literę. Tutaj robimy inaczej:

1. **Pokrycie (coverage)** — każdy piksel rozkładamy na kolory palety + tło wagami
   odwrotnie proporcjonalnymi do odległości w RGB. Antyaliasing JPEG-a jest wtedy
   przybliżeniem ułamkowego pokrycia piksela, a nie twardą etykietą.
2. **Izo-kontur** — dla pola pokrycia rysujemy poziomicę na poziomie 0,5 metodą
   marching squares. Przecięcie wypada *między* pikselami, więc kontur ma dokładność
   ok. 0,1 px — bez powiększania obrazu.
3. **Dopasowanie Bézierów** — kontur dzielimy w narożnikach (klasyczny problem:
   narożnik musi zostać narożnikiem), a każdy kawałek aproksymujemy sześciennymi
   Bézierami metodą Schneidera z tolerancją ~0,15 px.

Wynik: kilkadziesiąt segmentów mniej niż w tracerze siatkowym, a kontur leży tam,
gdzie naprawdę kończy się farba.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


# --------------------------------------------------------------------------------------
# pokrycie kolorów
# --------------------------------------------------------------------------------------

def color_coverage(
    arr: np.ndarray,
    palette: list[np.ndarray],
    background: np.ndarray,
    power: float = 2.0,
) -> np.ndarray:
    """Zwróć (H, W, len(palette)) ułamkowe pokrycie każdego koloru palety.

    Wagi 1/d^power po kolorach palety i tle; wiersze sumują się do 1.
    """
    px = arr.astype(np.float32)
    cand = np.stack(palette + [background], axis=0)  # (K+1, 3)
    d2 = ((px[:, :, None, :] - cand[None, None, :, :]) ** 2).sum(axis=3)
    w = 1.0 / np.power(np.maximum(d2, 1e-6), power / 2.0)
    w /= w.sum(axis=2, keepdims=True)
    return w[:, :, : len(palette)]


def normalize_coverage(cov: np.ndarray, floor: float = 0.08) -> np.ndarray:
    """Zsumuj pokrycia do 1 — dzięki temu sąsiednie kolory stykają się bez szczeliny.

    „Poziomica na 0,5" każdego koloru liczy się niezależnie; jeśli pokrycia nie sumują
    się dokładnie do 1 (np. po wygładzeniu), na styku dwóch kolorów zostaje włosowata
    biała szczelina — widoczna jako pęknięcie litery.
    """
    total = cov.sum(axis=2, keepdims=True)
    out = np.where(total > floor, cov / np.maximum(total, 1e-6), cov)
    return out.astype(np.float32)


def _dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    out = mask.copy()
    for _ in range(radius):
        src = out
        out = src.copy()
        out[1:, :] |= src[:-1, :]
        out[:-1, :] |= src[1:, :]
        out[:, 1:] |= src[:, :-1]
        out[:, :-1] |= src[:, 1:]
    return out


def demix_coverage(
    arr: np.ndarray,
    palette: list[np.ndarray],
    background: np.ndarray,
    snap: float = 50.0,
    reach: int = 3,
    solid: float = 45.0,
) -> np.ndarray:
    """Pokrycie z modelu **mieszaniny dwóch kolorów** — bez frędzli na krawędziach.

    Piksel antyaliasowany to mieszanka koloru kształtu i tego, co pod nim (tło albo
    drugi kształt). Model „najbliższy kolor" myli się tu systematycznie: szary piksel
    na styku czerni i bieli jest bliżej ciemnej czerwieni niż czerni, więc wokół liter
    powstawały czerwone obwódki i wcięcia. Tutaj dla każdej pary kolorów liczymy rzut
    piksela na odcinek między nimi i bierzemy parę o najmniejszym błędzie — dzięki temu
    szary staje się mieszanką czerni i bieli, a nie „prawie czerwienią".

    Pary kolorów ograniczamy do tych, które **naprawdę stykają się w okolicy piksela**
    (obecność liczona z pikseli „pełnych", rozdmuchanych o `reach` px). Bez tego JPEG-owa
    skaza chrominancji przy czerwonej literze „wyjaśniała się" jako mieszanka ciemnej
    czerwieni z bielą i wokół litery powstawała obwódka z drugiego odcienia.

    Zwraca (H, W, len(palette)) ułamkowe pokrycie (0–1) każdego koloru palety.
    """
    px = arr.astype(np.float32)
    h, w = px.shape[:2]
    cand = np.stack(palette + [background], axis=0).astype(np.float32)  # (K+1, 3)
    n = len(cand)
    present = None
    if reach > 0 and solid > 0:
        # które kolory palety mają w pobliżu piksel „pełny" (czysty kolor)
        d_pal = np.sqrt(((px[:, :, None, :] - cand[: len(palette)][None, None]) ** 2).sum(axis=3))
        near = d_pal.min(axis=2) < solid
        present = np.zeros((h, w, len(palette)), dtype=bool)
        for k in range(len(palette)):
            # „obecny" = ma w okolicy *rdzeń* koloru (5×5 czystych pikseli), nie pojedynczą
            # skazę. Pojedyncze piksele JPEG-owego przepalu wystarczały, by para
            # (ciemna czerwień, biel) „wyjaśniała" jasną czerwień na krawędziach liter.
            core = _erode(near & (d_pal.argmin(axis=2) == k), 2)
            present[:, :, k] = _dilate(core, reach + 2)
    best_res = np.full((h, w), np.inf, dtype=np.float32)
    best_i = np.zeros((h, w), dtype=np.int8)
    best_j = np.zeros((h, w), dtype=np.int8)
    best_t = np.zeros((h, w), dtype=np.float32)
    for i in range(n):
        for j in range(i + 1, n):
            a = cand[i]
            d = cand[j] - a
            denom = float(d @ d)
            if denom < 1e-6:
                continue
            t = np.clip(((px - a) @ d) / denom, 0.0, 1.0)
            res = ((px - a - t[:, :, None] * d[None, None, :]) ** 2).sum(axis=2)
            if present is not None:
                # para dozwolona tylko, gdy oba kolory są w okolicy (tło zawsze obecne)
                allowed = np.ones((h, w), dtype=bool)
                if i < len(palette):
                    allowed &= present[:, :, i]
                if j < len(palette):
                    allowed &= present[:, :, j]
                res = np.where(allowed, res, np.inf)
            better = res < best_res
            best_res = np.where(better, res, best_res)
            best_i = np.where(better, i, best_i)
            best_j = np.where(better, j, best_j)
            best_t = np.where(better, t, best_t)
    # Krawędź „tusz na tle": pokrycie liczone z jasności, nie z pełnego koloru.
    # JPEG w 4:2:0 podpróbkowuje chrominancję (2×2), więc kolor piksela na narożniku
    # jest „wyblakły" i rzut na odcinek kolor→tło dawał pokrycie za małe — narożniki
    # liter wychodziły zaokrąglone. Jasność jest pełnopikselowa, więc trzyma ostrość.
    bg_idx = len(palette)
    has_bg = (best_i == bg_idx) | (best_j == bg_idx)
    if has_bg.any():
        lum = (0.299 * px[:, :, 0] + 0.587 * px[:, :, 1] + 0.114 * px[:, :, 2])
        ink_idx = np.where(best_i == bg_idx, best_j, best_i)
        lum_ink = np.array([float(0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) for c in cand])
        lum_bg = float(0.299 * background[0] + 0.587 * background[1] + 0.114 * background[2])
        denom = np.maximum(lum_bg - lum_ink[ink_idx], 1e-3)
        t_lum = np.clip((lum_bg - lum) / denom, 0.0, 1.0)
        # best_t to udział koloru `j` w parze; gdy tło jest w `i`, tusz siedzi w `j`
        t_new = np.where(best_i == bg_idx, t_lum, 1.0 - t_lum)
        best_t = np.where(has_bg, t_new, best_t)

    cov = np.zeros((h, w, len(palette)), dtype=np.float32)
    for k in range(len(palette)):
        cov[:, :, k] = np.where(best_i == k, 1.0 - best_t, 0.0) + np.where(best_j == k, best_t, 0.0)

    # piksele, którym nie została żadna dozwolona para, dostają najlepszą parę globalną
    orphan = np.isinf(best_res)
    if orphan.any():
        cov_global = cov.copy()
        best_res2 = np.full((h, w), np.inf, dtype=np.float32)
        bi = np.zeros((h, w), dtype=np.int8)
        bj = np.zeros((h, w), dtype=np.int8)
        bt = np.zeros((h, w), dtype=np.float32)
        for i in range(n):
            for j in range(i + 1, n):
                a = cand[i]
                d = cand[j] - a
                denom = float(d @ d)
                if denom < 1e-6:
                    continue
                t = np.clip(((px - a) @ d) / denom, 0.0, 1.0)
                res = ((px - a - t[:, :, None] * d[None, None, :]) ** 2).sum(axis=2)
                better = res < best_res2
                best_res2 = np.where(better, res, best_res2)
                bi = np.where(better, i, bi)
                bj = np.where(better, j, bj)
                bt = np.where(better, t, bt)
        cov2 = np.zeros_like(cov)
        for k in range(len(palette)):
            cov2[:, :, k] = np.where(bi == k, 1.0 - bt, 0.0) + np.where(bj == k, bt, 0.0)
        cov = np.where(orphan[:, :, None], cov2, cov)

    if snap > 0:
        # Piksel bliski kolorowi z palety jest tym kolorem, nie „mieszanką". Bez tego
        # ciemniejsza czerwień (np. w cienkim napisie po JPEG-u) rozpadała się na dwie
        # warstwy palety: litera robiła się dwukolorowa i pękała na kawałki.
        pal = np.stack(palette, axis=0)
        dpal = np.sqrt(((px[:, :, None, :] - pal[None, None, :, :]) ** 2).sum(axis=3))
        nearest = dpal.argmin(axis=2)
        close = dpal.min(axis=2) < snap
        # Tylko *wnętrze* kształtu dostaje twarde 1.0. Piksel na krawędzi ma zostać
        # częściowo kryty — inaczej kontur wychodzi o pół piksela na zewnątrz i całe
        # logo robi się grubsze („pogrubione" litery to najczęstszy efekt tej pomyłki).
        close = _erode(close, 1)
        if present is not None:
            # „Przyciąganie" do koloru tylko wtedy, gdy ten kolor naprawdę jest w okolicy.
            # Inaczej JPEG-owa skaza na krawędzi litery ciągnęła piksel do trzeciego
            # koloru palety i wokół litery powstawała obwódka z innego odcienia.
            ok = np.zeros_like(close)
            for k in range(len(palette)):
                ok |= (nearest == k) & present[:, :, k]
            close &= ok
        one_hot = np.zeros_like(cov)
        for k in range(len(palette)):
            one_hot[:, :, k] = (nearest == k) & close
        cov = np.where(close[:, :, None], one_hot, cov)
    return np.clip(cov, 0.0, 1.0)


def _erode(mask: np.ndarray, radius: int) -> np.ndarray:
    """Erozja binarna bez SciPy (przesunięcia + AND)."""
    out = mask.copy()
    for _ in range(radius):
        src = out
        out = src.copy()
        out[1:, :] &= src[:-1, :]
        out[:-1, :] &= src[1:, :]
        out[:, 1:] &= src[:, :-1]
        out[:, :-1] &= src[:, 1:]
    return out


def points_in_polygon(pts: np.ndarray, poly: np.ndarray) -> np.ndarray:
    """Test przynależności wektorowo (ray casting) — dla siatki punktów."""
    x = pts[:, 0][:, None]
    y = pts[:, 1][:, None]
    x1 = poly[:, 0][None, :]
    y1 = poly[:, 1][None, :]
    x2 = np.roll(poly[:, 0], -1)[None, :]
    y2 = np.roll(poly[:, 1], -1)[None, :]
    cond = (y1 > y) != (y2 > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        xin = (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1
    crossings = cond & (x < xin)
    return (crossings.sum(axis=1) % 2) == 1


# --------------------------------------------------------------------------------------
# marching squares z podpikselową interpolacją
# --------------------------------------------------------------------------------------

# Przypadek = bity obecności wierzchołków komórki: a=1 (lewy górny), b=2 (prawy górny),
# c=4 (prawy dolny), d=8 (lewym dolny). Wartość: lista par krawędzi do połączenia.
_CASES: dict[int, tuple[tuple[str, str], ...]] = {
    0: (),
    1: (("T", "L"),),
    2: (("T", "R"),),
    3: (("L", "R"),),
    4: (("R", "B"),),
    5: (("T", "L"), ("R", "B")),
    6: (("T", "B"),),
    7: (("L", "B"),),
    8: (("B", "L"),),
    9: (("T", "B"),),
    10: (("T", "R"), ("B", "L")),
    11: (("R", "B"),),
    12: (("L", "R"),),
    13: (("T", "R"),),
    14: (("T", "L"),),
    15: (),
}


@dataclass
class Contour:
    points: np.ndarray  # (N, 2) float, zamknięty (bez powtórzonego pierwszego punktu)
    area: float  # znak: orientacja

    @property
    def perimeter(self) -> float:
        d = np.diff(np.vstack([self.points, self.points[:1]]), axis=0)
        return float(np.hypot(d[:, 0], d[:, 1]).sum())

    @property
    def mean_width(self) -> float:
        """Przybliżona szerokość kształtu: 2·pole/obwód (2 px dla paska 1 px)."""
        per = self.perimeter
        return 2.0 * abs(self.area) / per if per > 0 else 0.0

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        x = self.points[:, 0]
        y = self.points[:, 1]
        return float(x.min()), float(y.min()), float(x.max()), float(y.max())


def iso_contours(field: np.ndarray, level: float = 0.5) -> list[Contour]:
    """Poziomice pola (H, W) na zadanym poziomie — pętle zamknięte, współrzędne w pikselach."""
    f = np.pad(field.astype(np.float32), 1, mode="constant", constant_values=0.0)
    h, w = f.shape
    inside = f >= level
    a = inside[:-1, :-1]
    b = inside[:-1, 1:]
    c = inside[1:, 1:]
    d = inside[1:, :-1]
    case = a.astype(np.uint8) | (b.astype(np.uint8) << 1) | (c.astype(np.uint8) << 2) | (d.astype(np.uint8) << 3)

    # pozycje przecięć dla każdej krawędzi siatki (klucz = ("h"/"v", i, j))
    pos: dict[tuple[str, int, int], tuple[float, float]] = {}

    def h_point(i: int, j: int) -> tuple[float, float]:
        key = ("h", i, j)
        got = pos.get(key)
        if got is not None:
            return got
        v0 = float(f[i, j])
        v1 = float(f[i, j + 1])
        t = (level - v0) / (v1 - v0) if v1 != v0 else 0.5
        pt = (j + 0.5 + t, i + 0.5)
        pos[key] = pt
        return pt

    def v_point(i: int, j: int) -> tuple[float, float]:
        key = ("v", i, j)
        got = pos.get(key)
        if got is not None:
            return got
        v0 = float(f[i, j])
        v1 = float(f[i + 1, j])
        t = (level - v0) / (v1 - v0) if v1 != v0 else 0.5
        pt = (j + 0.5, i + 0.5 + t)
        pos[key] = pt
        return pt

    # zbierz odcinki: (klucz_a, klucz_b) + współrzędne
    seg_keys: list[tuple[tuple[str, int, int], tuple[str, int, int]]] = []
    seg_pts: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for case_id, pairs in _CASES.items():
        if not pairs:
            continue
        cells = np.argwhere(case == case_id)
        for i, j in cells:
            i = int(i)
            j = int(j)
            for e1, e2 in pairs:
                k1 = _edge_key(e1, i, j)
                k2 = _edge_key(e2, i, j)
                p1 = h_point(k1[1], k1[2]) if k1[0] == "h" else v_point(k1[1], k1[2])
                p2 = h_point(k2[1], k2[2]) if k2[0] == "h" else v_point(k2[1], k2[2])
                seg_keys.append((k1, k2))
                seg_pts.append((p1, p2))

    # łącz odcinki w pętle: każdy klucz krawędzi należy do dokładnie dwóch odcinków
    link: dict[tuple[str, int, int], list[int]] = {}
    for idx, (k1, k2) in enumerate(seg_keys):
        link.setdefault(k1, []).append(idx)
        link.setdefault(k2, []).append(idx)

    used = [False] * len(seg_keys)
    contours: list[Contour] = []
    for start in range(len(seg_keys)):
        if used[start]:
            continue
        k1, k2 = seg_keys[start]
        pts = [seg_pts[start][0], seg_pts[start][1]]
        used[start] = True
        cur = k2
        prev_pt = seg_pts[start][1]
        closed = False
        while True:
            cand = [idx for idx in link.get(cur, []) if not used[idx]]
            if not cand:
                break
            idx = cand[0]
            used[idx] = True
            ka, kb = seg_keys[idx]
            if ka == cur:
                nxt, pt = kb, seg_pts[idx][1]
            else:
                nxt, pt = ka, seg_pts[idx][0]
            if nxt == k1 and len(pts) > 3:
                closed = True
                break
            pts.append(pt)
            prev_pt = pt
            cur = nxt
        if not closed or len(pts) < 4:
            continue
        arr_pts = np.asarray(pts, dtype=np.float64) - 1.0  # zdejmij padding
        contours.append(Contour(arr_pts, _polygon_area(arr_pts)))
    return contours


def _edge_key(edge: str, i: int, j: int) -> tuple[str, int, int]:
    if edge == "T":
        return ("h", i, j)
    if edge == "B":
        return ("h", i + 1, j)
    if edge == "L":
        return ("v", i, j)
    return ("v", i, j + 1)


def _polygon_area(pts: np.ndarray) -> float:
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


# --------------------------------------------------------------------------------------
# upraszczanie i dopasowanie krzywych
# --------------------------------------------------------------------------------------

def rdp(points: np.ndarray, eps: float) -> np.ndarray:
    """Uproszczenie Ramer–Douglas–Peucker (na zamkniętym konturze)."""
    if len(points) < 3:
        return points
    keep = np.zeros(len(points), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        i0, i1 = stack.pop()
        if i1 <= i0 + 1:
            continue
        p0 = points[i0]
        p1 = points[i1]
        seg = p1 - p0
        length = float(np.hypot(*seg))
        chunk = points[i0 + 1: i1]
        if length < 1e-9:
            dist = np.hypot(*(chunk - p0).T)
        else:
            dist = np.abs(np.cross(seg, chunk - p0)) / length
        k = int(np.argmax(dist))
        if dist[k] > eps:
            idx = i0 + 1 + k
            keep[idx] = True
            stack.append((i0, idx))
            stack.append((idx, i1))
    return points[keep]


def _corner_indices(points: np.ndarray, angle_deg: float, window: int = 2) -> list[int]:
    """Wskaźniki narożników: zmiana kierunku większa niż `angle_deg` w oknie kilku punktów."""
    n = len(points)
    while window > 1 and n < 2 * window + 3:
        window -= 1
    if n < 5:
        return []
    cos_lim = math.cos(math.radians(angle_deg))
    out: list[int] = []
    for i in range(n):
        p0 = points[(i - window) % n]
        p1 = points[i]
        p2 = points[(i + window) % n]
        v1 = p1 - p0
        v2 = p2 - p1
        n1 = float(np.hypot(*v1))
        n2 = float(np.hypot(*v2))
        if n1 < 1e-9 or n2 < 1e-9:
            continue
        cosv = float(np.dot(v1, v2) / (n1 * n2))
        if cosv < cos_lim:
            out.append(i)
    # usuń skupiska: zostaw najostrzejszy w odległości < window
    picked: list[int] = []
    for i in out:
        if picked and i - picked[-1] < window:
            continue
        picked.append(i)
    return picked


def _bezier(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    mt = 1.0 - t
    return (
        (mt ** 3)[:, None] * p[0]
        + (3 * mt ** 2 * t)[:, None] * p[1]
        + (3 * mt * t ** 2)[:, None] * p[2]
        + (t ** 3)[:, None] * p[3]
    )


def _bezier_d1(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    mt = 1.0 - t
    return (
        (3 * mt ** 2)[:, None] * (p[1] - p[0])
        + (6 * mt * t)[:, None] * (p[2] - p[1])
        + (3 * t ** 2)[:, None] * (p[3] - p[2])
    )


def _bezier_d2(p: np.ndarray, t: np.ndarray) -> np.ndarray:
    mt = 1.0 - t
    return (6 * mt)[:, None] * (p[2] - 2 * p[1] + p[0]) + (6 * t)[:, None] * (p[3] - 2 * p[2] + p[1])


def _chord_params(points: np.ndarray) -> np.ndarray:
    d = np.hypot(*np.diff(points, axis=0).T)
    u = np.concatenate([[0.0], np.cumsum(d)])
    total = u[-1]
    if total <= 0:
        return np.linspace(0, 1, len(points))
    return u / total


def _fit_cubic_once(points: np.ndarray, u: np.ndarray, t1: np.ndarray, t2: np.ndarray) -> np.ndarray:
    """Najmniejsze kwadraty dla jednego sześciennego Béziera o zadanych stycznych końcowych.

    `t1`/`t2` to kierunki *ruchu*; drugi punkt kontrolny leży za końcem, więc liczymy go
    z wektora odwrotnego. (Bez tego łuk „wywijał się" na drugą stronę i dopasowanie
    rozjeżdżało się na kilkanaście kawałków.)
    """
    p0 = points[0]
    p3 = points[-1]
    t2 = -t2
    c00 = c01 = c11 = x0 = x1 = 0.0
    b0 = (1 - u) ** 3
    b1 = 3 * u * (1 - u) ** 2
    b2 = 3 * u ** 2 * (1 - u)
    b3 = u ** 3
    for i in range(len(points)):
        a1 = t1 * b1[i]
        a2 = t2 * b2[i]
        base = b0[i] * p0 + b1[i] * p0 + b2[i] * p3 + b3[i] * p3
        tmp = points[i] - base
        c00 += float(a1 @ a1)
        c01 += float(a1 @ a2)
        c11 += float(a2 @ a2)
        x0 += float(a1 @ tmp)
        x1 += float(a2 @ tmp)
    det = c00 * c11 - c01 * c01
    if abs(det) > 1e-12:
        alpha1 = (x0 * c11 - x1 * c01) / det
        alpha2 = (c00 * x1 - c01 * x0) / det
    else:
        alpha1 = alpha2 = 0.0
    seg = float(np.hypot(*(p3 - p0)))
    if alpha1 < 1e-6 or alpha2 < 1e-6:
        alpha1 = alpha2 = seg / 3.0
    return np.stack([p0, p0 + t1 * alpha1, p3 + t2 * alpha2, p3])


def _reparameterize(bez: np.ndarray, points: np.ndarray, u: np.ndarray) -> np.ndarray:
    for _ in range(4):
        q = _bezier(bez, u) - points
        d1 = _bezier_d1(bez, u)
        d2 = _bezier_d2(bez, u)
        num = (q * d1).sum(axis=1)
        den = (d1 * d1).sum(axis=1) + (q * d2).sum(axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            delta = np.where(np.abs(den) > 1e-12, num / den, 0.0)
        u = np.clip(u - delta, 0.0, 1.0)
    return np.sort(u)


def _max_error(bez: np.ndarray, points: np.ndarray, u: np.ndarray) -> tuple[float, int]:
    diff = _bezier(bez, u) - points
    dist2 = (diff ** 2).sum(axis=1)
    idx = int(np.argmax(dist2))
    return float(math.sqrt(float(dist2[idx]))), idx + 1


def _tangent(points: np.ndarray, at_start: bool) -> np.ndarray:
    if at_start:
        v = points[min(len(points) - 1, 1)] - points[0]
        if not np.any(v):
            v = points[min(len(points) - 1, 2)] - points[0]
        return v / (np.hypot(*v) or 1.0)
    v = points[-1] - points[-2]
    if not np.any(v):
        v = points[-1] - points[-3]
    return v / (np.hypot(*v) or 1.0)


def fit_cubics(points: np.ndarray, tol: float, depth: int = 0) -> list[np.ndarray]:
    """Dopasuj łańcuch Bézierów do punktów (algorytm Schneidera, rekurencyjnie)."""
    if len(points) < 2:
        return []
    if len(points) == 2:
        p0, p3 = points[0], points[-1]
        d = (p3 - p0) / 3.0
        return [np.stack([p0, p0 + d, p3 - d, p3])]
    u = _chord_params(points)
    t1 = _tangent(points, True)
    t2 = _tangent(points, False)
    bez = _fit_cubic_once(points, u, t1, t2)
    # Bez reparametryzacji błąd mierzy różnicę *parametrów*, nie geometrii: łuk wychodzi
    # wtedy „niedopasowany" i algorytm tnie go na kilkanaście kawałków.
    u = _reparameterize(bez, points, u)
    bez = _fit_cubic_once(points, u, t1, t2)
    err, split = _max_error(bez, points, u)
    if err <= tol or depth > 24:
        return [bez]
    split = max(1, min(len(points) - 2, split))
    left = fit_cubics(points[: split + 1], tol, depth + 1)
    right = fit_cubics(points[split:], tol, depth + 1)
    return left + right


def _fmt(v: float) -> str:
    text = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def smooth_closed(points: np.ndarray, passes: int = 1, window: int = 2) -> np.ndarray:
    """Wygładzenie konturu zamkniętego (średnia ruchoma z zawijaniem) — przed detekcją narożników."""
    if passes <= 0 or len(points) < 2 * window + 1:
        return points
    pts = points.copy()
    for _ in range(passes):
        acc = pts.copy()
        for k in range(1, window + 1):
            acc = acc + np.roll(pts, -k, axis=0) + np.roll(pts, k, axis=0)
        pts = acc / (2 * window + 1)
    return pts


def _smooth_run(run: np.ndarray, passes: int = 2, window: int = 2) -> np.ndarray:
    """Wygładzenie łańcucha punktów (średnia ruchoma) — zdejmuje drżenie konturu z JPEG-a."""
    if passes <= 0 or len(run) < 2 * window + 1:
        return run
    pts = run.copy()
    n = len(pts)
    for _ in range(passes):
        acc = pts.copy()
        for k in range(1, window + 1):
            acc += np.roll(pts, -k, axis=0)
            acc += np.roll(pts, k, axis=0)
        pts = acc / (2 * window + 1)
        # końce zostają na miejscu (żeby nie rozjechać narożników)
        pts[0] = run[0]
        pts[-1] = run[-1]
    return pts


def _fit_line(points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Prosta przez punkty (PCA): zwraca (punkt na prostej, kierunek jednostkowy)."""
    c = points.mean(axis=0)
    centered = points - c
    cov = centered.T @ centered
    w, v = np.linalg.eigh(cov)
    return c, v[:, int(np.argmax(w))]


def _line_intersection(p1: np.ndarray, d1: np.ndarray, p2: np.ndarray, d2: np.ndarray) -> np.ndarray | None:
    denom = float(d1[0] * d2[1] - d1[1] * d2[0])
    if abs(denom) < 1e-9:
        return None
    diff = p2 - p1
    t = float(diff[0] * d2[1] - diff[1] * d2[0]) / denom
    return p1 + d1 * t


def _line_fit_error(points: np.ndarray, c: np.ndarray, d: np.ndarray) -> float:
    """Maksymalne odchylenie punktów od prostej (px)."""
    cross = np.abs(np.cross(d, points - c))
    return float(cross.max()) if len(cross) else 0.0


def detect_corners(
    points: np.ndarray,
    angle_deg: float = 65.0,
    span: int = 8,
    side_err: float = 1.2,
    window: int = 3,
    max_shift: float = 2.5,
) -> tuple[list[int], np.ndarray]:
    """Znajdź narożniki i przestaw je w przecięcie sąsiednich prostych.

    Kąt mierzymy na krótkim oknie (`window` punktów), żeby odróżnić narożnik (~90°)
    od łuku o promieniu kilkunastu pikseli, a pozycję bierzemy z przecięcia prostych
    dopasowanych po obu stronach — dzięki temu wierzchołek jest dokładny, mimo że
    sam kontur z JPEG-a drży o ±0,5 px.
    """
    n = len(points)
    if n < 12:
        return [], points
    cos_lim = math.cos(math.radians(angle_deg))
    raw: list[int] = []
    for i in range(n):
        v1 = points[i] - points[(i - window) % n]
        v2 = points[(i + window) % n] - points[i]
        n1 = float(np.hypot(*v1))
        n2 = float(np.hypot(*v2))
        if n1 < 1e-9 or n2 < 1e-9:
            continue
        if float(np.dot(v1, v2) / (n1 * n2)) < cos_lim:
            raw.append(i)
    if not raw:
        return [], points
    # zostaw najostrzejszy z sąsiadów w promieniu 3 punktów
    groups: list[list[int]] = []
    for i in raw:
        if groups and i - groups[-1][-1] <= 3:
            groups[-1].append(i)
        else:
            groups.append([i])

    def _sharpness(i: int) -> float:
        v1 = points[i] - points[(i - window) % n]
        v2 = points[(i + window) % n] - points[i]
        return -float(np.dot(v1, v2) / (np.hypot(*v1) * np.hypot(*v2) + 1e-9))

    picked = [max(g, key=_sharpness) for g in groups]
    span_i = max(2, min(span, n // 6))
    snapped = points.copy()
    kept: list[int] = []
    for i in picked:
        prev = np.array([points[(i - k) % n] for k in range(1, span_i + 1)])
        nxt = np.array([points[(i + k) % n] for k in range(1, span_i + 1)])
        c1, d1 = _fit_line(prev)
        c2, d2 = _fit_line(nxt)
        if _line_fit_error(prev, c1, d1) > side_err or _line_fit_error(nxt, c2, d2) > side_err:
            continue
        if abs(float(d1[0] * d2[1] - d1[1] * d2[0])) < 0.2:
            continue
        x = _line_intersection(c1, d1, c2, d2)
        if x is not None and float(np.hypot(*(x - points[i]))) <= max_shift:
            snapped[i] = x
        kept.append(i)
    return kept, snapped


def _curvature_radius(points: np.ndarray, i: int, k: int = 2) -> float:
    n = len(points)
    a = points[(i - k) % n]
    b = points[i]
    c = points[(i + k) % n]
    ab = float(np.hypot(*(b - a)))
    bc = float(np.hypot(*(c - b)))
    ca = float(np.hypot(*(a - c)))
    area = 0.5 * abs(float(np.cross(b - a, c - a)))
    if area < 1e-9:
        return 1e9
    return (ab * bc * ca) / (4.0 * area)


def sharpen_corners(
    points: np.ndarray,
    radius_min: float = 6.0,
    side: int = 6,
    side_err: float = 0.7,
    max_shift: float = 3.0,
) -> np.ndarray:
    """Odtwórz ostre wierzchołki z zaokrągleń.

    Poziomica na 0,5 pola rozmytego JPEG-em zaokrągla każdy narożnik o promień ~1–2 px:
    litera wygląda „gumowo" mimo wiernego konturu. Tam, gdzie krzywizna jest bardzo duża
    (promień < `radius_min`), a po obu stronach kontur jest prosty, wstawiamy jedno
    przecięcie tych prostych — narożnik wraca do formy z oryginału.
    """
    n = len(points)
    if n < 4 * side + 4:
        return points
    sharp = np.array([_curvature_radius(points, i) < radius_min for i in range(n)])
    if not sharp.any():
        return points
    # skupiska punktów o dużej krzywiźnie
    regions: list[list[int]] = []
    i = 0
    while i < n:
        if not sharp[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and sharp[j + 1]:
            j += 1
        regions.append(list(range(i, j + 1)))
        i = j + 1
    if not regions:
        return points
    out: list[np.ndarray] = []
    consumed = np.zeros(n, dtype=bool)
    replace: dict[int, np.ndarray] = {}  # pierwszy indeks regionu -> punkt
    kill: set[int] = set()
    for reg in regions:
        if len(reg) > 2 * side:
            continue
        start = reg[0]
        end = reg[-1]
        prev = np.array([points[(start - 1 - t) % n] for t in range(side)])
        nxt = np.array([points[(end + 1 + t) % n] for t in range(side)])
        c1, d1 = _fit_line(prev)
        c2, d2 = _fit_line(nxt)
        if _line_fit_error(prev, c1, d1) > side_err or _line_fit_error(nxt, c2, d2) > side_err:
            continue
        if abs(float(d1[0] * d2[1] - d1[1] * d2[0])) < 0.2:
            continue
        x = _line_intersection(c1, d1, c2, d2)
        if x is None:
            continue
        centre = points[reg].mean(axis=0)
        if float(np.hypot(*(x - centre))) > max_shift:
            continue
        replace[start] = x
        for idx in reg[1:]:
            kill.add(idx)
    if not replace:
        return points
    for idx in range(n):
        if idx in kill:
            continue
        out.append(replace.get(idx, points[idx]))
    return np.asarray(out)


def _run_is_straight(run: np.ndarray, straight_tol: float) -> bool:
    """Czy kawałek między narożnikami to odcinek (w granicach `straight_tol` px)."""
    if len(run) < 3:
        return True
    p0 = run[0]
    p1 = run[-1]
    seg = p1 - p0
    length = float(np.hypot(*seg))
    if length < 1e-9:
        return False
    chunk = run[1:-1]
    dev = float(np.abs(np.cross(seg, chunk - p0)).max()) / length
    return dev <= straight_tol


def contour_to_path(
    points: np.ndarray,
    tol: float = 0.15,
    corner_deg: float = 40.0,
    simplify: float = 0.12,
    smooth_passes: int = 0,
    smooth_window: int = 2,
    straight_tol: float = 0.0,
    smooth_mode: str = "pre",
    corner_snap: float = 0.0,
    corner_span: int = 9,
    sharpen: float = 0.0,
) -> str:
    """Kontur (zamknięty) → `d` z literałami M/C/Z, z zachowanymi narożnikami.

    `smooth_mode="pre"` wygładza kontur przed detekcją narożników (lepsze proste,
    ale łagodniejsze końcówki), `"post"` wykrywa narożniki na surowym konturze,
    a wygładza tylko wnętrza odcinków między nimi (ostre końcówki liter).
    """
    if len(points) < 3:
        return ""
    if sharpen:
        points = sharpen_corners(points, radius_min=sharpen)
    corners: list[int] = []
    if smooth_mode == "pre" and smooth_passes:
        points = smooth_closed(points, smooth_passes, smooth_window)
    if corner_snap > 0:
        corners, points = detect_corners(points, corner_deg, span=corner_span)
    else:
        corners = _corner_indices(points, corner_deg)
    n = len(points)
    if not corners:
        runs = [points]
    else:
        runs = []
        for k in range(len(corners)):
            i0 = corners[k]
            i1 = corners[(k + 1) % len(corners)]
            run = points[i0:i1 + 1] if i1 > i0 else np.concatenate([points[i0:], points[: i1 + 1]])
            if len(run) >= 2:
                runs.append(run)
    parts: list[str] = []
    first = True
    for run in runs:
        if smooth_mode == "post" and smooth_passes:
            run = _smooth_run(run, smooth_passes, smooth_window)
        simplified = rdp(run, simplify)
        if len(simplified) < 2:
            continue
        if first:
            parts.append(f"M{_fmt(simplified[0][0])} {_fmt(simplified[0][1])}")
            first = False
        if straight_tol > 0 and _run_is_straight(run, straight_tol):
            # Krawędzie liter mają być proste jak w oryginale — Bézier na prostym odcinku
            # zawsze coś „dopowiada" i litera zaczyna faluje.
            end = simplified[-1]
            parts.append(f"L{_fmt(end[0])} {_fmt(end[1])}")
            continue
        for bez in fit_cubics(simplified, tol):
            parts.append(
                "C" + " ".join(f"{_fmt(x)} {_fmt(y)}" for x, y in bez[1:])
            )
    if not parts:
        return ""
    parts.append("Z")
    return "".join(parts)


def _point_in_polygon(pt: np.ndarray, poly: np.ndarray) -> bool:
    x, y = float(pt[0]), float(pt[1])
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = float(poly[i][0]), float(poly[i][1])
        x2, y2 = float(poly[(i + 1) % n][0]), float(poly[(i + 1) % n][1])
        if (y1 > y) != (y2 > y):
            xin = (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1
            if x < xin:
                inside = not inside
    return inside


def group_with_holes(contours: list[Contour], min_area: float = 0.0) -> list[list[Contour]]:
    """Pogrupuj kontury w (zewnętrzny, dziury, wyspy…) — kolejność wg zagnieżdżenia."""
    contours = [c for c in contours if abs(c.area) >= min_area]
    if not contours:
        return []
    bboxes = [c.bbox for c in contours]
    # parent = najmniejszy kontur, który zawiera dany punkt konturu
    parent: list[int | None] = [None] * len(contours)
    for i, c in enumerate(contours):
        probe = c.points[0]
        best = None
        best_area = float("inf")
        for j, other in enumerate(contours):
            if i == j:
                continue
            bx0, by0, bx1, by1 = bboxes[j]
            if not (bx0 <= probe[0] <= bx1 and by0 <= probe[1] <= by1):
                continue
            area = abs(other.area)
            if area < best_area and _point_in_polygon(probe, other.points):
                best_area = area
                best = j
        parent[i] = best
    groups: dict[int, list[int]] = {}
    for i in range(len(contours)):
        root = i
        guard = 0
        while parent[root] is not None and guard < 64:
            root = int(parent[root])  # type: ignore[arg-type]
            guard += 1
        groups.setdefault(root, []).append(i)
    out: list[list[Contour]] = []
    for root, members in groups.items():
        ordered = [contours[root]] + [contours[i] for i in members if i != root]
        out.append(ordered)
    return out


def trace_field(
    field: np.ndarray,
    tol: float = 0.15,
    corner_deg: float = 40.0,
    simplify: float = 0.12,
    min_area: float = 3.0,
    smooth_passes: int = 0,
    smooth_window: int = 2,
    straight_tol: float = 0.0,
    smooth_mode: str = "pre",
    corner_snap: float = 0.0,
    corner_span: int = 9,
    sharpen: float = 0.0,
    min_width: float = 0.0,
    rim_ratio: float = 0.0,
    core_radius: int = 0,
) -> list[str]:
    """Pole pokrycia → lista `d` (jeden wpis = jeden kształt wraz z dziurami).

    `min_width` odsiewa frędzle: cienkie paski 1–1,5 px na styku dwóch kolorów, które
    model mieszaniny czasem przypisze trzeciemu kolorowi palety (ciemna czerwień leży
    na linii czerni i czerwieni, więc „wyjaśnia" ich przejście). Prawdziwe kształty
    w logo są szersze niż 2 px.
    """
    contours = iso_contours(field, 0.5)
    if min_width > 0:
        contours = [
            c for c in contours
            if c.mean_width >= min_width or abs(c.area) >= 400.0
        ]
    core_pts = None
    if core_radius > 0:
        mask = field >= 0.5
        core = _erode(mask, core_radius)
        core_pts = np.argwhere(core)[:, ::-1].astype(np.float64) + 0.5  # (x, y)
    paths: list[str] = []
    for group in group_with_holes(contours, min_area=min_area):
        if rim_ratio > 0 and len(group) >= 2:
            # Obwódka: kształt, którego „dziura" zajmuje prawie całe pole — tak wyglądają
            # frędzle koloru wokół innego kształtu, a nie prawdziwa litera z licznikiem.
            outer = abs(group[0].area)
            inner = max(abs(c.area) for c in group[1:])
            if outer > 0 and inner / outer >= rim_ratio:
                continue
        if core_pts is not None:
            # Kształt bez „miąższu" (po erozji 2 px) to frędzla, nie element logo.
            outer_c = group[0]
            bx0, by0, bx1, by1 = outer_c.bbox
            sel = core_pts[
                (core_pts[:, 0] >= bx0) & (core_pts[:, 0] <= bx1)
                & (core_pts[:, 1] >= by0) & (core_pts[:, 1] <= by1)
            ]
            if len(sel) == 0:
                continue
            if len(sel) > 256:
                sel = sel[:: max(1, len(sel) // 256)]
            poly = outer_c.points
            if len(poly) > 400:
                poly = poly[:: max(1, len(poly) // 400)]
            if not points_in_polygon(sel, poly).any():
                continue
        d = "".join(
            contour_to_path(c.points, tol, corner_deg, simplify, smooth_passes, smooth_window,
                            straight_tol, smooth_mode, corner_snap, corner_span, sharpen)
            for c in group
        )
        if d:
            paths.append(d)
    return paths
