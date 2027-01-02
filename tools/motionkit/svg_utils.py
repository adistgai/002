"""SVG parsing, normalization, layer discovery and geometry helpers."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lxml import etree
from PIL import Image
import resvg_py

SVG_NS = "http://www.w3.org/2000/svg"
NSMAP = {None: SVG_NS}

DRAWABLE = {
    "path", "rect", "circle", "ellipse", "line", "polyline", "polygon",
    "g", "use", "text", "image", "switch",
}
SKIP_TAGS = {
    "defs", "title", "desc", "metadata", "style", "script", "foreignObject",
    "clipPath", "mask", "linearGradient", "radialGradient", "filter",
    "pattern", "symbol", "marker", "animate", "animateTransform", "animateMotion",
    "set", "mpath", "color-profile",
}
SHAPE_TAGS = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"}
PATH_LENGTH_TAGS = {"path", "line", "polyline", "polygon", "rect", "circle", "ellipse"}


@dataclass
class Layer:
    index: int
    id: str
    tag: str
    element: etree._Element
    bbox: tuple[float, float, float, float]  # x, y, w, h in viewBox units
    has_stroke: bool = False
    stroke_shapes: list[etree._Element] = field(default_factory=list)

    @property
    def center(self) -> tuple[float, float]:
        x, y, w, h = self.bbox
        return x + w / 2.0, y + h / 2.0


@dataclass
class Spec:
    name: str
    root: etree._Element
    viewbox: tuple[float, float, float, float]
    layers: list[Layer]
    warnings: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def vb_x(self) -> float:
        return self.viewbox[0]

    @property
    def vb_y(self) -> float:
        return self.viewbox[1]

    @property
    def vb_w(self) -> float:
        return self.viewbox[2]

    @property
    def vb_h(self) -> float:
        return self.viewbox[3]


def q(tag: str) -> str:
    return f"{{{SVG_NS}}}{tag}"


def local_name(element: etree._Element) -> str:
    return etree.QName(element).localname


def xml_to_string(root: etree._Element) -> str:
    return etree.tostring(root, encoding="unicode", xml_declaration=False)


def parse_viewbox(root: etree._Element) -> tuple[float, float, float, float]:
    vb = root.get("viewBox")
    if vb:
        parts = [float(p) for p in re.split(r"[\s,]+", vb.strip()) if p]
        if len(parts) == 4:
            return tuple(parts)  # type: ignore[return-value]
    w = parse_length(root.get("width"), 512.0)
    h = parse_length(root.get("height"), 512.0)
    return (0.0, 0.0, w, h)


def parse_length(value: str | None, default: float) -> float:
    if not value:
        return default
    m = re.match(r"^\s*([0-9.eE+-]+)\s*(px|pt|mm|cm|in|%)?\s*$", value)
    if not m:
        return default
    num = float(m.group(1))
    unit = m.group(2)
    if unit == "pt":
        num *= 96 / 72
    elif unit == "mm":
        num *= 96 / 25.4
    elif unit == "cm":
        num *= 96 / 2.54
    elif unit == "in":
        num *= 96
    return num


def _strip_unsafe(root: etree._Element, warnings: list[str]) -> None:
    for el in list(root.iter()):
        name = local_name(el)
        if name in ("script", "foreignObject"):
            warnings.append(f"Usunięto niebezpieczny element <{name}>")
            el.getparent().remove(el)
            continue
        for attr in list(el.attrib):
            low = attr.lower()
            if low.startswith("on"):
                warnings.append(f"Usunięto atrybut zdarzeniowy '{attr}'")
                del el.attrib[attr]
        href = el.get("href") or el.get("{http://www.w3.org/1999/xlink}href")
        if href and (href.startswith("http") or href.startswith("//") or href.startswith("file:")):
            warnings.append(f"Usunięto zewnętrzne odwołanie: {href[:80]}")
            for key in ("href", "{http://www.w3.org/1999/xlink}href"):
                if key in el.attrib:
                    del el.attrib[key]


def _unwrap_single_group(root: etree._Element) -> None:
    """Unwrap a plain top-level <g> wrapper so its children become layers."""
    children = [c for c in root if isinstance(c.tag, str)]
    if len(children) != 1 or local_name(children[0]) != "g":
        return
    g = children[0]
    blocking = {"transform", "opacity", "clip-path", "mask", "filter", "style"}
    if any(k in g.attrib for k in blocking):
        return
    if any(local_name(c) in SKIP_TAGS for c in g if isinstance(c.tag, str)):
        return
    idx = list(root).index(g)
    for offset, child in enumerate(list(g)):
        root.insert(idx + offset, child)
    root.remove(g)


def _is_stroked(element: etree._Element) -> bool:
    attr = element.get("stroke")
    if attr and attr not in ("none", "transparent"):
        return True
    for child in element.iter():
        s = child.get("stroke")
        if s and s not in ("none", "transparent"):
            return True
        style = child.get("style") or ""
        if re.search(r"stroke\s*:\s*(?!none|transparent)", style):
            return True
    style = element.get("style") or ""
    return bool(re.search(r"stroke\s*:\s*(?!none|transparent)", style))


def _collect_stroke_shapes(element: etree._Element) -> list[etree._Element]:
    shapes: list[etree._Element] = []
    for node in element.iter():
        if local_name(node) in PATH_LENGTH_TAGS:
            style = node.get("style") or ""
            stroke = node.get("stroke")
            has_stroke = (stroke and stroke not in ("none", "transparent")) or bool(
                re.search(r"stroke\s*:\s*(?!none|transparent)", style)
            )
            if has_stroke:
                shapes.append(node)
    return shapes


def render_png(
    svg_string: str,
    width: int,
    height: int,
    background: str | None = None,
) -> bytes:
    return resvg_py.svg_to_bytes(
        svg_string=svg_string,
        width=int(width),
        height=int(height),
        background=background,
    )


def _layer_bbox(root: etree._Element, layer: etree._Element, vb: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """Render a single layer in isolation and measure its alpha bounding box."""
    xs, ys, vw, vh = vb
    scale = min(1.0, 640.0 / max(vw, vh, 1.0))
    px_w = max(1, int(round(vw * scale)))
    px_h = max(1, int(round(vh * scale)))

    svg = etree.Element(q("svg"), nsmap=NSMAP)
    svg.set("viewBox", f"{xs} {ys} {vw} {vh}")
    svg.set("width", str(px_w))
    svg.set("height", str(px_h))
    for child in root:
        if local_name(child) in ("defs", "style"):
            svg.append(etree.fromstring(etree.tostring(child)))
    svg.append(etree.fromstring(etree.tostring(layer)))

    try:
        png = render_png(xml_to_string(svg), px_w, px_h)
        im = Image.open(io.BytesIO(png)).convert("RGBA")
        alpha = im.getchannel("A")
        box = alpha.getbbox()
    except Exception:
        box = None

    if not box:
        cx = xs + vw / 2
        cy = ys + vh / 2
        return (cx - 1, cy - 1, 2, 2)

    kx, ky = vw / px_w, vh / px_h
    x0 = xs + box[0] * kx
    y0 = ys + box[1] * ky
    x1 = xs + box[2] * kx
    y1 = ys + box[3] * ky
    return (x0, y0, max(x1 - x0, 1.0), max(y1 - y0, 1.0))


def load_spec(source: str | Path, measure: bool = True) -> Spec:
    """Parse an SVG file or string into a normalized, animatable Spec."""
    text = str(source)
    looks_like_svg = text.lstrip().startswith("<")
    path = Path("logo.svg") if looks_like_svg else Path(text)
    is_file = (not looks_like_svg) and path.is_file()
    raw = path.read_text(encoding="utf-8") if is_file else text
    parser = etree.XMLParser(remove_comments=True, remove_blank_text=True, resolve_entities=False)
    root = etree.fromstring(raw.encode("utf-8"), parser=parser)
    if local_name(root) != "svg":
        raise ValueError("Plik wejściowy nie jest dokumentem SVG (brak elementu <svg>)")

    name = path.stem if is_file else "logo"
    warnings: list[str] = []
    _strip_unsafe(root, warnings)

    if "viewBox" not in root.attrib:
        warnings.append("Brak viewBox — wygenerowano z width/height")
    vb = parse_viewbox(root)
    root.set("viewBox", f"{vb[0]} {vb[1]} {vb[2]} {vb[3]}")
    if root.nsmap.get(None) != SVG_NS:
        # dodajemy deklarację tylko, gdy dokument nie ma już domyślnej przestrzeni nazw
        root.set("xmlns", SVG_NS)
    root.attrib.pop("width", None)
    root.attrib.pop("height", None)
    # Preserve aspect ratio consistently
    root.set("preserveAspectRatio", root.get("preserveAspectRatio", "xMidYMid meet"))

    _unwrap_single_group(root)

    drawables = [c for c in root if isinstance(c.tag, str) and local_name(c) in DRAWABLE]
    skipped = [local_name(c) for c in root if isinstance(c.tag, str) and local_name(c) not in DRAWABLE and local_name(c) not in SKIP_TAGS]
    if skipped:
        warnings.append(f"Pominięto nieobsługiwane elementy najwyższego poziomu: {', '.join(sorted(set(skipped)))}")
    if not drawables:
        raise ValueError("Nie znaleziono żadnych warstw wektorowych do animacji")

    layers: list[Layer] = []
    for i, el in enumerate(drawables):
        lid = f"mk-layer-{i:03d}"
        el.set("id", lid)
        bbox = _layer_bbox(root, el, vb) if measure else (vb[0], vb[1], vb[2], vb[3])
        layers.append(
            Layer(
                index=i,
                id=lid,
                tag=local_name(el),
                element=el,
                bbox=bbox,
                has_stroke=_is_stroked(el),
                stroke_shapes=_collect_stroke_shapes(el),
            )
        )

    total_paths = sum(1 for _ in root.iter(q("path")))
    texts = sum(1 for _ in root.iter(q("text")))
    images = sum(1 for _ in root.iter(q("image")))
    filters = sum(1 for _ in root.iter(q("filter")))
    if texts:
        warnings.append(f"Znaleziono {texts} element(ów) <text> — rozważ zamianę na ścieżki (outline) przed eksportem")
    if images:
        warnings.append(f"Znaleziono {images} osadzonych obrazów rastrowych — animacje wektorowe będą działać tylko na części grafiki")
    if filters:
        warnings.append(f"Znaleziono {filters} filtr(ów) — eksport do GIF/MP4 może być wolniejszy")
    if total_paths > 300:
        warnings.append(f"Duża liczba ścieżek ({total_paths}) — rozważ optymalizację (motionkit optimize)")

    stats = {
        "layers": len(layers),
        "paths": total_paths,
        "texts": texts,
        "images": images,
        "filters": filters,
        "stroked_layers": sum(1 for l in layers if l.has_stroke),
    }
    return Spec(name=name, root=root, viewbox=vb, layers=layers, warnings=warnings, stats=stats)


def audit_report(spec: Spec) -> dict[str, Any]:
    return {
        "file": spec.name,
        "viewBox": list(spec.viewbox),
        "stats": spec.stats,
        "layers": [
            {
                "index": l.index,
                "id": l.id,
                "tag": l.tag,
                "bbox": [round(v, 2) for v in l.bbox],
                "center": [round(v, 2) for v in l.center],
                "stroked": l.has_stroke,
                "stroke_shapes": len(l.stroke_shapes),
            }
            for l in spec.layers
        ],
        "warnings": spec.warnings,
    }
