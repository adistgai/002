"""Raster → clean layered vector (SVG) tracing using palette separation + VTracer."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

import numpy as np
from lxml import etree
from PIL import Image, ImageFilter
import vtracer

from .isovec import demix_coverage, normalize_coverage, trace_field
from .refit import path_bbox, path_stats, refit_path, scale_path, straighten
from .svg_utils import NSMAP, q, render_png, xml_to_string

DEFAULT_PALETTE: list[tuple[str, str]] = [
    ("dark-red", "#9E131A"),
    ("red", "#E10025"),
    ("black", "#08080A"),
]


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    v = value.lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _border_artifact(d: str, width: int, height: int) -> bool:
    """Detect thin full-canvas JPEG border lines emitted by the tracer."""
    if len(d) > 260:
        return False
    nums = [float(x) for x in re.findall(r"-?(?:\d+\.?\d*|\.\d+)", d)]
    if len(nums) < 4:
        return True
    xs = nums[0::2]
    ys = nums[1::2]
    if not xs or not ys:
        return True
    dx, dy = max(xs) - min(xs), max(ys) - min(ys)
    return (dx > 0.85 * width and dy < 0.02 * height) or (dy > 0.85 * height and dx < 0.02 * width)


def _trace_mask(mask: Image.Image, speckle: int, precision: int) -> list[str]:
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "mask.png"
        dst = Path(tmp) / "out.svg"
        mask.save(src)
        cfg = vtracer.Config.bw()
        cfg.filter_speckle = speckle
        cfg.path_precision = precision
        cfg.corner_threshold = 60
        cfg.length_threshold = 2.0
        vtracer.convert_file(str(src), str(dst), cfg)
        root = etree.parse(str(dst)).getroot()
        return [p.get("d", "") for p in root.findall(q("path")) if p.get("d")]


def _path_bbox(d: str) -> tuple[float, float, float, float]:
    """Approximate bbox of a path (control points included) — enough to assign parts."""
    tokens = re.findall(r"[MmLlHhVvCcZz]|-?(?:\d+\.?\d*|\.\d+)", d)
    x = y = sx = sy = 0.0
    xs: list[float] = []
    ys: list[float] = []
    cmd = "M"
    nums: list[float] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            continue
        nums = []
        while i < len(tokens) and not tokens[i].isalpha():
            nums.append(float(tokens[i]))
            i += 1
        rel = cmd.islower()
        c = cmd.upper()
        step = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "Z": 0}.get(c, 2)
        if step == 0:
            x, y = sx, sy
            continue
        for k in range(0, len(nums) - step + 1, step):
            chunk = nums[k:k + step]
            if c == "H":
                x = x + chunk[0] if rel else chunk[0]
                xs.append(x); ys.append(y)
            elif c == "V":
                y = y + chunk[0] if rel else chunk[0]
                xs.append(x); ys.append(y)
            elif c == "C":
                pts = [(chunk[0], chunk[1]), (chunk[2], chunk[3]), (chunk[4], chunk[5])]
                if rel:
                    pts = [(x + px, y + py) for px, py in pts]
                x, y = pts[-1]
                for px, py in pts:
                    xs.append(px); ys.append(py)
            else:
                px, py = chunk[0], chunk[1]
                if rel:
                    px, py = x + px, y + py
                x, y = px, py
                if c == "M" and k == 0:
                    sx, sy = x, y
                xs.append(x); ys.append(y)
    if not xs or not ys:
        return (0.0, 0.0, 0.0, 0.0)
    return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def _find_gap(ink_rows: np.ndarray, height: int) -> tuple[float, float] | None:
    """Return the widest empty horizontal band that sits between content."""
    empty = np.flatnonzero(ink_rows == 0)
    if not empty.size:
        return None
    bands: list[tuple[int, int]] = []
    start = prev = int(empty[0])
    for row in empty[1:]:
        row = int(row)
        if row == prev + 1:
            prev = row
        else:
            bands.append((start, prev))
            start = prev = row
    bands.append((start, prev))
    best = None
    for y0, y1 in bands:
        thickness = y1 - y0 + 1
        if y0 == 0 or y1 >= height - 1:
            continue  # tylko wewnętrzne przerwy
        if thickness < max(4, int(0.015 * height)):
            continue
        if best is None or thickness > best[1] - best[0] + 1:
            best = (y0, y1)
    if best is None:
        return None
    return float(best[0]), float(best[1] + 1)


def _split_group(group: etree._Element, cut_y: float) -> list[etree._Element]:
    """Split one color group into parts above / below a horizontal gap (bez ruszania grupy przy porażce)."""
    buckets: list[list[etree._Element]] = [[], []]
    for path in group.findall(q("path")):
        _, y, _, h = _path_bbox(path.get("d", ""))
        buckets[0 if (y + h / 2) < cut_y else 1].append(path)
    filled = [paths for paths in buckets if paths]
    if len(filled) < 2:
        return []
    parts: list[etree._Element] = []
    for idx, paths in enumerate(filled, start=1):
        part = etree.Element(q("g"), dict(group.attrib))
        part.set("id", f"{group.get('id')}-{idx}")
        part.set("data-part", str(idx))
        for path in paths:
            part.append(path)  # przenosi węzeł
        parts.append(part)
    return parts


def trace_raster(
    source: str | Path,
    palette: list[tuple[str, str]] | None = None,
    background: str = "#FFFFFF",
    denoise: int = 3,
    speckle: int = 6,
    precision: int = 1,
    crop: bool = True,
    pad: float = 0.05,
    edge_trim: int = 3,
    split: bool = False,
    bg_tolerance: int = 48,
    defringe: int = 5,
    refine: float = 0.6,
    micro: float = 0.45,
    engine: str = "iso",
    iso_tol: float = 0.25,
    iso_corner: float = 50.0,
    iso_smooth: float = 0.5,  # wygładzenie pola pokrycia (px)
    iso_median: int = 0,
    iso_sharpen: float = 0.0,
    iso_smooth_runs: int = 0,
    iso_scale: float = 1.0,
    iso_exact_colors: bool = True,
    iso_snap: float = 3.0,
    iso_straight: float = 0.6,
    iso_min_area: float = 40.0,
    iso_min_width: float = 1.6,
    iso_rim_ratio: float = 0.75,
    iso_core: int = 2,
    iso_snap_color: float = 50.0,
    iso_reach: int = 3,
) -> tuple[str, dict[str, Any]]:
    """Zamień raster na warstwowy SVG w kolorach marki.

    Dwa silniki:

    * ``engine="iso"`` (domyślny) — pokrycie pikseli modelem mieszaniny dwóch kolorów,
      poziomica na 0,5 (marching squares, dokładność ~0,1 px) i dopasowanie Bézierów
      z detekcją i „snappingiem" narożników. Ostre krawędzie bez frędzli.
    * ``engine="vtracer"`` — klasyczny tor: twarda kwantyzacja + VTracer + refit.
      Szybki, ale krawędź siada na siatce pikseli i narożniki się zaokrąglają.
    """
    palette = palette or DEFAULT_PALETTE
    im = Image.open(source).convert("RGB")
    if edge_trim > 0:
        im = im.crop((edge_trim, edge_trim, im.width - edge_trim, im.height - edge_trim))
    width, height = im.size
    if denoise > 1:
        im = im.filter(ImageFilter.MedianFilter(size=denoise if denoise % 2 else denoise + 1))

    if engine == "iso" and iso_scale != 1.0:
        # Źródłowe JPG-i bywają powiększone 2× (miękkie krawędzie, ścięte narożniki).
        # Trace w połowie rozdzielczości wraca do „prawdziwej" ostrości: narożniki są
        # ciasne, a kontur nie drży od szumu JPEG-a. Współrzędne skalujemy z powrotem.
        im = im.resize(
            (max(1, round(im.width * iso_scale)), max(1, round(im.height * iso_scale))),
            Image.LANCZOS,
        )
        width, height = im.size

    arr = np.asarray(im, dtype=np.float32)
    # 1) najbliższy kolor marki dla każdego piksela
    colors = np.array([hex_to_rgb(hexval) for _, hexval in palette], dtype=np.float32)
    dist = ((arr[:, :, None, :] - colors[None, None, :, :]) ** 2).sum(axis=3)
    labels = dist.argmin(axis=2) + 1
    # 2) tło tylko tam, gdzie piksel jest naprawdę blisko koloru tła.
    #    Bez tego piksele przejściowe JPEG (np. czarno-czerwone) wpadały w tło
    #    i między sąsiednimi kształtami zostawały 1-px szczeliny widoczne przy animacji.
    bg_rgb = np.array(hex_to_rgb(background), dtype=np.float32)
    labels[((arr - bg_rgb) ** 2).sum(axis=2) < bg_tolerance ** 2] = 0

    coverage = None
    if engine == "iso":
        pal_rgb = [np.array(hex_to_rgb(hexval), dtype=np.float32) for _, hexval in palette]
        coverage = demix_coverage(arr, pal_rgb, bg_rgb, snap=iso_snap_color, reach=iso_reach)
        if iso_median > 0:
            # Mediana 3×3 zdejmuje plamy JPEG-a *wewnątrz* kształtu (pojedyncze blade
            # piksele robiły wcięcia w belkach liter), a nie zaokrągla krawędzi jak blur.
            size = iso_median if iso_median % 2 else iso_median + 1
            for k in range(coverage.shape[2]):
                ch = Image.fromarray((coverage[:, :, k] * 255).astype(np.uint8), "L")
                ch = ch.filter(ImageFilter.MedianFilter(size))
                coverage[:, :, k] = np.asarray(ch, dtype=np.float32) / 255.0
        if iso_smooth > 0:
            for k in range(coverage.shape[2]):
                ch = Image.fromarray((coverage[:, :, k] * 255).astype(np.uint8), "L")
                ch = ch.filter(ImageFilter.GaussianBlur(iso_smooth))
                coverage[:, :, k] = np.asarray(ch, dtype=np.float32) / 255.0
        # etykiety potrzebne tylko do wykrycia przerwy między znakiem a wordmarkiem
        best = coverage.max(axis=2)
        labels = np.where(best > 0.5, coverage.argmax(axis=2) + 1, 0)

    full_w = width if engine != "iso" or iso_scale == 1.0 else round(width / iso_scale)
    full_h = height if engine != "iso" or iso_scale == 1.0 else round(height / iso_scale)
    root = etree.Element(q("svg"), nsmap=NSMAP)
    root.set("viewBox", f"0 0 {full_w} {full_h}")
    root.set("width", str(full_w))
    root.set("height", str(full_h))

    measured: dict[str, str] = {}
    if engine == "iso" and iso_exact_colors:
        # Kolor wypełnienia bierzemy z obrazu (mediana „pełnych" pikseli warstwy), nie
        # z nominalnej palety. JPEG przyciemnia cienkie elementy, więc nominalna
        # czerwień świeciła obok oryginału — a my mamy wyglądać jak oryginał.
        for idx2, (name, hexval) in enumerate(palette, start=1):
            sel = coverage[:, :, idx2 - 1] > 0.9
            if int(sel.sum()) >= 50:
                med = np.median(arr[sel], axis=0)
                measured[name] = "#%02X%02X%02X" % tuple(int(round(v)) for v in med)

    layer_stats: dict[str, int] = {}
    for idx, (name, hexval) in enumerate(palette, start=1):
        fill_hex = measured.get(name, hexval)
        if coverage is not None:
            paths = trace_field(
                coverage[:, :, idx - 1],
                tol=iso_tol,
                corner_deg=iso_corner,
                simplify=0.12,
                min_area=iso_min_area,
                smooth_passes=iso_smooth_runs,
                smooth_window=2,
                straight_tol=iso_straight,
                smooth_mode="post",
                corner_snap=iso_snap,
                corner_span=8,
                sharpen=iso_sharpen,
                min_width=iso_min_width,
                rim_ratio=iso_rim_ratio,
                core_radius=iso_core,
            )
            paths = [d for d in paths if not _border_artifact(d, width, height)]
            if iso_scale != 1.0:
                paths = [scale_path(d, 1.0 / iso_scale) for d in paths]
            if not paths:
                continue
            group = etree.SubElement(root, q("g"), {
                "id": f"color-{name}",
                "data-color": hexval,
                "fill": fill_hex,
                "fill-rule": "evenodd",
            })
            for d in paths:
                etree.SubElement(group, q("path"), {"d": d})
            layer_stats[name] = len(paths)
            continue

        mask_im = Image.fromarray(np.where(labels == idx, 0, 255).astype(np.uint8), "L")
        if defringe and defringe >= 3:
            # Otwarcie morfologiczne: usuwa 1-2 px frędzle koloru powstające na styku
            # dwóch innych kolorów w JPEG-u (np. „ciemna czerwień" na granicy czerni i czerwieni),
            # nie ruszając dużych, właściwych kształtów.
            size = defringe if defringe % 2 else defringe + 1
            mask_im = mask_im.filter(ImageFilter.MaxFilter(size)).filter(ImageFilter.MinFilter(size))
        mask = np.asarray(mask_im)
        paths = _trace_mask(Image.fromarray(mask, "L"), speckle, precision)
        paths = [d for d in paths if not _border_artifact(d, width, height)]
        if refine > 0:
            paths = [refit_path(d, tolerance=refine) for d in paths]
        if micro > 0:
            paths = [straighten(d, tol=micro) for d in paths]
        paths = [d for d in paths if d]
        if not paths:
            continue
        group = etree.SubElement(root, q("g"), {
            "id": f"color-{name}",
            "data-color": hexval,
            "fill": hexval,
            "fill-rule": "evenodd",
        })
        for d in paths:
            etree.SubElement(group, q("path"), {"d": d})
        layer_stats[name] = len(paths)

    if not layer_stats:
        raise ValueError("Nie wykryto żadnych kolorów z palety w obrazie źródłowym")

    split_at: float | None = None
    if split:
        gap = _find_gap((labels != 0).sum(axis=1), height)
        if gap:
            split_at = (gap[0] + gap[1]) / 2 * (1.0 / iso_scale if engine == "iso" else 1.0)
            for group in list(root.findall(q("g"))):
                parts = _split_group(group, split_at)
                if len(parts) < 2:
                    continue
                idx = list(root).index(group)
                root.remove(group)
                for offset, part in enumerate(parts):
                    root.insert(idx + offset, part)
            layer_stats = {
                g.get("id"): len(g.findall(q("path"))) for g in root.findall(q("g"))
            }

    if crop:
        boxes = [path_bbox(p.get("d", "")) for p in root.iter(q("path"))]
        boxes = [b for b in boxes if b[2] > 0 and b[3] > 0]
        if boxes:
            x0 = min(b[0] for b in boxes)
            y0 = min(b[1] for b in boxes)
            x1 = max(b[0] + b[2] for b in boxes)
            y1 = max(b[1] + b[3] for b in boxes)
            p = pad * max(x1 - x0, y1 - y0)
            vx, vy = max(0.0, x0 - p), max(0.0, y0 - p)
            vw, vh = min(full_w - vx, x1 - x0 + 2 * p), min(full_h - vy, y1 - y0 + 2 * p)
            root.set("viewBox", f"{vx:.2f} {vy:.2f} {vw:.2f} {vh:.2f}")
            root.set("width", f"{vw:.2f}")
            root.set("height", f"{vh:.2f}")

    meta = {
        "engine": engine,
        "measured_colors": measured,
        "source": str(source),
        "size": [width, height],
        "palette": dict(palette),
        "background": background,
        "bg_tolerance": bg_tolerance,
        "layers": layer_stats,
        "split_at_y": split_at,
        "total_paths": sum(layer_stats.values()),
        "segments": sum(
            path_stats(p.get("d", ""))["segments"]
            for g in root.findall(q("g"))
            for p in g.iter(q("path"))
        ),
    }
    return xml_to_string(root), meta
