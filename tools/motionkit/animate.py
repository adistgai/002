"""Generate browser-ready animated SVG and deterministic per-frame SVG."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from lxml import etree

from .presets import MotionParams, clamp, frame_state, load_catalog
from .svg_utils import (
    NSMAP,
    SVG_NS,
    PATH_LENGTH_TAGS,
    Spec,
    q,
    xml_to_string,
)


def _output_root(spec: Spec, params: MotionParams) -> etree._Element:
    root = deepcopy(spec.root)
    if root.nsmap.get(None) != SVG_NS:
        root.set("xmlns", SVG_NS)
    w = params.width or round(spec.vb_w)
    h = params.height or round(spec.vb_h * (w / spec.vb_w))
    root.set("width", str(w))
    root.set("height", str(h))
    return root


def _wrap_layers(root: etree._Element, spec: Spec, clip_id: str | None = None) -> tuple[etree._Element, list[etree._Element]]:
    """Wrap each top-level layer in a dedicated <g>, optionally inside a wipe clip group."""
    if clip_id:
        holder = etree.Element(q("g"), {"clip-path": f"url(#{clip_id})"})
        insert_at = list(spec.root).index(spec.layers[0].element)
        root.insert(insert_at, holder)
    else:
        holder = root

    wrappers: list[etree._Element] = []
    for layer in spec.layers:
        element = root.find(f".//*[@id='{layer.id}']")
        if element is None:
            raise ValueError(f"Nie znaleziono warstwy {layer.id} w kopii SVG")
        parent = element.getparent()
        idx = list(parent).index(element)
        wrapper = etree.Element(q("g"), {"class": f"mk-layer-{layer.index}", "data-mk-id": layer.id})
        parent.remove(element)
        wrapper.append(element)
        parent.insert(idx, wrapper)
        wrappers.append(wrapper)
    return holder, wrappers


def _add_wipe_defs(root: etree._Element, spec: Spec, clip_id: str) -> etree._Element:
    defs = root.find(q("defs"))
    if defs is None:
        defs = etree.Element(q("defs"))
        root.insert(0, defs)
    clip = etree.SubElement(defs, q("clipPath"), {"id": clip_id})
    rect = etree.SubElement(
        clip,
        q("rect"),
        {
            "class": "mk-wipe-rect",
            "x": f"{spec.vb_x}",
            "y": f"{spec.vb_y}",
            "width": f"{spec.vb_w}",
            "height": f"{spec.vb_h}",
        },
    )
    return rect


def _prepare_draw_shapes(spec: Spec) -> None:
    """Normalize path lengths so stroke-dasharray: 1 reveals any shape correctly."""
    for layer in spec.layers:
        for shape in layer.stroke_shapes:
            if local := etree.QName(shape).localname:
                if local in PATH_LENGTH_TAGS and "stroke-dasharray" not in shape.attrib:
                    shape.set("pathLength", "1")


def _state_css(state: Any, include_dash: bool) -> str:
    tr = (
        f"translate({state.dx:.3f}px, {state.dy:.3f}px) "
        f"rotate({state.rot:.3f}deg) "
        f"scale({state.sx:.4f}, {state.sy:.4f})"
    )
    parts = [f"transform: {tr}", f"opacity: {clamp(state.opacity):.4f}"]
    if include_dash:
        parts.append(f"stroke-dashoffset: {1 - clamp(state.dash):.4f}")
    return "; ".join(parts)


def _state_attr(state: Any, cx: float, cy: float, include_dash: bool) -> dict[str, str]:
    tr = (
        f"translate({cx + state.dx:.3f} {cy + state.dy:.3f}) "
        f"rotate({state.rot:.3f}) "
        f"scale({state.sx:.4f} {state.sy:.4f}) "
        f"translate({-cx:.3f} {-cy:.3f})"
    )
    attrs = {"transform": tr, "opacity": f"{clamp(state.opacity):.4f}"}
    if include_dash:
        attrs["stroke-dasharray"] = "1"
        attrs["stroke-dashoffset"] = f"{1 - clamp(state.dash):.4f}"
    return attrs


def animated_svg(spec: Spec, params: MotionParams) -> str:
    """Build a self-contained SVG with CSS keyframe animation."""
    _prepare_draw_shapes(spec)
    root = _output_root(spec, params)
    clip_id = "mk-wipe-clip" if params.preset == "wipe-reveal" else None
    wipe_rect = _add_wipe_defs(root, spec, clip_id) if clip_id else None
    _, wrappers = _wrap_layers(root, spec, clip_id)

    steps = min(120, max(24, round(params.duration * params.fps)))
    include_dash = params.preset == "draw-on"
    iteration = "infinite" if params.loop else "1"
    fill_mode = "none" if params.loop else "both"

    css_lines: list[str] = []
    for i, wrapper in enumerate(wrappers):
        kf_name = f"mk-kf-{i}"
        keyframes: list[str] = []
        for step in range(steps + 1):
            t = step / steps
            state = frame_state(params.preset, i, len(wrappers), t, params)
            keyframes.append(f"  {t * 100:.2f}% {{ {_state_css(state, include_dash)} }}")
        css_lines.append(f"@keyframes {kf_name} {{\n" + "\n".join(keyframes) + "\n}")
        dash_rule = "stroke-dasharray: 1;" if include_dash else ""
        css_lines.append(
            f".mk-layer-{i} {{ transform-box: fill-box; transform-origin: center; "
            f"{dash_rule} animation: {kf_name} {params.duration:.3f}s linear 0s {fill_mode} {iteration}; }}"
        )

    if wipe_rect is not None:
        keyframes = []
        for step in range(steps + 1):
            t = step / steps
            state = frame_state(params.preset, 0, len(wrappers), t, params)
            keyframes.append(f"  {t * 100:.2f}% {{ width: {state.clip * spec.vb_w:.3f}px; }}")
        css_lines.append("@keyframes mk-wipe {\n" + "\n".join(keyframes) + "\n}")
        css_lines.append(
            f".mk-wipe-rect {{ animation: mk-wipe {params.duration:.3f}s linear 0s {fill_mode} {iteration}; }}"
        )

    style = root.find(q("style"))
    if style is None:
        style = etree.Element(q("style"))
        root.insert(0, style)
    style.text = "\n".join(css_lines)
    root.set("data-motion-preset", params.preset)
    root.set("data-motion-duration", f"{params.duration:.3f}")
    root.set("data-motion-loop", "true" if params.loop else "false")
    return xml_to_string(root)


def frame_svg(spec: Spec, params: MotionParams, t: float) -> str:
    """Build a static SVG at exact normalized time t (for raster export)."""
    _prepare_draw_shapes(spec)
    root = _output_root(spec, params)
    clip_id = "mk-wipe-clip" if params.preset == "wipe-reveal" else None
    wipe_rect = _add_wipe_defs(root, spec, clip_id) if clip_id else None
    _, wrappers = _wrap_layers(root, spec, clip_id)

    include_dash = params.preset == "draw-on"
    states = []
    for i, wrapper in enumerate(wrappers):
        state = frame_state(params.preset, i, len(wrappers), t, params)
        states.append(state)
        cx, cy = spec.layers[i].center
        for k, v in _state_attr(state, cx, cy, include_dash).items():
            wrapper.set(k, v)

    if wipe_rect is not None:
        wipe_rect.set("width", f"{states[0].clip * spec.vb_w:.3f}")

    return xml_to_string(root)


def preset_info() -> dict[str, Any]:
    return load_catalog()
